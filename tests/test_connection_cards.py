"""用真实宿主控件和临时数据验证配置、错误恢复及筛选，不访问外部服务。"""

import importlib
import json
import os
import sys
import threading
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[1] / "plugins"
pytest.importorskip("plugins.qt_frontend")
pytest.importorskip("PyQt5")
from PyQt5.QtCore import Qt  # noqa: E402
from PyQt5.QtTest import QTest  # noqa: E402
from PyQt5.QtWidgets import QApplication, QPushButton  # noqa: E402
from drifox_zero import sdk  # noqa: E402


@pytest.fixture
def ui(monkeypatch, tmp_path):
    app = QApplication.instance() or QApplication([])
    from plugins.qt_frontend.qt.config import Theme, qconfig, setTheme
    from plugins.qt_frontend.utils.design_tokens import Colors
    from PyQt5.QtGui import QColor, QPalette

    previous_theme = qconfig.theme
    old_palette = app.palette()
    if os.getenv("CONNECTION_UX_SHOTS"):
        setTheme(Theme.DARK, save=False)
        palette = QPalette(old_palette)
        palette.setColor(QPalette.Window, QColor(Colors.CONTENT_BG))
        palette.setColor(QPalette.WindowText, QColor(Colors.TEXT_PRIMARY))
        palette.setColor(QPalette.ButtonText, QColor(Colors.TEXT_PRIMARY))
        palette.setColor(QPalette.Text, QColor(Colors.TEXT_PRIMARY))
        app.setPalette(palette)
    monkeypatch.setattr(sys, "path", [*sys.path, str(ROOT)])
    monkeypatch.setattr(sdk, "get_app_data_dir", lambda: tmp_path)
    data = {}
    write = MagicMock(side_effect=lambda values: data.update(values) or True)
    caps = {"plugin.config.read": data.get, "plugin.config.write": write}
    monkeypatch.setattr(sdk, "caps_for", lambda cap, **_: caps.get(cap))
    yield SimpleNamespace(data=data, write=write, caps=caps, app=app)
    for widget in app.topLevelWidgets():
        if widget.property("connectionTest"):
            widget.close()
            widget.deleteLater()
    app.processEvents()
    if os.getenv("CONNECTION_UX_SHOTS"):
        app.setPalette(old_palette)
        setTheme(previous_theme, save=False)


def show(card, width=820, height=610):
    card.setProperty("connectionTest", True)
    card.resize(width, height)
    card.show()
    QTest.qWait(8)
    if hasattr(card, "isExpand"):
        QTest.mouseClick(card.card.expandButton, Qt.LeftButton)
        wait_until(lambda: card.isExpand and card.height() > card.card.height())
        QTest.qWait(240)
    return card


def shot(name, card):
    QTest.qWait(30)
    folder = os.getenv("CONNECTION_UX_SHOTS")
    if folder:
        from PyQt5.QtGui import QPixmap, QColor
        from PyQt5.QtWidgets import QWidget
        from plugins.qt_frontend.utils.design_tokens import Colors

        pixmap = QPixmap(card.size())
        pixmap.fill(QColor(Colors.CONTENT_BG))
        card.render(pixmap, flags=QWidget.DrawChildren)
        assert pixmap.save(str(Path(folder) / f"{name}.png"))


def wait_until(check):
    for _ in range(160):
        QTest.qWait(10)
        if check():
            return
    pytest.fail("控件未在预期时间内完成更新")


@pytest.mark.parametrize("name", ["feishu", "dingtalk", "qq", "wechat"])
def test_login_card_blocks_unconfigured_toggle_and_shows_retry(ui, name, monkeypatch):
    module = importlib.import_module(f"gateway-{name}.ui.config_card")
    cls = getattr(module, f"{name.capitalize()}ConfigCard")
    fetch = MagicMock(side_effect=RuntimeError("服务暂不可用"))
    monkeypatch.setattr(module, "fetch_qr", fetch)
    card = show(cls())
    QTest.mouseClick(card._switch, Qt.LeftButton)
    assert not card._switch.isChecked()
    assert "先扫码" in card._state_hint.text()
    ui.write.assert_not_called()
    shot("gateway-" + name, card)
    QTest.mouseClick(card._scan_btn, Qt.LeftButton)
    dialog = card._login
    assert card.isAncestorOf(dialog) and not dialog.isWindow()
    wait_until(dialog._retry.isVisible)
    shot("gateway-" + name + "-retry", card)
    QTest.mouseClick(dialog._retry, Qt.LeftButton)
    wait_until(lambda: fetch.call_count == 2 and dialog._retry.isVisible())
    QTest.keyClick(dialog, Qt.Key_Escape)
    wait_until(lambda: not module._WORKERS)
    assert card._login is None and card._scan_btn.isEnabled()


@pytest.mark.parametrize("name", ["feishu", "dingtalk", "qq", "wechat"])
def test_login_result_stays_in_origin_card(ui, name, monkeypatch):
    module = importlib.import_module(f"gateway-{name}.ui.config_card")
    ui.caps["ui.notify"] = MagicMock()
    cls = getattr(module, f"{name.capitalize()}ConfigCard")
    card = show(cls())
    gate = threading.Event()

    def finish(worker):
        gate.wait(2)
        worker.finished_state.emit(True, "已完成模拟登录")

    monkeypatch.setattr(module._LoginWorker, "run", finish)
    QTest.mouseClick(card._scan_btn, Qt.LeftButton)
    ui.data.update({key: "demo" for key in ("app_id", "appid", "client_id", "client_secret", "app_secret", "bot_token")})
    gate.set()
    wait_until(lambda: "扫码成功" in card._state_hint.text())
    wait_until(lambda: card._login is None)
    assert card._ready and card._state_hint.isVisible()
    shot("gateway-" + name + "-notice", card)
    gate.clear()
    QTest.mouseClick(card._scan_btn, Qt.LeftButton)
    worker = card._login._worker
    card.hide()
    gate.set()
    wait_until(lambda: not module._WORKERS)
    assert worker._cancelled and card._login is None
    ui.caps["ui.notify"].assert_not_called()


