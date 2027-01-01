"""语音听写浮窗。独立于输入区，在发起窗口所在屏幕显示。"""

from __future__ import annotations

from time import monotonic

from PyQt5.QtCore import QEvent, Qt, QTimer, pyqtSignal
from PyQt5.QtGui import QColor, QPainter
from PyQt5.QtWidgets import QApplication, QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget


class _Meter(QWidget):
    """有实时电平时显示最近的采样，其他状态使用单个指示灯。"""

    def __init__(self):
        super().__init__()
        self.setFixedSize(38, 34)
        self.samples = []
        self.color = "#ff827d"

    def update_level(self, value):
        self.samples = self.samples[-6:] + [value]
        self.update()

    def indicator(self, color):
        self.samples.clear()
        self.color = color
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(self.color))
        if not self.samples:
            painter.drawEllipse(13, 11, 12, 12)
        for i, value in enumerate(self.samples):
            height = 4 + 2 * round(13 * value)
            painter.drawRoundedRect(2 + i * 5, 17 - height // 2, 3, height, 1.5, 1.5)


class RecordingOverlay(QWidget):
    action = pyqtSignal()
    cancelled = pyqtSignal()
    local_requested = pyqtSignal()

    def __init__(self, owner):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.owner = owner
        self._closing = False
        self._level = None
        self._state = ""
        self._detail = ""
        self.setStyleSheet("""
            QFrame#panel {background:#20252d; border:1px solid #404750; border-radius:15px;}
            QLabel {background:transparent; color:#f5f7fa; font-size:14px; font-weight:600;}
            QLabel#hint {color:#bac2ce; font-size:12px; font-weight:400;}
            QPushButton {border:none; border-radius:8px; padding:8px 12px;
                         background:#363e4a; color:#f5f7fa; font-size:13px;}
            QPushButton:hover {background:#47515f;}
            QPushButton#action {background:#a5ead5; color:#112f2a; font-weight:600;}
            QPushButton#action:hover {background:#caf8eb;}
        """)
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        panel = QFrame(self)
        panel.setObjectName("panel")
        root.addWidget(panel)
        row = QHBoxLayout(panel)
        row.setContentsMargins(13, 12, 14, 12)
        row.setSpacing(10)
        self.meter = _Meter()
        row.addWidget(self.meter)
        labels = QVBoxLayout()
        labels.setSpacing(4)
        self.title = QLabel()
        self.hint = QLabel()
        self.hint.setObjectName("hint")
        for label in (self.title, self.hint):
            label.setTextFormat(Qt.PlainText)
            label.setMinimumWidth(1)
            labels.addWidget(label)
        row.addLayout(labels, 1)
        self.local_button = QPushButton("本机识别")
        self.local_button.setToolTip("仅在这台 Mac 上识别本次录音，不再上传")
        self.local_button.clicked.connect(self.local_requested)
        self.local_button.hide()
        self.primary = QPushButton("结束")
        self.primary.setObjectName("action")
        self.primary.clicked.connect(self.action)
        self.discard = QPushButton("取消")
        self.discard.setToolTip("取消本次听写 (Esc)")
        self.discard.clicked.connect(self.cancelled)
        for button in (self.local_button, self.primary, self.discard):
            button.setCursor(Qt.PointingHandCursor)
            row.addWidget(button)
        self.setFixedSize(406, 76)
        self._tick = QTimer(self)
        self._tick.timeout.connect(self._refresh)

    def start_recording(self, limit, level=None, local=False):
        self._local = local
        self._state = "recording"
        self._level = level
        self._limit = limit
        self._since = monotonic()
        screen = self.owner.screen() or QApplication.primaryScreen()
        if screen is not None:
            rect = screen.availableGeometry()
            self.move(rect.right() - self.width() - 32, rect.bottom() - self.height() - 32)
        self.show()
        QApplication.instance().installEventFilter(self)
        self._refresh()
        self._tick.start(100 if level else 250)

    def enter_recognizing(self, name):
        self._state = "recognizing"
        self._level = None
        self._since = monotonic()
        self._detail = name
        self.local_button.hide()
        self.primary.hide()
        self.meter.indicator("#91c9ff")
        self._refresh()
        self._tick.start(250)

    def hold(self, state, message, limit, offer_local=False):
        self.local_button.setVisible(state == "retry" and offer_local)
        if self.local_button.isVisible() and self.width() < 500:
            self.move(self.x() - 94, self.y())
            self.setFixedWidth(500)
        self._state = state
        self._since = monotonic()
        self._limit = limit
        self._detail = message
        self.primary.setText("重试" if state == "retry" else "插入")
        self.primary.show()
        self.meter.indicator("#ffd08c" if state == "retry" else "#a5ead5")
        self._refresh()
        self._tick.start(250)

    def _refresh(self):
        elapsed = int(monotonic() - self._since)
        stamp = f"{elapsed // 60}:{elapsed % 60:02d}"
        left = max(0, self._limit - elapsed)
        if self._state == "recording":
            if self._level:
                self.meter.update_level(self._level())
            title = ("本机听写" if self._local else "正在聆听") + f"   {stamp}"
            hint = f"还剩 {left} 秒，随后自动识别" if left <= 10 else "说完点结束，Esc 取消"
        elif self._state == "recognizing":
            title = f"正在识别   {stamp}"
            hint = self._detail
        else:
            title = "等待重试" if self._state == "retry" else "等待插入"
            title += f"   {left} 秒后清除"
            hint = self._detail
        self.title.setText(title)
        self.hint.setToolTip(hint)
        self.hint.setText(self.hint.fontMetrics().elidedText(hint, Qt.ElideRight, self.hint.width()))

    def eventFilter(self, obj, event):
        if (event.type() == QEvent.KeyPress and event.key() == Qt.Key_Escape
                and isinstance(obj, QWidget) and obj.window() in (self, self.owner.window())):
            self.cancelled.emit()
            return True
        return False

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton and self._state == "recording":
            self.action.emit()
            event.accept()
        else:
            super().mousePressEvent(event)

    def closeEvent(self, event):
        if not self._closing:
            self._closing = True
            self.cancelled.emit()
        super().closeEvent(event)

    def dismiss(self):
        QApplication.instance().removeEventFilter(self)
        self._tick.stop()
        self._level = None
        if not self._closing:
            self._closing = True
            self.close()
