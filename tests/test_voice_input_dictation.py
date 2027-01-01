"""用真实 Qt 控件和合成 WAV 验证听写，不访问麦克风和外网。"""

import importlib
import os
import sys
import threading
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PyQt5")
from PyQt5.QtCore import Qt  # noqa: E402
from PyQt5.QtTest import QTest  # noqa: E402
from PyQt5.QtWidgets import QApplication, QTextEdit, QWidget  # noqa: E402


def wait_for(check):
    for _ in range(150):
        QTest.qWait(10)
        if check():
            return
    pytest.fail("听写状态未按时更新")


@pytest.fixture
def voice(monkeypatch):
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(sys, "path", [*sys.path, str(Path(__file__).resolve().parents[1] / "plugins")])
    ui = importlib.import_module("voice-input.ui")
    flow = importlib.import_module("voice-input.ui.dictation")
    cloud = importlib.import_module("voice-input.ui.cloud_recognizer")
    probe = Path(cloud.make_probe_wav())
    try:
        audio = probe.read_bytes()
    finally:
        probe.unlink()
    owner = QWidget()
    area = owner.input_area = QTextEdit(owner)
    area.setPlainText("甲乙")
    cursor = area.textCursor()
    cursor.setPosition(1)
    area.setTextCursor(cursor)
    session = SimpleNamespace(session_id="original")
    owner.session_manager = SimpleNamespace(get_current_session=lambda: session)
    owner.show()
    app.processEvents()
    context = {"main_widget": owner, "session_id": "original"}
    cfg = {"sf_key": "test-key", "sf_model": "model"}
    recorder = Mock(spec=["start", "stop_and_save", "close"])
    recorder.stop_and_save.side_effect = lambda path: Path(path).write_bytes(audio)
    post = Mock(return_value={"text": "听写"})
    notify = Mock()
    monkeypatch.setattr(flow, "_make_recorder", lambda _: recorder)
    monkeypatch.setattr(flow, "_mac_first_use_hint", lambda _: None)
    for mod in (ui, flow):
        monkeypatch.setattr(mod, "_read_config", lambda: cfg)
        monkeypatch.setattr(mod, "_notify", notify)
    monkeypatch.setattr(cloud, "request_transcript", post)

    def click():
        ui._on_button_clicked(context)
        return ui._active

    yield SimpleNamespace(**locals())
    ui.unload_ui(None)
    owner.close()
    owner.deleteLater()
    QTest.qWait(5)


def test_primary_insert_undo_and_cleanup(voice):
    active = voice.click()
    path = Path(active.path)
    QTest.mouseClick(active.overlay.primary, Qt.LeftButton)
    wait_for(lambda: voice.ui._active is None)
    assert voice.area.toPlainText() == "甲听写乙"
    voice.area.undo()
    assert voice.area.toPlainText() == "甲乙"
    assert not path.exists()
    assert voice.post.call_args.args[3] == voice.audio


def test_wrong_window_and_switched_session(voice):
    active = voice.click()
    other = QWidget()
    voice.ui._on_button_clicked({"main_widget": other})
    assert active.state == "recording"
    voice.session.session_id = "other"
    voice.click()
    assert active.state == "recording"
    active.timer.timeout.emit()
    wait_for(lambda: active.state == "pending")
    active.overlay.primary.click()
    assert voice.area.toPlainText() == "甲乙"
    voice.session.session_id = "original"
    active.overlay.primary.click()
    assert voice.area.toPlainText() == "甲听写乙"


def test_changed_draft_requires_confirmation(voice):
    active = voice.click()
    voice.area.insertPlainText("新")
    voice.click()
    wait_for(lambda: active.state == "pending")
    assert voice.area.toPlainText() == "甲新乙"
    active.overlay.primary.click()
    assert voice.area.toPlainText() == "甲新听写乙"


@pytest.mark.parametrize("exit_way", ["escape", "unload", "close", "destroy"])
def test_discard_and_release(voice, exit_way):
    active = voice.click()
    path = Path(active.path)
    if exit_way == "escape":
        QTest.keyClick(voice.area, Qt.Key_Escape)
    elif exit_way == "unload":
        voice.ui.unload_ui(None)
    elif exit_way == "close":
        active.overlay.close()
    else:
        voice.area.deleteLater()
        QTest.qWait(20)
    assert not path.exists()
    assert voice.ui._active is None
    voice.recorder.close.assert_called_once()
    voice.post.assert_not_called()


def test_cancel_inflight_then_record_again(voice):
    voice.cfg["mm_key"] = "backup"
    gate = threading.Event()
    finished = threading.Event()

    def delayed(*args):
        gate.wait(2)
        finished.set()
        raise RuntimeError("超时")

    voice.post.side_effect = delayed
    old = voice.click()
    voice.click()
    wait_for(lambda: voice.post.called)
    old.overlay.discard.click()
    new = voice.click()
    gate.set()
    wait_for(finished.is_set)
    QTest.qWait(20)
    assert new is not old and new.state == "recording"
    assert voice.area.toPlainText() == "甲乙"
    voice.post.assert_called_once()


def test_fallback_retry_reuses_audio_and_expires(voice):
    voice.cfg["mm_key"] = "backup"
    voice.post.side_effect = RuntimeError("网络故障")
    active = voice.click()
    path = Path(active.path)
    voice.click()
    wait_for(lambda: active.state == "retry")
    assert not path.exists()
    assert [call.args[0] for call in voice.post.call_args_list] == [
        voice.ui._SILICONFLOW_URL, voice.ui._MINIMAX_URL,
    ]
    active.overlay.primary.click()
    wait_for(lambda: active.state == "retry")
    assert voice.post.call_count == 4
    assert all(call.args[3] == voice.audio for call in voice.post.call_args_list)
    active.timer.timeout.emit()
    assert active.audio == b"" and voice.ui._active is None


