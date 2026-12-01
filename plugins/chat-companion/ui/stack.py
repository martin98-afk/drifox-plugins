"""桌面活动气泡。会话身份与按钮绑定，更新摘要时保留编辑器和草稿。"""

from PyQt5.QtCore import QEvent, Qt
from PyQt5.QtWidgets import (
    QApplication, QFrame, QHBoxLayout, QLabel, QPushButton, QScrollArea, QSizePolicy, QVBoxLayout, QWidget,
)

from .appearance import Colors, IconButton, font_size_css, scale_font_size, track_surface, typography
from .activity import capability
from .chat import ActivityDialog


class SessionBubble(QFrame):
    def __init__(self, stack, key):
        super().__init__()
        self.setObjectName("sessionBubble")
        self.box = QVBoxLayout(self)
        self.box.setContentsMargins(10, 6, 10, 6)
        self.box.setSpacing(6)
        line = QHBoxLayout()
        line.setSpacing(1)
        self.hovered = False
        self.can_stop = False
        self.box.addLayout(line)
        self.body = QPushButton()
        self.body.setObjectName("sessionBody")
        self.body.clicked.connect(lambda: stack.open_session(key))
        self.body.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        labels = QVBoxLayout(self.body)
        labels.setContentsMargins(0, 0, 0, 0)
        labels.setSpacing(1)
        self.title = QLabel()
        self.title.setObjectName("sessionTitle")
        self.detail = QLabel()
        self.detail.setObjectName("sessionDetail")
        for label in (self.title, self.detail):
            label.setTextFormat(Qt.PlainText)
            label.setAttribute(Qt.WA_TransparentForMouseEvents)
            label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
            labels.addWidget(label)
        self.body.setCursor(Qt.PointingHandCursor)
        line.addWidget(self.body, 1)
        self.actions = []
        for glyph, name, callback in (
            ("reply", "快捷追问", lambda: stack.select_card(key)),
            ("stop", "停止回复", lambda: stack.stop_session(key)),
            ("close", "关闭通知", lambda: stack.pet.activity.dismiss(key)),
        ):
            button = IconButton(glyph, name, callback)
            self.actions.append(button)
            line.addWidget(button)
            if glyph == "stop":
                self.stop = button
        self.texts = ("", "")
        self.body.setFocusPolicy(Qt.StrongFocus)
        self.body.installEventFilter(self)
        QApplication.instance().focusChanged.connect(self.on_focus_changed)
        self.update_actions()

    def on_focus_changed(self, old, new):
        if (old and self.isAncestorOf(old)) or (new and self.isAncestorOf(new)):
            self.update_actions()

    def update_actions(self):
        focused = QApplication.focusWidget()
        visible = self.hovered or bool(focused and self.isAncestorOf(focused))
        for button in self.actions:
            button.setVisible(visible and (button is not self.stop or self.can_stop))

    def enterEvent(self, event):
        super().enterEvent(event)
        self.hovered = True
        self.update_actions()

    def leaveEvent(self, event):
        super().leaveEvent(event)
        self.hovered = False
        self.update_actions()

    def set_content(self, session, summary):
        self.body.setMinimumHeight(self.title.fontMetrics().height() + self.detail.fontMetrics().height() + 3)
        self.texts = (session.title, " · ".join(filter(None, (session.status, summary.replace("\n", " ")))))
        self.body.setAccessibleName(f"打开 {session.title}")
        self.body.setToolTip("\n".join(self.texts))
        self.can_stop = not session.closed and session.state in {"running", "waiting", "review"}
        self.update_actions()
        self.elide()

    def elide(self):
        for label, text in zip((self.title, self.detail), self.texts):
            label.setText(label.fontMetrics().elidedText(text, Qt.ElideRight, max(1, self.body.contentsRect().width())))

    def eventFilter(self, obj, event):
        if obj is self.body and event.type() == QEvent.Resize:
            self.elide()
        return super().eventFilter(obj, event)


