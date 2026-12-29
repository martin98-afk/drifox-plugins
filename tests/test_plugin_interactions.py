"""本地交互回归。Qt 卡片使用宿主公开 SDK 和同步测试端口，隔离外部服务。"""

import importlib
import os
from pathlib import Path
from unittest.mock import Mock

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).parents[1] / "plugins"


@pytest.fixture(autouse=True)
def plugin_path(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT))


def ui(name, part="worker"):
    return importlib.import_module(f"{name}.ui" + (f".{part}" if part else ""))


@pytest.fixture(scope="module")
def app():
    qt = pytest.importorskip("PyQt5.QtWidgets")
    return qt.QApplication.instance() or qt.QApplication([])


@pytest.fixture
def sdk(app):
    sdk = pytest.importorskip("drifox_zero.sdk")
    if "StrongBodyLabel" not in sdk.__all__:
        pytest.skip("当前进程尚未装载桌面 SDK")
    return sdk


class LocalPort:
    def __init__(self, plugin):
        self.worker = ui(plugin)

    def submit(self, op, command, callback, **_):
        callback(getattr(self.worker, op)(command))
        return True


def test_snake_buffer_and_suspend():
    w = ui("snake")
    w.dispatch(["init", 15, 15])
    w.dispatch(["turn", "UP"])
    w.dispatch(["turn", "LEFT"])
    assert w.dispatch(["tick"])["snake"][0] == (7, 6)
    assert w.dispatch(["tick"])["snake"][0] == (6, 6)
    assert w.dispatch(["suspend"])["state"] == "paused"
    assert w.dispatch(["suspend"])["state"] == "paused"
    assert w.dispatch(["tick"])["snake"][0] == (6, 6)


def test_2048_undo_only_keeps_successful_moves():
    dispatch = ui("game2048").dispatch
    grid = [[2, 2, 0, 0]] + [[0, 0, 0, 0]] * 3
    dispatch(["restore", dict(grid=grid, score=0, best=0, over=False, won=False)])
    assert not dispatch(["move", "up"])["can_undo"]
    assert dispatch(["move", "left"])["can_undo"]
    result = dispatch(["undo"])
    assert result["grid"] == grid and result["best_score"] == 4 and result["score"] == 0
    assert not result["can_undo"]


def test_solitaire_undo_and_invalid_move():
    dispatch = ui("solitaire").dispatch
    start = dispatch(["new"])
    assert not start["can_undo"]
    assert dispatch(["up", ["waste"]]) is None
    assert dispatch(["draw"])["can_undo"]
    assert dispatch(["undo"]) == start


def test_minesweeper_chord():
    w = ui("minesweeper")
    w.dispatch(["new", 3, 3, 1])
    game = w.game
    game._initialized = True
    game.state = w.GameState.PLAYING
    game._board = [[-1, 1, 0], [1, 1, 0], [0, 0, 0]]
    w.dispatch(["reveal", 1, 1])
    assert not w.dispatch(["reveal", 1, 1])["cells"]
    w.dispatch(["flag", 0, 0])
    result = w.dispatch(["reveal", 1, 1])
    assert result["state"] == "won" and len(result["cells"]) == 7


@pytest.mark.parametrize(
    "name,module,cls,button",
    [
        ("snake", "snake_card", "SnakeCard", "_canvas"),
        ("breakout", "breakout_card", "BreakoutCard", "_game_canvas"),
        ("tetris", "tetris_card", "TetrisCard", "_board_canvas"),
    ],
)
def test_hide_pauses_running_game(sdk, app, name, module, cls, button):
    from PyQt5.QtCore import Qt
    from PyQt5.QtTest import QTest

    widget = getattr(ui(name, module), cls)()
    port = LocalPort(name)
    widget.bind_worker(port)
    widget.show_card()
    app.processEvents()
    canvas = getattr(widget, button)
    QTest.keyClick(canvas, Qt.Key_Space)
    assert port.worker.game.state.value == "playing"
    widget.hide()
    app.processEvents()
    assert port.worker.game.state.value == "paused"
    widget.show_card()
    assert port.worker.game.state.value == "paused"
    QTest.keyClick(canvas, Qt.Key_Space)
    assert port.worker.game.state.value == "playing"
    widget.close()


