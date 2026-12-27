# -*- coding: utf-8 -*-
"""context-stats 插件测试

模拟 DriFox 运行时加载方式：
- 把 plugins/context-stats/ui 加入 sys.path
- 以 ui_plugin_context_stats 包名从文件加载（与 UIPluginRegistry.load_plugin 一致）
- 测试 data.py 聚合 / 缓存 / render.py echarts option 生成
"""

import importlib.util
import json
import sqlite3
import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest

_UI_DIR = Path(__file__).resolve().parent.parent / "plugins" / "context-stats" / "ui"


def _load_plugin_package():
    """以 ui_plugin_context_stats 包名加载插件 ui 包（与运行时一致）"""
    module_name = "ui_plugin_context_stats"
    if module_name in sys.modules:
        return sys.modules[module_name]
    if str(_UI_DIR) not in sys.path:
        sys.path.insert(0, str(_UI_DIR))
    spec = importlib.util.spec_from_file_location(module_name, _UI_DIR / "__init__.py")
    assert spec is not None and spec.loader is not None, "无法加载插件包"
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)

    class _FakeRegistry:
        """记录 register_welcome_tab 调用（触发子模块延迟导入）"""

        def __init__(self):
            self.tabs = {}

        def register_welcome_tab(
            self, plugin_name, mode_key, label, render_func, priority=0, metadata=None
        ):
            self.tabs[mode_key] = (label, render_func)

    module.register_ui(_FakeRegistry())
    return module


@pytest.fixture(scope="module")
def plugin():
    return _load_plugin_package()


@pytest.fixture()
def mock_db(tmp_path, monkeypatch):
    """创建带数据的 SQLite 测试库，替换插件 data 模块的 _find_db"""
    _load_plugin_package()
    data_mod = sys.modules["ui_plugin_context_stats.data"]

    db_path = tmp_path / "sessions.db"
    conn = sqlite3.connect(str(db_path))
    conn.execute(
        "CREATE TABLE sessions ("
        "id INTEGER PRIMARY KEY, session_id TEXT, project TEXT, created_at TEXT, "
        "message_count INTEGER, context_usage INTEGER, messages TEXT, compaction_state TEXT)"
    )

    today = datetime.now()
    # 3 天前：有 context_usage 的会话
    for i in range(1, 4):
        day = (today - timedelta(days=i)).strftime("%Y-%m-%d")
        conn.execute(
            "INSERT INTO sessions (session_id, project, created_at, message_count, context_usage, messages, compaction_state) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (f"legacy-{i}", "test-proj", f"{day} 10:00:00", 5, 1000, '[{"role":"user"}]', None),
        )
    # 5 天前：context_usage 缺失 → 走 messages 估算
    day5 = (today - timedelta(days=5)).strftime("%Y-%m-%d")
    conn.execute(
        "INSERT INTO sessions (session_id, project, created_at, message_count, context_usage, messages, compaction_state) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        ("legacy-5", "test-proj", f"{day5} 12:00:00", 8, 0, "中文内容" * 100, None),
    )
    # 20 天前：超出 14 天窗口，不应计入
    day20 = (today - timedelta(days=20)).strftime("%Y-%m-%d")
    conn.execute(
        "INSERT INTO sessions (session_id, project, created_at, message_count, context_usage, messages, compaction_state) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        ("legacy-20", "test-proj", f"{day20} 09:00:00", 99, 99999, "", None),
    )
    # 归档项目：不应计入
    conn.execute(
        "INSERT INTO sessions (session_id, project, created_at, message_count, context_usage, messages, compaction_state) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        ("archived-1", "__archived__/old", f"{day5} 08:00:00", 50, 50000, "", None),
    )
    conn.commit()
    conn.close()

    monkeypatch.setattr(data_mod, "_find_db", lambda: db_path)
    monkeypatch.setattr(data_mod, "_cache", {})  # 清缓存
    return db_path


# ── data.py ───────────────────────────────────────────────


