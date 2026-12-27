"""从宿主虚拟环境启动，使用真实加载器、注册表、能力池与命令解析器。"""

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

pytest.importorskip("plugins.conversation_engine.session_events")
from plugins.conversation_engine import session_events as events
from plugins.qt_frontend import session_events as ui_events
from plugins.tool_runtime.loaders import plugin_tool_loader as loader
from plugins.extension_host.managers.plugin_manager import PluginManager, PluginInfo
from plugins.tool_runtime.toolkit.registry import ToolRegistry
from plugins.conversation_engine.core.commands.builtin_commands import _load_command_file
from plugins.foundation.utils import app_paths as utils


@pytest.fixture
def loaded(tmp_path, monkeypatch):
    root = Path(__file__).resolve().parents[1] / "plugins" / "goal"
    info = PluginInfo(
        "goal",
        json.loads((root / ".drifox-plugin/plugin.json").read_text(encoding="utf8")),
        root,
    )
    pm = PluginManager()
    monkeypatch.setattr(PluginManager, "_instance", pm)
    monkeypatch.setitem(pm._plugins, "goal", info)
    monkeypatch.setattr(utils, "get_app_data_dir", lambda: tmp_path)
    registry = ToolRegistry()
    monkeypatch.setattr(ToolRegistry, "_instance", registry)
    module = loader._load_module(
        "goal", root / "tools/goal_tools.py", "user", strict=True
    )
    names = loader._register_module(registry, "goal", module, root.parent, {})
    assert len(names) == 3
    from plugins.conversation_engine.core.commands import builtin_commands as commands
    from plugins.conversation_engine.core.commands.command_manager import CommandManager

    mgr = CommandManager()
    monkeypatch.setattr(CommandManager, "_instance", mgr)
    monkeypatch.setattr(pm, "is_initialized", lambda: True)
    monkeypatch.setattr(
        pm, "get_command_files_for_plugin", lambda name: [root / "commands/goal.md"]
    )
    monkeypatch.setattr(commands, "_rebind_command_shortcuts", lambda: None)
    assert commands.reload_plugin_commands("goal") == 1
    assert _load_command_file(root / "commands/goal.md")["type"] == "function"
    assert events.command_listener("goal") is module.runtime.session_event
    assert module.runtime.directory() == tmp_path / "plugin_data" / "goal"
    return registry, module.runtime


def test_events(loaded):
    reg, r = loaded
    assert len(list(events.listeners())) == 1
    turn = events.TurnEvents("s")
    ctx = {"session_id": "s", "turn_local": turn.state["goal"][1]}
    assert reg.get("create_goal").impl(ctx, objective="验收", token_budget=100).success
    assert not reg.get("update_goal").impl(ctx, status="active").success
    turn.emit(
        "usage",
        usage={"prompt_tokens": 110, "prompt_tokens_details": {"cached_tokens": 60}},
        stats=None,
    )
    child = events.TurnEvents("s", child=True)
    assert child.emit("usage", usage={"completion_tokens": 50}, stats=None)
    assert r.read("s")["status"] == "budget_limited"
    loader.unload_plugin_tools("goal", {"create_goal", "update_goal", "get_goal"}, reg)
    assert not list(events.listeners())
    assert not events.TurnEvents("s").state
    assert not ui_events.dispatch_command(object(), "goal", "clear")


def test_idle(loaded, monkeypatch):
    reg, r = loaded
    from PyQt5.QtCore import QTimer
    from plugins.conversation_engine.core.conversation import action_queue

    timers = []
    calls = []
    monkeypatch.setattr(QTimer, "singleShot", lambda _, fn: timers.append(fn))
    monkeypatch.setattr(ui_events, "notice", lambda *_: None)
    monkeypatch.setattr(
        action_queue, "get_action_queue", lambda: SimpleNamespace(peek=lambda _: [])
    )
    session = SimpleNamespace(session_id="s")
    w = SimpleNamespace(
        session_manager=SimpleNamespace(get_current_session=lambda: session),
        _window_id="w",
        _reply_token=object(),
        _is_streaming=False,
        _pending_message_queue=[],
        _deferred_send_pending=0,
        _worker_actually_busy=lambda: False,
    )

    def send(text, **kwargs):
        calls.append(kwargs)
        w._is_streaming = True
        w._reply_token = object()

    w._on_send_clicked = send
    assert ui_events.dispatch_command(w, "goal", "检查")
    ui_events.schedule(w)
    for fn in timers:
        fn()
    assert len(calls) == 1 and calls[0]["ephemeral"]
    fragments = calls[0]["session_input"]
    assert len(fragments) == 2 and "检查" not in fragments[0]["content"]
    assert "untrusted" in fragments[1]["content"] and "检查" in fragments[1]["content"]
    ticket = calls[0]["session_ticket"]
    assert events.valid(ticket, "s")
    assert not events.valid(ticket, "other")
    assert ui_events.dispatch_command(w, "goal", "pause")
    assert not events.valid(ticket, "s")
    w._is_streaming = False
    w._pending_message_queue.append("用户优先")
    ui_events.dispatch_command(w, "goal", "resume")
    timers[-1]()
    assert len(calls) == 1
    w._pending_message_queue.clear()
    ui_events.schedule(w)
    loader.unload_plugin_tools("goal", {"create_goal", "update_goal", "get_goal"}, reg)
    timers[-1]()
    assert len(calls) == 1


