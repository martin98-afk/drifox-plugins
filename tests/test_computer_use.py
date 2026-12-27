# -*- coding: utf-8 -*-
"""离屏验证电脑控制插件（computer-use）。驱动仅用替身，禁止连接真实桌面。

需要 DriFox 宿主包与 PyQt5；CI 轻量环境缺依赖时整文件跳过。
插件按文件路径加载（目录名带连字符，与宿主 loader 一致）。
"""

import importlib.util
import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event
from types import SimpleNamespace

import pytest

os.environ["QT_QPA_PLATFORM"] = "offscreen"

_PLUGIN_ROOT = Path(__file__).resolve().parent.parent / "plugins" / "computer-use"


def _load_plugin_modules():
    ui_spec = importlib.util.spec_from_file_location(
        "computer_use_ui",
        _PLUGIN_ROOT / "ui" / "__init__.py",
        submodule_search_locations=[str(_PLUGIN_ROOT / "ui")],
    )
    ui = importlib.util.module_from_spec(ui_spec)
    sys.modules["computer_use_ui"] = ui
    ui_spec.loader.exec_module(ui)
    tool_spec = importlib.util.spec_from_file_location("computer_use_tool", _PLUGIN_ROOT / "tools" / "computer_use.py")
    tool = importlib.util.module_from_spec(tool_spec)
    sys.modules["computer_use_tool"] = tool
    tool_spec.loader.exec_module(tool)
    return tool, ui


try:
    from PyQt5.QtCore import QBuffer, QIODevice, Qt
    from PyQt5.QtGui import QImage
    from plugins.qt_frontend.ui_plugin_registry import UIPluginRegistry

    tool, ui = _load_plugin_modules()
except Exception as exc:  # noqa: BLE001 - 缺宿主/PyQt5 时整文件跳过
    pytestmark = pytest.mark.skip(reason=f"缺 DriFox 宿主或 PyQt5：{exc}")
    tool = ui = None


@pytest.fixture(autouse=True)
def isolated_window_state(monkeypatch):
    monkeypatch.setattr(tool._dispatch, "is_minimized", lambda pid, hwnd: False)


@pytest.fixture(scope="module")
def qapp():
    from PyQt5.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def context(window, **options):
    config = dict(enabled=True, **options)
    return dict(
        window_id=window,
        session_id="chat",
        turn_local={"turn": "turn"},
        capabilities={"plugin.config.read": lambda: config},
    )


def output(data=None, frame=None, text="ok"):
    return SimpleNamespace(
        is_error=False,
        text=text,
        structured_json=json.dumps(data or {}),
        images=[SimpleNamespace(mime_type="image/png", data_base64=frame)] if frame else [],
    )


@pytest.fixture()
def progress_pool(monkeypatch):
    from drifox_zero.capabilities.registry import CapabilityRegistry

    reg = CapabilityRegistry()
    monkeypatch.setattr(CapabilityRegistry, "_instance", reg)
    manifest = json.loads((_PLUGIN_ROOT / ".drifox-plugin/plugin.json").read_bytes())
    grants = frozenset(manifest["capabilities"])
    monkeypatch.setattr(reg, "resolve_declared", lambda name, **_: grants if name == "computer-use" else frozenset())
    yield reg.build_pool(plugin="computer-use", surface="ui", host=None)
    reg.clear()


@pytest.fixture()
def progress(monkeypatch, qapp, progress_pool):
    registry = UIPluginRegistry()
    monkeypatch.setattr(UIPluginRegistry, "_instance", registry)
    monkeypatch.setattr(ui, "caps_for", lambda *args, **kwargs: lambda window: dict(session_id="chat", name=window))
    ui.register_ui(registry)
    yield ui._progress
    ui.unload_ui(registry)
    qapp.processEvents()