def test_config_changed_waits_for_explicit_retry(voice):
    active = voice.click()
    voice.cfg["host_chain"] = ("https://example.invalid", "x", "test", "自选服务")
    voice.click()
    voice.post.assert_not_called()
    assert active.state == "retry"
    active.overlay.primary.click()
    wait_for(lambda: voice.ui._active is None)
    assert voice.post.call_args.args[0] == "https://example.invalid"
    assert voice.area.toPlainText() == "甲听写乙"


def test_save_error_releases_device(voice):
    active = voice.click()
    path = Path(active.path)
    voice.recorder.stop_and_save.side_effect = RuntimeError("写入失败")
    voice.click()
    voice.recorder.close.assert_called_once()
    voice.post.assert_not_called()
    assert voice.ui._active is None and not path.exists()


def test_silence_not_uploaded(voice):
    silent = voice.audio[:44] + bytes(len(voice.audio) - 44)
    voice.recorder.stop_and_save.side_effect = lambda path: Path(path).write_bytes(silent)
    voice.click()
    voice.click()
    assert voice.ui._active is None
    voice.post.assert_not_called()
    assert "没有录到声音" in voice.notify.call_args.args[-1]


def test_real_host_editor_and_callback(voice):
    pytest.importorskip("plugins.qt_frontend")
    from plugins.qt_frontend.widgets.bottom_input_area import SendableTextEdit
    from plugins.qt_frontend.ui_plugin_registry import callback_context

    editor = voice.owner.input_area = SendableTextEdit(voice.owner)
    editor.show()
    editor.setPlainText("桌面输入框")
    editor.selectAll()
    sent = Mock()
    editor.sendMessageRequested.connect(sent)
    context = callback_context("voice-input", voice.owner, {"button_id": "voice-input"})
    voice.ui._on_button_clicked(context)
    active = voice.ui._active
    assert active and active.session_id == "original"
    QTest.mouseClick(active.overlay, Qt.LeftButton)
    wait_for(lambda: voice.ui._active is None)
    assert editor.toPlainText() == "听写"
    sent.assert_not_called()
    editor.undo()
    assert editor.toPlainText() == "桌面输入框"


def test_invalid_host_never_uses_hidden_keys(voice):
    voice.cfg["config_error"] = "服务商失效"
    assert voice.click() is None
    voice.recorder.start.assert_not_called()
    voice.post.assert_not_called()


def test_no_fallback_after_provider_change(voice):
    voice.cfg["mm_key"] = "backup"

    def failure(*args):
        voice.cfg["provider"] = "minimax"
        raise RuntimeError("超时")

    voice.post.side_effect = failure
    active = voice.click()
    voice.click()
    wait_for(lambda: active.state == "retry")
    voice.post.assert_called_once()


def test_local_click_never_contacts_cloud(voice, monkeypatch):
    local = importlib.import_module("voice-input.ui.local_recognizer")
    transcribe = Mock(return_value="本机识别")
    monkeypatch.setattr(local, "recognize", transcribe)
    monkeypatch.setattr(voice.ui, "_read_config", lambda: pytest.fail("本机入口不读取云端配置"))
    voice.ui._on_local_clicked(voice.context)
    active = voice.ui._active
    assert active.local
    active.overlay.primary.click()
    wait_for(lambda: voice.ui._active is None)
    assert voice.area.toPlainText() == "甲本机识别乙"
    assert transcribe.call_args.args[0] == voice.audio
    voice.post.assert_not_called()


def test_retry_locally_stays_local(voice, monkeypatch):
    local = importlib.import_module("voice-input.ui.local_recognizer")
    monkeypatch.setattr(voice.flow, "supported", lambda: True)
    voice.post.side_effect = RuntimeError("服务余额不足")
    transcribe = Mock(side_effect=[RuntimeError("本机暂不可用"), "中文"])
    monkeypatch.setattr(local, "recognize", transcribe)
    active = voice.click()
    voice.click()
    wait_for(lambda: active.state == "retry")
    assert active.overlay.local_button.isVisible()
    active.overlay.local_button.click()
    wait_for(lambda: active.state == "retry")
    assert not active.overlay.local_button.isVisible()
    active.overlay.primary.click()
    wait_for(lambda: voice.ui._active is None)
    assert voice.area.toPlainText() == "甲中文乙"
    assert transcribe.call_count == 2
    voice.post.assert_called_once()
    voice.recorder.start.assert_called_once()
    assert all(call.args[0] == voice.audio for call in transcribe.call_args_list)


def test_native_rejects_bad_audio_without_running_swift(voice, monkeypatch):
    import subprocess

    local = importlib.import_module("voice-input.ui.local_recognizer")
    monkeypatch.setattr(local, "supported", lambda: True)
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: SimpleNamespace(returncode=0))
    monkeypatch.setattr(Path, "exists", lambda _: True)
    with pytest.raises(ValueError, match="16 kHz"):
        local.recognize(b"broken")


def test_right_click_to_stop_cloud_recording_keeps_audio_local(voice, monkeypatch):
    local = importlib.import_module("voice-input.ui.local_recognizer")
    monkeypatch.setattr(local, "recognize", lambda *_: "本机")
    voice.click()
    voice.ui._on_local_clicked(voice.context)
    wait_for(lambda: voice.ui._active is None)
    assert voice.area.toPlainText() == "甲本机乙"
    voice.post.assert_not_called()
