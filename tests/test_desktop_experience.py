"""离屏操作真实插件控件，使用临时目录、虚拟桌面和本地演示进程。"""
import asyncio
import importlib
import json
import os
import shutil
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("plugins.qt_frontend")
pytest.importorskip("drifox_zero.sdk")
from PyQt5.QtCore import Qt
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication, QLabel, QTextBrowser

ROOT = Path(__file__).resolve().parents[1] / "plugins"


@pytest.fixture(scope="module")
def app():
    qt = QApplication.instance() or QApplication([])
    previous = qt.quitOnLastWindowClosed()
    qt.setQuitOnLastWindowClosed(False)
    yield qt
    qt.setQuitOnLastWindowClosed(previous)


@pytest.fixture
def load(monkeypatch, app):
    loaded = []

    def module(plugin, filename):
        base = ROOT / plugin
        monkeypatch.syspath_prepend(str(base))
        prefix = "_desktop_" + plugin.replace("-", "_")
        pkg = ModuleType(prefix)
        component = "subagent_executors" if plugin == "codex-acp" else "ui"
        pkg.__path__ = [str(base if filename == "runtime" else base / component)]
        monkeypatch.setitem(sys.modules, prefix, pkg)
        loaded.append(prefix)
        return importlib.import_module(f"{prefix}.{filename}")

    yield module
    for name in tuple(sys.modules):
        if any(name.startswith(prefix + ".") for prefix in loaded):
            sys.modules.pop(name)


def capture(widget, name):
    QApplication.processEvents()
    destination = os.environ.get("DRIFOX_TEST_SHOTS")
    if destination:
        assert widget.grab().save(str(Path(destination) / (name + ".png")))


def test_event_deck_chat_button(load, app, monkeypatch, tmp_path):
    from PyQt5.QtWidgets import QPushButton, QWidget

    deck = load("event-deck", "__init__")
    monkeypatch.setattr(deck, "_PRESETS_PATH", str(tmp_path / "presets.json"))
    scene = importlib.import_module("plugins.desktop-studio.ui.scene").Scene
    chat = QWidget()
    chat.resize(720, 480)
    chat.show()
    layer = scene(chat, lambda: chat, None)
    cockpit = Mock()

    def layout(method, steps, *, widgets):
        assert method == "mount"
        if steps[0]["target"] == "desktop":
            return cockpit()
        layer.factories.update(widgets)
        layer.apply(steps)
        return layer.clear

    toggles = []
    clear = deck.mount({deck.SERVICE: layout, "session.active": lambda *_: {}}, toggles)
    try:
        button = chat.findChild(QPushButton, "goLive")
        assert button and button.isVisible() and "星际观测站" in button.text()
        assert button.y() >= 40 and chat.childAt(button.geometry().center()) is button
        for width, height in ((280, 480), (720, 250)):
            chat.resize(width, height)
            app.processEvents()
            assert not button.text() and not button.icon().isNull()
            assert button.width() == button.height() and chat.rect().contains(button.geometry())
        chat.resize(720, 480)
        app.processEvents()
        assert "星际观测站" in button.text()
        QTest.mouseClick(button, Qt.LeftButton)
        cockpit.assert_called_once()
        toggles[0]("关闭")
        cockpit.return_value.assert_called_once()
    finally:
        clear()
        chat.close()
    assert not toggles and chat.findChild(QPushButton, "goLive") is None


def test_autoloop_start(load, monkeypatch, tmp_path):
    mod = load("autoloop", "cards")
    controller = importlib.import_module(mod.__package__ + ".controller").AutoLoopController
    monkeypatch.setattr(mod, "_state_path", lambda: tmp_path / "config.json")
    starts = []
    monkeypatch.setattr(controller.get_instance(), "request_start", lambda cfg, _: starts.append(cfg))
    card = mod.AutoLoopConfigCard()
    card.resize(580, 400)
    card.show()
    assert not card._start_btn.isEnabled()
    card._prompt_edit.setPlainText("检查产品文档，按模块整理问题清单并附上复现步骤。")
    card._path_edit.setText(str(tmp_path / "missing"))
    QTest.mouseClick(card._start_btn, Qt.LeftButton)
    assert not starts and "不可用" in card._feedback.text()
    card._iteration_spin.setValue(2)
    assert "超过" in card._feedback.text()
    card._iteration_spin.setValue(12)
    monkeypatch.setenv("HOME", str(tmp_path))
    card._path_edit.setText("~")
    card._prompt_edit.setFocus()
    capture(card, "autoloop")
    QTest.keyClick(card._prompt_edit, Qt.Key_Return, Qt.ControlModifier)
    assert len(starts) == 1 and starts[0].project_path == str(tmp_path)
    card.close()