def test_worker_queue_and_cancel(progress, monkeypatch, qapp):
    entered, release, queued, cancelled = Event(), Event(), Event(), Event()
    calls = []

    def fake(ctx, *args):
        calls.append(ctx["window_id"])
        entered.set()
        assert release.wait(4)
        return output()

    monkeypatch.setattr(tool, "_run_in_session", fake)
    progress.updated.connect(lambda key, phase, data: queued.set() if phase == "queued" else None, Qt.DirectConnection)
    a, b = context("A"), context("B")
    b["is_cancelled"] = cancelled.is_set
    with ThreadPoolExecutor(2) as pool:
        first = pool.submit(
            tool._impl,
            a,
            action="run_steps",
            pid=3,
            window_id=4,
            steps=[{"tool": "click"}, {"tool": "type_text", "args": {"text": "private"}}],
        )
        try:
            assert entered.wait(2)
            second = pool.submit(tool._impl, b, action="click", pid=3, window_id=4)
            assert queued.wait(2)
            qapp.processEvents()
            one, two = [progress.notices[c["turn_local"]["progress"]] for c in (a, b)]
            assert one.phase == "running" and two.phase == "queued"
            assert one.title == "A" and two.title == "B"
            assert "点击" in one.detail.text() and "private" not in one.detail.text()
            assert not one.geometry().intersects(two.geometry())
            assert not one.windowFlags() & Qt.WindowTransparentForInput
            assert one.windowFlags() & Qt.WindowDoesNotAcceptFocus
            assert one.testAttribute(Qt.WA_ShowWithoutActivating)
            cancelled.set()
            assert not second.result(2).success
        finally:
            release.set()
        assert first.result(2).success
    qapp.processEvents()
    assert calls == ["A"] and one.phase == "waiting" and len(progress.notices) == 1
    tool._turn_event("abort", {"local": a["turn_local"]})
    qapp.processEvents()
    assert one.badge.text() == "已中止"
    progress.stop()
    assert not progress.notices and not progress.timer.isActive()


def test_driver_session_and_cursor(monkeypatch):
    calls = []

    class Driver:
        async def list_tools_json(self):
            calls.append(("catalog", True))
            props = {"delivery_mode": {"enum": ["background", "foreground"]}}
            return json.dumps([{"name": "click", "inputSchema": {"properties": props}}])

        async def start_session(self, request):
            calls.append(("start", request.session))

        async def set_agent_cursor_enabled(self, request):
            calls.append(("cursor", request.enabled))
            return output()

        async def set_agent_cursor_badge(self, request):
            raise RuntimeError("unsupported")

        async def call_tool(self, name, args):
            calls.append((name, json.loads(args)["session"]))
            return output()

    monkeypatch.setitem(
        sys.modules,
        "cua_driver",
        SimpleNamespace(
            StartSessionInput=SimpleNamespace,
            CaptureScope=SimpleNamespace(WINDOW="window", DESKTOP="desktop"),
            SetAgentCursorEnabledInput=SimpleNamespace,
            SetAgentCursorBadgeInput=SimpleNamespace,
        ),
    )
    monkeypatch.setattr(tool, "_driver", Driver())
    monkeypatch.setattr(tool, "_driver_tools", None)
    monkeypatch.setattr(tool, "_sessions", tool.OrderedDict())
    monkeypatch.setattr(tool._dispatch, "foreground_window", lambda: 100)
    for ctx in (
        context("A", show_cursor=True),
        context("A", show_cursor=True),
        context("A"),
        context("B", show_cursor=True),
    ):
        assert tool._impl(ctx, action="click", pid=3, window_id=4, x=1, y=1).success
    sessions = [s for name, s in calls if name == "click"]
    assert sessions[0] == sessions[1] == sessions[2] != sessions[3]
    assert [flag for name, flag in calls if name == "cursor"] == [True, False, True]
    assert len([s for name, s in calls if name == "start"]) == 2
    assert calls.count(("catalog", True)) == 1
    assert not tool._impl(context("A"), action="type_text", text="no", pid=3, window_id=4).success
    assert not any(name == "type_text" for name, _ in calls)
    if sys.platform == "win32":
        monkeypatch.setattr(tool._dispatch, "foreground_window", lambda: 4)
        result = tool._impl(context("A"), action="click", pid=3, window_id=4, x=1, y=1)
        assert not result.success and "前台" in result.error
        assert len([item for item in calls if item[0] == "click"]) == 4