@pytest.mark.parametrize("name", ["feishu", "dingtalk", "qq", "wechat"])
def test_login_inside_scrolled_settings(ui, name, monkeypatch):
    from PyQt5.QtCore import QBuffer, QIODevice
    from PyQt5.QtGui import QImage
    from PyQt5.QtWidgets import QScrollArea, QVBoxLayout, QWidget

    module = importlib.import_module(f"gateway-{name}.ui.config_card")
    cls = getattr(module, f"{name.capitalize()}ConfigCard")
    image = QImage(240, 240, QImage.Format_RGB32)
    image.fill(Qt.white)
    buffer = QBuffer()
    buffer.open(QIODevice.WriteOnly)
    assert image.save(buffer, "PNG")
    png = bytes(buffer.data())
    gate = threading.Event()

    def acquire(worker):
        gate.wait(2)
        worker.qr_ready.emit(png)

    monkeypatch.setattr(module._LoginWorker, "run", acquire)
    settings = QScrollArea()
    settings.setWidgetResizable(True)
    content = QWidget()
    stack = QVBoxLayout(content)
    stack.addSpacing(550)
    card = cls(content)
    stack.addWidget(card)
    stack.addSpacing(650)
    settings.setWidget(content)
    show(settings, 720, 550)
    settings.verticalScrollBar().setValue(160)
    QTest.mouseClick(card._switch, Qt.LeftButton)
    wait_until(lambda: card.isExpand and card._state_hint.isVisible())
    QTest.qWait(240)
    QTest.mouseClick(card._scan_btn, Qt.LeftButton)
    panel = card._login
    QTest.qWait(25)
    top = settings.verticalScrollBar().value()
    gate.set()
    wait_until(lambda: panel._image_label.pixmap() is not None)
    QTest.qWait(30)
    assert settings.verticalScrollBar().value() == top
    assert panel.visibleRegion().boundingRect().contains(panel._image_label.geometry())
    QTest.mouseClick(card.card.expandButton, Qt.LeftButton)
    wait_until(lambda: card._login is None)
    assert not card.isExpand


@pytest.mark.parametrize("name", ["telegram", "wecom", "discord", "slack"])
def test_automatic_cards_required_fields(ui, name, monkeypatch):
    from plugins.extension_host.contracts.plugin_config import parse_config_schema
    from plugins.qt_frontend import dependencies
    from plugins.qt_frontend.widgets.cards.settings import plugin_config_card as lib

    plugin = f"gateway-{name}"
    raw = json.loads((ROOT / plugin / ".drifox-plugin/plugin.json").read_bytes())
    schema = parse_config_schema(plugin, raw["config_schema"])
    from plugins.qt_frontend.widgets.cards.settings import plugin_config_form

    schemas = SimpleNamespace(get=lambda _: schema)
    monkeypatch.setattr(lib, "config_schemas", schemas)
    monkeypatch.setattr(plugin_config_form, "config_schemas", schemas)
    store = SimpleNamespace(
        effective_values=lambda _: ui.data,
        get=lambda _, key: ui.data.get(key, schema.get_field(key).default),
        set_values=lambda _, values: ui.write(values),
    )
    monkeypatch.setattr(plugin_config_form, "plugin_config_store", SimpleNamespace(PluginConfigStore=lambda: store))
    monkeypatch.setattr(dependencies, "event_bus", MagicMock())
    monkeypatch.setattr(lib.PluginConfigCard, "_resolve_plugin_icon", lambda self: None)
    monkeypatch.setattr(lib.PluginConfigCard, "_plugin_display_name", lambda self: raw["name"])
    card = show(lib.PluginConfigCard(plugin))
    fields = [f for f in schema.fields if f.required]
    assert len(fields) == (2 if name in {"wecom", "slack"} else 1)
    assert card.config_status() == ("missing", [field.label for field in fields])
    shot(plugin, card)
    for field in fields:
        edit = card._rows[field.key]
        assert edit.isVisible() and edit.placeholderText()
        QTest.mouseClick(edit, Qt.LeftButton)
        QTest.keyClicks(edit, "  offline  ")
        QTest.keyClick(edit, Qt.Key_Return)
        assert ui.data[field.key] == "offline"
    assert card.config_status() == ("ok", [])


def test_mobile_invalid_address_restore_and_batch_apply(ui, monkeypatch):
    package = importlib.import_module("mobile-remote.ui")
    module = importlib.import_module("mobile-remote.ui.config_card")
    service = MagicMock()
    service.config.return_value = dict(port=8766, poll_ms=400, enabled=False, lan_access=False, public_url="")
    service.tunnel.snapshot.return_value = (False, "", "")
    service.running.return_value = False
    service.auth.devices.return_value = []
    service.write_fields.side_effect = [False, True]
    monkeypatch.setattr(package, "get_service", lambda: service)
    gate = threading.Event()
    monkeypatch.setattr(package, "apply_config", lambda: (gate.wait(2), ""))
    card = show(module.MobileRemoteConfigCard())
    card._public_url.setText("http://example.test")
    QTest.mouseClick(card._save_btn, Qt.LeftButton)
    service.write_fields.assert_not_called()
    assert "HTTPS" in card._status.text()
    shot("mobile-remote-invalid", card)
    QTest.mouseClick(card._discard, Qt.LeftButton)
    assert not card._public_url.text()
    card._public_url.setText("  https://example.test ")
    QTest.mouseClick(card._save_btn, Qt.LeftButton)
    assert "保存失败" in card._status.text() and card._discard.isEnabled()
    QTest.mouseClick(card._save_btn, Qt.LeftButton)
    try:
        assert not card._save_btn.isEnabled() and not card._switch.isEnabled()
        assert service.write_fields.call_args.args[0]["public_url"] == "https://example.test/"
    finally:
        gate.set()
    wait_until(card._save_btn.isEnabled)
    shot("mobile-remote", card)
    service.auth.devices.return_value = [{"name": "工作手机", "device_id": "test1"}]
    card._refresh()
    QTest.mouseClick(card._revoke_btn, Qt.LeftButton)
    assert card._confirm_revoke.isVisible()
    shot("mobile-remote-notice", card)
    QTest.mouseClick(card._revoke_btn, Qt.LeftButton)
    assert not card._confirm_revoke.isVisible()
    QTest.mouseClick(card._revoke_btn, Qt.LeftButton)
    service.auth.devices.return_value.append({"name": "备用手机", "device_id": "test2"})
    QTest.mouseClick(card._confirm_revoke, Qt.LeftButton)
    service.auth.revoke_all.assert_not_called()
    QTest.mouseClick(card._revoke_btn, Qt.LeftButton)
    QTest.mouseClick(card._confirm_revoke, Qt.LeftButton)
    service.auth.revoke_all.assert_called_once()