def test_memory_reset_cancels_flip_back(sdk, app):
    from PyQt5.QtCore import Qt
    from PyQt5.QtTest import QTest

    widget = ui("memory-match", "memory_card").MemoryMatchCard()
    port = LocalPort("memory-match")
    widget.bind_worker(port)
    widget.show_card()
    cards = port.worker.game._cards
    other = next(i for i, face in enumerate(cards[0]) if face != cards[0][0])
    QTest.keyClick(widget._cards[0][0], Qt.Key_Space)
    QTest.mouseClick(widget._cards[0][other], Qt.LeftButton)
    assert widget._flip_timer.isActive()
    widget._new_game()
    assert not widget._flip_timer.isActive()
    widget.close()


def test_card_offsets(sdk):
    card = ui("solitaire", "solitaire_card")
    offsets = card.SolitaireCard._col_offsets([{"face_up": True}] * 16)
    assert len(set(offsets)) == 16 and offsets == sorted(offsets)
    assert offsets[-1] + card.CARD_H <= card.TAB_H


def test_chess_undo_ignores_late_reply(sdk, monkeypatch):
    chess = ui("chinese-chess", "chess_board")
    monkeypatch.setattr(chess, "_caps", lambda *args: {}.get)
    widget = chess.ChessCard()
    widget._start_ai_move = Mock()
    widget._apply_move(chess.gen_legal_moves(widget._board, chess.RED)[0])
    old = widget._gen_id
    reply = chess.gen_legal_moves(widget._board, chess.BLACK)[0]
    widget._undo_btn.click()
    marker = widget._ai_task = object()
    widget._on_ai_done(reply, "llm", gen_id=old)
    assert widget._board == chess.initial_board() and widget._ai_task is marker
    widget.close()


def test_screenshot_release_and_cancel(app):
    from PyQt5.QtCore import QPoint, QRect, Qt
    from PyQt5.QtGui import QPixmap
    from PyQt5.QtTest import QTest

    mod = ui("quick-screenshot", "overlay")
    image = QPixmap(150, 150)
    image.setDevicePixelRatio(1.5)
    image.fill(Qt.red)
    overlay = mod._ScreenshotOverlay(image, QRect(0, 0, 100, 100))
    captured, cancelled = [], []
    visible = []
    overlay.captured.connect(lambda _: visible.append(overlay.isVisible()))
    overlay.captured.connect(captured.append)
    overlay.cancelled.connect(lambda: cancelled.append(True))
    overlay.show()
    QTest.mousePress(overlay, Qt.LeftButton, pos=QPoint(1, 2))
    QTest.mouseRelease(overlay, Qt.LeftButton, pos=QPoint(100, 99))
    assert visible == [False]
    assert captured[0].width() == 148 and captured[0].height() == 147 and not cancelled
    other = mod._ScreenshotOverlay(image, QRect(0, 0, 100, 100))
    other.cancelled.connect(lambda: cancelled.append(True))
    other.show()
    other.close()
    assert cancelled == [True]


def test_agent_search_keeps_active_filter(sdk, monkeypatch):
    mod = ui("pixel-team-studio", "cards")
    agents = [
        {"name": "QA", "description": "回归测试"},
        {"name": "Dev", "description": "修复"},
    ]
    monkeypatch.setattr(mod.team_data, "list_agents", lambda: agents)
    widget = mod.PixelTeamStudioCard()
    widget._sync_agents()
    widget._agent_search.setText("qa 回归")
    assert (
        not widget._agent_tiles["QA"].isHidden()
        and widget._agent_tiles["Dev"].isHidden()
    )
    agents[0]["description"] = "走查"
    widget._sync_agents()
    assert not widget._agent_empty.isHidden()
    widget._agent_search.clear()
    assert not widget._agent_tiles["QA"].isHidden()
    widget.close()