class BubbleDeck(QWidget):
    """折叠时在前景气泡后露出至多两层，底边也可点击展开。"""

    def __init__(self, scroll, toggle):
        super().__init__()
        self.depth = 0
        self.step = 0
        self.layers = []
        for _ in range(2):
            layer = QPushButton(self)
            layer.setObjectName("stackLayer")
            layer.setFocusPolicy(Qt.NoFocus)
            layer.setCursor(Qt.PointingHandCursor)
            layer.clicked.connect(toggle)
            layer.hide()
            layer.lower()
            self.layers.append(layer)
        self.column = QVBoxLayout(self)
        self.column.setContentsMargins(0, 0, 0, 0)
        self.column.addWidget(scroll)

    def set_hidden_count(self, count):
        self.depth = min(count, len(self.layers))
        self.step = max(4, round(scale_font_size(14) * 0.4))
        self.column.setContentsMargins(0, 0, 0, self.depth * self.step)
        label = f"展开其余 {count} 条会话通知"
        for index, layer in enumerate(self.layers):
            layer.setToolTip(label)
            layer.setAccessibleName(label)
            layer.setVisible(index < self.depth)
        self.position_layers()

    def position_layers(self):
        for level, layer in enumerate(self.layers[:self.depth], start=1):
            inset = level * (self.step + 3)
            offset = level * self.step
            layer.setGeometry(self.rect().adjusted(inset, offset, -inset, offset - self.depth * self.step))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.position_layers()


