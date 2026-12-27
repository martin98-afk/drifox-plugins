# -*- coding: utf-8 -*-
"""context-stats 合并用量面板后的回归测试：旧格式与 append-only（df-log-v1）消息日志统计口径"""

import importlib.util
import json
import sqlite3
import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest

_UI_DIR = Path(__file__).resolve().parent.parent / "plugins" / "context-stats" / "ui"


@pytest.fixture(scope="module")
def data_mod():
    spec = importlib.util.spec_from_file_location("cus_data", _UI_DIR / "data.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["cus_data"] = mod
    spec.loader.exec_module(mod)
    return mod


def _digest(tag: str) -> bytes:
    import hashlib

    return hashlib.sha256(tag.encode("utf-8")).digest()


def _zstd_blob(text: str) -> bytes:
    """构造宿主 serde 序列化格式（ZSTD\x01 + zstd frame）"""
    from compression import zstd

    raw = text.encode("utf-8")
    comp = zstd.ZstdCompressor(level=3)
    comp.set_pledged_input_size(len(raw))
    return b"ZSTD\x01" + comp.compress(raw) + comp.flush()


@pytest.fixture()
def mock_db(tmp_path, monkeypatch, data_mod):
    db_path = tmp_path / "sessions.db"
    conn = sqlite3.connect(str(db_path))
    conn.execute(
        "CREATE TABLE sessions ("
        "id INTEGER PRIMARY KEY, session_id TEXT, project TEXT, created_at TEXT, "
        "message_count INTEGER, context_usage INTEGER, messages BLOB, compaction_state TEXT)"
    )
    conn.execute(
        "CREATE TABLE session_message_events ("
        "session_id TEXT, revision INTEGER, position INTEGER, removed INTEGER, refs BLOB)"
    )
    conn.execute(
        "CREATE TABLE session_message_objects ("
        "session_id TEXT, digest BLOB, body BLOB, extra BLOB)"
    )

    today = datetime.now()
    day2 = (today - timedelta(days=2)).strftime("%Y-%m-%d")

    # 旧格式会话：context_usage 有值，message_count=5
    conn.execute(
        "INSERT INTO sessions (session_id, project, created_at, message_count, context_usage, messages, compaction_state) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        ("legacy-1", "proj-a", f"{day2} 10:00:00", 5, 1000, b'[{"role":"user"}]', None),
    )
    # 旧格式会话：context_usage=0，zstd BLOB → 解压后估算
    conn.execute(
        "INSERT INTO sessions (session_id, project, created_at, message_count, context_usage, messages, compaction_state) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (
            "legacy-2",
            "proj-a",
            f"{day2} 11:00:00",
            3,
            0,
            _zstd_blob("中文内容" * 100),
            '{"active":true}',
        ),
    )
    # 新格式会话 A：message_count 失真（1），事件日志重放当前 2 条；context_usage 有值
    sid_a = "log-a"
    d1, d2 = _digest("a1"), _digest("a2")
    conn.execute(
        "INSERT INTO sessions (session_id, project, created_at, message_count, context_usage, messages, compaction_state) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (sid_a, "proj-b", f"{day2} 12:00:00", 1, 5000, b"df-log-v1:2", None),
    )
    conn.execute("INSERT INTO session_message_events VALUES (?,?,?,?,?)", (sid_a, 1, 0, 0, d1 + d2))
    conn.execute("INSERT INTO session_message_events VALUES (?,?,?,?,?)", (sid_a, 2, 1, 1, d2))
    # 新格式会话 B：context_usage=0 → 重放 objects 正文估算 token
    sid_b = "log-b"
    d3 = _digest("b1")
    body = _zstd_blob(json.dumps({"role": "user", "content": "中文内容" * 100}, ensure_ascii=False))
    conn.execute(
        "INSERT INTO sessions (session_id, project, created_at, message_count, context_usage, messages, compaction_state) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (sid_b, "proj-b", f"{day2} 13:00:00", 0, 0, b"df-log-v1:1", None),
    )
    conn.execute("INSERT INTO session_message_events VALUES (?,?,?,?,?)", (sid_b, 1, 0, 0, d3))
    conn.execute("INSERT INTO session_message_objects VALUES (?,?,?,?)", (sid_b, d3, body, None))
    # 归档项目：不应计入
    conn.execute(
        "INSERT INTO sessions (session_id, project, created_at, message_count, context_usage, messages, compaction_state) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        ("archived-1", "__archived__/old", f"{day2} 09:00:00", 50, 50000, b"", None),
    )
    conn.commit()
    conn.close()

    monkeypatch.setattr(data_mod, "_find_db", lambda: db_path)
    return db_path