def test_mascot_reloads_without_summoning_hidden_window(app, monkeypatch):
    import sys

    monkeypatch.setitem(sys.modules, "live2d", Mock())
    mod = ui("live2d-mascot", "")
    hidden = Mock()
    hidden.isVisible.return_value = False
    monkeypatch.setattr(mod.pet, "_windows", [hidden])
    monkeypatch.setattr(
        mod.pet, "_settings", lambda: Mock(value=lambda key, default: default)
    )
    names = []
    monkeypatch.setattr(mod.pet, "list_models", lambda: names)
    panel = mod.MascotPanel()
    assert not panel._summon_btn.isEnabled()
    names.append("模型")
    panel.show_card()
    assert panel._summon_btn.isEnabled()
    panel._top_box.click()
    panel._through_box.click()
    hidden.set_click_through.assert_not_called()
    hidden.set_on_top.assert_not_called()
    monkeypatch.setattr(mod.pet, "summon", lambda name: None)
    panel.show()
    panel._summon_btn.click()
    assert not panel._summon_btn.isEnabled()
    assert "没有可用模型" in panel._status.text() and panel._status.isVisible()
    panel.close()


def test_companion_history_preserves_selection(sdk):
    mod = ui("chat-companion", "chat")
    from PyQt5.QtWidgets import QPlainTextEdit

    widget = Mock()
    widget.history = QPlainTextEdit()
    widget.inline = False
    widget.target = ("w", "a")
    widget.selector.currentData.return_value = widget.target
    row = Mock(entries=["正在查看的内容"], closed=False, pending={})
    widget.activity.sessions = {widget.target: row}
    widget.activity.muted = set()
    widget.activity.cards = {}
    mod.ActivityDialog.choose(widget)
    widget.history.selectAll()
    row.entries.append("新内容")
    mod.ActivityDialog.choose(widget)
    assert widget.history.textCursor().selectedText() == "正在查看的内容"


def test_2048_close_during_tile_update(sdk, app):
    from PyQt5.QtCore import Qt
    from PyQt5.QtTest import QTest

    widget = ui("game2048", "game2048_card").Game2048Card()
    widget.bind_worker(LocalPort("game2048"))
    grid = [[2, 2, 0, 0]] + [[0, 0, 0, 0]] * 3
    widget.restore_live(1, dict(grid=grid, score=0, best=0, over=False, won=False))
    widget.show_card()
    QTest.keyClick(widget, Qt.Key_A)
    assert not widget._undo_btn.isEnabled()
    QTest.qWait(190)
    assert widget._undo_btn.isEnabled()
    QTest.mouseClick(widget._undo_btn, Qt.LeftButton)
    assert widget._state["grid"] == grid
    QTest.keyClick(widget, Qt.Key_W)
    widget.deleteLater()
    QTest.qWait(220)


def test_cancel_pending_screenshot_restores_window(app, monkeypatch):
    from PyQt5.QtWidgets import QWidget

    mod = ui("quick-screenshot", "")
    window = QWidget()
    window.show()
    capture = Mock()
    monkeypatch.setattr(mod, "_start_capture", capture)
    mod._on_screenshot_hidden_clicked({"main_widget": window})
    assert not window.isVisible()
    mod._close_active_overlay()
    assert window.isVisible() and mod._pending_timer is None
    capture.assert_not_called()
    window.close()


