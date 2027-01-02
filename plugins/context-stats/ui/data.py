# -*- coding: utf-8 -*-
"""数据层 — SQLite 读取 + 模块级缓存（欢迎卡片 tab 专用）

设计约束（闭包）：
- 不导入 app.core 或 app.widgets 内部的任何模块
- 所有文件操作直接通过 sqlite3/stdlib 完成
- 基于 .drifox/sessions.db 文件直接读取数据
- 兼容两种消息存储：append-only 日志（messages 列存 df-log-v1:<head> 指针，
  正文在 session_message_objects、事件在 session_message_events）与旧版完整 JSON/zstd BLOB
- 当前 ui_process.lazy 在独立 UI 进程生成 HTML；查询仍保持有界 + 模块级缓存
"""

import json
import os
import sqlite3
import time
import traceback
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from loguru import logger


# ── 路径常量 ──────────────────────────────────────────────

_PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent.parent.parent
_DEV_DB_PATH = Path(os.environ.get("DRIFOX_DATA_DIR") or _PROJECT_ROOT / ".drifox") / "sessions.db"
_USER_DB_PATH = Path.home() / ".drifox" / "sessions.db"

# 探测结果缓存：db 文件运行期不会移动，避免每次渲染都 stat 两条路径
_found_db_path: Optional[Path] = None


def _find_db() -> Optional[Path]:
    """查找 sessions.db 文件路径（开发环境 → 用户目录兜底）"""
    global _found_db_path
    if _found_db_path is not None and _found_db_path.exists():
        return _found_db_path
    _found_db_path = None
    if _DEV_DB_PATH.exists():
        _found_db_path = _DEV_DB_PATH
    elif not os.environ.get("DRIFOX_DATA_DIR") and _USER_DB_PATH.exists():
        _found_db_path = _USER_DB_PATH
    return _found_db_path


# ── Token 快速估算 ────────────────────────────────────────

# 删除表：删除全部 CJK 统一表意文字后长度差即中文字符数。
# str.translate 走 C 层实现，比逐字符 Python 循环快 ~2.5x（9 万字符 ≈ 4ms）。
_CJK_DELETE_TABLE = str.maketrans("", "", "".join(map(chr, range(0x4E00, 0x9FFF + 1))))


def _fast_estimate_tokens(text: str) -> int:
    """快速估算文本的 token 数（无需 tiktoken 依赖）

    经验公式（cl100k_base 类分词器近似，覆盖 GPT/DeepSeek/Qwen/Claude）：
    - 中文约 1.2 token/字
    - 英文/代码约 1 token / 4 字符
    """
    if not text:
        return 0
    chinese = len(text) - len(text.translate(_CJK_DELETE_TABLE))
    non_chinese = len(text) - chinese
    estimated = int(chinese * 1.2 + non_chinese / 4.0)
    return max(1, estimated)


# ── append-only 消息日志（df-log-v1）读取 ────────────────

_LOG_PREFIX = "df-log-v1:"
_DIGEST_SIZE = 32
_ESTIMATE_TEXT_LIMIT = 50000

try:  # Python 3.14+ PEP 784；宿主锁定 3.14，缺失时跳过压缩数据估算
    from compression import zstd as _zstd
except Exception:  # pragma: no cover
    _zstd = None


def _parse_head(raw) -> int:
    """解析 append-only 消息日志指针 df-log-v1:<head>；旧格式（JSON/BLOB）返回 0"""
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
        conn = sqlite3.connect(db_path.resolve().as_uri() + "?mode=ro", uri=True, timeout=3)
        conn.row_factory = sqlite3.Row
        return conn
    except Exception as e:
        logger.error(f"[ContextStats] 无法打开数据库: {e}")
        return None


def _is_compacted(raw) -> bool:
    """兼容宿主的 JSON、ZSTD 状态，单条损坏时仍可统计其他会话。"""
    if not raw:
        return False
    try:
        state = json.loads(_decode_blob(raw))
    except (ValueError, RecursionError):
        return False
    return isinstance(state, dict) and state.get("active") is True