def test_ssh_filter_is_local(ui, monkeypatch):
    mod = importlib.import_module("ssh-toolkit.ui.connections_card")
    records = [
        dict(name="研发测试", host="dev.example.test", user="dev", note="缓存", password="unsearchable"),
        dict(name="预发", host="qa.example.test", user="tester", port=2222),
    ]
    monkeypatch.setattr(mod, "_load_conns", lambda: (records, None))
    monkeypatch.setattr(mod, "_pool_active", lambda _: False)
    probes = MagicMock()
    monkeypatch.setattr(mod._ConnectionsCard, "_refresh_status", probes)
    card = show(mod._ConnectionsCard())
    before = probes.call_count
    full = card.height()
    QTest.mouseClick(card._search, Qt.LeftButton)
    QTest.keyClicks(card._search, "QA 2222")
    assert "匹配 1 个" in card._summary.text()
    shot("ssh-toolkit", card)
    assert card.height() < full
    card._search.setText("unsearchable")
    assert "无匹配" in card._summary.text()
    card._search.clear()
    assert card.height() == full
    assert probes.call_count == before
    pool, store = MagicMock(), MagicMock()
    monkeypatch.setattr(mod, "_pool", pool)
    monkeypatch.setattr(mod, "_store", store)
    row = card._filtered_rows[0][0]
    ask = row.findChild(QPushButton, "removeConnection")
    confirm = row.findChild(QPushButton, "confirmRemove")
    QTest.mouseClick(ask, Qt.LeftButton)
    assert confirm.isVisible() and ask.text() == "取消"
    shot("ssh-toolkit-notice", card)
    card._search.setText("研发")
    assert not confirm.isVisible()
    pool.close_by_name.assert_not_called()
    store.remove_connection.side_effect = PermissionError("无写入权限")
    QTest.mouseClick(ask, Qt.LeftButton)
    QTest.mouseClick(confirm, Qt.LeftButton)
    store.remove_connection.assert_called_once_with("研发测试")
    assert any("删除失败" in label._full for label in row.findChildren(mod._ElidedLabel))


def test_vision_refresh_missing_and_rollback(ui):
    ui.data.update(vision_provider="alpha", vision_model="custom")
    mod = importlib.import_module("vision-proxy.ui.config_card")
    card = show(mod._VisionConfigCard())
    assert card._provider_combo.currentData() == "alpha"
    ui.caps["provider.list"] = lambda: [{"id": "alpha", "display_name": "视觉服务商"}]
    ui.caps["model.enumerate"] = lambda _: [{"name": "picture", "supports_vision": True}]
    QTest.mouseClick(card._refresh_btn, Qt.LeftButton)
    assert card._model_combo.currentData() == "custom"
    ui.write.assert_not_called()
    card._model_combo.setCurrentIndex(card._model_combo.findData("picture"))
    assert ui.data["vision_model"] == "picture"
    shot("vision-proxy", card)
    ui.write.side_effect = lambda _: False
    card._provider_combo.setCurrentIndex(0)
    assert "未能保存" in card._hint.text()
    assert card._provider_combo.currentData() == "alpha"
    ui.write.assert_called_with({"vision_provider": "", "vision_model": ""})


@pytest.mark.parametrize("name", ["voice-input", "voice-reply"])
def test_voice_test_missing_input_and_stale_response(ui, name, monkeypatch):
    mod = importlib.import_module(f"{name}.ui.config_card")
    monkeypatch.setattr(mod, "host_providers", lambda _: [])
    monkeypatch.setattr(mod, "host_models", lambda *_: [])
    ui.data["engine"] = "api"
    asr = name == "voice-input"
    if asr:
        ui.data["macos_local"] = False
    card = show(mod._VoiceInputConfigCard() if asr else mod._VoiceConfigCard())
    editor = card._sf_key if asr else card._key_edit
    QTest.mouseClick(card._test_btn, Qt.LeftButton)
    assert "Key" in card._test_result.text()
    shot(name, card)
    editor.setText("offline")
    if asr:
        assert card._probe_chain()[0][1] == card._sf_model.currentData()
    else:
        card._url_edit.setText("broken")
        QTest.mouseClick(card._test_btn, Qt.LeftButton)
        assert "地址" in card._test_result.text()
        card._url_edit.setText("https://example.test/speech")
    worker = mod._AsrProbeWorker if asr else mod._TtsProbeWorker
    gate = threading.Event()

    def run(self):
        gate.wait(2)
        self.done.emit(True, "旧结果")

    monkeypatch.setattr(worker, "run", run)
    QTest.mouseClick(card._test_btn, Qt.LeftButton)
    try:
        assert not card._test_btn.isEnabled()
        editor.setText("changed")
    finally:
        gate.set()
    wait_until(card._test_btn.isEnabled)
    assert "重新测试" in card._test_result.text() and "旧结果" not in card._test_result.text()