def test_board_search(load, app, monkeypatch, tmp_path):
    mod = load("taskboard", "board_card")
    controller = importlib.import_module(mod.__package__ + ".controller").TaskBoardController
    monkeypatch.setattr(controller, "_instance", None)
    card = mod.TaskBoardCard()
    card.set_context_provider(lambda: {"project_root": str(tmp_path)})
    card.resize(1040, 620)
    card.show()
    control = card._controller
    release = control.add_task("验收移动端布局", "检查平板和手机的 UI")
    for title, status in (("汇总调研反馈", "inprogress"), ("对照原稿检查文案", "review"), ("归档周报", "done")):
        task = control.add_task(title)
        control.move_task(task.id, status)
    app.processEvents()
    capture(card, "taskboard")
    card._search.setFocus()
    card._search.setText("布局 ui")
    assert not card._clear_btn.isEnabled()
    assert not card._cards[release.id].isHidden()
    assert sum(not row.isHidden() for row in card._cards.values()) == 1
    card._search.setText("字体")
    assert "没有匹配" in card._hint_label.text()
    release.last_summary = "字体已更新"
    control.task_changed.emit(release.id)
    app.processEvents()
    assert not card._cards[release.id].isHidden()
    capture(card, "taskboard-search")
    QTest.keyClick(card._search, Qt.Key_Escape)
    assert card._clear_btn.isEnabled() and all(not row.isHidden() for row in card._cards.values())
    card.close()


def test_channel_search(load, app, tmp_path):
    mod = load("group-channel", "channel_list")
    store = importlib.import_module(mod.__package__ + ".store")
    store.set_data_root(tmp_path)
    widget = mod.ChannelList(None, {"is_dark": False})
    team = widget._store.create_channel("产品体验评审", [store.Member("ui", "UI 设计师")])
    widget._store.create_channel("开发问答", [store.Member("dev", "开发者")])
    widget._store.create_channel("文档协作", [store.Member("editor", "主编")])
    widget.resize(280, 500)
    widget.show()
    capture(widget, "group-channel")
    widget._search.setFocus()
    widget._search.setText("评审 ui")
    widget.refresh()
    app.processEvents()
    assert len([r for r in widget._rows if not r.isHidden()]) == 1
    QTest.keyClick(widget._search, Qt.Key_Return)
    assert mod.state.current_channel_id() == team.id
    capture(widget, "group-channel-search")
    widget._search.setText("nothing")
    assert widget._stack.currentWidget() == widget._empty_page
    QTest.keyClick(widget._search, Qt.Key_Escape)
    assert widget._stack.currentWidget() == widget._list_page
    widget.close()


def test_bili_switch_day(load):
    mod = load("bili-scroll", "cards")
    card = mod.BiliScrollCard()
    card.resize(960, 660)
    card.show()
    history = {"day": "2026-12-28", "text": "上期回顾"}
    card._render_snapshot({"reports": [history]})
    assert "上期回顾" in card._report_view.toPlainText()
    assert history["day"] in card._report_meta.text()
    fresh = {"day": "2026-12-29", "text": "## 今日精选\n\n**动手学摄影**\n\n用自然光拍好静物。", "today": True}
    snapshot = {
        "reports": [fresh, history],
        "status": {"今日已挑/配额": "2 / 6", "自动评论": "关", "自动跑": "关", "扫码凭证": "不存在"},
        "seen_rows": [{"title": "动手学摄影", "date": fresh["day"], "up": "影像课堂", "status": "挑了"}],
    }
    card._render_snapshot(snapshot)
    capture(card, "bili-scroll")
    QTest.keyClick(card._report_picker, Qt.Key_Down)
    card._render_snapshot(snapshot)
    assert "上期回顾" in card._report_view.toPlainText()
    card._render_snapshot({"reports": [fresh]})
    assert "今日精选" in card._report_view.toPlainText()
    card.close()