def test_parse_head(data_mod):
    assert data_mod._parse_head(b"df-log-v1:12") == 12
    assert data_mod._parse_head("df-log-v1:3") == 3
    assert data_mod._parse_head(b"df-log-v1:0") == 0
    assert data_mod._parse_head(b"ZSTD\x01\x00\x01") == 0
    assert data_mod._parse_head(None) == 0


def test_fetch_stats_append_only(mock_db, data_mod):
    stats = data_mod._fetch_stats()
    assert stats["error"] is None

    # 4 个非归档会话；归档排除
    assert stats["total_sessions"] == 4
    # 消息数：legacy 5 + 3 + 新格式 A 2 + 新格式 B 1 = 11（A 的 message_count=1 不生效）
    assert stats["total_messages"] == 11
    # token：known = 1000 + 5000，回退估算 > 0
    assert stats["total_tokens"] > 6000
    # 压缩会话：legacy-2 的 compaction_state 含 active:true
    assert stats["total_compacted"] == 1
    assert stats["compaction_rate"] == pytest.approx(0.25)
    assert stats["sessions_per_project"] == {"proj-a": 2, "proj-b": 2}

    day2 = (datetime.now() - timedelta(days=2)).strftime("%m-%d")
    msgs = dict(stats["daily_messages"])
    toks = dict(stats["daily_tokens"])
    sessions = dict(stats["daily_sessions"])
    assert sessions[day2] == 4
    assert msgs[day2] == 11
    assert toks[day2] > 6000
    # 窗口外补零
    assert len(stats["daily_tokens"]) == 14
    assert stats["avg_messages_per_session"] == pytest.approx(11 / 4, abs=0.05)


def test_window_archive_prefix_and_compaction_formats(mock_db, data_mod):
    today = datetime.now().date()
    with sqlite3.connect(mock_db) as conn:
        conn.executemany(
            "INSERT INTO sessions (session_id, project, created_at, message_count, context_usage, compaction_state) "
            "VALUES (?, ?, ?, 1, 123, ?)",
            [
                ("begin", "xxarchivedyy", (today - timedelta(days=13)).isoformat(), _zstd_blob('{"active": true}')),
                ("today", "proj-c", today.isoformat(), "invalid"),
                ("future", "proj-c", (today + timedelta(days=1)).isoformat(), None),
                ("past", "proj-c", (today - timedelta(days=14)).isoformat(), None),
            ],
        )
    conn.close()
    stats = data_mod._fetch_stats()
    assert stats["error"] is None
    assert stats["total_sessions"] == 6 and stats["total_compacted"] == 2
    assert stats["sessions_per_project"]["xxarchivedyy"] == 1
    assert stats["daily_sessions"][0][1] == stats["daily_sessions"][-1][1] == 1


def test_database_without_compaction_column(mock_db, data_mod):
    with sqlite3.connect(mock_db) as conn:
        conn.execute("ALTER TABLE sessions DROP COLUMN compaction_state")
    conn.close()
    stats = data_mod._fetch_stats()
    assert stats["error"] is None
    assert stats["total_sessions"] == 4 and stats["total_compacted"] == 0