def test_speak_preview_and_cancel_real_send(ui, monkeypatch):
    mod = importlib.import_module("speak-up.ui.settings_page")
    runtime = importlib.import_module("speakup_core.runtime")
    runner = MagicMock()
    runner.state_snapshot.return_value = dict(running=True, interval_seconds=1800, misses=0)
    monkeypatch.setattr(runtime, "get_runner", lambda: runner)
    default = importlib.import_module("speakup_core.config").DEFAULTS
    monkeypatch.setattr(mod, "load_config", lambda: default)
    monkeypatch.setattr(mod, "save_config", ui.write)
    card = show(mod.SpeakUpSettingsPage(), height=1400)
    card._controls["quiet_start_hour"].setValue(23)
    assert "次日" in card._preview.text()
    QTest.mouseClick(card._real_btn, Qt.LeftButton)
    runner.roll.assert_not_called()
    assert card._confirm.isVisible()
    shot("speak-up-notice", card)
    QTest.mouseClick(card._cancel, Qt.LeftButton)
    runner.roll.assert_not_called()
    assert not card._confirm.isVisible()
    shot("speak-up", card)
    ui.write.side_effect = lambda _: False
    card._controls["interval_minutes"].setValue(2)
    assert "未保存" in card._status.text()
    assert card._controls["interval_minutes"].parentWidget().error.isVisible()


def test_webdav_backup_refreshes_once_and_filters(ui, monkeypatch):
    mod = importlib.import_module("webdav-backup.ui.cards")
    monkeypatch.setattr(mod.cfg_mod, "load_config", lambda: {"server_url": "https://example.test"})
    monkeypatch.setattr(mod.cfg_mod, "is_configured", lambda _: True)
    monkeypatch.setattr(mod.cfg_mod, "load_state", dict)
    backup = MagicMock(return_value={"ok": True, "message": "已备份"})
    fetch = MagicMock(return_value={"ok": True, "items": [
        {"name": "backup-2026-03.zip", "size": 24000}, {"name": "backup-2026-04.zip", "size": 30000},
    ]})
    monkeypatch.setattr(mod.engine, "run_backup", backup)
    monkeypatch.setattr(mod.engine, "run_list", fetch)
    card = show(mod.WebDavBackupCard(), 1100, 770)
    QTest.mouseClick(card._backup_btn, Qt.LeftButton)
    wait_until(lambda: not card._busy)
    backup.assert_called_once()
    fetch.assert_called_once()
    assert len(card._rows) == 2
    QTest.mouseClick(card._search, Qt.LeftButton)
    QTest.keyClicks(card._search, "04")
    assert card._rows[0].isHidden() and not card._rows[1].isHidden()
    shot("webdav-backup", card)
    client = MagicMock()
    monkeypatch.setattr(mod.engine, "_make_client", lambda _: client)
    monkeypatch.setattr(mod.engine, "_remote_dir", lambda _: "backup")
    row = card._rows[1]
    QTest.mouseClick(row._delete_btn, Qt.LeftButton)
    assert row._delete_btn.text() == "确认删除？"
    client.delete.assert_not_called()
    shot("webdav-backup-confirm", card)
    card._search.setText("03")
    card._search.clear()
    assert row._delete_btn.text() == "删除"
    fetch.return_value = {"ok": True, "items": [{"name": "backup-2026-03.zip"}]}
    QTest.mouseClick(row._delete_btn, Qt.LeftButton)
    QTest.mouseClick(row._delete_btn, Qt.LeftButton)
    wait_until(lambda: not card._busy)
    client.delete.assert_called_once_with("backup/backup-2026-04.zip")
    assert len(card._rows) == 1 and fetch.call_count == 2
    reveal = MagicMock()
    restore = MagicMock(return_value={
        "ok": True, "message": "有 1 个文件需手动恢复", "applied": 12, "pending": ["demo"],
        "finish_script": "/example/restore-demo.bat",
    })
    monkeypatch.setattr(mod.engine, "run_restore", restore)
    monkeypatch.setattr(mod.engine, "reveal_path", reveal)
    for _ in range(2):
        QTest.mouseClick(card._rows[0]._restore_btn, Qt.LeftButton)
    wait_until(lambda: not card._busy)
    assert card._guide.isVisible() and card._split_panel.isHidden()
    shot("webdav-backup-notice", card)
    reveal.assert_not_called()
    QTest.mouseClick(card._guide.widget().cancelButton, Qt.LeftButton)
    assert card._steps_btn.isVisible() and card._split_panel.isVisible()
    QTest.mouseClick(card._steps_btn, Qt.LeftButton)
    QTest.mouseClick(card._guide.widget().yesButton, Qt.LeftButton)
    reveal.assert_called_once_with(Path("/example/restore-demo.bat"))