def test_notice_outcomes(load, monkeypatch):
    mod = load("computer-use", "progress")
    notice = mod._Notice("整理并核验示例材料的格式与内容")
    notice.show()
    notice.update_status("running", {"action": "run_steps", "steps": ["click", "type_text", "verify_state"],
                                     "target": (42, 67)})
    notice.update_status("waiting", {"failed": True, "executed": 1})
    assert notice.step_meter.value() == 1
    assert "执行出错" in notice.history[-1]
    assert "示例材料" in notice.caption.toolTip()
    monkeypatch.setattr(mod, "monotonic", lambda: notice.started + 3661)
    notice.tick()
    assert notice.clock.text() == "1:01:01"
    capture(notice, "computer-use")
    notice.update_status("running", {"action": "click", "target": (42, 67), "steps": []})
    assert notice.step_meter.isHidden()
    notice.close()


def test_acp_local_demo(load, tmp_path):
    mod = load("codex-acp", "stdio")
    with pytest.raises(ValueError, match="行第"):
        mod.launch_args(False, {"command": sys.executable, "args": "[wrong]"})
    assert mod.launch_args(False, {"command": sys.executable, "args": ["-V"]})[-1] == "-V"
    if shutil.which("node") is None:
        pytest.skip("当前环境无 Node.js")
    instance = mod.StdioExecutor(
        executor_spec={"demo": True},
        task_id="acp-local-demo",
        agent_name="本地助手",
        task_description="离线演示",
        llm_config={},
        agent_manager=None,
    )
    instance.thread_cwd = str(tmp_path)
    result = instance.execute_turn([{"role": "user", "content": "离线演示"}], "")
    assert "ACP 自检成功" in result and "离线演示" in result


def test_acp_invalid_frame_and_denied_permission(load):
    mod = load("codex-acp", "stdio")
    frames = [
        b"\n",
        b'{"jsonrpc":"2.0","id":9,"method":"session/request_permission"}\n',
        b"unexpected log\n",
    ]
    process = SimpleNamespace(
        stdin=SimpleNamespace(write=Mock(), drain=AsyncMock()),
        stdout=SimpleNamespace(readline=AsyncMock(side_effect=frames)),
    )
    connection = mod.Connection(process, lambda: False)
    with pytest.raises(ValueError, match="initialize.*stderr"):
        asyncio.run(connection.request("initialize"))
    reply = json.loads(process.stdin.write.call_args.args[0])
    assert reply["id"] == 9 and reply["result"]["outcome"]["outcome"] == "cancelled"


def test_goal_budget_recovery(load, tmp_path):
    goal = load("goal", "runtime")
    goal.directory = lambda: tmp_path
    state, _ = goal.command("demo", "--budget 10,000 总结\n会议")
    assert state["token_budget"] == 10000 and state["objective"] == "总结\n会议"
    goal.charge("demo", state["epoch"], {"completion_tokens": 11000})
    assert "11000" in goal.describe(goal.read("demo"))
    for text in ("budget", "budget 10,00", "budget -10", "resume 11,000", "resume 20k"):
        with pytest.raises(ValueError):
            goal.command("demo", text)
    assert goal.read("demo")["token_budget"] == 10000
    state, wake = goal.command("demo", "resume\t12，000")
    assert wake and state["token_budget"] == 12000
    state, _ = goal.command("demo", "budget 13_000")
    assert state["token_budget"] == 13000


