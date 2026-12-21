# -*- coding: utf-8 -*-
"""数据层 — SQLite 读取 + Token 估算 + 异步 Worker

设计约束（闭包）：
- 不导入 app.core 或 app.widgets 内部的任何模块
- 所有文件操作直接通过 sqlite3/stdlib 完成
- 基于 .drifox/sessions.db 文件直接读取数据
"""

import sqlite3
import traceback
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from PyQt5.QtCore import QObject, pyqtSignal
from loguru import logger

try:  # Python 3.14+ PEP 784；宿主锁定 3.14，缺失时跳过压缩数据估算
    from compression import zstd as _zstd
except Exception:  # pragma: no cover
    _zstd = None


# ── 路径常量 ──────────────────────────────────────────────

_PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent.parent
_DEV_DB_PATH = _PROJECT_ROOT / ".drifox" / "sessions.db"
_USER_DB_PATH = Path.home() / ".drifox" / "sessions.db"


def _find_db() -> Optional[Path]:
    """查找 sessions.db 文件路径（开发环境 → 用户目录兜底）"""
    if _DEV_DB_PATH.exists():
        return _DEV_DB_PATH
    if _USER_DB_PATH.exists():
        return _USER_DB_PATH
    return None


# ── Token 快速估算 ────────────────────────────────────────


def _fast_estimate_tokens(text: str) -> int:
    """快速估算文本的 token 数（无需 tiktoken 依赖）

    经验公式（cl100k_base 类分词器近似，覆盖 GPT/DeepSeek/Qwen/Claude）：
    - 中文约 1.2 token/字
    - 英文/代码约 1 token / 4 字符
    """
    if not text:
        return 0
    chinese = sum(1 for c in text if "\u4e00" <= c <= "\u9fff")
    non_chinese = len(text) - chinese
    estimated = int(chinese * 1.2 + non_chinese / 4.0)
    return max(1, estimated)


def _estimate_messages_tokens(messages_json: str) -> int:
    """估算整条会话消息 JSON 的 token 数（快速但不精确）"""
    if not messages_json:
        return 0
    if isinstance(messages_json, str) and len(messages_json) > 10:
        return _fast_estimate_tokens(messages_json)
    return 0


# ── append-only 消息日志（df-log-v1）读取 ────────────────

_LOG_PREFIX = "df-log-v1:"
_DIGEST_SIZE = 32
_ESTIMATE_TEXT_LIMIT = 100000


def _parse_head(raw) -> int:
    """解析 append-only 消息日志指针 df-log-v1:<head>；旧格式（JSON/zstd BLOB）返回 0"""
    if isinstance(raw, (bytes, bytearray, memoryview)):
        raw = bytes(raw).decode("ascii", "ignore")
    if not isinstance(raw, str) or not raw.startswith(_LOG_PREFIX):
        return 0
    try:
        head = int(raw[len(_LOG_PREFIX):])
    except ValueError:
        return 0
    return head if head > 0 else 0


def _decode_blob(data) -> str:
    """解压宿主 serde 序列化数据（ZSTD\x01 / JSON\x01 / 原始 JSON）为文本"""
    if isinstance(data, str):
        return data
    if not isinstance(data, (bytes, bytearray, memoryview)):
        return ""
    raw = bytes(data)
    if raw.startswith(b"ZSTD\x01"):
        if _zstd is None:
            return ""
        try:
            raw = _zstd.ZstdDecompressor().decompress(raw[5:])
        except Exception:
            return ""
    elif raw.startswith(b"JSON\x01"):
        raw = raw[5:]
    return raw.decode("utf-8", "ignore")


def _log_message_counts(conn: sqlite3.Connection, heads: Dict[str, int]) -> Dict[str, int]:
    """按事件日志计算当前消息数：每个事件是区间替换，净增量 = refs 条数 - removed"""
    counts: Dict[str, int] = {}
    sids = list(heads)
    for start in range(0, len(sids), 400):
        batch = sids[start:start + 400]
        placeholders = ",".join("?" * len(batch))
        rows = conn.execute(
            f"SELECT session_id, revision, removed, length(refs) AS ref_bytes "
            f"FROM session_message_events WHERE session_id IN ({placeholders})",
            batch,
        ).fetchall()
        for row in rows:
            sid = row["session_id"]
            if row["revision"] <= heads[sid]:
                counts[sid] = counts.get(sid, 0) + row["ref_bytes"] // _DIGEST_SIZE - row["removed"]
    return counts