def test_fetch_stats_aggregation(mock_db):
    """聚合正确性：14 天窗口、context_usage 直读、fallback 估算、归档排除"""
    _load_plugin_package()
    data_mod = sys.modules["ui_plugin_context_stats.data"]

    stats = data_mod.get_stats()
    assert stats["error"] is None

    # 近 14 天序列固定 14 项
    assert len(stats["daily_tokens"]) == 14
    assert len(stats["daily_messages"]) == 14

    # 3 天前（context_usage=1000）+ 5 天前（估算 >0）
    assert stats["total_tokens"] > 1000
    # 消息量：5+5+5+8 = 23（归档排除）
    assert stats["total_messages"] == 23

    # 20 天前不计入
    labels = [label for label, _ in stats["daily_tokens"]]
    assert all(
        label not in (datetime.now() - timedelta(days=20)).strftime("%m-%d")
        for label in labels
    )


def test_fetch_stats_cache_hit(mock_db, monkeypatch):
    """缓存命中：db mtime 不变时二次读取不重查；mtime 变化且超 TTL 后重查"""
    _load_plugin_package()
    data_mod = sys.modules["ui_plugin_context_stats.data"]
    # 实现行为：key 变化但 TTL 内返回旧数据（防切 tab 反复查询），此处置 0 验证失效路径
    monkeypatch.setattr(data_mod, "_CACHE_TTL_SECONDS", 0.0)

    stats1 = data_mod.get_stats()
    stats2 = data_mod.get_stats()
    assert stats1 is stats2  # 同一缓存对象

    # 修改 db（模拟新会话）→ 缓存失效
    conn = sqlite3.connect(str(mock_db))
    day = (datetime.now() - timedelta(days=1)).strftime("%Y-%m-%d")
    conn.execute(
        "INSERT INTO sessions (session_id, project, created_at, message_count, context_usage, messages, compaction_state) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        ("proj2-1", "proj2", f"{day} 11:00:00", 3, 500, "", None),
    )
    conn.commit()
    conn.close()
    stats3 = data_mod.get_stats()
    assert stats3 is not stats1
    assert stats3["total_messages"] == 26


def test_fetch_stats_no_db(tmp_path, monkeypatch):
    """无数据库 → 返回 error"""
    _load_plugin_package()
    data_mod = sys.modules["ui_plugin_context_stats.data"]

    monkeypatch.setattr(data_mod, "_find_db", lambda: None)
    monkeypatch.setattr(data_mod, "_cache", {})
    stats = data_mod.get_stats()
    assert stats["error"] is not None
    assert stats["daily_tokens"] == []


# ── render.py ─────────────────────────────────────────────


def test_render_welcome_tab_html(mock_db):
    """输出 markdown 片段：单个合并 echarts 代码块（单坐标系双 Y 轴），JSON 可解析"""
    _load_plugin_package()
    render_mod = sys.modules["ui_plugin_context_stats.render"]

    html = render_mod.render_welcome_tab({"is_dark": True})
    assert "```echarts" in html
    assert "会话 **4**" in html and "项目 **1**" in html
    assert "每会话 5.8 条" in html and "已压缩" in html
    assert html.count("```echarts") == 1  # 合并单图（token + 消息双 Y 轴）

    # 提取 echarts JSON 并验证可解析
    import re

    blocks = re.findall(r"```echarts\n(.*?)\n```", html, re.DOTALL)
    assert len(blocks) == 1
    opt = json.loads(blocks[0])
    assert opt["backgroundColor"] == "transparent"
    # 单坐标系：1 个 grid / 1 条 x 轴 / 2 条 y 轴（左右）/ 2 个 series / 1 个标题
    assert len(opt["grid"]) == 1
    assert len(opt["xAxis"]) == 1
    assert len(opt["yAxis"]) == 2
    assert len(opt["series"]) == 2
    assert len(opt["title"]) == 1
    assert len(opt["xAxis"][0]["data"]) == 14
    assert opt["yAxis"][0]["position"] == "left"
    assert opt["yAxis"][1]["position"] == "right"
    # x 轴显示日期标签（单图共享轴）
    assert opt["xAxis"][0]["axisLabel"]["show"] is True