def test_workbuddy_tabs(load, app, tmp_path, monkeypatch):
    from PyQt5.QtGui import QPixmap

    monkeypatch.delitem(sys.modules, "_state", raising=False)
    mod = load("workbuddy", "artifact_panel")
    card = mod.ArtifactPanelCard(SimpleNamespace(workdir=str(tmp_path)))
    card.resize(700, 500)
    card.show()
    wd = str(tmp_path)
    image = tmp_path / "色板.png"
    resource = QPixmap(150, 100)
    resource.fill(Qt.blue)
    assert resource.save(str(image))
    report = tmp_path / "数据摘要.txt"
    report.write_text("今日汇总", encoding="utf-8")
    spec = importlib.util.spec_from_file_location("wb_present_test", ROOT / "workbuddy/tools/wb_present.py")
    presenter = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(presenter)
    assert not presenter._present_impl({"workdir": wd}, paths=["不存在.txt"]).success
    assert not mod._state.get_all(wd)
    result = presenter._present_impl(
        {"workdir": wd}, paths=[image.name, report.name, str(image)], message="图表与数据摘要已生成"
    )
    assert result.success and len(mod._state.get_all(wd)[0]["items"]) == 2
    QTest.mouseClick(card._refresh_btn, Qt.LeftButton)
    assert card._tabs.count() == 2
    app.processEvents()
    preview = card._tabs.widget(0).findChild(QLabel)
    assert preview.pixmap()
    old_size = preview.pixmap().size()
    card.resize(800, 590)
    app.processEvents()
    assert preview.pixmap().size() != old_size
    card._tabs.tabBar().moveTab(1, 0)
    report.write_text("已更新数据摘要\n\n汇总 12 份原始记录，形成 2 项重点结论。", encoding="utf-8")
    card.request_focus(str(report))
    QTest.mouseClick(card._refresh_btn, Qt.LeftButton)
    assert card._tabs.currentIndex() == 0
    assert "已更新" in card._tabs.widget(0).findChild(QTextBrowser).toPlainText()
    assert report.name in card._file_info.text()
    capture(card, "workbuddy")
    ui = importlib.import_module(mod.__package__ + ".__init__")
    registry = Mock()
    monkeypatch.setattr(ui, "_POPUP_BRIDGE", ui._PopupBridge(registry))
    bridge = ui._POPUP_BRIDGE
    bridge._requested.emit(str(tmp_path / "other"), str(image))
    app.processEvents()
    assert card._tabs.currentIndex() == 0
    bridge._requested.emit(wd, str(image))
    card.hide()
    app.processEvents()
    assert not card.isVisible() and card._tabs.currentIndex() == 0
    registry.toggle_floating_card.assert_not_called()
    card.show()
    bridge._requested.emit(wd, str(image))
    app.processEvents()
    assert card._tabs.currentIndex() == 1
    report.write_text("月度复盘已更新\n\n检查记录 12 份，已按领域整理 2 条改进建议。", encoding="utf-8")
    bridge._requested.emit(wd, str(report))
    app.processEvents()
    assert "月度复盘" in card._tabs.widget(0).findChild(QTextBrowser).toPlainText()
    capture(card, "workbuddy-notice")
    registry.get_floating_card_widget.return_value = card
    assert ui._handle_artifacts_command(owner=card)
    registry.reveal_floating_card.assert_called_once_with("artifacts", main_widget=card)
    card.set_context_provider(lambda: {"project_root": str(tmp_path / "new")})
    QTest.mouseClick(card._refresh_btn, Qt.LeftButton)
    assert card._tabs.count() == 1 and not card._open_tabs
    mod.cleanup()
    card.close()


def test_file_designer_retry(load, monkeypatch, tmp_path):
    mod = load("file-designer", "docx_window")
    from PyQt5.QtWidgets import QWidget
    from drifox_zero import sdk

    monkeypatch.setattr(sdk, "caps_for", lambda *_, **kw: tmp_path)
    card = mod.DocxWindowCard.__new__(mod.DocxWindowCard)
    QWidget.__init__(card)
    card._view = None
    card._current_path = "示例.csv"
    card._annotations_dirty = False
    card._annotations = [{"seq": 1, "anchors": ["A1"], "comment": "初稿"}]
    monkeypatch.setattr(card, "_push_ui_state", lambda: None)
    assert card._save_annotations()
    path = card._annotations_path()
    with monkeypatch.context() as context:
        def full(*args):
            raise OSError("写入失败")

        context.setattr(Path, "replace", full)
        card.on_annotation_updated(1, "修订稿")
        assert card._annotations_dirty
        assert json.loads(path.read_text(encoding="utf-8"))[0]["comment"] == "初稿"
        other = tmp_path / "第二份.csv"
        other.write_text("A,B", encoding="utf-8")
        assert not card.open_path(other)
        assert card._current_path == "示例.csv"
    mod.DocxBridge(card).ui_retry_save()
    assert not card._annotations_dirty
    assert card._load_annotations()[0]["comment"] == "修订稿"
    assert list(path.parent.iterdir()) == [path]
    card._outer_bg = card._accent_hex = ""
    def render_error(*_, **kwargs):
        raise ValueError("渲染失败")

    assert not card._open_generic(other, {"parse": lambda _: {}, "render": render_error})
    assert card._current_path == "示例.csv"
    assert card._annotations[0]["comment"] == "修订稿"