def test_notch_retry_respects_draft_and_scroll(app):
    from PyQt5.QtCore import Qt
    from PyQt5.QtTest import QTest

    panel = ui("notch-chat", "panel").Panel(Mock())
    panel._pin_native = Mock()
    panel._become_key = Mock()
    panel.expand()
    panel._tool_schema = []
    panel.chat.send = Mock(return_value=True)
    panel.input.setPlainText("请解释一下")
    QTest.mouseClick(panel.send, Qt.LeftButton)
    panel.set_state("streaming")
    panel.append_delta("很长的回复\n" * 150)
    bar = panel.reply.verticalScrollBar()
    bar.setValue(20)
    panel.append_delta("新进度")
    assert bar.value() == 20
    panel.input.setPlainText("新草稿")
    panel.set_state("failed")
    panel.finish("failed", "暂时无法访问")
    QTest.mouseClick(panel.retry, Qt.LeftButton)
    assert panel.input.toPlainText() == "新草稿"
    panel.input.clear()
    QTest.mouseClick(panel.retry, Qt.LeftButton)
    assert panel.input.toPlainText() == "请解释一下"
    panel.new_session()
    assert panel.retry.isHidden() and panel.copy.isHidden()
    panel.close()


def test_context_search_middle_and_escape(sdk, app):
    from types import SimpleNamespace
    from PyQt5.QtCore import Qt
    from PyQt5.QtTest import QTest

    browser = ui("context-insight", "browser").ContextBrowser()
    step = SimpleNamespace(
        index=245,
        ts="",
        model="本地示例",
        input_tokens=8200,
        output_tokens=120,
        delta_tokens=0,
        has_usage=True,
        context_composition={"system": 100, "assistant": 8000},
    )
    analysis = SimpleNamespace(
        meta=SimpleNamespace(session_id="test", system_prompt="系统提示"),
        steps=[step],
        messages=[{"role": "user", "content": f"记录 {i}"} for i in range(246)],
        msg_categories=[],
        msg_tokens=[],
        system_tokens=100,
    )
    analysis.messages[101]["content"] = "文" * 500 + "中间项 <b>TEST</b>"
    browser.set_analysis(analysis)
    assert "记录 100" not in browser._detail.toPlainText()
    QTest.mouseClick(browser._older, Qt.LeftButton)
    assert "记录 100" in browser._detail.toPlainText()
    browser._search.setText("test")
    QTest.keyClick(browser._search, Qt.Key_Return)
    assert "中间项 <b>TEST</b>" in browser._detail.toPlainText()
    assert not browser._newer.isEnabled() and not browser._older.isEnabled()
    analysis.steps = []
    browser.set_analysis(analysis)
    assert "中间项" not in browser._detail.toPlainText()
    analysis.meta.session_id = "next"
    browser.set_analysis(analysis)
    assert not browser._search.text()
    browser.close()


def test_solitaire_hide_cancels_drag_and_stops_clock(sdk, app):
    from PyQt5.QtCore import QPoint, Qt
    from PyQt5.QtTest import QTest

    widget = ui("solitaire", "solitaire_card").SolitaireCard()
    widget.bind_worker(LocalPort("solitaire"))
    widget.show_card()
    app.processEvents()
    card = next(c for c in widget._card_widgets if c.pile == ("tableau", 0))
    point = card.mapToGlobal(card.rect().center())
    widget.on_card_pressed(card, point)
    widget.on_card_drag_move(card, point + QPoint(24, 10))
    assert widget._ghost and widget._timer.isActive()
    QTest.keyClick(widget, Qt.Key_Escape)
    assert widget._ghost is None and widget._drag is None
    widget.on_card_pressed(card, point)
    widget.on_card_drag_move(card, point + QPoint(24, 10))
    widget.hide()
    assert widget._drag is None and not widget._timer.isActive()
    assert not widget._elapsed.isValid()
    widget.show_card()
    assert widget._timer.isActive() and widget._elapsed.isValid()
    widget.close()


def test_notice_stays_in_context_header(sdk, app):
    from PyQt5.QtCore import Qt
    from PyQt5.QtTest import QTest

    widget = ui("context-insight", "insights").InsightsPage()
    notify = Mock()
    widget._ctx = {"capabilities": {"ui.notify": notify}}
    widget.resize(820, 420)
    widget.show()
    app.processEvents()
    widget._scroll.verticalScrollBar().setValue(300)
    for _ in range(2):
        QTest.mouseClick(widget._btn_settings, Qt.LeftButton)
    app.processEvents()
    notice = widget._notice
    assert notice.isVisible() and widget.isAncestorOf(notice)
    assert not widget._scroll.isAncestorOf(notice)
    assert not notice.isWindow()
    widget._on_top_tab("session")
    assert notice.isHidden()
    widget.close()
    notify.assert_not_called()