def _estimate_log_tokens(conn: sqlite3.Connection, sid: str, head: int) -> int:
    """重放当前消息（区间替换）并解压正文估算 token"""
    refs: List[bytes] = []
    for _rev, pos, removed, data in conn.execute(
        "SELECT revision, position, removed, refs FROM session_message_events "
        "WHERE session_id = ? AND revision <= ? ORDER BY revision",
        (sid, head),
    ):
        if len(data) % _DIGEST_SIZE or pos < 0 or removed < 0 or pos + removed > len(refs):
            return 0
        refs[pos:pos + removed] = [
            data[i:i + _DIGEST_SIZE] for i in range(0, len(data), _DIGEST_SIZE)
        ]
    if not refs:
        return 0
    total = 0
    budget = _ESTIMATE_TEXT_LIMIT
    for start in range(0, len(refs), 400):
        batch = refs[start:start + 400]
        placeholders = ",".join("?" * len(batch))
        rows = conn.execute(
            f"SELECT digest, body, extra FROM session_message_objects "
            f"WHERE session_id = ? AND digest IN ({placeholders})",
            (sid, *batch),
        ).fetchall()
        objects = {row["digest"]: row for row in rows}
        for key in batch:
            row = objects.get(key)
            if row is None or budget <= 0:
                continue
            text = _decode_blob(row["body"])
            if row["extra"]:
                text += _decode_blob(row["extra"])
            if len(text) > budget:
                text = text[:budget]
            total += _fast_estimate_tokens(text)
            budget -= len(text)
    return total


# ── SQLite 数据读取 ──────────────────────────────────────


def _get_db_connection() -> Optional[sqlite3.Connection]:
    """获取 SQLite 数据库连接（只读模式）"""
    db_path = _find_db()
    if db_path is None:
        return None
    try:
        conn = sqlite3.connect(str(db_path), timeout=3)
        conn.row_factory = sqlite3.Row
        return conn
    except Exception as e:
        logger.error(f"[ContextUsageStats] 无法打开数据库: {e}")
        return None