@pytest.mark.skipif(not os.environ.get("DRIFOX_TEST_SHOTS"), reason="按需运行本地 Servo 界面测试")
def test_file_designer_servo(load, app, monkeypatch, tmp_path):
    mod = load("file-designer", "docx_window")
    from drifox_zero import sdk

    def storage(key, *args, **kw):
        if key == "storage.data_dir":
            return tmp_path
        return None

    monkeypatch.setattr(sdk, "caps_for", storage)
    refs = []
    monkeypatch.setattr(mod, "write_ref", lambda title, text: refs.append((title, text)) or True)
    card = mod.DocxWindowCard()
    card.resize(940, 620)
    card.show()
    path = tmp_path / "产品体验清单.csv"
    path.write_text("模块,目标,负责人,进度\n工作台,统一入口,产品,已完成\n表格,列宽自适应,开发,验收中\n文档,保留历史标注,设计,已完成", encoding="utf-8")
    assert card.open_path(path), card._last_status

    def wait_for(check):
        for _ in range(160):
            if check():
                return
            QTest.qWait(50)
        pytest.fail(card._last_status)

    page = card._view.page()
    ready = []
    try:
        for _ in range(60):
            page.runJavaScript("!!(window.__bridge && document.querySelector('[data-anchor]'))", ready.append)
            QTest.qWait(100)
            if ready and ready[-1]:
                break
        assert ready and ready[-1], (ready, card._last_status)
        page.runJavaScript("document.getElementById('fd-btn-annotate').click()")
        wait_for(lambda: card._annotate_on)
        page.runJavaScript(
            """document.querySelector('td[data-anchor]').click()
            document.querySelector('#note-box .nb-input').value = '建议按模块分组'
            document.querySelector('#note-box .nb-save').click()"""
        )
        wait_for(lambda: len(card._annotations) == 1)
        QTest.qWait(400)
        capture(card, "file-designer")
        aligned = []
        page.runJavaScript(
            """(function(){
              var cell = document.querySelector('td.has-note').getBoundingClientRect()
              var badge = document.querySelector('.sheet-note').getBoundingClientRect()
              return badge.left > cell.left + cell.width / 2 && badge.right <= cell.right
            })()""",
            aligned.append,
        )
        wait_for(lambda: bool(aligned))
        assert aligned[-1]
        card.set_context_provider(lambda: {"is_dark": True})
        card.refresh_theme()
        QTest.qWait(250)
        capture(card, "file-designer-dark")
        page.runJavaScript("document.getElementById('fd-btn-send').click()")
        wait_for(lambda: len(refs) == 1)
        assert "建议按模块分组" in refs[0][1]
        QTest.qWait(240)
        capture(card, "file-designer-notice")
    finally:
        card.close()
        card.deleteLater()
        QTest.qWait(200)


def test_board_local_notices(load, app, monkeypatch, tmp_path):
    mod = load("taskboard", "board_card")
    controller = importlib.import_module(mod.__package__ + ".controller").TaskBoardController
    monkeypatch.setattr(controller, "_instance", None)
    sent = Mock()
    first, other = mod.TaskBoardCard(), mod.TaskBoardCard()
    for board in (first, other):
        board.set_context_provider(lambda: {"project_root": str(tmp_path), "capabilities": {"ui.notify": sent}})
        board.resize(950, 490)
        board.show()
    app.processEvents()
    QTest.mouseClick(first._add_btn, Qt.LeftButton)
    app.processEvents()
    dialog = first.findChild(mod.TaskDialog)
    assert dialog.isVisible() and not dialog.isWindow()
    dialog.title_edit.setText("验收移动端布局")
    QTest.keyClick(dialog.title_edit, Qt.Key_Return)
    app.processEvents()
    assert first._notice.isVisible() and "已发布" in first._notice.text()
    assert other._notice.isHidden()
    capture(first, "taskboard-notice")
    task = first._controller.get_tasks()[0]
    QTest.mouseDClick(first._cards[task.id], Qt.LeftButton)
    app.processEvents()
    detail = first.findChild(mod.TaskDetailDialog)
    assert detail.isVisible() and not detail.isWindow()
    detail.accept()
    first.hide()
    first._controller._on_worker_finished(task.id, "TASK_ADVANCE", "完成", "", origin=first._origin)
    app.processEvents()
    assert not first.isVisible() and other._notice.isHidden()
    sent.assert_not_called()
    first.close()
    other.close()


