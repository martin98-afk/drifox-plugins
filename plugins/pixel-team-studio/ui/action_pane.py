"""工作室内的操作页。标题、选择区和确认栏均留在卡片布局内。"""

from PyQt5.QtCore import Qt, pyqtSignal
from PyQt5.QtGui import QKeySequence
from PyQt5.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QPlainTextEdit,
    QPushButton,
    QShortcut,
    QVBoxLayout,
)
from drifox_zero.sdk import LineEdit

from .palette import rgba


class ActionPane(QFrame):
    closed = pyqtSignal()

    def __init__(self, parent):
        super().__init__(parent)
        self.setObjectName("teamActions")
        self._commit = None
        self._choices = []
        self._editor = None
        box = QVBoxLayout(self)
        box.setContentsMargins(14, 12, 14, 12)
        self.title = QLabel(self)
        self.title.setObjectName("teamActionTitle")
        self.hint = QLabel(self)
        for label in (self.title, self.hint):
            label.setWordWrap(True)
            label.setTextFormat(Qt.PlainText)
            box.addWidget(label)
        self.options = QListWidget(self)
        self.options.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.options.currentRowChanged.connect(self._select)
        self.options.itemActivated.connect(self._accept)
        self.name = LineEdit(self)
        self.name.setPlaceholderText("团队名称")
        self.name.setMaxLength(100)
        self.name.returnPressed.connect(self._accept)
        self.message = QPlainTextEdit(self)
        self.message.setPlaceholderText("输入消息…")
        self.name.textChanged.connect(self._validate)
        self.message.textChanged.connect(self._validate)
        box.addWidget(self.options, 1)
        box.addWidget(self.name)
        box.addWidget(self.message, 1)
        self.detail = QLabel(self)
        self.detail.setWordWrap(True)
        self.detail.setTextFormat(Qt.PlainText)
        box.addWidget(self.detail)
        box.addStretch()
        buttons = QHBoxLayout()
        buttons.addStretch()
        self.cancel = QPushButton("取消", self)
        self.confirm = QPushButton(self)
        self.confirm.setObjectName("teamConfirm")
        self.cancel.clicked.connect(self.dismiss)
        self.confirm.clicked.connect(self._accept)
        for button in (self.cancel, self.confirm):
            button.setCursor(Qt.PointingHandCursor)
            buttons.addWidget(button)
        box.addLayout(buttons)
        self.escape = QShortcut(QKeySequence(Qt.Key_Escape), self)
        self.escape.setContext(Qt.WidgetWithChildrenShortcut)
        self.escape.activated.connect(self.dismiss)
        self.hide()

    def apply_palette(self, palette):
        ink, accent = rgba(palette["text"]), palette["accent"]
        border = rgba(palette["border"])
        self.setStyleSheet(f"""
            QFrame#teamActions {{ border-radius: 10px; background: {rgba(palette["card_bg"])}; }}
            QLabel {{ color: {ink}; font-size: 13px; }}
            QLabel#teamActionTitle {{ font-weight: bold; font-size: 16px; }}
            QListWidget, QPlainTextEdit, QLineEdit {{
                background: {rgba(palette["panel_bg"])}; color: {ink}; font-size: 14px;
                border-radius: 8px; border: 1px solid {border}; padding: 6px;
            }}
            QListWidget::item {{ padding: 8px 10px; border-radius: 6px; }}
            QListWidget::item:selected {{ background: {rgba(accent, 44)}; color: {ink}; }}
            QPushButton {{ background: {rgba(palette["hover_bg"])}; color: {ink};
                border: 1px solid {border}; border-radius: 7px; padding: 7px 17px; }}
            QPushButton#teamConfirm {{ background: {rgba(accent, 48)}; font-weight: bold; }}
            QPushButton:hover, QPushButton:focus {{ border: 1px solid {rgba(accent)}; }}
            QPushButton:disabled {{ color: {rgba(palette["text"], 115)}; }}
        """)

    def present(
        self, title, action, callback, *, hint="", choices=(), editor=None, value=""
    ):
        self._choices = list(choices)
        self._commit = callback
        self._editor = editor
        self.title.setText(title)
        self.hint.setText(hint)
        self.hint.setVisible(bool(hint))
        self.name.setVisible(editor is self.name)
        self.message.setVisible(editor is self.message)
        self.name.setText(value)
        self.message.clear()
        self.confirm.setText(action)
        self.options.clear()
        self.options.setVisible(bool(self._choices))
        self.detail.hide()
        if self._choices:
            self.options.addItems([label for label, _ in self._choices])
            self.options.setCurrentRow(0)
        self._validate()
        self.show()
        (editor or (self.options if self._choices else self.cancel)).setFocus()
        if editor is self.name:
            self.name.selectAll()

    def _select(self, row):
        if 0 <= row < len(self._choices):
            text = self._choices[row][1] or ""
            self.detail.setText(text[:200])
            self.detail.setVisible(bool(text))
        self._validate()

    def _value(self):
        if self._editor is self.name:
            return self.name.text().strip()
        if self._editor is self.message:
            return self.message.toPlainText().strip()
        return self.options.currentRow()

    def _validate(self):
        enabled = (
            bool(self._value())
            if self._editor
            else not self._choices or self._value() >= 0
        )
        self.confirm.setEnabled(enabled)

    def _accept(self):
        if self._commit and self.isVisible() and self.confirm.isEnabled():
            callback, value = self._commit, self._value()
            self.dismiss()
            callback(value)

    def dismiss(self):
        self._commit = None
        self._editor = None
        self.message.clear()
        self.hide()
        self.closed.emit()
