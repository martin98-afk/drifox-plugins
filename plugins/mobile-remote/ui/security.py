"""电脑端设置固定安全码。密码只交给本机校验器，不经过插件配置同步。"""
import threading

from PyQt5.QtCore import Qt, pyqtSignal
from PyQt5.QtWidgets import QDialog, QHBoxLayout, QLineEdit, QVBoxLayout
from drifox_zero.sdk import BodyLabel, CaptionLabel, LineEdit, PushButton


class SecurityDialog(QDialog):
    finished_save = pyqtSignal(str)

    def __init__(self, service, parent, *, reset=False):
        super().__init__(parent)
        self._service = service
        self._reset = reset
        self._saving = False
        self.setWindowTitle("切换为一次性配对码" if reset else "固定安全码")
        self.setWindowModality(Qt.WindowModal)
        self.setMinimumWidth(420)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(14)
        layout.addWidget(BodyLabel("删除固定安全码？" if reset else "设置手机连接的固定安全码", self))
        if not reset:
            hint = CaptionLabel("使用 15–128 个字符，建议用独立的长口令。手机通过 HTTPS 入口连接，扫码后输入一次即可。", self)
            hint.setWordWrap(True)
            layout.addWidget(hint)
            self.code, self.confirm = LineEdit(self), LineEdit(self)
            for label, field in (("新安全码", self.code), ("确认安全码", self.confirm)):
                row = QHBoxLayout()
                title = BodyLabel(label, self)
                title.setMinimumWidth(120)
                row.addWidget(title)
                field.setAccessibleName(label)
                field.setEchoMode(QLineEdit.Password)
                row.addWidget(field, 1)
                layout.addLayout(row)
            self.code.returnPressed.connect(self.confirm.setFocus)
            self.confirm.returnPressed.connect(self._submit)
        text = "切换后需重新扫码。" if reset else "设置后停用一次性配对码。"
        warning = CaptionLabel(text + "所有已配对设备将断开，需重新连接。", self)
        warning.setWordWrap(True)
        layout.addWidget(warning)
        self.error = BodyLabel("", self)
        self.error.setWordWrap(True)
        self.error.hide()
        layout.addWidget(self.error)
        actions = QHBoxLayout()
        actions.addStretch(1)
        self.cancel = PushButton("取消", self)
        self.cancel.clicked.connect(self.reject)
        self.save = PushButton("确认切换" if reset else "保存并启用", self)
        self.save.clicked.connect(self._submit)
        for button in (self.cancel, self.save):
            button.setAutoDefault(False)
            button.setFixedWidth(120)
            actions.addWidget(button)
        layout.addLayout(actions)
        self.finished_save.connect(self._done)

    def reject(self):
        if not self._saving:
            super().reject()

    def _submit(self):
        if self._saving:
            return
        code = None if self._reset else self.code.text()
        if not self._reset and code != self.confirm.text():
            self.error.setText("两次输入的安全码不一致")
            self.error.show()
            self.confirm.setFocus()
            self.confirm.selectAll()
            return
        self._saving = True
        self.setEnabled(False)
        self.error.hide()
        threading.Thread(target=self._write, args=(code,), name="mobile-remote-security", daemon=True).start()

    def _write(self, code):
        try:
            self._service.auth.set_fixed_code(code)
            if code is None and self._service.running():
                self._service.auth.pair_code(renew=True)
            message = ""
        except ValueError as exc:
            message = str(exc)
        except Exception:
            message = "保存失败，请检查电脑端插件数据目录的写入权限"
        try:
            self.finished_save.emit(message)
        except RuntimeError:
            pass

    def _done(self, message):
        self._saving = False
        self.setEnabled(True)
        if message:
            self.error.setText(message)
            self.error.show()
        else:
            self.accept()