class NotificationStack(QFrame):
    def __init__(self, pet):
        super().__init__(pet, Qt.Tool | Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_MacAlwaysShowToolWindow, True)
        self.pet = pet
        self.expanded = True
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.layout_box = QVBoxLayout(self)
        self.layout_box.setContentsMargins(0, 0, 0, 0)
        self.layout_box.setSpacing(4)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.viewport().setAutoFillBackground(False)
        self.content = QWidget()
        self.rows = QVBoxLayout(self.content)
        self.rows.setAlignment(Qt.AlignTop)
        self.rows.setContentsMargins(0, 0, 0, 0)
        self.rows.setSpacing(5)
        self.scroll.setWidget(self.content)
        self.content.setAutoFillBackground(False)
        self.deck = BubbleDeck(self.scroll, self.toggle_stack)
        self.layout_box.addWidget(self.deck)
        self.toggle = IconButton("collapse", "收起活动", self.toggle_stack)
        self.toggle.setObjectName("stackToggle")
        self.layout_box.addWidget(self.toggle, 0, Qt.AlignHCenter)
        self.selected = None
        self.editor = None
        self.widgets = {}
        self.content.installEventFilter(self)
        track_surface(self)

    def refresh_style(self):
        c = Colors
        self.setStyleSheet(typography() + f"""
            QScrollArea {{ background: transparent; }}
            QFrame#sessionBubble, QPushButton#stackLayer, QPushButton#stackToggle {{
                background-color: {c.CARD_BG_SOLID}; border: 1px solid {c.BORDER};
                border-radius: {min(22, scale_font_size(18))}px;
            }}
            QPushButton#stackLayer {{ background-color: {c.CONTENT_BG}; }}
            QPushButton#stackLayer:hover {{ border-color: {c.BORDER_ACCENT}; }}
            QLabel, QPushButton#sessionBody, QPushButton#companionIcon {{
                background: transparent; border: none; padding: 0;
            }}
            QLabel#sessionTitle {{ font-weight: 600; }}
            QLabel#sessionDetail {{ color: {c.TEXT_SECONDARY}; {font_size_css(12)} }}
            QPushButton#companionIcon, QPushButton#stackToggle {{
                color: {c.TEXT_PRIMARY}; border-radius: {self.toggle.sizeHint().height() // 2}px;
            }}
            QPushButton#companionIcon:hover, QPushButton#companionIcon:focus {{
                background: {c.HOVER_BG};
            }}
            QPushButton#stackToggle:hover {{ border-color: {c.BORDER_ACCENT}; }}
        """)
        self.toggle.updateGeometry()
        self.refresh()

    def action_feedback(self, text):
        notify = capability("ui.notify")
        if notify:
            notify("智能伙伴", text, kind="warning")

    def open_session(self, key):
        focus = capability("session.focus")
        if not focus or not focus(*key, reopen=True):
            self.action_feedback("找不到该会话或可恢复的历史记录")

    def stop_session(self, key):
        stop = capability("session.interrupt")
        if not stop or not stop(window_id=key[0], expected_session_id=key[1]):
            self.action_feedback("该会话已结束或已切换")

    def select_card(self, key):
        self.selected = key if self.selected != key else None
        if self.selected and self.editor is None:
            self.editor = ActivityDialog(self.pet, inline=True)
        self.refresh()
        if self.selected:
            self.raise_()
            self.activateWindow()
            self.editor.input.setFocus()

    def toggle_stack(self):
        self.expanded = not self.expanded
        self.selected = None
        self.refresh()

    def refresh(self):
        cards = self.pet.activity.cards
        if self.selected not in cards:
            self.selected = None
        if not cards or not self.pet.notifications or not self.pet.isVisible() or (
            self.pet.chat and self.pet.chat.isVisible()
        ):
            self.hide()
            return
        keys = list(reversed(cards)) if self.expanded else [self.selected or next(reversed(cards))]
        if self.editor and not self.selected:
            self.editor.hide()
        for key in self.widgets.keys() - set(keys):
            row = self.widgets.pop(key)
            if self.editor and self.editor.parent() is row:
                self.editor.setParent(self.content, Qt.Widget)
            self.rows.removeWidget(row)
            row.hide()
            row.deleteLater()
        for index, key in enumerate(keys):
            row = self.widgets.get(key)
            if row is None:
                row = self.widgets[key] = SessionBubble(self, key)
            if self.rows.indexOf(row) != index:
                self.rows.insertWidget(index, row)
                row.show()
            row.set_content(self.pet.activity.sessions[key], cards[key])
            if self.selected == key:
                if self.editor.parent() is not row:
                    self.editor.setParent(row, Qt.Widget)
                    row.box.addWidget(self.editor)
                if self.editor.target != key:
                    self.editor.select_target(key)
                self.editor.show()
        label = f"{'收起' if self.expanded else '展开'}活动（{len(cards)}）"
        self.deck.set_hidden_count(len(cards) - len(keys))
        self.toggle.setToolTip(label)
        self.toggle.setAccessibleName(label)
        self.toggle.glyph = "collapse" if self.expanded else "expand"
        self.toggle.setVisible(len(cards) > 1)
        self.toggle.update()
        self.fit_content()
        if self.isHidden():
            self.show()
            self.pet.anchor(self)
            self.pet.pin()

    def eventFilter(self, obj, event):
        # 追问、附件和审批可在活动推送之后改变行高。
        if obj is self.content and event.type() == QEvent.LayoutRequest and self.isVisible():
            self.fit_content()
        return super().eventFilter(obj, event)

    def fit_content(self):
        area = self.pet.screen_area()
        font_px = scale_font_size(14)
        width = max(224, min(310, font_px * 17))
        if self.selected:
            width = max(280, min(360, font_px * 20))
        self.setFixedWidth(min(area.width(), width))
        for row in self.widgets.values():
            row.box.activate()
        self.rows.activate()
        height = sum(row.sizeHint().height() for row in self.widgets.values()) + max(0, len(self.widgets) - 1) * self.rows.spacing()
        height += self.deck.column.contentsMargins().bottom()
        footer = 0 if self.toggle.isHidden() else self.toggle.sizeHint().height() + self.layout_box.spacing()
        self.setFixedHeight(min(height + footer + 2, max(80, area.height() // 2)))
        self.pet.anchor(self)
