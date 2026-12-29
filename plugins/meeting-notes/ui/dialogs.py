# -*- coding: utf-8 -*-
"""会议卡片内的反馈和操作栏。操作绑定原始会议，切换或关闭即取消。"""

from __future__ import annotations

from PyQt5.QtCore import Qt, QTimer
from PyQt5.QtWidgets import QFrame, QHBoxLayout, QLabel, QPlainTextEdit, QVBoxLayout
from drifox_zero.sdk import PushButton


class Notice(QFrame):
    def __init__(self, parent):
        super().__init__(parent)
        self.setObjectName("meetingNotice")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.setSpacing(6)
        top = QHBoxLayout()
        self.title = QLabel(self)
        self.title.setTextFormat(Qt.PlainText)
        self.title.setWordWrap(True)
        top.addWidget(self.title, 1)
        self.dismiss = PushButton("关闭", self)
        self.dismiss.clicked.connect(self.clear)
        top.addWidget(self.dismiss)
        layout.addLayout(top)
        self.details = QPlainTextEdit(self)
        self.details.setReadOnly(True)
        self.details.setFixedHeight(46)
        layout.addWidget(self.details)
        self.actions = QHBoxLayout()
        self.actions.setSpacing(6)
        layout.addLayout(self.actions)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.clear)
        self.hide()

    def clear(self):
        self.timer.stop()
        while self.actions.count():
            button = self.actions.takeAt(0).widget()
            button.hide()
            button.deleteLater()
        self.hide()

    def present(self, theme, kind, title, text, actions=()):
        """只保留一条反馈。警告和操作等用户处理，成功提示短暂停留。"""
        self.clear()
        if not self.parentWidget().isVisible():
            return
        color = {"success": theme.success, "error": theme.error, "warning": theme.warm}.get(kind, theme.accent)
        self.setStyleSheet(
            f"QFrame#meetingNotice {{background: {theme.dim(color, 0.12)};"
            f" border: 1px solid {theme.dim(color, 0.4)}; border-radius: 9px;}}"
            f"QPlainTextEdit {{background: transparent; border: 0; color: {theme.text_primary}; {theme.font(-1)}}}"
        )
        self.title.setStyleSheet(f"color: {color}; {theme.font(0, 600)}")
        self.title.setText(title)
        self.details.setPlainText(text)
        self.details.setVisible(bool(text))
        self.dismiss.setText("取消" if actions else "关闭")
        for label, callback, enabled in actions:
            button = PushButton(label, self)
            button.setEnabled(enabled)
            button.clicked.connect(lambda _, fn=callback, btn=button: self._invoke(btn, fn))
            self.actions.addWidget(button, 1)
        if len(actions) == 1:
            # 与上一步最右侧的「删除会议」错开，避免连续两次点击误删。
            self.actions.itemAt(0).widget().setFixedWidth(112)
            self.actions.setAlignment(Qt.AlignLeft)
        else:
            self.actions.setAlignment(Qt.Alignment())
        self.show()
        if actions:
            self.dismiss.setFocus()
        elif kind == "success" and len(text) < 70:
            self.timer.start(5500)

    def _invoke(self, button, callback):
        if button.isVisible() and button.isEnabled():
            self.clear()
            callback()
