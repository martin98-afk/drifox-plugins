"""伙伴快捷聊天。每个操作携带用户选择的窗口、会话和请求标识。"""

import json
from pathlib import Path

from PyQt5.QtCore import QSignalBlocker, Qt
from PyQt5.QtWidgets import (
    QCheckBox, QDialog, QFileDialog, QFrame, QHBoxLayout, QLabel, QLineEdit,
    QListWidget, QPlainTextEdit, QPushButton, QScrollArea, QVBoxLayout, QWidget,
)
from drifox_zero.sdk import ComboBox

from .activity import capability, runtime_hint
from .appearance import Colors, IconButton, font_size_css, scale_font_size, track_surface, typography


class AnswerForm(QWidget):
    def __init__(self, snapshot):
        super().__init__()
        self.fields = []
        layout = QVBoxLayout(self)
        for index, question in enumerate(snapshot.get("questions", [])):
            prompt = question.get("question") or f"问题 {index + 1}"
            label = QLabel()
            label.setTextFormat(Qt.PlainText)
            label.setText(prompt)
            label.setWordWrap(True)
            layout.addWidget(label)
            choices = []
            for option in question.get("options") or []:
                name = option.get("label", "") if isinstance(option, dict) else str(option)
                box = QCheckBox(name)
                if not question.get("multiple"):
                    box.toggled.connect(lambda on, b=box, peers=choices: self.exclusive(on, b, peers))
                layout.addWidget(box)
                choices.append(box)
            edit = QLineEdit(placeholderText="输入答案或补充说明")
            edit.setText(str(snapshot.get("answers", {}).get(index, "")))
            layout.addWidget(edit)
            self.fields.append((prompt, choices, edit))

    @staticmethod
    def exclusive(on, selected, peers):
        if on:
            for peer in peers:
                if peer is not selected:
                    peer.setChecked(False)

    def answer(self):
        parts = []
        for prompt, choices, edit in self.fields:
            values = [box.text() for box in choices if box.isChecked()]
            if edit.text().strip():
                values.append(edit.text().strip())
            if values:
                parts.append(f"问题「{prompt}」的回答：\n" + "，".join(values))
        return "\n---\n".join(parts)