def test_chess_unavailable_retry_is_inside_board_and_undoable(sdk, app, monkeypatch):
    from PyQt5.QtCore import Qt
    from PyQt5.QtTest import QTest

    chess = ui("chinese-chess", "chess_board")
    monkeypatch.setattr(chess, "_caps", lambda *args: {}.get)
    monkeypatch.setattr(chess, "start_ai_move", Mock(return_value=False))
    widget = chess.ChessCard()
    widget.resize(615, 610)
    widget.show_card()
    widget._apply_move(chess.gen_legal_moves(widget._board, chess.RED)[0])
    QTest.qWait(310)
    old = widget._gen_id
    for _ in range(2):
        QTest.mouseClick(widget._retry_btn, Qt.LeftButton)
        app.processEvents()
        assert widget._retry_btn.isVisible() and not widget._game_over
        assert (
            widget._error_bar.geometry().top()
            > widget._new_game_btn.geometry().bottom()
        )
    widget._on_ai_done(None, "error", "上一次错误", gen_id=old)
    assert "上一次错误" not in widget._reason.text()
    QTest.mouseClick(widget._undo_btn, Qt.LeftButton)
    assert widget._error_bar.isHidden() and widget._board == chess.initial_board()
    widget.close()


def test_team_action_pane_cancels_on_escape_and_hide(sdk, app, monkeypatch):
    from PyQt5.QtCore import Qt
    from PyQt5.QtTest import QTest

    mod = ui("pixel-team-studio", "cards")
    templates = [{"name": f"模板 {i}"} for i in range(20)]
    monkeypatch.setattr(mod.team_data, "list_templates", lambda: templates)
    send = Mock(return_value=1)
    monkeypatch.setattr(mod.team_data, "broadcast_to_team", send)
    widget = mod.PixelTeamStudioCard()
    widget.resize(600, 425)
    widget.show()
    app.processEvents()
    actions = widget._actions
    QTest.mouseClick(widget._new_team_btn, Qt.LeftButton)
    assert actions.isVisible() and widget.isAncestorOf(actions)
    QTest.keyClick(actions.options, Qt.Key_End)
    assert actions.options.currentRow() == 19
    QTest.keyClick(actions.options, Qt.Key_Escape)
    assert actions.isHidden()
    widget._on_broadcast_team("x", "测试组")
    assert not actions.confirm.isEnabled()
    actions.message.setPlainText("仅本地测试")
    widget.hide()
    actions.confirm.click()
    send.assert_not_called()
    widget.show()
    widget._on_broadcast_team("x", "测试组")
    actions.message.setPlainText("新消息")
    QTest.mouseClick(actions.confirm, Qt.LeftButton)
    send.assert_called_once_with("x", "新消息")
    assert widget._status_label.isVisible() and actions.isHidden()
    remove = Mock()
    monkeypatch.setattr(mod.team_data, "remove_member", remove)
    widget._sync_teams(
        [
            dict(
                run_id="x",
                label="测试",
                members=[dict(window_id="a", agent_name="助手")],
            )
        ]
    )
    widget._trash_zone._on_remove("a")
    assert actions.isVisible() and actions.confirm.text() == "确认移除"
    QTest.mouseClick(actions.cancel, Qt.LeftButton)
    remove.assert_not_called()
    widget.close()