def test_preview_isolated_and_opt_in(progress, qapp, monkeypatch):
    image = QImage(80, 40, QImage.Format_RGB32)
    image.fill(Qt.blue)
    buffer = QBuffer()
    buffer.open(QIODevice.WriteOnly)
    image.save(buffer, "PNG")
    frame = bytes(buffer.data().toBase64()).decode()
    monkeypatch.setattr(tool, "_run_in_session", lambda *a: output({"app_name": "Chrome"}, frame))
    a, b, c = context("A", show_preview=True), context("B"), context("C", show_preview=True, capture_scope="desktop")
    for ctx in (a, b, c):
        result = tool._impl(ctx, action="get_state", pid=3, window_id=4)
        assert result.image_data[0]["data"] == frame
    qapp.processEvents()
    one, two, three = [progress.notices[ctx["turn_local"]["progress"]] for ctx in (a, b, c)]
    assert not one.image.pixmap().isNull() and two.image.pixmap() is None and three.image.pixmap() is None
    assert one.height() > two.height() and one.image.width() >= 400
    assert "截图" in one.stamp.text()
    normal = one.size()
    one.enlarge.click()
    assert one.width() > normal.width() and one.image.pixmap().width() > 0
    one.fold.click()
    assert one.size() == two.size() and one.image.isHidden()
    one.fold.click()
    assert one.width() > normal.width() and not one.image.isHidden()
    tool._turn_event("finish", {"local": a["turn_local"]})
    qapp.processEvents()
    assert one.image.pixmap() is None and two.phase == "waiting"
    progress.configure("show_progress", False)
    assert not progress.notices
    tool._impl(b, action="get_state", pid=3, window_id=4)
    qapp.processEvents()
    assert not progress.notices


def test_result_compaction(monkeypatch):
    state = {"tree_markdown": "[1] AXButton", "capture_id": "abc", "ui_tree_revision": 44}
    response = output({"observation": {"state": state}, "ok": True, "executed": 1}, text="[1] AXButton")
    monkeypatch.setattr(tool, "_run_in_session", lambda *args: response)
    result = tool._impl(context("A"), action="run_steps", pid=3, window_id=4, steps=[{"tool": "click"}])
    assert result.content.count("AXButton") == 1 and "abc" in result.content and "ui_tree_revision" in result.content
    raw = tool._impl(context("A"), action="call", tool_name="run_steps", pid=3, window_id=4, steps=[{"tool": "click"}])
    assert raw.content.count("AXButton") == 2
    response.is_error = True
    assert response.structured_json in tool._impl(context("A"), action="get_state").error
    assert not tool._impl(context("A"), action="get_desktop_state").success
    assert not tool._impl(context("A", max_steps=1), action="run_steps", steps=[{}, {}]).success


def test_settings_only_save_changes(monkeypatch, qapp):
    changes = {}

    def caps(name, **kwargs):
        if name == "plugin.config.write":
            return lambda key, value: changes.update({key: value}) or True
        return changes.get

    monkeypatch.setattr(ui, "caps_for", caps)
    page = ui._SettingsPage()
    assert not changes
    assert page.feedback["show_progress"].isChecked() and not page.feedback["show_preview"].isChecked()
    page.feedback["show_progress"].setChecked(False)
    assert not page.feedback["show_preview"].isEnabled()
    assert changes == {"show_progress": False}
    assert page.background_only.isChecked() and not page.feedback["show_cursor"].isChecked()
    page.background_only.setChecked(False)
    assert changes["background_only"] is False
    page.deleteLater()