def test_render_number_abbreviation(mock_db):
    """数字缩写：概要行 8M 形式；y 轴 formatter 带单位后缀，数据按单位缩放"""
    _load_plugin_package()
    render_mod = sys.modules["ui_plugin_context_stats.render"]

    # mock 数据 token 单日最大 1000+ → k 单位
    html = render_mod.render_welcome_tab({"is_dark": True})
    import re

    opt = json.loads(re.findall(r"```echarts\n(.*?)\n```", html, re.DOTALL)[0])
    assert opt["yAxis"][0]["axisLabel"]["formatter"] == "{value}k"
    # 3/2/1 天前 context_usage=1000 → 缩放后 1.0（k 单位），今天为 0
    assert opt["series"][0]["data"][-4:-1] == [1.0, 1.0, 1.0]
    assert opt["series"][0]["data"][-1] == 0.0
    # 消息量 < 1000 → 原值显示
    assert opt["yAxis"][1]["axisLabel"]["formatter"] == "{value}"


def test_fmt_k_abbreviation(plugin):
    """_fmt_k：8000000 → '8M'（去尾 .0），1234 → '1.2k'"""
    render_mod = sys.modules["ui_plugin_context_stats.render"]
    assert render_mod._fmt_k(8_000_000) == "8M"
    assert render_mod._fmt_k(8_500_000) == "8.5M"
    assert render_mod._fmt_k(8_000) == "8k"
    assert render_mod._fmt_k(1_234) == "1.2k"
    assert render_mod._fmt_k(500) == "500"


def test_scale_unit(plugin):
    """_scale_unit：按最大值选 M / k / 原值"""
    render_mod = sys.modules["ui_plugin_context_stats.render"]
    assert render_mod._scale_unit([8_000_000, 1_000]) == (1_000_000, "M")
    assert render_mod._scale_unit([5_000, 1_000]) == (1_000, "k")
    assert render_mod._scale_unit([500, 100]) == (1, "")


def test_combined_option_big_numbers(plugin):
    """大 token 数（≥1M）→ 左轴 M 缩写，series 数据按 1e6 缩放；tooltip 后缀联动"""
    render_mod = sys.modules["ui_plugin_context_stats.render"]
    p = render_mod._palette(True)
    tokens = [("01-01", 8_000_000), ("01-02", 1_200_000)]
    msgs = [("01-01", 300), ("01-02", 150)]
    opt = render_mod._combined_option(tokens, msgs, p)

    assert opt["yAxis"][0]["axisLabel"]["formatter"] == "{value}M"
    assert opt["series"][0]["data"] == [8.0, 1.2]
    assert opt["yAxis"][1]["axisLabel"]["formatter"] == "{value}"
    assert opt["series"][1]["data"] == [300, 150]
    # tooltip 缩写后缀与缩放联动
    assert "M tokens" in opt["tooltip"]["formatter"]
    assert " 条" in opt["tooltip"]["formatter"]


def test_render_dark_light_palette(mock_db):
    """明暗色板切换：accent 色不同"""
    _load_plugin_package()
    render_mod = sys.modules["ui_plugin_context_stats.render"]

    html_dark = render_mod.render_welcome_tab({"is_dark": True})
    html_light = render_mod.render_welcome_tab({"is_dark": False})

    assert "#62a0ea" in html_dark
    assert "#2878dc" in html_light


def test_render_no_data(tmp_path, monkeypatch):
    """空库 → 提示文案，无 echarts 代码块"""
    _load_plugin_package()
    render_mod = sys.modules["ui_plugin_context_stats.render"]
    data_mod = sys.modules["ui_plugin_context_stats.data"]

    db_path = tmp_path / "empty.db"
    conn = sqlite3.connect(str(db_path))
    conn.execute(
        "CREATE TABLE sessions ("
        "id INTEGER PRIMARY KEY, session_id TEXT, project TEXT, created_at TEXT, "
        "message_count INTEGER, context_usage INTEGER, messages TEXT, compaction_state TEXT)"
    )
    conn.commit()
    conn.close()

    monkeypatch.setattr(data_mod, "_find_db", lambda: db_path)
    monkeypatch.setattr(data_mod, "_cache", {})
    html = render_mod.render_welcome_tab({"is_dark": True})
    assert "暂无会话数据" in html
    assert "```echarts" not in html


# ── append-only（df-log-v1）消息格式 ──────────────────────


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


def _add_log_tables(conn):
    conn.execute(
        "CREATE TABLE session_message_events ("
        "session_id TEXT, revision INTEGER, position INTEGER, removed INTEGER, refs BLOB)"
    )
    conn.execute(
        "CREATE TABLE session_message_objects ("
        "session_id TEXT, digest BLOB, body BLOB, extra BLOB)"
    )