def _empty_stats(error: Optional[str] = None) -> dict:
    return {
        "daily_tokens": [],
        "daily_messages": [],
        "total_tokens": 0,
        "total_messages": 0,
        "daily_sessions": [],
        "total_sessions": 0,
        "sessions_per_project": {},
        "total_compacted": 0,
        "compaction_rate": 0.0,
        "avg_messages_per_session": 0.0,
        "error": error,
    }


def _fetch_stats() -> dict:
    """从数据库读取近 14 天统计

    Returns:
        dict with keys:
        - daily_tokens: List[Tuple[str, int]] (MM-DD, 估算 token 数), 最近 14 天
        - daily_messages: List[Tuple[str, int]] (MM-DD, 消息数), 最近 14 天
        - total_tokens: int（近 14 天 token 合计）
        - total_messages: int（近 14 天消息合计）
        - daily_sessions / total_sessions / sessions_per_project: 会话分布
        - total_compacted / compaction_rate / avg_messages_per_session: 压缩与消息统计
        - error: Optional[str]
    """
    result = _empty_stats()

    conn = _get_db_connection()
    if conn is None:
        result["error"] = "无法连接到数据库"
        return result

    try:
        cursor = conn.cursor()

        # 1. ═══ 最近 14 天日期轴 ═══
        today = datetime.now().date()
        date_labels = [
            (today - timedelta(days=i)).strftime("%m-%d") for i in range(13, -1, -1)
        ]
        daily_tokens_map: Dict[str, int] = {dl: 0 for dl in date_labels}
        daily_messages_map: Dict[str, int] = {dl: 0 for dl in date_labels}
        daily_sessions = dict.fromkeys(date_labels, 0)
        projects = result["sessions_per_project"]

        # 2. ═══ 近 14 天会话逐条读取（messages 只取前 16 字节判断格式） ═══
        #    新格式（append-only）：messages 列仅存指针 df-log-v1:<head>，
        #    正文在 session_message_objects、变更在 session_message_events，
        #    且 message_count 列不再等于完整消息数 → 消息数按事件日志重放；
        #    旧格式：messages 列是完整 JSON/zstd BLOB，message_count 仍可信。
        #    DATE(created_at) 输出恒为 'YYYY-MM-DD'，[5:] 切片直接得 'MM-DD'
        columns = {row["name"] for row in cursor.execute("PRAGMA table_info(sessions)")}
        state = "compaction_state" if "compaction_state" in columns else "NULL"
        cursor.execute(
            f"SELECT session_id, project, {state} as state, DATE(created_at) as day, "
            "COALESCE(message_count, 0) as message_count, "
            "COALESCE(context_usage, 0) as context_usage, "
            "substr(messages, 1, 16) as msg_head "
            "FROM sessions "
            "WHERE created_at >= ? AND created_at < ? "
            "AND COALESCE(project, '') NOT GLOB '__archived__*' "
            "ORDER BY created_at DESC",
            ((today - timedelta(days=13)).isoformat(), (today + timedelta(days=1)).isoformat()),
        )
        log_heads: Dict[str, int] = {}
        log_days: Dict[str, str] = {}
        legacy_zero: List[Tuple[str, str]] = []
        log_zero: List[Tuple[str, int, str]] = []
        for row in cursor:
            day_str = row["day"]
            if not day_str:
                continue
            label = day_str[5:]
            if label not in daily_messages_map:
                continue
            daily_sessions[label] += 1
            if project := row["project"]:
                projects[project] = projects.get(project, 0) + 1
            if _is_compacted(row["state"]):
                result["total_compacted"] += 1
            sid = row["session_id"]
            head = _parse_head(row["msg_head"])
            if head:
                log_heads[sid] = head
                log_days[sid] = label
            else:
                daily_messages_map[label] += row["message_count"]
            usage = row["context_usage"]
            if usage > 0:
                daily_tokens_map[label] += usage
            elif head:
                log_zero.append((sid, head, label))
            else:
                legacy_zero.append((sid, label))

        # 3. ═══ 新格式消息数：事件日志重放（区间替换净增量 = refs 条数 - removed） ═══
        for sid, count in _log_message_counts(conn, log_heads).items():
            label = log_days.get(sid)
            if label:
                daily_messages_map[label] += count

        # 4. ═══ 回退：context_usage=0 的会话估算 token（各取最近 100 条足够反映趋势） ═══
        for sid, head, label in log_zero[:100]:
            daily_tokens_map[label] += _estimate_log_tokens(conn, sid, head)
        for sid, label in legacy_zero[:100]:
            row = conn.execute(
                "SELECT messages FROM sessions WHERE session_id = ?", (sid,)
            ).fetchone()
            if row is None or row["messages"] is None:
                continue
            text = _decode_blob(row["messages"])[:_ESTIMATE_TEXT_LIMIT]
            daily_tokens_map[label] += _fast_estimate_tokens(text)

        # 5. ═══ 组装结果 ═══
        for dl in date_labels:
            result["daily_tokens"].append((dl, daily_tokens_map[dl]))
            result["daily_messages"].append((dl, daily_messages_map[dl]))

        result["total_tokens"] = sum(v for _, v in result["daily_tokens"])
        result["total_messages"] = sum(v for _, v in result["daily_messages"])
        result["daily_sessions"] = list(daily_sessions.items())
        result["total_sessions"] = count = sum(daily_sessions.values())
        if count:
            result["avg_messages_per_session"] = result["total_messages"] / count
            result["compaction_rate"] = result["total_compacted"] / count

        conn.close()
    except Exception as e:
        result["error"] = f"{e}"
        logger.error(f"[ContextStats] 数据读取失败: {e}\n{traceback.format_exc()}")
        try:
            conn.close()
        except Exception:
            pass

    return result