def test_meeting_full_text_search_and_enter(ui, monkeypatch):
    mod = importlib.import_module("meeting-notes.ui.card")
    records = [
        mod.store.Meeting("aa", "产品复盘", 1773400000, status="done"),
        mod.store.Meeting("bb", "设计周会", 1773400000, status="done", duration_sec=800,
                          speaker_names={"1": "小林"}, summary_md="发布节奏",
                          segments=[mod.store.Segment(15, "1", "周五提交 UI 初稿")]),
    ]
    monkeypatch.setattr(mod.store, "list_meetings", lambda: records)
    load = MagicMock(side_effect=lambda mid: next(r for r in records if r.id == mid))
    monkeypatch.setattr(mod.store, "load", load)
    card = show(mod.MeetingNotesCard(), 1050, 690)
    card.show_card()
    QTest.mouseClick(card._search_btn, Qt.LeftButton)
    card._search.setText("小林 发布 ui")
    assert card._items["aa"].isHidden() and not card._items["bb"].isHidden()
    load.assert_called_once()
    QTest.keyClick(card._search, Qt.Key_Return)
    assert card._meeting.id == "bb"
    shot("meeting-notes", card)
    ui.caps["ui.notify"] = MagicMock()
    remove = MagicMock(return_value=False)
    monkeypatch.setattr(mod.store, "delete", remove)
    monkeypatch.setattr(mod.store, "audio_path_for", lambda _: Path("/example/mock.wav"))
    badge = next(row._badge for row in card._find_rows() if row._badge)
    QTest.mouseClick(badge, Qt.LeftButton)
    assert badge._edit.isVisible() and badge.isAncestorOf(badge._edit)
    QTest.keyClick(badge._edit, Qt.Key_Escape)
    assert badge._edit is None
    bar = card._notice
    for confirm in (False, True):
        QTest.mouseClick(card._more_btn, Qt.LeftButton)
        assert bar.isVisible() and card.isAncestorOf(bar) and not bar.isWindow()
        QTest.mouseClick(bar.actions.itemAt(3).widget(), Qt.LeftButton)
        assert "设计周会" in bar.details.toPlainText()
        remove.assert_not_called()
        if confirm:
            QTest.mouseClick(bar.actions.itemAt(0).widget(), Qt.LeftButton)
            remove.assert_called_once_with("bb")
            assert "删除失败" in bar.title.text() and card._meeting.id == "bb"
        else:
            shot("meeting-notes-notice", card)
            QTest.mouseClick(bar.dismiss, Qt.LeftButton)
            assert not bar.isVisible()
    card.hide()
    card._notify("info", "迟到的结果", "内容")
    assert bar.isHidden()
    ui.caps["ui.notify"].assert_not_called()
    card.show()
    card._search.setText("不存在的会议")
    assert card._list_empty.isVisible()


def test_ip_history_filter_does_not_poll(ui, monkeypatch):
    state = importlib.import_module("ip-switcher.ui.state")
    monkeypatch.setitem(sys.modules, "state", state)
    monkeypatch.setitem(sys.modules, "config", SimpleNamespace())
    manager = MagicMock()
    monkeypatch.setattr(importlib.import_module("ip-switcher.ui.proxy_pool"), "get_manager", manager)
    mod = importlib.import_module("ip-switcher.ui.ip_switcher_card")
    assert mod.get_config.__module__ == "ip-switcher.ui.config"
    monkeypatch.setattr(mod, "get_manager", manager)
    monkeypatch.setattr(mod, "get_config", dict)
    history = [
        state.SwitchEvent(1773400000, "startup", "未使用", "192.0.2.1"),
        state.SwitchEvent(1773400001, "manual", "192.0.2.1", "", False, "未获得新地址"),
    ]
    local_state = state.IPState()
    for event in history:
        local_state.record_switch(event.trigger, event.old_ip, event.new_ip, event.success, event.note)
    local_state.set_pool_state("stopped")
    monkeypatch.setattr(mod, "get_state", lambda: local_state)
    manager.return_value.is_running.return_value = False
    card = show(mod.IPSwitcherCard(), 520, 530)
    monkeypatch.setattr(card, "_fetch_pool_size_async", MagicMock())
    monkeypatch.setattr(card, "_refresh_opencode", MagicMock())
    card._apply_latest_theme()
    card._refresh_all()
    assert card._stat_labels["success_rate"].text() == "50%"
    manager.reset_mock()
    card._fetch_pool_size_async.reset_mock()
    QTest.mouseClick(card._only_failed, Qt.LeftButton)
    assert len(card._history_labels) == 1
    manager.assert_not_called()
    card._fetch_pool_size_async.assert_not_called()
    shot("ip-switcher", card)


def test_magpie_refresh_offline(ui, monkeypatch):
    mod = importlib.import_module("magpie.ui.magpie_page")
    monkeypatch.setattr(mod, "_read_config", lambda: {"port": 3430, "key": ""})
    monkeypatch.setattr(mod, "_magpie_installed", lambda: True)
    monkeypatch.setattr(mod, "_link_status", lambda: False)
    probe = MagicMock(return_value=False)
    monkeypatch.setattr(mod, "_probe", probe)
    card = show(mod.MagpieWebPage())
    QTest.mouseClick(card._reload_btn, Qt.LeftButton)
    wait_until(card._reload_btn.isEnabled)
    probe.assert_called_once()
    assert "3430" in card._status.text() and card._guide.isVisible()
    shot("magpie", card)
    ui.caps["ui.notify"] = MagicMock()
    clipboard = MagicMock()
    monkeypatch.setattr(QApplication, "clipboard", lambda: clipboard)
    QTest.mouseClick(card._copy_btn, Qt.LeftButton)
    clipboard.setText.assert_called_once()
    assert card._notice.isVisible() and "已复制" in card._notice_text.toPlainText()
    shot("magpie-notice", card)
    card._notify("连接失败", "请稍后再试")
    assert "已复制" not in card._notice_text.toPlainText()
    QTest.mouseClick(card._dismiss, Qt.LeftButton)
    assert card._notice.isHidden()
    card.hide()
    card._notify("迟到的结果", "内容")
    assert card._notice.isHidden()
    ui.caps["ui.notify"].assert_not_called()


CONNECTORS = [
    path.parents[1].name for path in sorted(ROOT.glob("*/.drifox-plugin/plugin.json"))
    if "connector" in json.loads(path.read_bytes()).get("keywords", [])
]