def test_bili_local_notice(load, app, monkeypatch):
    mod = load("bili-scroll", "cards")
    card = mod.BiliScrollCard()
    card.resize(580, 510)
    card.show()
    card._render_snapshot({"reports": [{"day": "2026-12-28", "text": "上期回顾"}]})
    monkeypatch.setattr(card, "_credential_present", lambda: False)
    app.processEvents()
    QTest.mouseClick(card._run_btn, Qt.LeftButton)
    app.processEvents()
    assert "扫码登录" in card._hint_lb.text()
    assert not card._page_scroll.isAncestorOf(card._hint_lb)
    capture(card, "bili-scroll-notice")
    scroll = card._page_scroll.verticalScrollBar()
    assert scroll.maximum() > 0
    scroll.setValue(scroll.maximum())
    card._on_worker_error("后台状态读取失败")
    app.processEvents()
    assert card._hint_lb.isVisible() and card._hint_lb.visibleRegion().boundingRect().height() > 0
    card.hide()
    card._render_round({"round": {"status": "timeout", "error": "已超时"}})
    assert not card.isVisible()
    card.close()


def test_autoloop_local_notice(load, app, monkeypatch, tmp_path):
    mod = load("autoloop", "cards")
    controller = importlib.import_module(mod.__package__ + ".controller").AutoLoopController
    monkeypatch.setattr(controller, "_instance", None)
    monkeypatch.setattr(mod, "_state_path", lambda: tmp_path / "config.json")
    sent, hide = Mock(), Mock()
    context = {"window_id": "w1", "project_root": str(tmp_path),
               "capabilities": {"ui.notify": sent, "ui.card.hide": hide}}
    card = mod.AutoLoopConfigCard()
    card.set_context_provider(lambda: context)
    card.resize(640, 450)
    card.show()
    card._prompt_edit.setPlainText("检查看板的空状态和异常输入")
    QTest.mouseClick(card._start_btn, Qt.LeftButton)
    assert "当前窗口缺少" in card._feedback.text()
    card.close()
    running = mod.AutoLoopRunningCard()
    running.set_context_provider(lambda: context)
    running.resize(660, 300)
    running.show()
    app.processEvents()
    ctrl = controller.get_instance()
    ctrl._sessions["w1"].pool = context["capabilities"]
    running.set_task("检查看板的空状态和异常输入")
    ctrl._on_error("w1", "读取输入时出错")
    assert "出错" in running._status_label.text()
    ctrl._on_completed("w1", "已检查 12 个用例，复测通过。")
    assert running.isVisible() and "复测通过" in running._log_label.text()
    capture(running, "autoloop-notice")
    QTest.mouseClick(running._dismiss, Qt.LeftButton)
    assert not running.isVisible()
    hide.assert_called_once_with("running", global_scope=True)
    sent.assert_not_called()
    running.close()