def test_parse_head(plugin):
    """_parse_head：只认 df-log-v1:<head> 指针，旧格式返回 0"""
    data_mod = sys.modules["ui_plugin_context_stats.data"]
    assert data_mod._parse_head(b"df-log-v1:12") == 12
    assert data_mod._parse_head("df-log-v1:3") == 3
    assert data_mod._parse_head(b"df-log-v1:0") == 0
    assert data_mod._parse_head(b"ZSTD\x01\x00\x01") == 0
    assert data_mod._parse_head('[{"role":"user"}]') == 0
    assert data_mod._parse_head(None) == 0


def test_fetch_stats_append_only(mock_db, monkeypatch):
    """新格式：消息数按事件日志重放（不信任失真的 message_count 列），
    token 回退解压 session_message_objects 正文估算"""
    _load_plugin_package()
    data_mod = sys.modules["ui_plugin_context_stats.data"]
    monkeypatch.setattr(data_mod, "_CACHE_TTL_SECONDS", 0.0)
    monkeypatch.setattr(data_mod, "_cache", {})

    conn = sqlite3.connect(str(mock_db))
    _add_log_tables(conn)

    today = datetime.now()
    day2 = (today - timedelta(days=2)).strftime("%Y-%m-%d")
    day4 = (today - timedelta(days=4)).strftime("%Y-%m-%d")

    # 会话 A：context_usage 有值；message_count 列失真（1），事件日志重放当前 2 条
    sid_a = "log-a"
    d1, d2 = _digest("a1"), _digest("a2")
    conn.execute(
        "INSERT INTO sessions (session_id, project, created_at, message_count, context_usage, messages, compaction_state) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (sid_a, "test-proj", f"{day2} 10:00:00", 1, 5000, b"df-log-v1:2", None),
    )
    # rev1 追加 2 条；rev2 把第 2 条替换成 d2（净 2 条）
    conn.execute("INSERT INTO session_message_events VALUES (?,?,?,?,?)", (sid_a, 1, 0, 0, d1 + d2))
    conn.execute("INSERT INTO session_message_events VALUES (?,?,?,?,?)", (sid_a, 2, 1, 1, d2))

    # 会话 B：context_usage=0 → 重放 objects 正文估算 token
    sid_b = "log-b"
    d3 = _digest("b1")
    body = _zstd_blob(json.dumps({"role": "user", "content": "中文内容" * 100}, ensure_ascii=False))
    conn.execute(
        "INSERT INTO sessions (session_id, project, created_at, message_count, context_usage, messages, compaction_state) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (sid_b, "test-proj", f"{day2} 11:00:00", 0, 0, b"df-log-v1:1", None),
    )
    conn.execute("INSERT INTO session_message_events VALUES (?,?,?,?,?)", (sid_b, 1, 0, 0, d3))
    conn.execute("INSERT INTO session_message_objects VALUES (?,?,?,?)", (sid_b, d3, body, None))

    # 会话 C：旧格式 zstd BLOB，context_usage=0 → 解压后估算
    sid_c = "legacy-zstd"
    conn.execute(
        "INSERT INTO sessions (session_id, project, created_at, message_count, context_usage, messages, compaction_state) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (sid_c, "test-proj", f"{day4} 09:00:00", 2, 0, _zstd_blob("中文内容" * 100), None),
    )
    conn.commit()
    conn.close()

    stats = data_mod.get_stats()
    assert stats["error"] is None
    toks = dict(stats["daily_tokens"])
    msgs = dict(stats["daily_messages"])

    # 2 天前：原 mock 会话 5 条 + 会话 A 2 条 + 会话 B 1 条 = 8（A 的 message_count=1 不生效）
    assert msgs[day2[5:]] == 8
    # 2 天前 token：原 1000 + A 5000 + B 估算（约 1200+）
    assert toks[day2[5:]] > 6000
    # 4 天前：旧格式 zstd 解压估算 > 0（原实现直接 str(压缩字节) 会得到极小值）
    assert toks[day4[5:]] > 100
    # 总消息数：原 23 + A 2 + B 1 + C 2 = 28
    assert stats["total_messages"] == 28