@pytest.mark.parametrize("name", CONNECTORS)
def test_mcp_host_widget_offline(ui, monkeypatch, name):
    """单独实例化宿主服务器行。信号接到本地记录器，无启动、授权或联网。"""
    from plugins.extension_host.managers.plugin_manager import PluginManager
    from plugins.qt_frontend.widgets.cards.settings import mcp_setting_card as lib

    path = ROOT / name / ".mcp.json"
    cfg = json.loads(path.read_bytes())["mcpServers"][name]
    entry = PluginManager._build_mcp_entry(None, name, cfg, path)
    stored = MagicMock(return_value=True)
    monkeypatch.setattr(lib, "mcp", SimpleNamespace(
        get_credential=lambda *_: "", set_credential=stored, MCPState=lib.mcp.MCPState,
    ))
    monkeypatch.setattr(lib.MCPServerRow, "_has_oauth_token", staticmethod(lambda _: False))
    monkeypatch.setattr(lib, "_resolve_mcp_server_icon", lambda _: None)
    card = lib.MCPServerRow(entry)
    show(card, 740, card.sizeHint().height())
    shot("mcp-" + name, card)
    events = []
    card.enabledChanged.connect(lambda key, val: events.append((key, val)))
    checked = card.switch.isChecked()
    QTest.mouseClick(card.switch, Qt.LeftButton)
    assert events == [(name, not checked)]
    if entry.get("credential"):
        assert card._cred_label.text() == cfg["credential"]["label"]
        assert card._cred_edit.placeholderText() == cfg["credential"]["placeholder"]
        assert card._cred_get_btn.toolTip() == cfg["credential"]["getUrl"]
        QTest.mouseClick(card._cred_edit, Qt.LeftButton)
        QTest.keyClicks(card._cred_edit, "  offline  ")
        QTest.keyClick(card._cred_edit, Qt.Key_Return)
        QTest.keyClick(card._cred_edit, Qt.Key_Return)
        stored.assert_called_once_with(name, name, "offline")
    elif (entry.get("auth") or {}).get("type") == "oauth":
        requested, cancelled = [], []
        card.authorizeRequested.connect(requested.append)
        card.cancelAuthorizeRequested.connect(cancelled.append)
        QTest.mouseClick(card._auth_btn, Qt.LeftButton)
        card._set_authorizing(True)
        QTest.mouseClick(card._auth_btn, Qt.LeftButton)
        assert requested == cancelled == [name]
        assert not card._auth_btn.isEnabled()
    else:
        assert card._auth_btn is None and card._cred_edit is None


def test_provider_picker_mouse_and_keyboard(ui, monkeypatch):
    """隔离注册本仓库的服务商定义，走真实的宿主选择页，不拉取账号和目录。"""
    from plugins.conversation_engine.registries.provider_registry import ProviderRegistry
    from plugins.qt_frontend.widgets.cards.settings import provider_picker_card as picker

    registry = ProviderRegistry()
    monkeypatch.setattr(ProviderRegistry, "get_instance", lambda: registry)
    monkeypatch.setattr(registry, "ensure_loaded", lambda: None)
    monkeypatch.setenv("DRIFOX_NO_CODEBUDDY_REFRESH", "1")
    names = {}
    packages = (
        "linksapi", "grok-oauth", "magpie", "codebuddy-intl", "command-code", "ollama", "openai",
        "oaipro-provider", "rjfw-provider", "tencent-hunyuan", "multimodal-providers",
    )
    for package in packages:
        directory = ROOT / package / "providers"
        for path in sorted(directory.glob("[!_]*.py")):
            spec = importlib.util.spec_from_file_location("_test_catalog", path)
            module = importlib.util.module_from_spec(spec)
            monkeypatch.setitem(sys.modules, spec.name, module)
            spec.loader.exec_module(module)
            if package == "codebuddy-intl":
                monkeypatch.setattr(module, "_bootstrap", lambda: None)

            def register(provider):
                provider.icon_dir = str(directory / "icons")
                provider.icon_dir_light = str(directory / "icons_light")
                assert registry.register(provider, source=package)
                names[provider.name] = package

            module.register(SimpleNamespace(register=register))
    assert set(names.values()) == set(packages)
    wall = show(picker.ProviderPickerCard(), 1100, 1100)
    picked = []
    wall.providerPicked.connect(picked.append)
    assert set(wall.provider_names()) == set(names) | {picker.CUSTOM_ENTRY}
    for tile in wall.tiles():
        if tile.provider_name not in names:
            continue
        QTest.mouseClick(tile, Qt.LeftButton)
        QTest.keyClick(tile, Qt.Key_Return)
        assert picked[-2:] == [tile.provider_name] * 2
        summary = picker.preset_provider_summary(tile.provider_name)
        assert summary["模型名称"] == registry.get(tile.provider_name).default_model
        assert tile.captionLabel.text()
    shot("provider-picker", wall)


def test_magpie_rejects_another_http_service(ui, monkeypatch):
    import http.client

    page = importlib.import_module("magpie.ui.magpie_page")
    client = MagicMock()
    monkeypatch.setattr(http.client, "HTTPConnection", lambda *args, **kwargs: client)
    response = client.getresponse.return_value.__enter__.return_value
    response.status = 200
    response.read.return_value = b"unrelated"
    assert page._probe(3430) is None
    client.request.assert_called_once_with("GET", "/")
    response.status = 401
    response.read.return_value = b"Use MAGPIE_WEB_KEY"
    assert page._probe(3430) is True
    assert page._ensure_web_key({"key": "configured"}) == "configured"
    ui.caps["plugin.config.write"] = MagicMock(return_value=False)
    with pytest.raises(RuntimeError, match="保存"):
        page._ensure_web_key({})


def test_magpie_download_verifies_before_replacing(ui, tmp_path, monkeypatch):
    import hashlib
    import io
    import urllib.request

    rt = importlib.import_module("magpie.ui.runtime")
    dest = tmp_path / "magpie"
    dest.write_bytes(b"old")
    reply = b"runtime"

    def open_test(*args, **kwargs):
        data = io.BytesIO(reply)
        data.geturl = lambda: "https://example.invalid/local-test"
        return data

    monkeypatch.setattr(urllib.request, "urlopen", open_test)
    cancel = threading.Event()
    args = (dest, "darwin-arm64", len(reply))
    with pytest.raises(RuntimeError, match="校验"):
        rt._download(*args, "invalid", MagicMock(), cancel)
    assert dest.read_bytes() == b"old"
    cancel.set()
    digest = hashlib.sha256(reply).hexdigest()
    with pytest.raises(InterruptedError):
        rt._download(*args, digest, MagicMock(), cancel)
    assert list(tmp_path.iterdir()) == [dest]
    cancel.clear()
    rt._download(*args, digest, MagicMock(), cancel)
    assert dest.read_bytes() == reply