def test_loaded_plugin_turn_lifecycle(monkeypatch, qapp, progress_pool):
    from drifox_zero.capabilities.pool import CapabilityDenied

    from plugins.tool_runtime.loaders import plugin_tool_loader
    from plugins.conversation_engine import session_events
    from plugins.extension_host.capabilities import resolve
    from plugins.tool_runtime.toolkit.registry import ToolRegistry
    from plugins.tool_runtime.execution.tool_executor import ToolExecutor

    root = Path(tool.__file__).parents[1]
    name = root.name
    manifest = json.loads((root / ".drifox-plugin/plugin.json").read_text(encoding="utf-8"))
    registry = UIPluginRegistry()
    tools = ToolRegistry()
    monkeypatch.setattr(UIPluginRegistry, "_instance", registry)
    monkeypatch.setattr(ToolRegistry, "_instance", tools)
    monkeypatch.setattr(resolve, "declared_for", lambda _: manifest["capabilities"])
    monkeypatch.setattr(plugin_tool_loader, "_is_item_enabled", lambda *_: True)
    plugin_tool_loader._register_module(tools, name, tool, root.parent, {})
    published = {}
    publish = registry.publish_service

    def capture(cap_id, pool, instance, **kwargs):
        publish(cap_id, pool, instance, **kwargs)
        published[cap_id] = instance

    monkeypatch.setattr(registry, "publish_service", capture)
    assert registry.load_plugin(name, root)
    cap_id = "service.computer-use:progress"
    try:
        progress = published[cap_id]
        post = progress_pool[cap_id]
        with pytest.raises(AttributeError):
            post("stop")
        events = session_events.TurnEvents("chat")
        monkeypatch.setattr(tool, "_config", lambda ctx: {"enabled": True})
        monkeypatch.setattr(tool, "_run_in_session", lambda *args: output())
        executor = ToolExecutor.__new__(ToolExecutor)
        executor._session_id = "chat"
        executor._workdir = ""
        executor._builtin_tools = SimpleNamespace(_team_window_id="", _team_agent_name="")
        executor._backend = SimpleNamespace(_window_id="tab")
        stopped = Event()
        ctx = {"_session_events": events, "_cancelled": stopped.is_set}
        entry = tools.get("computer_use")

        def run(sid):
            return executor._execute_registered_tool(entry, {"action": "list_windows"}, sid, ctx, "call")()

        assert not run("other").success
        # 宿主支持并发聊天。排队时原回合中止，且 UI 已切到另一个会话。
        queued = Event()
        progress.updated.connect(
            lambda _, phase, data: queued.set() if phase == "queued" else None, Qt.DirectConnection
        )
        with ThreadPoolExecutor(1) as pool:
            with tool._lock:
                pending = pool.submit(run, "chat")
                assert queued.wait(2)
                executor._session_id = "new"
                stopped.set()
            assert not pending.result(2).success
        qapp.processEvents()
        assert not progress.notices
        stopped.clear()
        # 恢复后即使 UI 仍在另一会话，反馈也只能归属发起回合。
        assert run("chat").success
        qapp.processEvents()
        key = ("tab", "chat", events.turn_id)
        assert progress.notices[key].phase == "waiting"
        events.emit("finish", error="failed")
        qapp.processEvents()
        assert progress.notices[key].badge.text() == "执行出错"
        from PyQt5.QtCore import QEventLoop, QTimer

        loop = QEventLoop()
        QTimer.singleShot(1950, loop.quit)
        loop.exec_()
        assert not progress.notices and not progress.timer.isActive()
    finally:
        registry.unload_plugin(name)
    assert cap_id not in progress_pool
    with pytest.raises(CapabilityDenied):
        post("post", key, "waiting", {})
    assert not progress.notices


@pytest.fixture()
def calls(monkeypatch):
    records = []

    def fake(ctx, name, args, scope, cursor, protected):
        records.append((name, args, scope, cursor, protected))
        return output()

    monkeypatch.setattr(tool, "_run_in_session", fake)
    return records


@pytest.mark.parametrize(
    "request_args",
    [
        dict(action="bring_to_front"),
        dict(action="activate_window"),
        dict(action="launch_app"),
        dict(action="kill_app"),
        dict(action="clipboard_write"),
        dict(action="run_script"),
        dict(action="browser_prepare"),
        dict(action="call", tool_name="move_cursor"),
        dict(action="call", tool_name="start_session"),
        dict(action="call", tool_name="set_config"),
        dict(action="call", tool_name="replay_trajectory"),
        dict(action="call", tool_name="something_new"),
        dict(action="click", delivery_mode="foreground"),
        dict(action="type_text", arguments={"target": {"kind": "desktop"}}),
        dict(action="press_key", scope="desktop"),
        dict(action="hotkey", keys=["Ctrl", "V"]),
        dict(action="call", tool_name="click", arguments={"session": "other"}),
        dict(action="run_steps", steps=[{"tool": "click"}], foreground_fallback=True),
        dict(action="run_steps", steps=[{"click": {"delivery_mode": "foreground"}}]),
        dict(action="run_steps", steps=[{"tool": "type_text", "scope": "desktop"}]),
        dict(action="run_steps", steps=[{"tool": "click", "args": {}, "delivery_mode": "foreground"}]),
        dict(action="run_steps", steps=[{"tool": "click", "args": {"window_id": 8}}]),
        dict(
            action="run_steps",
            steps=[{"tool": "click", "args": {"target": {"kind": "window", "pid": 4, "window_id": 5}}}],
        ),
        dict(action="run_steps", steps=[{"tool": "click"}], observe={"window_id": 10}),
        dict(action="run_steps", steps=[{"tool": "run_script"}]),
        dict(
            action="call",
            tool_name="run_steps",
            arguments={"steps": [{"tool": "click", "args": {"delivery_mode": "foreground"}}]},
        ),
    ],
)
def test_background_only_rejects_before_dispatch(calls, request_args):
    assert not tool._impl(context("A", capture_scope="desktop"), pid=3, window_id=4, **request_args).success
    assert not calls