def test_group_local_notices(load, app, tmp_path, monkeypatch):
    from PyQt5.QtWidgets import QPushButton, QDialogButtonBox
    mod = load("group-channel", "card")
    store = importlib.import_module(mod.__package__ + ".store")
    channels = importlib.import_module(mod.__package__ + ".channel_list")
    info = importlib.import_module(mod.__package__ + ".info_panel")
    store.set_data_root(tmp_path)
    channel = store.get_store().create_channel("产品评审", [store.Member("ui", "设计师"), store.Member("test", "测试工程师")])
    mod.state.set_current_channel(channel.id)
    page = mod.ChannelPage()
    page.set_context_provider(lambda: {"is_dark": False})
    page.resize(660, 480)
    page.show_card()
    page.select_channel(channel.id)
    app.processEvents()
    box = page._input
    QTest.mouseClick(box.emoji_btn, Qt.LeftButton)
    app.processEvents()
    assert box._emoji_popup.isVisible() and not box._emoji_popup.isWindow()
    capture(page, "group-channel-emoji-notice")
    QTest.mouseClick(box._emoji_popup.findChild(QPushButton), Qt.LeftButton)
    assert box.text() == "😀"
    box.edit.insertPlainText(" @")
    app.processEvents()
    assert box._popup.isVisible() and not box._popup.isWindow() and box._emoji_popup.isHidden()
    capture(page, "group-channel-notice")
    QTest.keyClick(box.edit, Qt.Key_Return)
    assert box.text() == "😀 @设计师"
    page.close()
    panel = info.ChannelInfoPanel()
    panel.resize(420, 540)
    panel.show()
    app.processEvents()
    QTest.mouseClick(panel.findChild(QPushButton, "gcDanger"), Qt.LeftButton)
    app.processEvents()
    assert panel._inline_form and not panel._inline_form.isWindow()
    capture(panel, "group-channel-delete-notice")
    panel._inline_form.reject()
    QTest.mouseClick(panel.findChild(QPushButton, "gcDanger"), Qt.LeftButton)
    assert panel._inline_form
    panel.set_channel(None)
    assert not panel._inline_form
    assert store.get_store().get_channel(channel.id)
    panel.close()
    sidebar = channels.ChannelList(None, {"is_dark": False})
    sidebar.resize(310, 540)
    monkeypatch.setattr(sidebar, "_agents", lambda: [{"name": "设计师"}])
    sidebar.show()
    QTest.mouseClick(sidebar._add_btn, Qt.LeftButton)
    app.processEvents()
    dlg = sidebar._inline_form
    assert dlg.isVisible() and not dlg.isWindow()
    QTest.mouseClick(dlg.findChild(QDialogButtonBox).button(QDialogButtonBox.Ok), Qt.LeftButton)
    assert "不能为空" in dlg._hint.text()
    capture(sidebar, "group-channel-create-notice")
    dlg.name_edit.setText("体验优化")
    row = dlg._rows[0]
    row.check.setChecked(True)
    dialogs = importlib.import_module(mod.__package__ + ".dialogs")
    monkeypatch.setattr(dialogs, "_model_tree_cache", [{"name": "本地服务", "id": "local", "models": ["评审模型"]}])
    QTest.mouseClick(row.model_btn, Qt.LeftButton)
    app.processEvents()
    picker = dlg._inline_form
    assert picker.isVisible() and not picker.isWindow()
    picker._provider_list.setCurrentRow(1)
    picker._model_list.setCurrentRow(0)
    capture(sidebar, "group-channel-model-notice")
    assert picker.width() <= picker.parentWidget().width()
    QTest.mouseClick(picker.findChild(QDialogButtonBox).button(QDialogButtonBox.Ok), Qt.LeftButton)
    assert row.member().model == "local:评审模型"
    app.processEvents()
    assert dlg.isVisible() and dlg.name_edit.text() == "体验优化"
    QTest.mouseClick(dlg.findChild(QDialogButtonBox).button(QDialogButtonBox.Ok), Qt.LeftButton)
    assert any(item.name == "体验优化" for item in store.get_store().list_channels())
    sidebar.close()