def test_magpie_session_open_search_and_resume(ui, monkeypatch):
    mod = importlib.import_module("magpie.ui.magpie_page")
    monkeypatch.setattr(mod, "_link_status", lambda: True)
    rows = [{"title": "会话一", "session_id": "one"}, {"title": "会话二", "session_id": "two"}]
    messages = [{"role": "assistant", "content": "<img src=x> 搜索结果", "message_index": 80}]
    page = MagicMock(return_value={"messages": messages})
    search = MagicMock(return_value=[{"session_id": "two", "message_index": 80, "message_id": None}])
    ui.caps["session.history"] = {"list": lambda: rows, "message_window": page, "search_content": search}
    select = MagicMock(return_value=True)
    hide = MagicMock()
    ui.caps.update({"session.manage": {"request_select": select}, "ui.card.hide": hide})
    card = show(mod.MagpieWebPage(), 740, 670)
    assert not page.called
    QTest.mouseClick(card._sessions_btn, Qt.LeftButton)
    panel = card._sessions
    wait_until(lambda: panel.listing.count() == 2)
    assert not search.called
    panel.search.setText("搜索结果")
    wait_until(lambda: "匹配正文" in panel.body.toPlainText())
    assert panel.listing.count() == 1 and panel._sid == "two"
    assert "<img src=x>" in panel.body.toPlainText() and "<img " not in panel.body.toHtml()
    assert page.call_args.kwargs["before_index"] == 81
    QTest.mouseClick(panel.resume, Qt.LeftButton)
    select.assert_called_once_with("two", "")
    hide.assert_called_once_with("magpie:web", global_scope=True)
    QTest.mouseClick(panel.back, Qt.LeftButton)
    assert not panel.body.toPlainText() and not panel.listing.count() and not panel.search.text()


def test_magpie_markdown_export_excludes_system_and_tools(ui, tmp_path):
    text = importlib.import_module("magpie.ui.session_text")
    rows = [
        {"role": "user", "content": "问题"},
        {"role": "assistant", "content": [{"text": "回复"}]},
        {"role": "system", "content": "仅系统"},
        {"role": "user", "content": "<system-reminder>内部"},
        {"role": "tool", "content": "工具返回"},
    ]
    history = {"messages": lambda sid: rows}
    path = tmp_path / "chat.md"
    assert text.export_chat(history, "sid", "会话", str(path), lambda: False)
    data = path.read_text()
    assert "问题" in data and "回复" in data
    assert all(value not in data for value in ("仅系统", "内部", "工具返回"))
    assert not text.export_chat(history, "sid", "会话", str(path), lambda: True)
    assert path.read_text() == data


def test_magpie_models_validate_local_gateway(ui, monkeypatch):
    import http.client

    rt = importlib.import_module("magpie.ui.runtime")
    client = MagicMock()
    monkeypatch.setattr(http.client, "HTTPConnection", lambda *args, **kwargs: client)
    response = client.getresponse.return_value.__enter__.return_value
    response.status = 403
    with pytest.raises(PermissionError):
        rt.local_models()
    response.status = 200
    response.read.return_value = b'{"name":"unrelated"}'
    with pytest.raises(RuntimeError):
        rt.local_models()
    response.read.side_effect = [b'{"name":"magpie"}', b'{"data":[{"id":"demo"},"demo","next"]}']
    assert rt.local_models() == ["demo", "next"]


def test_magpie_agent_candidate_must_match_local_catalog(ui, tmp_path, monkeypatch):
    agent = importlib.import_module("magpie.ui.agent_link")
    path = tmp_path / "agent-link.json"
    monkeypatch.setattr(agent, "_agent_marker", lambda: path)
    monkeypatch.setattr(agent, "is_registered", lambda: True)
    start = MagicMock()
    assert not agent.connect_local_agent("example", start, "--help")
    assert agent.connect_local_agent("example", start, "demo/a")
    start.assert_called_once_with(["example", "drifox", "model", "demo/a"], name="magpie-drifox")
    path.write_text("{}")
    assert not agent.connect_local_agent("example", start, "demo/a")
    assert not agent.selected_model(["demo/a"])
    gateway = {"url": "https://example.invalid/v1", "model": "demo/a"}
    path.write_text(json.dumps({"drifoxGateway": gateway}))
    assert not agent.selected_model(["demo/a"])
    gateway["url"] = "http://127.0.0.1:3425/v1"
    path.write_text(json.dumps({"drifoxGateway": gateway}))
    assert not agent.selected_model(["other"])
    assert agent.selected_model(["demo/a"]) == "demo/a"
    path.write_text("{")
    assert not agent.selected_model(["demo/a"])


def test_magpie_model_requires_user_click(ui, monkeypatch):
    mod = importlib.import_module("magpie.ui.magpie_page")
    agent = importlib.import_module("magpie.ui.agent_link")
    monkeypatch.setattr(agent, "selected_model", lambda models: models[0])
    ui.caps["ui.provider.connect_local"] = MagicMock(return_value="unchanged")
    switch = ui.caps["model.set"] = MagicMock(return_value={"ok": True})
    card = show(mod.MagpieWebPage())
    card._on_models((["demo/a"], False), "", card._sync_generation)
    assert card._apply_btn.isHidden()
    card._on_models((["demo/a"], True), "", card._sync_generation)
    assert not switch.called and card._apply_btn.isVisible()
    QTest.mouseClick(card._apply_btn, Qt.LeftButton)
    switch.assert_called_once_with(model="demo/a", provider="magpie")
    assert card._apply_btn.isHidden() and "已应用到当前对话" in card._notice_text.toPlainText()