def test_window_binding_and_batch_checks(calls):
    ctx = context("A")
    assert not tool._impl(ctx, action="type_text", text="abc").success
    args = {"snapshot_id": "s00000001", "element_index": 0, "value": "abc", "ui_tree_revision": 9}
    steps = [
        {"tool": "set_value", "args": args, "wait_for": {"role": "textfield"}},
        {"click": {"role": "button", "name": "OK"}, "expect": [{"text": "done"}]},
    ]
    result = tool._impl(ctx, action="run_steps", pid=3, window_id=4, steps=steps, observe={})
    assert result.success and len(calls) == 1
    name, sent, scope, cursor, protected = calls[0]
    assert name == "run_steps" and protected and not cursor and scope == "window"
    assert sent["foreground_fallback"] is False and sent["observe"] == {}
    first, second = sent["steps"]
    assert first["wait_for"] == {"role": "textfield"} and second["expect"] == [{"text": "done"}]
    assert first["args"] == dict(
        value="abc", pid=3, window_id=4, ui_tree_revision=9, element_token="s00000001:0", delivery_mode="background"
    )
    assert "element_index" in args and "delivery_mode" not in steps[1]["click"]


def test_explicit_interactive_mode_and_capture_limit(calls):
    ctx = context("A", background_only=False)
    assert tool._impl(ctx, action="activate_window", pid=3, window_id=4).success
    assert calls[0][0] == "bring_to_front"
    assert not tool._impl(ctx, action="call", tool_name="get_desktop_state").success
    assert not tool._impl(ctx, action="run_steps", steps=[{"click": {"scope": "desktop"}}]).success
    assert len(calls) == 1


def test_browser_route_and_zoom(calls):
    ctx = context("A")
    target = dict(target_id="target", tab_id="tab")
    assert not tool._impl(ctx, action="browser_click", ref="r").success
    assert tool._impl(ctx, action="get_browser_state", **target).success
    assert calls[-1][1]["snapshot_format"] == "semantic_v2"
    assert tool._impl(ctx, action="browser_pointer", **target, gesture="hover", ref="r").success
    assert calls[-1][1] == dict(**target, action="hover", ref="r", delivery_mode="background")
    assert tool._impl(ctx, action="browser_dialog", **target, dialog_action="inspect").success
    assert calls[-1][1]["action"] == "inspect"
    win = dict(pid=3, window_id=4)
    assert tool._impl(ctx, action="get_window_state", **win, query="OK").success
    assert calls[-1][1]["include_screenshot"] is False
    assert tool._impl(ctx, action="zoom", **win, x1=0, y1=0, x2=120, y2=120).success
    assert tool._impl(ctx, action="click", **win, from_zoom=True, x=4, y=5).success
    assert calls[-1][1]["from_zoom"] and calls[-1][1]["delivery_mode"] == "background"
    assert tool._impl(
        ctx, action="perform_secondary_action", **win, secondary_action="Expand", element_token="s00000001:2"
    ).success
    assert calls[-1][0] == "click" and calls[-1][1]["action"] == "expand"


def test_exact_window_lookup_and_verification(monkeypatch):
    windows = [{"window_id": 4, "pid": 5}, {"window_id": 9, "pid": 3}]
    monkeypatch.setattr(tool, "_run_in_session", lambda *a: output({"windows": windows}))
    assert json.loads(tool._impl(context("A"), action="get_window", window_id=4).content) == windows[0]
    assert not tool._impl(context("A"), action="get_window", pid=3, window_id=4).success
    for data in ({"status": "unknown"}, {"status": "unsatisfied"}, {"ok": False, "executed": 1}, {"effect": "refused"}):
        assert not tool._result(output(data), "verify_state").success
    assert "勿直接重复" in tool._result(output({"effect": "unverifiable"}), "click").content


def test_platform_catalog(monkeypatch):
    schema = {
        "inputSchema": {
            "properties": {"session": {}, "delivery_mode": {"enum": ["background"]}},
            "required": ["session", "x"],
        }
    }
    monkeypatch.setattr(tool, "_catalog", lambda: dict(click=schema, kill_app=schema, get_desktop_state=schema))
    ctx = context("A")
    assert json.loads(tool._impl(ctx, action="describe").content)["tools"] == ["click"]
    data = json.loads(tool._impl(ctx, action="describe", tool_name="click").content)
    assert data["required"] == ["x"] and data["properties"] == {"delivery_mode": {"const": "background"}}
    assert "run_script" not in json.loads(tool._impl(ctx, action="discover").content)["actions"]