class ActivityDialog(QDialog):
    def __init__(self, pet, inline=False):
        flags = Qt.Widget if inline else Qt.Tool | Qt.WindowTitleHint | Qt.WindowCloseButtonHint
        super().__init__(pet, flags)
        self.setAttribute(Qt.WA_MacAlwaysShowToolWindow, True)
        self.inline = inline
        self.new_from = None
        self.setWindowTitle("智能伙伴 · 快捷聊天")
        self.pet = pet
        self.activity = pet.activity
        self.target = None
        self.request = None
        self.form = None
        self.drafts = {}
        size = scale_font_size(14)
        self.resize(max(400, size * 26), max(380, size * 24))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(8)
        row = QHBoxLayout()
        row.setSpacing(6)
        self.selector = ComboBox()
        self.selector.setAccessibleName("会话")
        self.selector.currentIndexChanged.connect(self.choose)
        row.addWidget(self.selector, 1)
        self.open = self.button(row, "打开会话", self.focus_target)
        layout.addLayout(row)
        self.history = QPlainTextEdit(readOnly=True)
        self.history.setPlaceholderText("本次运行的会话活动会显示在这里")
        layout.addWidget(self.history, 1)
        self.latest = QPushButton("↓ 查看最新活动")
        self.latest.setObjectName("latest")
        self.latest.setAutoDefault(False)
        self.latest.setCursor(Qt.PointingHandCursor)
        self.latest.hide()
        self.latest.clicked.connect(self.jump_to_latest)
        layout.addWidget(self.latest, 0, Qt.AlignRight)
        bar = self.history.verticalScrollBar()
        bar.valueChanged.connect(self.update_latest)
        bar.rangeChanged.connect(self.update_latest)
        self.request_layout = QVBoxLayout()
        layout.addLayout(self.request_layout)
        self.files = QListWidget()
        self.files.setMaximumHeight(65)
        self.files.setToolTip("双击移除附件")
        self.files.itemDoubleClicked.connect(self.remove_file)
        self.files.setVisible(False)
        layout.addWidget(self.files)
        composer = QFrame()
        composer.setObjectName("composer")
        row = QHBoxLayout(composer)
        row.setContentsMargins(5, 2, 5, 2)
        row.setSpacing(2)
        self.attach = IconButton("attach", "添加附件", self.add_files)
        row.addWidget(self.attach)
        self.attach.setAccessibleName("添加上下文文件")
        self.input = QLineEdit(placeholderText="继续跟进…")
        self.input.setObjectName("followUp")
        self.input.returnPressed.connect(self.send_message)
        row.addWidget(self.input, 1)
        self.send = IconButton("send", "发送", self.send_message)
        row.addWidget(self.send)
        layout.addWidget(composer)
        actions = QHBoxLayout()
        self.new = self.button(actions, "新聊天", self.new_chat)
        self.stop = self.button(actions, "停止", lambda: self.control("session.interrupt"))
        self.mute = self.button(actions, "静音", self.toggle_mute)
        self.clear = self.button(actions, "关闭通知", self.dismiss_card)
        layout.addLayout(actions)
        self.feedback = QLabel()
        self.feedback.setObjectName("feedback")
        self.feedback.setWordWrap(True)
        self.feedback.hide()
        self.feedback.setTextFormat(Qt.PlainText)
        layout.addWidget(self.feedback)
        self.details = self.button(actions, "隐藏活动", self.toggle_history)
        if inline:
            layout.setContentsMargins(4, 0, 4, 2)
            layout.setSpacing(3)
            self.stop.hide()
            self.mute.hide()
        self.history.setVisible(not inline)
        self.details.setVisible(not inline)
        self.selector.setVisible(not inline)
        self.open.setVisible(not inline)
        self.new.setVisible(not inline)
        self.clear.setVisible(not inline)
        self.activity.changed.connect(self.refresh)
        self.activity.session_created.connect(self.follow_new_chat)
        track_surface(self)

    def refresh_style(self):
        c = Colors
        text_style = typography()
        if self.inline:
            self.setStyleSheet(text_style + f"""
                QDialog {{ background: transparent; }}
                QLabel, QCheckBox {{ background: transparent; }}
                QFrame#composer {{ background: {c.CONTENT_BG}; border: 1px solid {c.BORDER}; border-radius: 15px; }}
                QPushButton {{ color: {c.TEXT_PRIMARY}; background: {c.HOVER_BG};
                               border: 1px solid {c.BORDER}; border-radius: 7px; padding: 3px 7px; }}
                QPushButton:hover, QPushButton:focus {{ border-color: {c.BORDER_ACCENT}; }}
                QComboBox, QPlainTextEdit, QLineEdit, QListWidget, QAbstractItemView, QScrollArea {{
                    background: {c.CONTENT_BG}; color: {c.TEXT_PRIMARY}; border: 1px solid {c.BORDER};
                    border-radius: 6px; padding: 3px;
                }}
                QLineEdit#followUp {{ background: transparent; border: none; padding: 3px; }}
                QPushButton#companionIcon {{ background: transparent; border: none; padding: 0; }}
                QPushButton#companionIcon:hover, QPushButton#companionIcon:focus {{ background: {c.HOVER_BG}; }}
                QLabel#feedback {{ color: {c.TEXT_SECONDARY}; {font_size_css(12)} }}
            """)
            return
        self.setStyleSheet(text_style + f"""
            QDialog {{ background: {c.CARD_BG_SOLID}; }}
            QLabel, QCheckBox {{ background: transparent; }}
            QFrame#composer {{ background: {c.CONTENT_BG}; border: 1px solid {c.BORDER}; border-radius: 18px; }}
            QLineEdit#followUp {{ background: transparent; border: none; padding: 4px; {font_size_css(14)} }}
            QPushButton {{ color: {c.TEXT_SECONDARY_HOVER}; background: transparent; border: none;
                           border-radius: 8px; padding: 4px 10px; {font_size_css(13)} }}
            QPushButton:hover, QPushButton:focus {{ color: {c.TEXT_PRIMARY}; background: {c.HOVER_BG}; }}
            QPushButton#latest {{ background: {c.SELECTED_BG}; color: {c.TEXT_PRIMARY};
                                 border: 1px solid {c.BORDER_ACCENT}; font-weight: 600; }}
            QPushButton:pressed {{ background: {c.SELECTED_BG}; }}
            QComboBox {{
                background: {c.CONTENT_BG}; color: {c.TEXT_PRIMARY}; border: 1px solid {c.BORDER};
                border-radius: 9px; padding: 4px 10px; min-height: 26px; {font_size_css(14)}
            }}
            QComboBox:hover {{ border-color: {c.BORDER_ACCENT}; }}
            QComboBox::drop-down {{ width: 26px; border: none; }}
            QComboBox QAbstractItemView {{
                background: {c.CARD_BG_SOLID}; color: {c.TEXT_PRIMARY}; border: 1px solid {c.BORDER};
                border-radius: 9px; padding: 6px; outline: 0; {font_size_css(14)}
            }}
            QComboBox QAbstractItemView::item {{ min-height: 30px; padding: 2px 9px; border-radius: 7px; }}
            QComboBox QAbstractItemView::item:hover {{ background: {c.HOVER_BG}; }}
            QComboBox QAbstractItemView::item:selected {{ background: {c.SELECTED_BG}; color: {c.TEXT_PRIMARY}; }}
            QPlainTextEdit {{
                background: {c.CONTENT_BG}; color: {c.TEXT_PRIMARY}; border: 1px solid transparent;
                border-radius: 12px; padding: 8px; {font_size_css(14)}
            }}
            QPlainTextEdit:focus {{ border-color: {c.BORDER}; }}
            QListWidget {{
                background: {c.CONTENT_BG}; color: {c.TEXT_PRIMARY}; border: 1px solid {c.BORDER};
                border-radius: 8px; padding: 2px;
            }}
            QScrollBar:vertical {{ background: transparent; width: 8px; margin: 2px; }}
            QScrollBar::handle:vertical {{ background: {c.BORDER}; border-radius: 4px; min-height: 24px; }}
            QScrollBar::handle:vertical:hover {{ background: {c.TEXT_MUTED}; }}
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
            QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: transparent; }}
            QPushButton#companionIcon {{ background: transparent; border: none; padding: 0; }}
            QPushButton#companionIcon:hover, QPushButton#companionIcon:focus {{ background: {c.HOVER_BG}; }}
            QLabel#feedback {{ color: {c.TEXT_SECONDARY}; {font_size_css(12)} }}
        """)

    def set_feedback(self, text):
        self.feedback.setText(text)
        self.feedback.setVisible(bool(text))

    def update_latest(self, *_):
        bar = self.history.verticalScrollBar()
        self.latest.setVisible(
            not self.inline and not self.history.isHidden() and bar.value() < bar.maximum() - 1
        )

    def jump_to_latest(self):
        bar = self.history.verticalScrollBar()
        bar.setValue(bar.maximum())

    def toggle_history(self):
        show = self.history.isHidden()
        self.history.setVisible(show)
        self.update_latest()
        self.details.setText("隐藏活动" if show else "显示活动")
        self.adjustSize()

    def new_chat(self):
        self.new_from = self.target
        if not self.control("session.new"):
            self.new_from = None

    def follow_new_chat(self, key):
        if self.new_from and key[0] == self.new_from[0] and key != self.new_from:
            follow = self.target == self.new_from
            self.new_from = None
            if follow:
                self.select_target(key)

    @staticmethod
    def button(row, text, action):
        button = QPushButton(text)
        button.setAutoDefault(False)
        button.clicked.connect(action)
        row.addWidget(button)
        return button

    def select_target(self, key):
        self.refresh(key=key)

    def refresh(self, key=None):
        # 只列当前打开的会话；关掉或切换走的历史不再出现在下拉里。
        live = {identity: item for identity, item in self.activity.sessions.items() if not item.closed}
        key = key or self.target
        # 当前目标关闭时保留草稿，避免把发送按钮和 Fox 提示切到另一个会话。
        if key is None:
            key = next(reversed(live), None)
        with QSignalBlocker(self.selector):
            self.selector.clear()
            if key is not None and key not in live:
                self.selector.addItem("原会话已关闭，请选择会话", userData=key)
                self.selector.setCurrentIndex(0)
            for identity, item in reversed(list(live.items())):
                self.selector.addItem(item.title or identity[1], userData=identity)
                if key == identity:
                    self.selector.setCurrentIndex(self.selector.count() - 1)
        self.choose()

    def choose(self, *_):
        key = self.selector.currentData()
        changed = key != self.target
        if changed:
            if self.target:
                self.drafts[self.target] = self.input.text(), self.paths()
            self.target = key
            text, paths = self.drafts.get(key, ("", []))
            self.input.setText(text)
            self.files.clear()
            self.files.addItems(paths)
            self.files.setVisible(bool(paths))
            self.set_feedback("")
        row = self.activity.sessions.get(key)
        active = bool(row and not row.closed)
        entries = list(row.entries) if row else []
        self.history.setToolTip(runtime_hint(key[1]) if active else "")
        text = "\n\n".join(entries[-1:] if self.inline else entries)
        if changed or self.history.toPlainText() != text:
            bar = self.history.verticalScrollBar()
            position = bar.value()
            follow = changed or position >= bar.maximum() - 1
            cursor = self.history.textCursor()
            anchor, head = cursor.anchor(), cursor.position()
            self.history.setPlainText(text)
            if not changed and anchor != head:
                cursor = self.history.textCursor()
                limit = self.history.document().characterCount() - 1
                cursor.setPosition(min(anchor, limit))
                cursor.setPosition(min(head, limit), cursor.KeepAnchor)
                self.history.setTextCursor(cursor)
            bar.setValue(bar.maximum() if follow else position)
        for button in (self.input, self.send, self.new, self.attach):
            button.setEnabled(active)
        self.stop.setEnabled(active and row.state in ("running", "waiting", "review"))
        self.mute.setText("取消静音" if key in self.activity.muted else "静音")
        self.mute.setEnabled(bool(row))
        self.open.setEnabled(bool(row))
        self.clear.setEnabled(key in self.activity.cards)
        req = next(iter(row.pending.items()), None) if active else None
        self.render_request((key, *req) if req else None)
        if not self.activity.connected:
            self.set_feedback("需要支持跨会话活动的 DriFox 主程序")

    def render_request(self, request):
        if request == self.request:
            return
        self.request = request
        while self.request_layout.count():
            widget = self.request_layout.takeAt(0).widget()
            if widget:
                widget.hide()
                widget.deleteLater()
        self.form = None
        if not request:
            return
        key, call, kind = request
        api = capability("question.control" if kind == "question" else "permission.control")
        if not api:
            return
        if kind == "question":
            snap = api["snapshot"](*key)
            if snap.get("tool_call_id") == call:
                self.form = AnswerForm(snap)
                scroll = QScrollArea()
                scroll.setWidgetResizable(True)
                scroll.setMaximumHeight(170)
                scroll.setWidget(self.form)
                self.request_layout.addWidget(scroll)
                self.button(self.request_layout, "提交答案", lambda: self.resolve(request, "answer"))
        else:
            snap = api["snapshot"](*key, call)
            if snap:
                preview = QPlainTextEdit(readOnly=True)
                preview.setMaximumHeight(100)
                preview.setPlainText(f'{snap.get("tool_name", "")} · {snap.get("workdir", "")}\n'
                                     + json.dumps(snap.get("arguments"), ensure_ascii=False, indent=2))
                self.request_layout.addWidget(preview)
                self.button(self.request_layout, "允许一次", lambda: self.resolve(request, "allow"))
                self.button(self.request_layout, "拒绝", lambda: self.resolve(request, "deny"))

    def resolve(self, request, decision):
        if request != self.request:
            return
        key, call, _ = request
        if decision == "answer":
            text = self.form.answer()
            api = capability("question.control")
            accepted = text and api and api["answer"](text, window_id=key[0], session_id=key[1], call_id=call)
        else:
            api = capability("permission.control")
            accepted = api and api["answer"](*key, call, decision)
        if accepted:
            self.set_feedback("已提交")
            if self.inline:
                self.pet.bubble.select_card(None)
        elif decision == "allow" and api and api["snapshot"](*key, call):
            self.set_feedback("请确认操作详情，稍候再点允许")
        else:
            self.set_feedback("请求已失效或答案为空")

    def hideEvent(self, event):
        super().hideEvent(event)
        if not self.inline and self.pet.isVisible():
            self.pet.bubble.refresh()

    def paths(self):
        return [self.files.item(i).text() for i in range(self.files.count())]

    def remove_file(self, item):
        self.files.takeItem(self.files.row(item))
        self.files.setVisible(bool(self.files.count()))
        self.input.setFocus()

    def add_files(self):
        target = self.target
        paths, _ = QFileDialog.getOpenFileNames(self, "添加上下文文件")
        if target != self.target:
            self.set_feedback("目标会话已切换，请确认后重新添加附件")
            return
        known = set(self.paths())
        self.files.addItems([p for p in dict.fromkeys(paths) if p not in known])
        self.files.setVisible(bool(self.files.count()))

    def send_message(self):
        text = self.input.text().strip()
        paths = self.paths()
        row = self.activity.sessions.get(self.target)
        if not row or row.closed or not (text or paths):
            return
        if any(not Path(p).is_file() for p in paths):
            self.set_feedback("附件已移动或删除，双击移除后可重新选择")
            return
        if self.control("session.send", text, attachments=paths):
            self.input.clear()
            self.files.clear()
            self.files.hide()
            if self.inline:
                self.pet.bubble.select_card(None)

    def control(self, name, *args, **kwargs):
        handler = capability(name)
        accepted = self.target and handler and handler(
            *args, window_id=self.target[0], expected_session_id=self.target[1], **kwargs)
        message = "已请求停止" if name == "session.interrupt" else "已加入目标会话队列"
        if not accepted:
            message = "操作未执行，请检查来源会话是否仍然打开"
        self.set_feedback("" if accepted and self.inline else message)
        return accepted

    def focus_target(self):
        focus = capability("session.focus")
        if self.target and focus and focus(*self.target, reopen=True):
            if self.inline:
                self.pet.bubble.select_card(None)
            else:
                self.hide()
        else:
            self.set_feedback("找不到原会话或可恢复的历史记录")

    def dismiss_card(self):
        self.activity.dismiss(self.target)

    def toggle_mute(self):
        from .pet import settings

        if not self.target:
            return
        if self.target in self.activity.muted:
            self.activity.muted.remove(self.target)
        else:
            self.activity.muted.add(self.target)
            self.dismiss_card()
        settings.setValue("muted", list(map(list, self.activity.muted)))
        self.choose()
