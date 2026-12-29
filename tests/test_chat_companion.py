"""验证临时动画、窗口标志和宿主活动之间的交互。"""

import importlib
import math
import os
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PyQt5")
from PyQt5.QtCore import QPoint, QSettings, Qt
from PyQt5.QtTest import QSignalSpy, QTest
from PyQt5.QtWidgets import QApplication

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="session")
def companion_app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def pet(tmp_path, monkeypatch, companion_app):
    app = companion_app
    monkeypatch.syspath_prepend(str(ROOT / "plugins"))
    module = importlib.import_module("chat-companion.ui.pet")
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.IniFormat)
    monkeypatch.setattr(module, "settings", settings)
    monkeypatch.setattr(module, "config_snapshot", lambda: {})
    monkeypatch.setattr(module, "save_option", lambda *args: None)
    activity = importlib.import_module("chat-companion.ui.activity")
    monkeypatch.setattr(activity, "capability", lambda name: None)
    widget = module.NullSignalWindow()
    widget.show()
    yield widget
    widget.close()
    widget.deleteLater()
    app.processEvents()


def test_double_click_and_new_activity(pet):
    QTest.mouseClick(pet, Qt.LeftButton)
    assert pet.click_timer.isActive()
    QTest.mouseDClick(pet, Qt.LeftButton)
    QTest.mouseRelease(pet, Qt.LeftButton)
    assert pet.state == "jumping" and not pet.click_timer.isActive()
    pet.activity.connected = True
    deliver(pet, "started")
    for _ in range(18):
        pet.advance()
    assert pet.state == "running"