def test_queued_mode_change_rejects_input(monkeypatch, calls):
    ctx = context("A", background_only=False)
    config = tool._config(ctx)
    queued = Event()
    monkeypatch.setattr(tool, "_publish", lambda key, phase, **data: queued.set() if phase == "queued" else None)
    with ThreadPoolExecutor(1) as pool:
        with tool._lock:
            pending = pool.submit(tool._impl, ctx, action="bring_to_front", pid=3, window_id=4)
            assert queued.wait(2)
            config["background_only"] = True
        assert not pending.result(2).success
    assert not calls


def test_drag_persists_across_updates_and_turns(progress, qapp):
    from PyQt5.QtCore import QPoint

    saved = []
    progress.save_position = saved.append
    key = ("A", "chat", "turn")
    info = dict(target=(3, 4), action="get_window_state", steps=[])
    progress.receive(key, "running", info)
    notice = progress.notices[key]
    pos = notice.pos() + QPoint(7, 5)
    press = SimpleNamespace(button=lambda: Qt.LeftButton, globalPos=lambda: pos, accept=lambda: None)
    notice.mousePressEvent(press)
    notice.mouseMoveEvent(SimpleNamespace(buttons=lambda: Qt.LeftButton, globalPos=lambda: QPoint(49, 42)))
    notice.mouseReleaseEvent(press)
    assert saved == [[42, 37]]
    progress.receive(key, "waiting", {"preview": True})
    progress.receive(key, "running", info)
    assert notice.pos() == QPoint(42, 37)
    progress.remove(key)
    progress.receive(("B", "chat", "next"), "running", info)
    assert next(iter(progress.notices.values())).pos() == QPoint(42, 37)


def test_live_view_releases_on_target_change_and_hide(progress, monkeypatch):
    key = ("A", "chat", "turn")
    info = dict(target=(3, 4), action="get_window_state", steps=[])
    progress.receive(key, "running", info)
    notice = progress.notices[key]
    calls = []
    monkeypatch.setattr(notice.live, "update", lambda w, v, target: calls.append(target) or True)
    monkeypatch.setattr(notice.live, "close", lambda: calls.append("close"))
    progress.receive(key, "waiting", {"preview": True})
    assert calls[-1] == (3, 4) and "实况" in notice.stamp.text()
    notice.fold.click()
    assert calls[-1] == "close"
    notice.fold.click()
    assert calls[-1] == (3, 4)
    progress.receive(key, "running", dict(info, target=(3, 9)))
    assert calls[-1] == "close" and not notice.preview
    progress.receive(key, "waiting", {"preview": True})
    progress.configure("show_preview", False)
    assert calls[-1] == "close" and not notice.preview


def test_tab_preview_only_reads_exact_tab_without_dom(monkeypatch):
    ctx = context("A", show_preview=True)
    key = ("A", "chat", "turn")
    ctx["turn_local"]["progress"] = key
    calls, events = [], []

    def fake(ctx, name, args, *rest):
        calls.append((name, args))
        return output(frame="data")

    monkeypatch.setattr(tool, "_run_in_session", fake)
    monkeypatch.setattr(tool, "_publish", lambda key, phase, **data: events.append((phase, data)))
    target = ("tab", "browser", "tab-one")
    tool._tab_preview(ctx, key, target, True)
    assert calls == [
        (
            "get_browser_state",
            dict(
                target_id="browser",
                tab_id="tab-one",
                include_snapshot=False,
                include_screenshot=True,
                max_image_dimension=1080,
            ),
        )
    ]
    assert events == [("frame", dict(target=target, frame="data"))]
    tool._turn_event("finish", {"local": ctx["turn_local"]})
    tool._tab_preview(ctx, key, target, True)
    assert len(calls) == 1