def _fetch_session_stats() -> dict:
    """从数据库中读取会话统计数据

    Returns:
        dict with keys:
        - total_sessions: int
        - total_messages: int
        - total_tokens: int
        - avg_daily_tokens: int
        - total_compacted: int (已压缩会话数)
        - daily_sessions: List[Tuple[str, int]] (日期, 会话数), 最近 14 天
        - daily_messages: List[Tuple[str, int]] (日期, 消息数), 最近 14 天
        - daily_tokens: List[Tuple[str, int]] (日期, 估算 token 数), 最近 14 天
        - sessions_per_project: Dict[str, int]
        - avg_messages_per_session: float
        - compaction_rate: float
        - error: Optional[str]
    """
    result = {
        "total_sessions": 0,
        "total_messages": 0,
        "total_tokens": 0,
        "avg_daily_tokens": 0,
        "total_compacted": 0,
        "daily_sessions": [],
        "daily_messages": [],
        "daily_tokens": [],
        "sessions_per_project": {},
        "avg_messages_per_session": 0.0,
        "compaction_rate": 0.0,
        "error": None,
    }

    conn = _get_db_connection()
    if conn is None:
        result["error"] = "无法连接到数据库"
        return result

    try:
        cursor = conn.cursor()

        # 1. ═══ 一次读取全部非归档会话的轻量元数据 ═══
        #    新格式（append-only）：messages 列仅存指针 df-log-v1:<head>，
        #    正文在 session_message_objects、变更在 session_message_events，
        #    且 message_count 列不再等于完整消息数 → 消息数按事件日志重放；
        #    旧格式：messages 列是完整 JSON/zstd BLOB，message_count 仍可信。
        cursor.execute(
            "SELECT session_id, DATE(created_at) as day, "
            "COALESCE(message_count, 0) as message_count, "
            "COALESCE(context_usage, 0) as context_usage, "
            "substr(messages, 1, 16) as msg_head, "
            "project, "
            "CASE WHEN instr(compaction_state, '\"active\":true') > 0 THEN 1 ELSE 0 END as compacted "
            "FROM sessions WHERE project NOT LIKE '__archived__%'"
        )
        today = datetime.now()
        date_labels = [(today - timedelta(days=i)).strftime("%m-%d") for i in range(13, -1, -1)]
        daily_sessions_map: Dict[str, int] = {dl: 0 for dl in date_labels}
        daily_messages_map: Dict[str, int] = {dl: 0 for dl in date_labels}
        daily_tokens_map: Dict[str, int] = {dl: 0 for dl in date_labels}

        total_sessions = 0
        total_messages = 0
        total_tokens_known = 0
        compacted_count = 0
        projects: Dict[str, int] = {}
        log_heads: Dict[str, int] = {}
        log_days: Dict[str, str] = {}
        legacy_zero: List[Tuple[str, Optional[str]]] = []
        log_zero: List[Tuple[str, int, Optional[str]]] = []

        for row in cursor.fetchall():
            total_sessions += 1
            project = row["project"]
            projects[project] = projects.get(project, 0) + 1
            if row["compacted"]:
                compacted_count += 1

            day_str = row["day"]
            label: Optional[str] = None
            if day_str:
                try:
                    label = datetime.strptime(day_str, "%Y-%m-%d").strftime("%m-%d")
                except (ValueError, TypeError):
                    label = None
            if label not in daily_sessions_map:
                label = None  # 14 天窗口外
            if label:
                daily_sessions_map[label] += 1

            sid = row["session_id"]
            head = _parse_head(row["msg_head"])
            if head:
                log_heads[sid] = head
                if label:
                    log_days[sid] = label
            else:
                total_messages += row["message_count"]
                if label:
                    daily_messages_map[label] += row["message_count"]

            usage = row["context_usage"]
            if usage > 0:
                total_tokens_known += usage
                if label:
                    daily_tokens_map[label] += usage
            elif head:
                log_zero.append((sid, head, label))
            else:
                legacy_zero.append((sid, label))

        # 2. ═══ 新格式消息数：事件日志重放（区间替换净增量 = refs 条数 - removed） ═══
        for sid, count in _log_message_counts(conn, log_heads).items():
            total_messages += count
            label = log_days.get(sid)
            if label:
                daily_messages_map[label] += count

        # 3. ═══ Token 回退：context_usage=0 的会话估算 ═══
        total_tokens_estimated = 0
        for sid, head, label in log_zero:
            tokens = _estimate_log_tokens(conn, sid, head)
            total_tokens_estimated += tokens
            if label:
                daily_tokens_map[label] += tokens
        for sid, label in legacy_zero:
            row = conn.execute(
                "SELECT messages FROM sessions WHERE session_id = ?", (sid,)
            ).fetchone()
            if row is None or row["messages"] is None:
                continue
            text = _decode_blob(row["messages"])[:_ESTIMATE_TEXT_LIMIT]
            tokens = _fast_estimate_tokens(text)
            total_tokens_estimated += tokens
            if label:
                daily_tokens_map[label] += tokens

        result["total_sessions"] = total_sessions
        result["total_messages"] = total_messages
        result["total_tokens"] = total_tokens_known + total_tokens_estimated
        result["total_compacted"] = compacted_count
        result["compaction_rate"] = compacted_count / total_sessions if total_sessions > 0 else 0.0
        result["sessions_per_project"] = dict(sorted(projects.items(), key=lambda kv: -kv[1]))

        for dl in date_labels:
            result["daily_sessions"].append((dl, daily_sessions_map[dl]))
            result["daily_messages"].append((dl, daily_messages_map[dl]))
            result["daily_tokens"].append((dl, daily_tokens_map[dl]))

        # 6. ═══ 平均消息数 / 日均 token ═══
        result["avg_messages_per_session"] = round(total_messages / total_sessions, 1) if total_sessions > 0 else 0.0

        total_in_window = sum(v for _, v in result["daily_tokens"])
        result["avg_daily_tokens"] = int(round(total_in_window / 14)) if total_in_window > 0 else 0

        conn.close()
    except Exception as e:
        result["error"] = f"{e}"
        logger.error(f"[ContextUsageStats] 数据读取失败: {e}\n{traceback.format_exc()}")
        try:
            conn.close()
        except Exception:
            pass

    return result


# ── 异步工作器 ───────────────────────────────────────────


class _DataWorker(QObject):
    """后台线程执行数据库读取"""

    finished = pyqtSignal(object)
    error = pyqtSignal(str)

    def __init__(self):
        super().__init__()

    def run(self):
        try:
            data = _fetch_session_stats()
            self.finished.emit(data)
        except Exception as e:
            self.error.emit(f"{e}\n{traceback.format_exc()}")
