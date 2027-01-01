"""用原 QTextEdit 提供的光标矩形做短距离跟随。选区和组字交还原生控件。"""

from time import monotonic

from PyQt5.QtCore import Qt, QTimer, QEvent
from PyQt5.QtGui import QPainter
from PyQt5.QtWidgets import QWidget


class Caret(QWidget):
    def __init__(self, edit, skin):
        super().__init__(edit.viewport())
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WA_NoSystemBackground)
        self.skin = skin
        self.edit = edit
        self.original = None
        self.composing = False
        self.moved = 0
        self.left = None
        self.timer = QTimer(self)
        self.timer.setInterval(16)
        self.timer.timeout.connect(self.step)
        edit.cursorPositionChanged.connect(self.follow)
        edit.selectionChanged.connect(self.follow)
        edit.installEventFilter(self)
        self.follow()

    def restore(self):
        self.timer.stop()
        self.hide()
        if self.original is not None:
            self.edit.setCursorWidth(self.original)
            self.original = None

    def stop(self):
        self.restore()
        self.edit.removeEventFilter(self)
        self.edit.cursorPositionChanged.disconnect(self.follow)
        self.edit.selectionChanged.disconnect(self.follow)
        self.deleteLater()

    def eventFilter(self, obj, event):
        if event.type() == QEvent.InputMethod:
            self.composing = bool(event.preeditString())
            self.restore()
        elif event.type() in (QEvent.FocusOut, QEvent.Hide):
            self.composing = False
            self.left = None
            self.restore()
        elif event.type() == QEvent.FocusIn:
            self.left = self.edit.cursorRect().x()
        return False

    def follow(self):
        edit = self.edit
        if self.composing or not edit.hasFocus() or edit.textCursor().hasSelection() or edit.isReadOnly():
            self.restore()
            return
        self.moved = monotonic()
        if not self.timer.isActive():
            self.timer.start()
        self.step()

    def step(self):
        edit = self.edit
        if monotonic() - self.moved > 0.45 or not edit.hasFocus() or self.composing:
            self.restore()
            self.left = edit.cursorRect().x()
            return
        r = edit.cursorRect()
        h = min(r.height(), edit.fontMetrics().height())
        top = r.center().y() - h // 2
        if self.left is None or abs(self.left - r.x()) > 90 or abs(top - self.y()) > 4:
            self.left = r.x()
        else:
            self.left += (r.x() - self.left) * 0.48
        if self.original is None:
            self.original = edit.cursorWidth()
            edit.setCursorWidth(0)
        self.setGeometry(round(self.left), top, 2, max(h, 1))
        self.show()
        self.raise_()

    def paintEvent(self, event):
        p = QPainter(self)
        p.fillRect(self.rect(), self.skin.accent)
        p.end()