@pytest.mark.skipif(sys.platform != "win32", reason="验证 Windows 缩略图结构体和系统调用参数")
def test_thumbnail_contract_isolated(progress, monkeypatch):
    import ctypes
    from computer_use_ui import live

    assert ctypes.sizeof(live._Properties) == 45 and live._Properties.visible.offset == 37
    events = []
    owner = [3]

    class Native:
        def GetWindowThreadProcessId(self, source, pid):
            pid._obj.value = owner[0]
            return 1

        def IsIconic(self, source):
            return 0

        def DwmRegisterThumbnail(self, dest, source, handle):
            handle._obj.value = 77
            events.append(("register", source.value))
            return 0

        def DwmQueryThumbnailSourceSize(self, handle, size):
            size._obj.cx, size._obj.cy = 800, 600
            return 0

        def DwmUpdateThumbnailProperties(self, handle, props):
            rect = props._obj.destination
            assert props._obj.visible and props._obj.opacity == 255
            assert abs((rect.right - rect.left) / (rect.bottom - rect.top) - 4 / 3) < 0.02
            events.append(("update", handle.value))
            return 0

        def DwmUnregisterThumbnail(self, handle):
            events.append(("close", handle.value))

    native = Native()
    monkeypatch.setattr(
        live, "ctypes", SimpleNamespace(byref=ctypes.byref, windll=SimpleNamespace(user32=native, dwmapi=native))
    )
    monkeypatch.setattr(live, "QApplication", SimpleNamespace(platformName=lambda: "windows"))
    key = ("A", "chat", "turn")
    progress.receive(key, "running", dict(target=(3, 98765), action="get_window_state", steps=[]))
    progress.receive(key, "waiting", dict(preview=True))
    assert events[:2] == [("register", 98765), ("update", 77)]
    owner[0] = 5
    progress.tick()
    assert events[-1] == ("close", 77) and not progress.notices[key].live.handle.value


def test_background_chord_and_native_defaults(calls):
    ctx = context("A")
    win = dict(pid=3, window_id=4)
    assert tool._impl(ctx, action="press_key", key="Ctrl+S", **win).success
    assert calls[-1][:2] == ("hotkey", dict(keys=["ctrl", "s"], delivery_mode="background", **win))
    assert not tool._impl(ctx, action="press_key", key="Ctrl+C", **win).success
    assert tool._impl(ctx, action="call", tool_name="get_window_state", query="abc", **win).success
    assert "include_screenshot" not in calls[-1][1]
    assert not tool._impl(ctx, action="run_steps", steps=[{"wait_for": {"app": "other"}}], **win).success


@pytest.mark.parametrize("reject", [False, True])
def test_settings_toggle_registers_tool_and_checks_result(monkeypatch, qapp, reject):
    from plugins.extension_host.host import PluginHostService
    from plugins.tool_runtime.loaders import plugin_tool_loader
    from plugins.extension_host.managers.plugin_config_store import PluginConfigStore
    from plugins.extension_host.managers.plugin_manager import PluginManager
    from plugins.tool_runtime.toolkit.registry import ToolRegistry

    values = {"enabled": True}
    disabled = {"computer-use:tools", "computer-use:tools:computer_use", "other:tools"}
    tools = ToolRegistry()
    pm = PluginManager.__new__(PluginManager)
    pm._disabled_components_cache = frozenset(disabled)
    monkeypatch.setattr(
        pm, "_save_disabled_components", lambda keys: setattr(pm, "_disabled_components_cache", frozenset(keys))
    )
    monkeypatch.setattr(pm, "is_initialized", lambda: True)
    monkeypatch.setattr(pm, "is_enabled", lambda name: True)
    monkeypatch.setattr(PluginManager, "_instance", pm)
    monkeypatch.setattr(ToolRegistry, "_instance", tools)
    monkeypatch.setattr(
        plugin_tool_loader, "_is_item_enabled", lambda name, item: pm.is_item_enabled(name, "tools", item)
    )
    from plugins.foundation.capabilities.plugin_host import manage_tools
    manage = manage_tools(None, SimpleNamespace(plugin="computer-use"))

    def caps(name, **kwargs):
        return {
            "plugin.config.read": values.get,
            "plugin.config.write": lambda key, value: PluginConfigStore().set_values("computer-use", {key: value}),
            "plugin.tools.manage": manage,
        }[name]

    monkeypatch.setattr(ui, "caps_for", caps)
    monkeypatch.setattr(PluginConfigStore, "set_values", lambda self, name, data: values.update(data) or True)
    events = []

    def toggle(plugin, component, enabled):
        events.append((plugin, component, enabled))
        if enabled and not reject:
            plugin_tool_loader._register_module(tools, plugin, tool, _PLUGIN_ROOT.parent, {})
        else:
            tools.unregister_by_source("plugin:" + plugin)

    fake = SimpleNamespace(on_plugin_component_toggled=toggle)
    monkeypatch.setattr(PluginHostService, "get_instance", lambda: fake)
    page = ui._SettingsPage()
    assert not page.enabled.isChecked() and not events
    page.enabled.setChecked(True)
    assert events[0] == ("computer-use", "tools", True)
    if reject:
        assert not values["enabled"] and not page.enabled.isChecked()
        assert pm.disabled_keys() == disabled and "失败" in page.status.text()
    else:
        assert values["enabled"] and ui._tool_registered()
        assert pm.disabled_keys() == {"other:tools"}
        assert tools.get("computer_use").danger == "dangerous"
        page.enabled.setChecked(False)
        assert not values["enabled"] and not ui._tool_registered()
        assert events[-1] == ("computer-use", "tools", False)
    page.deleteLater()