def test_gaze_atlas_and_transparency(pet):
    module = importlib.import_module("chat-companion.ui.pet")
    assert (pet.sprite.width(), pet.sprite.height()) == (1536, 2288)
    assert pet.sprite.toImage().hasAlphaChannel()
    for sector in range(16):
        angle = sector * math.pi / 8
        offset = QPoint(round(100 * math.sin(angle)), round(-100 * math.cos(angle)))
        assert module.look_frame(offset) == (sector % 8, 9 + sector // 8)
    pet.change_flag(Qt.WindowTransparentForInput, "click_through", True)
    pet.change_flag(Qt.WindowStaysOnTopHint, "on_top", False)
    assert pet.isVisible() and pet.windowFlags() & Qt.WindowTransparentForInput
    pet.dismiss()
    assert not pet.isVisible() and not pet.timer.isActive()


def deliver(pet, kind, call="", key=("w1", "s1"), summary=""):
    event = dict(window_id=key[0], session_id=key[1], title=key[1], event_type=kind,
                 event_id=str(len(pet.activity.seen)), call_id=call, summary=summary or kind)
    pet.activity.receive(event)
    return event


def test_concurrent_tools_and_session_reset(pet):
    deliver(pet, "started")
    deliver(pet, "tool_started", "a")
    deliver(pet, "permission", "b")
    deliver(pet, "tool_finished", "a")
    assert pet.activity.state == "waiting"
    deliver(pet, "tool_started", "b")
    assert pet.activity.state == "review"
    deliver(pet, "tool_finished", "b")
    assert pet.activity.state == "running"
    deliver(pet, "failed")
    assert pet.activity.state == "failed"
    deliver(pet, "changed", key=("w1", "other"))
    assert pet.activity.sessions["w1", "s1"].closed
    assert pet.activity.state == "idle"


def test_stack_scopes_reply_and_drafts(pet, monkeypatch, tmp_path):
    from unittest.mock import Mock

    chat = importlib.import_module("chat-companion.ui.chat")
    handler = Mock(return_value=True)
    monkeypatch.setattr(chat, "capability", lambda name: handler)
    a, b = ("w1", "s1"), ("w2", "s2")
    deliver(pet, "finished", key=a)
    event = deliver(pet, "finished", key=b)
    pet.activity.receive(event)
    assert list(pet.activity.cards) == [a, b]
    pet.open_chat(a)
    panel = pet.chat
    panel.input.setText("草稿")
    panel.select_target(b)
    assert not panel.input.text()
    panel.input.setText("回复后台窗口")
    attachment = tmp_path / "图片.png"
    attachment.touch()
    panel.files.addItem(str(attachment))
    panel.send_message()
    handler.assert_called_once_with("回复后台窗口", window_id="w2", expected_session_id="s2",
                                    attachments=[str(attachment)])
    panel.toggle_mute()
    deliver(pet, "finished", key=b)
    assert b not in pet.activity.cards
    panel.select_target(a)
    assert panel.input.text() == "草稿"
    deliver(pet, "closed", key=a)
    assert not panel.send.isEnabled()
    assert not panel.history.toolTip()
    assert panel.input.text() == "草稿"
    panel.send_message()
    assert handler.call_count == 1


def test_sidebar_toggles_pet_without_opening_settings(pet, monkeypatch):
    from unittest.mock import Mock

    ui = importlib.import_module("chat-companion.ui")
    registry = Mock()
    monkeypatch.setattr(ui, "config_snapshot", lambda: {})
    monkeypatch.setattr(ui, "capability", lambda name: None)
    monkeypatch.setattr(ui, "companion_window", lambda: pet)
    monkeypatch.setattr(ui, "settings", importlib.import_module(f"{ui.__name__}.pet").settings)
    monkeypatch.setattr(ui, "_registered", False)
    pet.dismiss()
    ui.register_ui(registry)
    item = registry.register_sidebar_item.call_args.kwargs
    assert item["label"] == "智能伙伴"
    registry.register_window.assert_not_called()
    for visible in (True, False, True):
        item["on_click"]({})
        assert pet.isVisible() == visible
        assert ui.settings.value("visible", type=bool) == visible
    registry.open_window.assert_not_called()


def test_inline_card_and_new_chat_target(pet, monkeypatch):
    from unittest.mock import Mock

    chat = importlib.import_module("chat-companion.ui.chat")
    send = Mock(return_value=True)
    monkeypatch.setattr(chat, "capability", lambda name: send)
    a, b = ("wa", "a"), ("wb", "b")
    deliver(pet, "finished", key=a)
    deliver(pet, "finished", key=b)
    pet.bubble.toggle_stack()
    pet.bubble.select_card(a)
    editor = pet.bubble.editor
    assert editor.isVisible() and not editor.isWindow()
    assert editor.target == a
    editor.input.setText("就地回复")
    editor.send_message()
    send.assert_called_with("就地回复", window_id="wa", expected_session_id="a", attachments=[])
    # 发送成功即收起，重新点开才再次展开。
    assert not editor.isVisible()
    pet.bubble.select_card(a)
    assert editor.isVisible()
    pet.open_chat(b)
    pet.chat.new_chat()
    deliver(pet, "created", key=("wa", "wrong"))
    assert pet.chat.target == b
    deliver(pet, "created", key=("wb", "new"))
    assert pet.chat.target == ("wb", "new")
    assert pet.chat.input.isEnabled()


def test_hot_config_and_passive_visibility(pet, monkeypatch):
    module = importlib.import_module("chat-companion.ui.pet")
    values = {"visibility_mode": "demand", "auto": False, "manual": "waving", "scale": "125",
              "notification_stack_size": "10", "notifications": False}
    monkeypatch.setattr(module, "config_snapshot", lambda: values)
    pet.sync_config()
    assert pet.state == "waving" and pet.width() == 240 and pet.activity.limit == 10
    pet.application_state_changed(Qt.ApplicationInactive)
    assert not pet.isVisible()


def test_clicks_focus_main_restore_and_stop_only_the_clicked_bubble(pet, monkeypatch):
    from unittest.mock import Mock

    pet_module = importlib.import_module("chat-companion.ui.pet")
    stack = importlib.import_module("chat-companion.ui.stack")
    focus, restore, stop = (Mock(return_value=True) for _ in range(3))
    monkeypatch.setattr(pet_module, "capability", {"window.focus_main": focus}.get)
    monkeypatch.setattr(stack, "capability", {"session.focus": restore, "session.interrupt": stop}.get)
    QTest.mouseClick(pet, Qt.LeftButton)
    QTest.qWait(QApplication.doubleClickInterval() + 100)
    focus.assert_called_once_with()
    assert pet.chat is None
    a, b = ("wa", "a"), ("wb", "b")
    deliver(pet, "started", key=a)
    deliver(pet, "finished", key=b)
    bubble = pet.bubble
    assert len(bubble.widgets) == 2 and bubble.isVisible()
    bubble.widgets[a].stop.click()
    stop.assert_called_once_with(window_id="wa", expected_session_id="a")
    assert bubble.widgets[b].stop.isHidden()
    bubble.widgets[b].body.click()
    restore.assert_called_once_with("wb", "b", reopen=True)
    assert b not in pet.activity.cards and b not in bubble.widgets
    assert a in pet.activity.cards
    deliver(pet, "closed", key=b)
    assert b not in pet.activity.cards and b not in bubble.widgets


@pytest.mark.parametrize("via_state", [False, True])
def test_completed_bubble_disappears_when_session_is_read(pet, monkeypatch, via_state):
    module = importlib.import_module("chat-companion.ui.activity")
    activity = pet.activity
    activity.table = True
    key, other = ("w1", "s1"), ("w1", "s2")
    current = key

    def snapshot():
        return dict(window_id=current[0], session_id=current[1])

    monkeypatch.setattr(module, "capability", {"window.current": snapshot}.get)

    def finish():
        if via_state:
            activity.receive_state({"session_id": key[1], "state": ""})
        else:
            deliver(pet, "finished", key=key)

    deliver(pet, "started", key=key)
    assert key in pet.bubble.widgets
    finish()
    assert key not in activity.cards and key not in activity.stamps
    assert not pet.bubble.isVisible()

    current = other
    deliver(pet, "changed", key=other)
    deliver(pet, "started", key=key)
    finish()
    assert activity.sessions[key].outcome == "已完成"
    assert key in pet.bubble.widgets
    current = key
    deliver(pet, "changed", key=key)
    assert key not in activity.cards and key not in activity.stamps
    assert not pet.bubble.isVisible()
    current = other
    deliver(pet, "changed", key=other)
    assert not pet.bubble.isVisible()
    deliver(pet, "started", key=key)
    assert key in pet.bubble.widgets


def test_inactive_bubble_swaps_stop_for_close(pet):
    from PyQt5.QtCore import QEvent

    app = QApplication.instance()
    key, other = ("w1", "s1"), ("w2", "s2")
    deliver(pet, "started", key=key)
    deliver(pet, "finished", key=other)
    row = pet.bubble.widgets[key]
    app.sendEvent(row, QEvent(QEvent.Enter))
    app.processEvents()
    assert row.stop.isVisible() and row.close_button.isHidden()
    deliver(pet, "finished", key=key)
    app.sendEvent(row, QEvent(QEvent.Enter))
    app.processEvents()
    assert row.stop.isHidden() and row.close_button.isVisible()
    row.close_button.click()
    app.processEvents()
    assert key not in pet.activity.cards and key not in pet.bubble.widgets

def test_character_gallery_saves_through_schema_and_imports_manifest(pet, tmp_path, monkeypatch):
    import json

    from plugins.extension_host.contracts.plugin_config import parse_config_schema
    from plugins.extension_host.managers.plugin_config_store import PluginConfigStore
    from plugins.extension_host.registries import plugin_config_registry

    gallery = importlib.import_module("chat-companion.ui.gallery")
    ui = importlib.import_module("chat-companion.ui.pet")
    monkeypatch.setattr(plugin_config_registry, "_instance", plugin_config_registry.PluginConfigRegistry())
    manifest = json.loads((ui.ROOT / ".drifox-plugin/plugin.json").read_text(encoding="utf-8"))
    plugin_config_registry.get_instance().register(parse_config_schema(ui.PLUGIN, manifest["config_schema"]))
    monkeypatch.setattr(PluginConfigStore, "_path", lambda *_: tmp_path / "config.json")
    directory = tmp_path / "pets" / "firefly"
    directory.mkdir(parents=True)
    sheet = pet.sprite.copy(0, 0, 1536, 1872)
    assert sheet.save(str(directory / "firefly.png"))
    custom = directory / "pet.json"
    custom.write_text(json.dumps({"displayName": "萤灯", "spritesheetPath": "firefly.png"}), encoding="utf-8")
    monkeypatch.setattr(gallery, "libraries", lambda: [directory.parent])
    form = gallery.CompanionConfigForm()
    selector = form._rows["sprite_path"]
    presets = {"" if name == "null-signal" else f"preset:{name}" for name in gallery.BUILTINS}
    assert set(selector.buttons) == presets | {str(custom)}
    monkeypatch.setattr(ui, "config_snapshot", lambda: PluginConfigStore().effective_values(ui.PLUGIN))
    from plugins.foundation.infra.ui_event_bus import UIEventBus
    bus = UIEventBus.get_instance()
    def update(payload):
        if payload.get("plugin_name") == ui.PLUGIN:
            pet.sync_config()
    bus.subscribe("plugin.config.changed", update)
    try:
        for key, title in (("preset:fireball", "Fireball"), (str(custom), "萤灯"), ("", "Null Signal")):
            selector.buttons[key].click()
            assert selector.buttons[key].isChecked()
            assert PluginConfigStore().get(ui.PLUGIN, "sprite_path") == key
            assert pet.windowTitle() == title
            assert pet.sprite.height() == (1872 if key == str(custom) else 2288)
        external = str(directory / "firefly.png")
        monkeypatch.setattr(gallery.QFileDialog, "getOpenFileName", lambda *_: (external, ""))
        selector.browse()
        assert pet.windowTitle() == "firefly"
        selector.buttons["preset:hoots"].click()
        reopened = gallery.CompanionConfigForm()
        assert external in reopened._rows["sprite_path"].buttons
        assert reopened._rows["sprite_path"].buttons["preset:hoots"].isChecked()
        reopened.deleteLater()
    finally:
        bus.unsubscribe("plugin.config.changed", update)
        form.deleteLater()

def test_startup_replay_and_idle_tabs_do_not_notify(pet, monkeypatch):
    module = importlib.import_module("chat-companion.ui.activity")
    a, b = ("w1", "empty"), ("w1", "restored")
    events = [dict(window_id=w, session_id=s, title=s, event_type=k, summary=k, event_id=str(i))
              for i, ((w, s), k) in enumerate([(a, "created"), (b, "changed"), (b, "finished")])]
    live = [dict(window_id=b[0], session_id=b[1], title="恢复的标签", state="idle")]
    feed = {"subscribe": lambda _: True, "snapshot": lambda _: events, "sessions": lambda: live}
    monkeypatch.setattr(module, "capability", lambda name: feed)
    pet.activity.connect_host()
    deliver(pet, "created", key=("w2", "new"))
    deliver(pet, "changed", key=("w2", "restored"))
    pet.activity.sync_sessions()
    assert a in pet.activity.sessions and b in pet.activity.sessions
    assert not pet.activity.cards and not pet.bubble.isVisible()
    deliver(pet, "started", key=b)
    assert list(pet.activity.cards) == [b] and pet.bubble.isVisible()


def test_initial_snapshot_recovers_only_current_work(pet, monkeypatch):
    module = importlib.import_module("chat-companion.ui.activity")
    rows = [dict(window_id=k, session_id=k, title=k, state=s, permission_id=p)
            for k, s, p in [("a", "idle", ""), ("b", "streaming", ""), ("c", "idle", "approval")]]
    feed = {"subscribe": lambda _: True, "snapshot": lambda _: [], "sessions": lambda: rows}
    monkeypatch.setattr(module, "capability", lambda name: feed)
    pet.activity.connect_host()
    assert set(pet.activity.cards) == {("b", "b"), ("c", "c")}
    pet.activity.dismiss(("b", "b"))
    pet.activity.sync_sessions()
    assert ("b", "b") not in pet.activity.cards


def test_theme_refresh_resizes_existing_bubble_editor_and_gallery(pet, monkeypatch):
    from plugins.qt_frontend.utils import design_tokens
    from PyQt5.QtWidgets import QPushButton

    style = importlib.import_module("chat-companion.ui.appearance")
    gallery = importlib.import_module("chat-companion.ui.gallery").CharacterGallery(None)
    gallery.resize(520, 500)
    gallery.show()
    deliver(pet, "started")
    stack = pet.bubble
    key = ("w1", "s1")
    stack.select_card(key)
    editor = stack.editor
    editor.input.setText("保留的草稿")
    monkeypatch.setattr(style, "get_font_family_css", lambda: "font-family: 'Arial';")
    monkeypatch.setattr(design_tokens, "_cached_font_size_key", "7")
    monkeypatch.setattr(design_tokens, "_cached_font_size_delta", 7)
    style.refresh_surfaces()
    QApplication.processEvents()
    for widget in (gallery.buttons[""], gallery.findChild(QPushButton, "libraryAction"),
                   stack.widgets[key].title, editor.input):
        assert widget.font().family() == "Arial" and widget.font().pixelSize() >= 20
    assert stack.widgets[key].body.height() >= stack.widgets[key].title.fontMetrics().height() * 2 - 3
    assert editor.input.text() == "保留的草稿"
    assert not editor.stop.isVisible() and not editor.mute.isVisible()
    gallery.resize(245, 500)
    QApplication.processEvents()
    assert gallery.columns < 3
    gallery.close()
    gallery.deleteLater()

def test_folded_stack_exposes_clickable_layers_and_tracks_remaining_sessions(pet):
    keys = [(f"w{i}", f"s{i}") for i in range(4)]
    stack = pet.bubble
    for key in keys:
        deliver(pet, "started", key=key)
    stack.toggle.click()
    QApplication.processEvents()

    deck = stack.deck
    front = stack.widgets[keys[-1]]
    assert list(stack.widgets) == [keys[-1]]
    near, far = deck.layers
    front_bottom = front.mapTo(deck, front.rect().bottomLeft()).y()
    assert front_bottom < near.geometry().bottom() < far.geometry().bottom() < stack.height()
    assert far.width() < near.width() < front.width()
    for layer in deck.layers:
        point = QPoint(layer.width() // 2, layer.height() - 2)
        assert deck.childAt(layer.mapTo(deck, point)) is layer

    QTest.mouseClick(far, Qt.LeftButton, pos=QPoint(far.width() // 2, far.height() - 2))
    QApplication.processEvents()
    assert stack.mode == "expanded" and len(stack.widgets) == 4
    assert all(layer.isHidden() for layer in deck.layers)
    stack.toggle.click()
    for key, depth in zip(reversed(keys[1:]), (2, 1, 0)):
        pet.activity.dismiss(key)
        QApplication.processEvents()
        assert sum(layer.isVisible() for layer in deck.layers) == depth
        assert deck.column.contentsMargins().bottom() == depth * deck.step
    assert list(stack.widgets) == [keys[0]]

def test_stack_ball_shows_count_and_cycles_three_modes(pet):
    keys = [(f"w{i}", f"s{i}") for i in range(3)]
    stack = pet.bubble
    for key in keys:
        deliver(pet, "started", key=key)
    assert stack.mode == "expanded"
    stack.toggle.click()
    assert stack.mode == "collapsed" and len(stack.widgets) == 1
    stack.toggle.click()
    assert stack.mode == "ball"
    assert stack.ball.isVisible() and stack.ball.count == 3
    assert stack.deck.isHidden() and stack.toggle.isHidden()
    assert stack.ball.tone == "running"
    stack.toggle_stack()
    assert stack.mode == "expanded" and len(stack.widgets) == 3

def test_single_notification_cycles_only_card_and_ball(pet):
    stack = pet.bubble
    deliver(pet, "started")
    assert stack.mode == "expanded" and stack.stack_modes() == ("expanded", "ball")
    stack.toggle.click()
    assert stack.mode == "ball" and stack.ball.count == 1
    stack.toggle.click()
    assert stack.mode == "expanded" and len(stack.widgets) == 1

def test_ball_tone_tracks_overall_state(pet):
    stack = pet.bubble
    deliver(pet, "started")
    deliver(pet, "finished")
    stack.set_mode("ball")
    assert stack.ball.tone == "done"
    deliver(pet, "failed", key=("w2", "s2"))
    stack.refresh()
    assert stack.ball.tone == "failed"
    deliver(pet, "permission", "c", key=("w3", "s3"))
    pet.activity.dismiss(("w2", "s2"))
    stack.refresh()
    assert stack.ball.tone == "waiting"

def test_chat_and_stack_center_above_pet_and_fit_screen_edges(pet, monkeypatch):
    from PyQt5.QtCore import QRect

    area = QRect(-1200, 0, 1200, 1000)
    monkeypatch.setattr(pet, "screen_area", lambda: area)
    pet.move(-750, 620)
    deliver(pet, "started")
    stack = pet.bubble

    def centered_above(window):
        frame = window.frameGeometry()
        assert abs(frame.center().x() - pet.geometry().center().x()) <= 1
        assert frame.bottom() == pet.geometry().top() - 5

    centered_above(stack)
    deliver(pet, "started", key=("w2", "s2"))
    centered_above(stack)
    stack.toggle.click()
    centered_above(stack)
    pet.move(area.left(), 620)
    assert stack.frameGeometry().left() == area.left()
    pet.move(area.right() - pet.width() + 1, 620)
    assert stack.frameGeometry().right() == area.right()
    pet.move(-750, 0)
    assert stack.frameGeometry().top() == pet.geometry().bottom() + 5
    pet.move(-750, 620)
    pet.open_chat(("w1", "s1"))
    centered_above(pet.chat)


def test_compact_bubble_uses_text_width_until_hover_or_keyboard_focus(pet):
    from PyQt5.QtCore import QEvent
    from PyQt5.QtWidgets import QWidget

    key = ("w1", "s1")
    deliver(pet, "started", key=key, summary="处理工作目录中的文件。" * 25)
    app = QApplication.instance()
    stack = pet.bubble
    row = stack.widgets[key]
    other = QWidget()
    other.show()
    other.activateWindow()
    app.processEvents()
    app.sendEvent(row, QEvent(QEvent.Leave))
    app.processEvents()
    assert all(button.isHidden() for button in row.actions)
    width = stack.width()
    text_width = row.body.width()
    assert width <= 310 and text_width >= width - 30
    compact_text = row.detail.text()
    app.sendEvent(row, QEvent(QEvent.Enter))
    app.processEvents()
    assert row.stop.isVisible() and row.close_button.isHidden()
    assert stack.width() == width and row.body.width() < text_width
    assert len(row.detail.text()) < len(compact_text)
    # 离开后保留 140ms。等实际定时信号，避免并行运行时事件队列繁忙导致误判。
    timeout = QSignalSpy(row.leave_timer.timeout)
    app.sendEvent(row, QEvent(QEvent.Leave))
    assert row.stop.isVisible() and row.leave_timer.isActive()
    assert timeout.wait(2000)
    app.processEvents()
    assert all(button.isHidden() for button in row.actions)
    assert row.detail.text() == compact_text
    stack.activateWindow()
    row.body.setFocus(Qt.TabFocusReason)
    app.processEvents()
    assert row.body.hasFocus() and row.stop.isVisible()
    stack.select_card(key)
    assert stack.width() > width and stack.editor.input.isVisible()
    other.close()


def test_drag_keeps_pet_inside_screen(pet, monkeypatch):
    """拖出屏幕边缘时窗口实时贴边，不会停在可视区外。"""
    from PyQt5.QtCore import QEvent, QPoint, QPointF
    from PyQt5.QtGui import QMouseEvent

    area = pet.screen_area()
    monkeypatch.setattr(pet, "screen_area", lambda: area)
    monkeypatch.setattr(pet, "area_at", lambda point: area)
    pet.move(area.left() + 40, area.top() + 40)
    start = pet.pos() + QPoint(10, 10)
    pet.press = start
    pet.origin = pet.pos()
    pet.previous_x = start.x()
    end = QPoint(area.right() + 600, area.bottom() + 600)
    event = QMouseEvent(QEvent.MouseMove, QPointF(10, 10), QPointF(end), Qt.LeftButton, Qt.LeftButton,
                        Qt.NoModifier)
    pet.mouseMoveEvent(event)
    geometry = pet.geometry()
    assert geometry.right() == area.right() and geometry.bottom() == area.bottom()


def test_single_window_background_sessions_follow_activity_table(pet, monkeypatch):
    """单窗口多会话：sessions() 只列当前会话，后台输出会话靠活动表与 session.list 补齐。"""
    module = importlib.import_module("chat-companion.ui.activity")
    current = dict(window_id="w1", session_id="cur", title="当前会话", state="idle")
    states = {"bg": "streaming"}
    titles = {"cur": "当前会话", "bg": "后台任务"}

    def cap(name):
        if name == "conversation.activity":
            return {
                "subscribe": lambda _: True,
                "subscribe_states": lambda _: True,
                "snapshot": lambda _: [],
                "sessions": lambda: [dict(current)],
                "states": lambda: dict(states),
            }
        if name == "session.list":
            return lambda: [{"session_id": sid, "title": title} for sid, title in titles.items()]
        if name == "window.current":
            return lambda: dict(current)
        return None

    monkeypatch.setattr(module, "capability", cap)
    pet.activity.connect_host()
    assert pet.activity.table
    bg = ("w1", "bg")
    assert pet.activity.sessions[bg].title == "后台任务"
    assert pet.activity.sessions[bg].state == "running"
    assert bg in pet.activity.cards
    # 切换当前会话不把后台输出会话标成可恢复
    deliver(pet, "changed", key=("w1", "other"))
    assert not pet.activity.sessions[bg].closed
    pet.activity.sync_sessions()
    assert not pet.activity.sessions[bg].closed
    # 活动表状态变化实时落到会话行与通知
    pet.activity.receive_state({"session_id": "bg", "state": "question"})
    assert pet.activity.sessions[bg].state == "waiting"
    pet.activity.receive_state({"session_id": "bg", "state": "streaming"})
    assert pet.activity.sessions[bg].state == "running"
    pet.activity.receive_state({"session_id": "bg", "state": ""})
    assert pet.activity.sessions[bg].state == "idle" and pet.activity.sessions[bg].outcome == "已完成"
    assert bg in pet.activity.cards
    # 新出现的后台会话按 session.list 标题建档
    titles["bg2"] = "第二任务"
    pet.activity.receive_state({"session_id": "bg2", "state": "streaming"})
    assert pet.activity.sessions[("w1", "bg2")].title == "第二任务"
    assert ("w1", "bg2") in pet.activity.cards

def test_native_pin_tracks_on_top_flag(pet, monkeypatch):
    """置顶开启/关闭都要重新钉原生层级，隐藏的浮层不碰。"""
    module = importlib.import_module("chat-companion.ui.native")
    calls = []
    monkeypatch.setattr(module, "pin", lambda window, on_top: calls.append((window, on_top)) or True)
    pet.pin()
    assert (pet, True) in calls
    assert all(not window.isVisible() for window, _ in calls if window is pet.bubble)
    calls.clear()
    pet.change_flag(Qt.WindowStaysOnTopHint, "on_top", False)
    assert calls and all(on_top is False for _, on_top in calls)


def test_screen_change_pulls_pet_back(pet, monkeypatch):
    """换显示器后旧坐标可能落在屏外，恢复时要拉回可视区。"""
    from PyQt5.QtCore import QRect

    area = QRect(0, 0, 1200, 900)
    monkeypatch.setattr(pet, "screen_area", lambda: area)
    pet.move(area.right() + 500, area.bottom() + 500)
    pet.screens_changed()
    assert pet.geometry().right() == area.right()
    assert pet.geometry().bottom() == area.bottom()

def test_companion_window_survives_module_reload(companion_app, monkeypatch):
    """热重载换掉整代模块后，伙伴窗口必须仍被找回，不能再建第二个。

    宿主 unload_plugin 靠 sys.modules 里的旧模块跑 unload_ui：旧模块一旦缺失，
    close_companion 就不会执行，旧窗口连同 QApplication 上的连接继续活着。
    存活状态若只记在模块全局，新一代模块判空就会再建一份，屏幕上出现两个伙伴。
    """
    import sys
    from PyQt5 import sip

    ui_dir = ROOT / "plugins" / "chat-companion" / "ui"
    loaded = []

    def load_generation(name):
        """按宿主的方式整包加载一份 ui/：包名独立，等于换掉整代模块。"""
        spec = importlib.util.spec_from_file_location(name, ui_dir / "__init__.py")
        package = importlib.util.module_from_spec(spec)
        sys.modules[name] = package
        spec.loader.exec_module(package)
        module = sys.modules[name + ".pet"]
        monkeypatch.setattr(module, "config_snapshot", lambda: {})
        monkeypatch.setattr(module, "save_option", lambda *args: None)
        sys.modules[name + ".activity"].capability = lambda cap: None
        loaded.append(name)
        return module

    for name in [m for m in list(sys.modules) if m.startswith("chat_companion_gen")]:
        sys.modules.pop(name, None)

    old = load_generation("chat_companion_gen1")
    first = old.companion_window()
    first.show()

    # 新一代模块：模块级 _window 是全新的 None，窗口必须从 QApplication 上找回。
    new = load_generation("chat_companion_gen2")
    assert new._window is None
    assert new.companion_window() is first
    assert not sip.isdeleted(first)

    try:
        new.close_companion()
        assert not sip.isdeleted(first)  # deleteLater 走事件循环，此刻还没销毁
        companion_app.sendPostedEvents(None, 52)  # QEvent.DeferredDelete
        companion_app.processEvents()
        assert sip.isdeleted(first)
        assert new.current_window() is None
        assert new.companion_window() is not first
    finally:
        new.close_companion()
        companion_app.sendPostedEvents(None, 52)
        companion_app.processEvents()
        for name in [m for m in list(sys.modules) if any(m.startswith(p + ".") or m == p for p in loaded)]:
            sys.modules.pop(name, None)