def test_bili_settings_local_notice(load, app, monkeypatch):
    """设置卡用实际线程、工具分派和本地二维码，替换联网实现。"""
    from PyQt5.QtWidgets import QScrollArea
    import threading

    mod = load("bili-scroll", "settings_card")
    # 本地生成的 PNG，内容仅为 DriFox offline UI test。
    png = (
        "iVBORw0KGgoAAAANSUhEUgAAAIQAAACEAQMAAABrihHkAAAABlBMVEX///8AAABVwtN+AAAACXBIWXMAAA"
        "9hAAAPYQGoP6dpAAAAz0lEQVRIie2UUQ7DMAhDfQPf/5a+AbPZunX72JSwz1IpIk8VScAAXPbDqkoCq50B"
        "8SrRVO3vE28KouJMSZY/ECb2lDQk3t++TjrzsfdaLJM7Bj/lsEosAeV6Io+ztgjpHajGA4Ku3yP8hDiy6+"
        "d84cjYFkmLJF/uFYwI/akYDwNiJ9djDhiR5N57RuYDYnWnTRxYR8a2SBcxnYLShKRBIio9/9gj3bmIOnWa"
        "kBskE4md/THJW1/K3Cdp2ggLE9JhGTmMSLUEKsFPs26dXPbFbuFfIq47hrAxAAAAAElFTkSuQmCC"
    )
    fixture = json.dumps({
        "status": "qrcode_ready",
        "qrcode_image": "data:image/png;base64," + png,
    })
    impls = {"bili_login": lambda: fixture, "bili_login_check": lambda: '{"status":"scanning"}'}
    core = ModuleType("biliscroll_core")
    core.bili_impl = SimpleNamespace(IMPLS=impls)
    monkeypatch.setitem(sys.modules, "biliscroll_core", core)
    mcp = importlib.import_module(mod.__package__ + ".mcp_handler")
    popup = Mock()
    monkeypatch.setattr(mcp, "_maybe_qrcode_popup", popup)
    monkeypatch.setattr(mod, "_load_all", dict)
    save = Mock(return_value=True)
    monkeypatch.setattr(mod, "_save", save)
    monkeypatch.setattr(mod, "read_credential", dict)
    monkeypatch.setattr(mod.BiliSettingsCard, "_models_from_host", lambda _: [])
    card = mod.BiliSettingsCard()
    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    scroll.setWidget(card)
    scroll.resize(690, 440)
    scroll.show()

    def wait_for(check):
        for _ in range(100):
            if check():
                return
            QTest.qWait(20)
        pytest.fail(card._status_lb.text())

    wait_for(lambda: card._thread is None)
    QTest.mouseClick(card._login_btn, Qt.LeftButton)
    wait_for(lambda: "已扫码" in card._status_lb.text())
    assert card._login_preview.isVisible() and not card._login_preview.isWindow()
    assert card._login_preview.visibleRegion().boundingRect().height() >= 192
    capture(scroll, "bili-scroll-settings-notice")
    QTest.mouseClick(card._login_btn, Qt.LeftButton)
    assert card._login_preview.isHidden() and not card._poll_timer.isActive()
    impls["bili_login"] = lambda: '{"status":"qrcode_ready","qrcode_image":"坏数据"}'
    QTest.mouseClick(card._login_btn, Qt.LeftButton)
    wait_for(lambda: "生成失败" in card._status_lb.text())
    assert not card._polling and card._login_btn.isEnabled()
    release = threading.Event()
    impls["bili_login"] = lambda: fixture if release.wait(2) else ""
    QTest.mouseClick(card._login_btn, Qt.LeftButton)
    pending = card._thread
    card._keywords.setPlainText(" 技术访谈 ")
    card._persona.setPlainText(" 简明 ")
    scroll.hide()
    save.assert_called_once_with({"keywords": "技术访谈", "persona": "简明"})
    release.set()
    wait_for(lambda: pending not in pending.active)
    assert not card._polling and card._login_preview.isHidden()
    popup.assert_not_called()
    scroll.close()
    scroll.deleteLater()


def test_group_message_notice(load, app):
    from PyQt5.QtWidgets import QToolButton
    mod = load("group-channel", "widgets")
    bubble = mod.MessageBubble("设计师", "首轮检查完成，建议缩小标题并留出更多阅读空间。", message_id="1")
    bubble.resize(430, 180)
    received = Mock()
    bubble.reaction_requested.connect(received)
    bubble.show()
    assert not hasattr(bubble, "_tools")
    QTest.mouseClick(bubble.findChild(QToolButton, "gcMsgMore"), Qt.LeftButton)
    app.processEvents()
    assert bubble._tools.isVisible() and not bubble._tools.isWindow()
    QTest.mouseClick(bubble._tools.findChild(QToolButton), Qt.LeftButton)
    received.assert_called_once_with("1", "👍")
    assert bubble._tools.isHidden()
    bubble.close()