def test_screenshot_result_replaces_only_its_own_visible_notice(sdk, app):
    from PyQt5.QtWidgets import QWidget

    mod = ui("quick-screenshot", "")
    owner = QWidget()
    owner.resize(500, 264)
    owner.show()
    ctx = {"main_widget": owner}
    mod._notify_result(ctx, "第一次")
    mod._notify_result(ctx, "第二次")
    app.processEvents()
    bars = [w for w in owner.findChildren(sdk.InfoBar) if w.isVisible()]
    assert len(bars) == 1 and bars[0].parentWidget() is owner
    owner.hide()
    mod._notify_result(ctx, "已切走")
    assert [w for w in owner.findChildren(sdk.InfoBar) if not w.isHidden()] == bars
    owner.close()


def test_companion_feedback_in_pet_and_notification_stack(
    sdk, app, monkeypatch, tmp_path
):
    from PyQt5.QtCore import QSettings, Qt
    from PyQt5.QtTest import QTest

    mod = ui("chat-companion", "pet")
    monkeypatch.setattr(
        mod, "settings", QSettings(str(tmp_path / "local.ini"), QSettings.IniFormat)
    )
    monkeypatch.setattr(mod, "config_snapshot", lambda: {})
    monkeypatch.setattr(mod, "save_option", Mock())
    for module in ("stack", "activity"):
        monkeypatch.setattr(
            ui("chat-companion", module), "capability", lambda name: None
        )
    widget = mod.NullSignalWindow()
    widget.show()
    widget.activity.connected = True
    widget.cycle_stack()
    assert widget.notice.isVisible() and widget.isAncestorOf(widget.notice)
    widget.notifications = True
    for kind in ("started", "tool_started"):
        widget.activity.receive(
            dict(
                window_id="w",
                session_id="s",
                title="本地",
                event_type=kind,
                event_id=kind,
                call_id="a",
                summary=kind,
            )
        )
    stack = widget.bubble
    stack.refresh()
    app.processEvents()
    card = next(iter(stack.widgets.values()))
    QTest.mouseClick(card.body, Qt.LeftButton)
    assert stack.feedback.isVisible() and stack.isAncestorOf(stack.feedback)
    widget.close()
    widget.release()


def test_music_login_returns_to_same_card_on_cancel_and_switch(app, monkeypatch):
    import sys
    from types import SimpleNamespace
    from PyQt5.QtCore import Qt, pyqtSignal
    from PyQt5.QtTest import QTest
    from PyQt5.QtWidgets import QLabel, QPushButton, QVBoxLayout, QWidget

    class OfflinePage(QLabel):
        loadFinished = pyqtSignal(bool)

        def setUrl(self, url):
            self.setText("离线占位页")
            self.loadFinished.emit(False)

        def setZoomFactor(self, scale):
            self.scale = scale

    monkeypatch.setitem(
        sys.modules,
        "PyQt5.QtWebEngineWidgets",
        SimpleNamespace(QWebEngineView=OfflinePage),
    )
    login = ui("music-studio", "login_window")
    owner = QWidget()
    owner.resize(470, 320)
    player = QLabel("播放器", owner)
    QVBoxLayout(owner).addWidget(player)
    owner.show()
    app.processEvents()
    done = Mock()
    for i, action in enumerate(("click", "escape", "hide"), start=1):
        panel = login.open_login_window(player, done)
        app.processEvents()
        assert panel.isVisible() and not panel.isWindow() and player.isHidden()
        assert panel.parentWidget() is owner and owner.rect().contains(panel.geometry())
        assert 0.35 <= panel.findChild(OfflinePage).scale < 1
        retry, cancel = panel.findChildren(QPushButton)
        assert retry.isVisible()
        QTest.mouseClick(retry, Qt.LeftButton)
        assert done.call_count == i - 1
        assert retry.isVisible()
        if action == "click":
            QTest.mouseClick(cancel, Qt.LeftButton)
        elif action == "escape":
            QTest.keyClick(cancel, Qt.Key_Escape)
        else:
            owner.hide()
            owner.show()
        app.processEvents()
        assert done.call_count == i and done.call_args.args == ("",)
        assert player.isVisible() and owner.layout().count() == 1
    owner.close()