def test_voice_input_model_default_and_legacy_id(ui, monkeypatch):
    mod = importlib.import_module("voice-input.ui.config_card")
    monkeypatch.setattr(mod, "host_providers", lambda _: [("speech", "语音服务")])
    monkeypatch.setattr(mod, "host_models", lambda *_: [("first", True), ("second", False)])
    ui.data.update(macos_local=False, host_provider="speech:first", siliconflow_api_key="unused")
    card = show(mod._VoiceInputConfigCard())
    models = card._source_model_combo
    assert models.currentData() == "first"
    models.setCurrentIndex(models.findData("second"))
    ui.write.assert_called_with({"host_provider": "speech", "host_model": "second"})
    models.setCurrentIndex(0)
    card._echo()
    assert models.currentData() == ""
    resolve = MagicMock(return_value=None)
    monkeypatch.setattr(mod, "resolve_override", resolve)
    assert card._probe_chain() == []
    resolve.assert_called_once_with("voice-input", "speech")
    ui.write.side_effect = lambda _: False
    models.setCurrentIndex(models.findData("first"))
    assert models.currentData() == ""
    assert "未保存" in card._test_result.text()


def test_voice_input_local_isolated_from_cloud(ui, monkeypatch):
    mod = importlib.import_module("voice-input.ui.config_card")
    monkeypatch.setattr(mod, "supported", lambda: True)
    monkeypatch.setattr(mod, "host_providers", lambda _: [("speech", "语音服务")])
    monkeypatch.setattr(mod, "host_models", lambda *_: [("asr", True)])
    ui.data.update(macos_local=False, host_provider="speech", host_model="asr", siliconflow_api_key="unchanged")
    before = ui.data.copy()
    check = MagicMock(return_value="模型已就绪")
    monkeypatch.setattr(mod, "recognize", check)
    card = show(mod._VoiceInputConfigCard())
    card._local.click()
    assert ui.data == dict(before, macos_local=True)
    assert not card._source_row.isEnabled() and not card._source_model_row.isEnabled()
    assert card._test_btn.text() == "检查本机"
    card._test_btn.click()
    wait_until(card._test_btn.isEnabled)
    check.assert_called_once_with()
    assert "模型已就绪" in card._test_result.text()
    card._local.click()
    assert ui.data == dict(before, macos_local=False)
    assert card._source_row.isEnabled() and card._source_model_row.isEnabled()
    assert card._test_btn.text() == "测试连接"


def test_voice_input_narrow_dark_layout_and_resize(ui, monkeypatch):
    from PyQt5.QtCore import QPoint
    from PyQt5.QtGui import QColor, QPalette

    mod = importlib.import_module("voice-input.ui.config_card")
    monkeypatch.setattr(mod, "supported", lambda: True)
    monkeypatch.setattr(mod, "host_providers", lambda _: [("mm", "语音识别 · MiniMax 语音识别")])
    monkeypatch.setattr(mod, "host_models", lambda *_: [("asr-1.0", True)])
    ui.data["macos_local"] = False
    card = show(mod._VoiceInputConfigCard(), width=320)
    title = card.card.titleLabel
    palette = title.palette()
    palette.setColor(QPalette.WindowText, QColor("#f5f5f5"))
    title.setPalette(palette)
    text = "硅基流动 · API Key 无效或无权限（HTTP 401），请检查服务商的配置和模型名称"
    card._show_probe(False, text)
    dark_style = card._test_result.styleSheet()
    assert text in card._test_result.text()

    def fits(width):
        card.resize(width, card.height())
        QTest.qWait(20)
        assert card.widget().width() == card.viewport().width() == width
        assert card.widget().height() == card.viewport().height()
        widgets = [card.card.expandButton, card._test_btn, card._reset_btn, card._test_result]
        for row in card._rows:
            if row.isVisible():
                widgets.extend([row.label, row.control])
                if row.link:
                    widgets.append(row.link)
                assert not row.label.geometry().intersects(row.control.geometry())
        for widget in widgets:
            if widget.isVisible():
                pos = widget.mapTo(card, QPoint(0, 0))
                assert 0 <= pos.x() < pos.x() + widget.width() <= width
                assert 0 <= pos.y() < pos.y() + widget.height() <= card.height()
        assert card._test_btn.geometry().right() < card._reset_btn.geometry().left()

    for width in (320, 375, 499, 500, 600, 820, 280):
        fits(width)
        assert card._sf_rows[0].stacked == (width < 500)
    palette.setColor(QPalette.WindowText, QColor("#0f172a"))
    title.setPalette(palette)
    assert card._test_result.styleSheet() != dark_style
    card._source_combo.setCurrentIndex(1)
    card._show_probe(False, "MiniMax · 账户余额不足，请更换服务或充值（HTTP 402）")
    fits(320)
    card._local.click()
    card._show_probe(True, "本机普通话 简体中文模型已就绪 · 315 ms")
    fits(320)
    fits(680)
    assert not card._source_row.isEnabled()
    card._invalidate_probe()
    assert not card._test_result.isVisible()
    fits(320)


@pytest.mark.parametrize("mac, saved, expected", [
    (True, None, True), (True, False, False), (True, True, True),
    (False, None, False), (False, True, False),
])
def test_voice_input_platform_default(ui, monkeypatch, mac, saved, expected):
    mod = importlib.import_module("voice-input.ui.config_card")
    local = importlib.import_module("voice-input.ui.local_recognizer")
    voice = importlib.import_module("voice-input.ui")
    monkeypatch.setattr(local, "supported", lambda: mac)
    monkeypatch.setattr(mod, "supported", lambda: mac)
    monkeypatch.setattr(mod, "host_providers", lambda _: [])
    monkeypatch.setattr(mod, "host_models", lambda *_: [])
    ui.data["siliconflow_api_key"] = "mock"
    if saved is not None:
        ui.data["macos_local"] = saved
    card = show(mod._VoiceInputConfigCard(), width=320)
    assert card._local.isChecked() == expected
    assert card._local.isEnabled() == mac
    chain = voice._build_chain(voice._read_config())
    assert chain == card._probe_chain()
    assert (chain == [local.LOCAL_SERVICE]) == expected
    ui.write.assert_not_called()
    card._reset_btn.click()
    assert card._local.isChecked() == mac