def test_minimized_uses_controls_without_restoring(monkeypatch, calls):
    monkeypatch.setattr(tool._dispatch, "is_minimized", lambda pid, hwnd: (pid, hwnd) == (5, 8))
    win = dict(pid=5, window_id=8)
    ctx = context("A")
    result = tool._impl(ctx, action="get_state", include_screenshot=True, **win)
    assert result.success and "控件模式" in result.content
    assert calls[-1][1] == dict(**win, include_screenshot=False, include_accessibility_tree=True)
    assert tool._impl(ctx, action="click", element_token="s00000001:1", **win).success
    assert calls[-1][1]["delivery_mode"] == "background"
    observe = {"include_screenshot": True}
    assert tool._impl(
        ctx,
        action="run_steps",
        steps=[{"set_value": {"role": "textfield", "name": "标题", "value": "x"}}],
        observe=observe,
        **win,
    ).success
    assert calls[-1][1]["observe"] == dict(include_screenshot=False, include_accessibility_tree=True)
    assert observe == {"include_screenshot": True}
    assert tool._impl(ctx, action="verify", include_screenshot=True, **win).success
    assert calls[-1][1]["include_screenshot"] is False
    assert tool._impl(ctx, action="get_state", pid=5, window_id=7, include_screenshot=True).success
    assert calls[-1][1]["include_screenshot"] is True
    assert [c[0] for c in calls] == ["get_window_state", "click", "run_steps", "verify_state", "get_window_state"]


def test_minimized_preflight_rejects_whole_pixel_batch(monkeypatch, calls):
    monkeypatch.setattr(tool._dispatch, "is_minimized", lambda *a: True)
    ctx = context("A")
    win = dict(pid=5, window_id=8)
    steps = [{"hotkey": {"keys": ["ctrl", "s"]}}, {"drag": {"from_x": 1, "from_y": 2, "to_x": 3, "to_y": 4}}]
    result = tool._impl(ctx, action="call", tool_name="run_steps", steps=steps, **win)
    assert not result.success and "最小化" in result.error and not calls
    assert not tool._impl(ctx, action="click", x=1, y=3, **win).success and not calls
    assert tool._impl(ctx, action="browser_click", target_id="browser", tab_id="tab", ref="r").success


def test_canvas_comparison_is_window_and_turn_scoped(monkeypatch):
    ctx = context("A")
    win = dict(pid=5, window_id=8)
    frames = iter(["a", None, "a", "a", "b"])
    monkeypatch.setattr(tool, "_run_in_session", lambda *a: output(frame=next(frames)))
    tool._impl(ctx, action="get_state", **win)
    tool._impl(ctx, action="drag", from_x=1, from_y=2, to_x=3, to_y=4, **win)
    assert "截图相同" in tool._impl(ctx, action="get_state", **win).content
    assert (
        "截图相同"
        not in tool._impl(ctx, action="run_steps", pid=5, window_id=7, steps=[{"click": {"x": 1, "y": 3}}]).content
    )
    assert (
        "截图相同"
        not in tool._impl(ctx, action="run_steps", pid=5, window_id=7, steps=[{"click": {"x": 1, "y": 3}}]).content
    )
    tool._turn_event("finish", {"local": ctx["turn_local"]})
    assert "pixel_check" not in ctx["turn_local"]


def test_minimized_notice_marks_no_live_image(progress):
    key = ("A", "chat", "turn")
    progress.receive(key, "running", dict(target=(5, 8), action="get_window_state", steps=[], minimized=True))
    progress.receive(key, "waiting", dict(preview=True, minimized=True))
    notice = progress.notices[key]
    assert "最小化" in notice.image.text() and "控件模式" in notice.stamp.text()