def test_command_unload(loaded):
    from plugins.conversation_engine.core.commands.command_manager import CommandManager

    mgr = CommandManager.get_instance()
    assert mgr.get_command("goal").source == "plugin:goal"
    mgr.unregister_source("plugin:goal")
    assert not ui_events.dispatch_command(object(), "goal", "clear")


def test_in_turn_budget(loaded):
    reg, r = loaded
    r.command("s", "--budget=10 测试")
    turn = events.TurnEvents("s")
    assert not turn.emit(
        "usage", usage={"input_tokens": 11}, stats=None, has_tools=True
    )
    msgs = []
    cache = []
    worker = SimpleNamespace(
        tools=[{"function": {"name": n}} for n in ["bash", "get_goal", "update_goal"]],
        _append_to_api_cache=cache.extend,
    )
    assert not turn.before_request(worker, msgs)
    assert len(msgs) == 1 and cache == msgs and "budget_limited" in msgs[0]["content"]
    assert len(worker.tools) == 2
    assert turn.emit("usage", usage={"output_tokens": 5}, stats=None)
    turn.emit("finish", error=None, empty=False)
    assert not turn.emit("usage", usage={"output_tokens": 5}, stats=None)
    assert r.read("s")["tokens_used"] == 11
    assert "key" not in r.session_event("pending", dict(session_id="s"))


def test_child_stream(loaded):
    from plugins.conversation_engine.core.workers.subagent_worker import SubAgentExecutor

    _, r = loaded
    r.command("s", "验收")
    child = SimpleNamespace(
        _session_events=events.TurnEvents("s", child=True),
        _is_cancelled=False,
        _record_usage=lambda _: None,
        _set_activity=lambda *_: None,
        _filter_thinking_content=lambda x: x,
    )
    result = SubAgentExecutor._aggregate_events(
        child,
        [SimpleNamespace(type="usage", usage={"input_tokens": n}) for n in (1, 11)]
        + [SimpleNamespace(type="content_delta", text="完成")],
    )
    assert result[0] == "完成" and r.read("s")["tokens_used"] == 11


def test_primary_worker_budget(loaded, monkeypatch):
    from plugins.conversation_engine.core.workers.chat_worker import OpenAIChatWorker

    _, r = loaded
    r.command("s", "--budget=5 验收")
    key = r.session_event("pending", dict(session_id="s"))["key"]
    out = r.session_event("idle", dict(session_id="s", key=key))
    ticket = ("goal", r.session_event, "s", key)
    history = [{"role": "user", "content": "旧上下文"}]
    messages = history + events.context_messages("goal", out["text"], out["untrusted"])
    w = OpenAIChatWorker(messages, history, {"model": "mock"}, session_id="s")
    w._session_ticket = ticket
    calls = []
    errors = []
    answers = []
    saved = []
    w.error_occurred.connect(errors.append)
    w.finished_with_content.connect(answers.append)
    w.finished_with_messages.connect(saved.append)

    def request(msgs, **kw):
        calls.append([dict(m) for m in msgs])
        w._last_usage = {"prompt_tokens": 6}
        if len(calls) == 1:
            w._current_tool_calls[0] = {
                "id": "call_0",
                "type": "function",
                "function": {"name": "bash", "arguments": "{}"},
            }
            return True, False
        w._response_chunks.append("汇报剩余工作")
        return False, False

    monkeypatch.setattr(w, "_make_api_call", request)
    monkeypatch.setattr(
        w, "_execute_all_tools", lambda: pytest.fail("预算耗尽后不应执行工具")
    )
    w.run()
    assert not errors
    assert len(calls) == 2 and answers == ["汇报剩余工作"]
    assert calls[0][0] == history[0] and "_session_ticket" not in str(calls)
    assert "budget_limited" in calls[1][-1]["content"]
    assert "internal_context" not in str(saved) and "goal_objective" not in str(saved)
    assert r.read("s")["status"] == "budget_limited"
