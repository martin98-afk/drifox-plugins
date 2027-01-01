"""一次听写的生命周期。Qt 对象和录音设备仅由主线程操作。"""

from __future__ import annotations

import os
import tempfile

from loguru import logger
from PyQt5.QtCore import QObject, QTimer, Qt
from PyQt5.QtWidgets import QApplication

from . import _build_chain, _finished, _mac_first_use_hint, _make_recorder, _notify, _read_config
from .cloud_recognizer import RecognizeWorker
from .local_recognizer import LOCAL_SERVICE, supported
from .overlay import RecordingOverlay
from .wav_utils import read_recording

_MAX_RECORD_SEC = 60
_RETAIN_SEC = 60


def _draft(area):
    cursor = area.textCursor()
    return area.document().revision(), cursor.anchor(), cursor.position()


class Dictation(QObject):
    def __init__(self, owner, session_id, chain):
        super().__init__()
        self.owner = owner
        self.session_id = session_id or ""
        self.local = chain == [LOCAL_SERVICE]
        self.chain = chain
        self.area = getattr(owner, "input_area", None)
        self.state = "starting"
        self.path = ""
        self.recorder = self.overlay = self.worker = None
        self.audio = b""
        self.text = ""
        self.timer = QTimer(self)
        self.timer.setTimerType(Qt.PreciseTimer)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self._timeout)

    def at_origin(self):
        """与宿主工具栏回调使用相同的会话来源，同一窗口也可能复用输入框。"""
        try:
            if (self.area is None or self.area is not getattr(self.owner, "input_area", None)
                    or not self.owner.isVisible() or self.area.isReadOnly()):
                return False
            manager = getattr(self.owner, "session_manager", None)
            current = manager.get_current_session() if manager is not None else None
            return (getattr(current, "session_id", "") or "") == self.session_id
        except Exception:
            return False

    def start(self):
        try:
            if not self.at_origin():
                self.cancel()
                _notify(self.owner, "warning", "语音听写", "请先打开可编辑的对话")
                return
            self.draft = _draft(self.area)
            self.owner.destroyed.connect(self.cancel)
            self.area.destroyed.connect(self.cancel)
            QApplication.instance().aboutToQuit.connect(self.cancel)
            fd, self.path = tempfile.mkstemp(suffix=".wav", prefix="drifox_voice_")
            os.close(fd)
            _mac_first_use_hint(self.owner)
            self.recorder = _make_recorder(self.path)
            self.recorder.start()
            self.overlay = RecordingOverlay(self.owner)
            self.overlay.action.connect(self.advance)
            self.overlay.cancelled.connect(self.cancel)
            self.overlay.local_requested.connect(self.use_local)
            self.state = "recording"
            self.timer.start(_MAX_RECORD_SEC * 1000)
            self.overlay.start_recording(_MAX_RECORD_SEC, getattr(self.recorder, "level", None), self.local)
        except Exception as exc:
            self._fail(f"录音启动失败：{exc}")

    def _timeout(self):
        if self.state == "recording":
            self.advance()
        else:
            self.cancel()

    def advance(self):
        if self.state == "recording":
            self.timer.stop()
            self.state = "saving"
            try:
                self.recorder.stop_and_save(self.path)
                self.recorder = None
                self.audio = read_recording(self.path)
                self._remove_wav()
            except Exception as exc:
                self._fail(f"录音未上传：{exc}")
                return
            self._submit()
        elif self.state == "retry":
            self._submit(retry=True)
        elif self.state == "pending":
            self._insert(manual=True)
        elif self.state == "recognizing" and self.at_origin():
            _notify(self.owner, "info", "语音听写", "正在识别，可在浮窗取消")

    def use_local(self):
        if self.state in ("recording", "retry"):
            self.local = True
            self.advance()

    def _submit(self, retry=False):
        if self.local:
            self.chain = [LOCAL_SERVICE]
            self._recognize()
            return
        cfg = _read_config()
        chain = _build_chain(cfg)
        if not chain:
            self._hold("retry", cfg.get("config_error") or "请检查听写配置后重试")
        elif not retry and chain != self.chain:
            self._hold("retry", "配置已变更，重试将使用新配置")
        else:
            self.chain = chain
            self._recognize()

    def _recognize(self):
        self.timer.stop()
        self.state = "recognizing"
        self.local = self.chain == [LOCAL_SERVICE]
        url, model, key, name = self.chain[0]
        self.overlay.enter_recognizing(name)
        try:
            self.worker = RecognizeWorker(self.audio, url, model, key)
            self.worker.done.connect(self._result, Qt.QueuedConnection)
            self.worker.start()
        except Exception:
            self._hold("retry", "识别启动失败，请重试")

    def _result(self, text, error):
        if self.state != "recognizing" or self.sender() is not self.worker:
            return
        self.worker = None
        if error:
            name = self.chain[0][3]
            if len(self.chain) > 1 and self.chain == _build_chain(_read_config()):
                self.chain = self.chain[1:]
                self._recognize()
            else:
                self._hold("retry", f"{name} · {error}")
            return
        self.audio = b""
        self.text = text
        self._insert()

    def _insert(self, manual=False):
        if not self.at_origin():
            self._hold("pending", "请回到原对话后点插入")
            return
        try:
            if not manual and _draft(self.area) != self.draft:
                self._hold("pending", "草稿或光标已变动，请确认插入位置")
                return
            cursor = self.area.textCursor()
            cursor.insertText(self.text)
            self.area.setTextCursor(cursor)
            self.area.setFocus()
        except RuntimeError:
            self._fail("当前输入框不可用")
            return
        count = len(self.text)
        self.cancel()
        _notify(self.owner, "success", "语音听写", f"已插入 {count} 字，可继续编辑")

    def _hold(self, state, message):
        self.state = state
        self.chain = []
        self.timer.start(_RETAIN_SEC * 1000)
        self.overlay.hold(state, message, _RETAIN_SEC, offer_local=not self.local and supported())

    def _fail(self, message):
        self.cancel()
        if self.at_origin():
            _notify(self.owner, "error", "语音听写", message)

    def _remove_wav(self):
        if self.path:
            try:
                os.remove(self.path)
            except FileNotFoundError:
                pass
            except OSError:
                logger.warning("[voice-input] 临时录音未能删除")
                return
            self.path = ""

    def cancel(self):
        """先失效，再释放资源。在途请求只丢弃结果，不启动后续请求。"""
        if self.state == "closed":
            return
        self.state = "closed"
        self.timer.stop()
        if self.worker is not None:
            self.worker.cancel()
            self.worker = None
        self.chain = []
        self.audio = b""
        self.text = ""
        if self.recorder is not None:
            try:
                self.recorder.close()
            except Exception:
                logger.warning("[voice-input] 录音设备关闭失败")
            self.recorder = None
        self._remove_wav()
        if self.overlay is not None:
            self.overlay.dismiss()
            self.overlay = None
        _finished(self)
        self.deleteLater()