# ── 模块级缓存 ───────────────────────────────────────────

# 缓存 TTL：db mtime 变化（新会话写入）后 TTL 内不重查，
# 避免用户在欢迎卡片各 tab 间快速切换时反复全表查询；60s 数据新鲜度足够。
_CACHE_TTL_SECONDS = 60.0

_cache: dict = {"key": None, "ts": 0.0, "data": None}


def get_stats() -> dict:
    """带模块级缓存的统计读取（主线程安全、轻量）

    缓存 key = (主库及 WAL 修改时间, 当天日期)：
    - key 相同且无查询错误（db 未变化）→ 命中
    - key 变化但 TTL 内（60s）→ 用旧数据，避免快速切 tab 反复查询
    - key 变化且超过 TTL → 重查
    - 跨天 → 日期键变化自动重查
    - 无 db → 返回空结果避免反复失败查询
    """
    global _cache

    db_path = _find_db()
    if db_path is None:
        return _empty_stats("无法连接到数据库")

    # SQLite 写入可先落到 WAL，主库时间戳可能数分钟保持不变。
    revisions = []
    for path in (db_path, db_path.with_name(db_path.name + "-wal")) if db_path else ():
        try:
            revisions.append(path.stat().st_mtime_ns)
        except OSError:
            revisions.append(0)
    revision = tuple(revisions)
    day_key = datetime.now().strftime("%Y-%m-%d")
    cache_key = (revision, day_key)

    # 1) db 未变化 → 永远命中（get 防御：缓存可能被测试/热重载置空）
    cached = _cache.get("data")
    cached_key = _cache.get("key")
    age = time.monotonic() - _cache.get("ts", 0.0)
    if cached_key == cache_key and isinstance(cached, dict) and not cached.get("error"):
        return cached
    # 2) 变化但 TTL 内 → 旧数据兜底（防快速切 tab 反复查询）
    if isinstance(cached, dict) and cached_key and cached_key[1] == day_key:
        # Never let a transient SQLite failure stick permanently to an unchanged mtime.
        ttl = 5.0 if cached.get("error") else _CACHE_TTL_SECONDS
        if age < ttl:
            return cached

    data = _fetch_stats()
    _cache = {"key": cache_key, "ts": time.monotonic(), "data": data}
    return data
