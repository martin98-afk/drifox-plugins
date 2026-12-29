"""桌面活动气泡。会话身份与按钮绑定，更新摘要时保留编辑器和草稿。"""

from PyQt5.QtCore import QEvent, QRectF, QSize, Qt, QTimer, QVariantAnimation
from PyQt5.QtGui import QColor, QPainter, QPainterPath, QPen
from PyQt5.QtWidgets import (
    QApplication, QFrame, QHBoxLayout, QLabel, QPushButton, QScrollArea, QSizePolicy, QVBoxLayout, QWidget,
)

from drifox_zero.sdk import readable_text_on

from .appearance import Colors, IconButton, font_size_css, scale_font_size, track_surface, typography
from .activity import capability
from .chat import ActivityDialog
from . import native


class StatusGlyph(QWidget):
    """标题行前的状态图标：勾、惊叹号或圆点，不挤占标题宽度。"""

    TONES = {
        "done": "SUCCESS", "failed": "ERROR", "question": "WARNING", "permission": "WARNING",
        "waiting": "WARNING", "running": "INFO", "review": "TEXT_ACCENT",
    }

    def __init__(self):
        super().__init__()
        self.tone = ""
        self.previous = ""
        self.progress = 1.0
        self.setFixedSize(16, 14)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.fade = QVariantAnimation(self)
        self.fade.setDuration(180)
        self.fade.setStartValue(0.0)
        self.fade.setEndValue(1.0)
        self.fade.valueChanged.connect(self.set_progress)
        self.fade.finished.connect(self.finish_fade)
        self.hide()

    def set_tone(self, tone, label):
        if tone != self.tone:
            self.previous = self.tone
            self.progress = 0.0
            self.fade.stop()
            self.fade.start()
        self.tone = tone
        self.setAccessibleName(label)
        self.setVisible(bool(tone))
        self.update()

    def set_progress(self, value):
        self.progress = float(value)
        self.update()

    def finish_fade(self):
        self.previous = ""
        self.progress = 1.0
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        if self.previous and self.progress < 1.0:
            painter.setOpacity(1.0 - self.progress)
            self.draw_tone(painter, self.previous)
        painter.setOpacity(self.progress if self.previous else 1.0)
        self.draw_tone(painter, self.tone)

    def draw_tone(self, painter, tone):
        if not tone:
            return
        name = self.TONES.get(tone)
        color = QColor(getattr(Colors, name)) if name else QColor(Colors.TEXT_MUTED)
        if tone == "done":
            path = QPainterPath()
            path.moveTo(3.2, 7.3)
            path.lineTo(6.0, 10.0)
            path.lineTo(10.8, 4.5)
            painter.setPen(QPen(color, 2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            painter.drawPath(path)
        elif tone in ("failed", "question", "permission", "waiting"):
            painter.setPen(Qt.NoPen)
            painter.setBrush(color)
            painter.drawEllipse(QRectF(5.8, 2.6, 2.4, 6.2))
            painter.drawEllipse(QRectF(5.8, 10.2, 2.4, 2.4))
        elif tone in ("running", "review"):
            painter.setPen(Qt.NoPen)
            painter.setBrush(color)
            painter.drawEllipse(QRectF(3, 3, 8, 8))
        else:
            painter.setPen(QPen(color, 1.6))
            painter.setBrush(Qt.NoBrush)
            painter.drawEllipse(QRectF(3, 3, 8, 8))


# 通知栏三态：展开全部、折叠成一张、收成带数字的圆球。
STACK_MODES = ("expanded", "collapsed", "ball")
BALL_TONES = {"done": "SUCCESS", "failed": "ERROR", "waiting": "WARNING",
              "running": "INFO", "closed": "TEXT_MUTED"}


class BallBadge(QPushButton):
    """折叠成圆球时的角标：底色反映整体状态，中间是通知条数。"""

    def __init__(self, callback):
        super().__init__()
        self.setObjectName("stackBall")
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.NoFocus)
        self.tone = "done"
        self.count = 0
        self.clicked.connect(callback)

    def sizeHint(self):
        # 圆球是「不占桌面」的形态，比按钮行还小一圈，只保证数字能读。
        side = max(24, round(scale_font_size(14) * 1.7))
        return QSize(side, side)

    def set_state(self, tone, count):
        self.tone = tone
        self.count = count
        self.setAccessibleName(f"{count} 条会话通知，点击展开")
        self.setToolTip(f"{count} 条会话通知")
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        color = QColor(getattr(Colors, BALL_TONES.get(self.tone, "INFO")))
        rect = QRectF(1, 1, self.width() - 2, self.height() - 2)
        painter.setPen(QPen(QColor(Colors.CARD_BG_SOLID), 1.2))
        painter.setBrush(color)
        painter.drawEllipse(rect)
        font = self.font()
        font.setBold(True)
        font.setPixelSize(max(9, round(scale_font_size(14) * 0.68)))
        painter.setFont(font)
        painter.setPen(QColor(readable_text_on(color.name())))
        painter.drawText(rect, Qt.AlignCenter, "99+" if self.count > 99 else str(self.count))


def repolish(widget):
    """动态属性变了要重新匹配 QSS，否则徽标和卡片边框不换色。"""
    style = widget.style()
    style.unpolish(widget)
    style.polish(widget)
    widget.update()


class SessionBubble(QFrame):
    def __init__(self, stack, key):
        super().__init__()
        self.setObjectName("sessionBubble")
        self.stack = stack
        self.key = key
        self.request = None
        self.box = QVBoxLayout(self)
        self.box.setContentsMargins(5, 6, 5, 6)
        self.box.setSpacing(6)
        line = QHBoxLayout()
        line.setSpacing(1)
        self.hovered = False
        self.can_stop = False
        self.leave_timer = QTimer(self, singleShot=True, interval=140)
        self.leave_timer.timeout.connect(self.check_hover)
        self.box.addLayout(line)
        self.note = QLabel()
        self.note.setObjectName("bubbleNote")
        self.note.setTextFormat(Qt.PlainText)
        self.note.setWordWrap(True)
        self.note.hide()
        self.box.addWidget(self.note)
        self.ops = QHBoxLayout()
        self.ops.setContentsMargins(0, 0, 0, 0)
        self.ops.setSpacing(4)
        self.box.addLayout(self.ops)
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
        self.glyph = StatusGlyph()
        line.addWidget(self.glyph, 0, Qt.AlignVCenter)
        line.addWidget(self.body, 1)
        self.actions = []
        for glyph, name, callback in (
            ("reply", "快捷追问", lambda: stack.select_card(key)),
            ("stop", "停止回复", lambda: stack.stop_session(key)),
            ("close", "关闭通知", lambda: stack.dismiss_session(key)),
        ):
            button = IconButton(glyph, name, callback)
            self.actions.append(button)
            line.addWidget(button)
            if glyph == "stop":
                self.stop = button
            elif glyph == "close":
                self.close_button = button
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
            if button is self.stop:
                button.setVisible(visible and self.can_stop)
            elif button is self.close_button:
                button.setVisible(visible and not self.can_stop)
            else:
                button.setVisible(visible)

    def enterEvent(self, event):
        super().enterEvent(event)
        self.leave_timer.stop()
        self.hovered = True
        self.update_actions()

    def leaveEvent(self, event):
        super().leaveEvent(event)
        # 按钮行贴卡片内缘，鼠标移出时留 140ms 再收，避免掠过边缘反复闪。
        self.leave_timer.start()

    def check_hover(self):
        if self.underMouse():
            return
        self.hovered = False
        self.update_actions()
        # 延迟离开事件已到达，此帧恢复标签宽度，避免下一次刷新前仍显示短摘要。
        self.box.activate()
        self.elide()

    def set_content(self, session, summary):
        self.body.setMinimumHeight(self.title.fontMetrics().height() + self.detail.fontMetrics().height() + 3)
        self.texts = (session.title, summary.replace("\n", " "))
        self.set_marker(*session.marker)
        self.body.setAccessibleName(f"打开 {session.title}")
        self.can_stop = not session.closed and session.state in {"running", "waiting", "review"}
        self.sync_request(session)
        self.update_actions()
        self.elide()

    def set_marker(self, tone, text):
        self.glyph.set_tone(tone, text)
        value = tone or "idle"
        if self.property("tone") != value:
            self.setProperty("tone", value)
            repolish(self)

    def show_note(self, text):
        self.note.setText(text)
        self.note.show()

    def op_button(self, text, callback):
        button = QPushButton()
        button.setObjectName("bubbleAction")
        button.setAutoDefault(False)
        button.setCursor(Qt.PointingHandCursor)
        button.setAccessibleName(text)
        limit = scale_font_size(14) * 5
        button.setText(button.fontMetrics().elidedText(text, Qt.ElideRight, limit))
        button.setMaximumWidth(limit + scale_font_size(14))
        button.clicked.connect(lambda _checked=False: callback())
        self.ops.addWidget(button)
        return button

    def sync_request(self, session):
        """把待回答/待审批做成卡片内的直达操作，完整表单仍走「快捷追问」。"""
        pending = next(iter(session.pending.items()), None) if not session.closed else None
        request = (pending[1], pending[0]) if pending else None
        if request == self.request:
            return
        self.request = request
        self.note.hide()
        while self.ops.count():
            item = self.ops.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.hide()
                widget.deleteLater()
        if not request:
            return
        kind, call = request
        api = capability("question.control" if kind == "question" else "permission.control")
        snapshot = api.get("snapshot") if isinstance(api, dict) else None
        if snapshot is None:
            return
        if kind == "question":
            self.build_question(api, snapshot, call)
        else:
            self.build_permission(api, snapshot, call)

    def build_permission(self, api, snapshot, call):
        detail = snapshot(*self.key, call)
        if not detail:
            return
        self.show_note(f"请求执行 {detail.get('tool_name') or '操作'}")
        self.op_button("允许一次", lambda: self.resolve_permission(api, call, "allow"))
        self.op_button("拒绝", lambda: self.resolve_permission(api, call, "deny"))

    def build_question(self, api, snapshot, call):
        detail = snapshot(*self.key)
        if detail.get("tool_call_id") != call:
            return
        questions = detail.get("questions") or []
        first = questions[0] if len(questions) == 1 and isinstance(questions[0], dict) else None
        prompt = str(questions[0].get("question") or "等待回答") if questions else "等待回答"
        self.show_note(prompt)
        options = []
        if first and not first.get("multiple"):
            options = [str(o.get("label", "")) if isinstance(o, dict) else str(o) for o in (first.get("options") or [])]
            options = [text for text in options if text]
        if 0 < len(options) <= 2:
            for option in options:
                self.op_button(option, lambda text=option: self.answer_question(api, call, prompt, text))
        else:
            self.op_button("展开回答" if questions else "展开填写", lambda: self.stack.select_card(self.key))

    def resolve_permission(self, api, call, decision):
        answer = api.get("answer") if isinstance(api, dict) else None
        if not answer or not answer(*self.key, call, decision):
            self.stack.action_feedback("授权请求已失效")

    def answer_question(self, api, call, prompt, text):
        answer = api.get("answer") if isinstance(api, dict) else None
        if not answer or not answer(f"问题「{prompt}」的回答：\n{text}",
                                    window_id=self.key[0], session_id=self.key[1], call_id=call):
            self.stack.action_feedback("提问已失效或会话已结束")


    def elide(self):
        for label, text in zip((self.title, self.detail), self.texts):
            label.setText(label.fontMetrics().elidedText(text, Qt.ElideRight, max(1, self.body.contentsRect().width())))

    def eventFilter(self, obj, event):
        if obj is self.body and event.type() == QEvent.Resize:
            self.elide()
        elif obj is self.body and event.type() == QEvent.ContextMenu:
            self.contextMenuEvent(event)
            return True
        return super().eventFilter(obj, event)

    def contextMenuEvent(self, event):
        from drifox_zero.sdk import Action, CheckableMenu

        menu = CheckableMenu(parent=self)
        action = Action("静音该会话通知", menu)
        action.triggered.connect(lambda _checked=False: self.mute())
        menu.addAction(action)
        menu.aboutToHide.connect(menu.deleteLater)
        menu.popup(event.globalPos())

    def mute(self):
        from .pet import settings

        activity = self.stack.pet.activity
        activity.muted.add(self.key)
        activity.dismiss(self.key)
        settings.setValue("muted", list(map(list, activity.muted)))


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
        self.mode = "expanded"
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
        self.deck = BubbleDeck(self.scroll, self.expand_stack)
        self.layout_box.addWidget(self.deck)
        self.feedback = QLabel(self)
        self.feedback.setTextFormat(Qt.PlainText)
        self.feedback.setWordWrap(True)
        self.feedback.setAlignment(Qt.AlignCenter)
        self.feedback.setStyleSheet(
            "background:#FFF0CB; color:#6D3E12; padding:5px 8px; border-radius:8px; font-size:12px;"
        )
        self.feedback.hide()
        self.feedback_timer = QTimer(self, singleShot=True)
        self.feedback_timer.timeout.connect(self._clear_feedback)
        self.layout_box.addWidget(self.feedback)
        self.toggle = IconButton("collapse", "收起活动", self.toggle_stack)
        self.toggle.setObjectName("stackToggle")
        self.layout_box.addWidget(self.toggle, 0, Qt.AlignHCenter)
        self.ball = BallBadge(self.toggle_stack)
        self.ball.hide()
        self.layout_box.addWidget(self.ball, 0, Qt.AlignHCenter)
        self.selected = None
        self.editor = None
        self.widgets = {}
        self.content.installEventFilter(self)
        self.expire_timer = QTimer(self, interval=60000)
        self.expire_timer.timeout.connect(self.expire_cards)
        track_surface(self)

    def refresh_style(self):
        c = Colors
        self.setStyleSheet(typography() + f"""
            QScrollArea {{ background: transparent; }}
            QScrollBar:vertical {{ background: transparent; width: 8px; margin: 2px; }}
            QScrollBar::handle:vertical {{
                background: {c.BORDER}; border-radius: 4px; min-height: 24px;
            }}
            QScrollBar::handle:vertical:hover {{ background: {c.TEXT_MUTED}; }}
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
            QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: transparent; }}
            QFrame#sessionBubble, QPushButton#stackLayer, QPushButton#stackToggle {{
                background-color: {c.CARD_BG_SOLID}; border: 1px solid {c.BORDER};
                border-radius: {min(22, scale_font_size(18))}px;
            }}
            QPushButton#stackBall {{ background: transparent; border: none; }}
            QPushButton#stackLayer {{ background-color: {c.CONTENT_BG}; }}
            QPushButton#stackLayer:hover {{ border-color: {c.BORDER_ACCENT}; }}
            QLabel, QPushButton#sessionBody, QPushButton#companionIcon {{
                background: transparent; border: none; padding: 0;
            }}
            QLabel#sessionTitle {{ font-weight: 600; }}
            QLabel#sessionDetail {{ color: {c.TEXT_SECONDARY}; {font_size_css(12)} }}
            QFrame#sessionBubble[tone="question"], QFrame#sessionBubble[tone="permission"],
            QFrame#sessionBubble[tone="waiting"] {{ border-color: {c.WARNING}; }}
            QLabel#bubbleNote {{ color: {c.TEXT_PRIMARY}; {font_size_css(12)} }}
            QPushButton#bubbleAction {{
                color: {c.TEXT_PRIMARY}; background: {c.HOVER_BG}; border: 1px solid {c.BORDER};
                border-radius: 8px; padding: 2px 8px; {font_size_css(12)}
            }}
            QPushButton#bubbleAction:hover, QPushButton#bubbleAction:focus {{ border-color: {c.BORDER_ACCENT}; }}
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
        if not self.isVisible() or self.mode == "ball":
            return
        self.feedback.setText(text)
        self.feedback.show()
        self.feedback_timer.start(4000)
        self.fit_content()

    def _clear_feedback(self):
        self.feedback_timer.stop()
        self.feedback.hide()
        if self.isVisible():
            self.fit_content()

    def open_session(self, key):
        focus = capability("session.focus")
        if not focus or not focus(*key, reopen=True):
            self.action_feedback("找不到该会话或可恢复的历史记录")
        elif self.pet.activity.is_completed(self.pet.activity.sessions.get(key)):
            self.pet.activity.dismiss(key)

    def stop_session(self, key):
        stop = capability("session.interrupt")
        if not stop or not stop(window_id=key[0], expected_session_id=key[1]):
            self.action_feedback("该会话已结束或已切换")

    def dismiss_session(self, key):
        self.pet.activity.dismiss(key)

    def select_card(self, key):
        self.selected = key if self.selected != key else None
        if self.selected and self.editor is None:
            self.editor = ActivityDialog(self.pet, inline=True)
        self.refresh()
        if self.selected:
            self.raise_()
            self.activateWindow()
            self.editor.input.setFocus()

    def stack_modes(self):
        """只有一条通知时「展开」与「折叠成一张」视觉相同，只留卡片与圆球两态。"""
        return STACK_MODES if len(self.pet.activity.cards) > 1 else ("expanded", "ball")

    def toggle_stack(self):
        """多条：展开 → 折叠成一张 → 圆球 → 展开；单条：卡片 ⇄ 圆球。"""
        order = self.stack_modes()
        # collapsed 与 expanded 在单条时视觉相同，按展开位置继续循环。
        current = order.index(self.mode if self.mode in order else "expanded")
        self.set_mode(order[(current + 1) % len(order)])

    def expand_stack(self):
        """点露出的边缘是「看全部」，直接展开而不是进圆球。"""
        self.set_mode("expanded")

    def set_mode(self, mode):
        self._clear_feedback()
        self.mode = mode if mode in STACK_MODES else "expanded"
        self.selected = None
        self.refresh()

    def summary_tone(self, cards):
        """汇总全部卡片的色调：全完成绿、有失败红、有待处理黄、在跑蓝、可恢复灰。"""
        tones = set()
        for key in cards:
            row = self.pet.activity.sessions.get(key)
            tones.add(row.marker[0] if row else "")
        for tone in ("failed", "question", "permission", "waiting", "running", "review", "closed"):
            if tone in tones:
                return {"question": "waiting", "permission": "waiting", "review": "running"}.get(tone, tone)
        return "done"

    def refresh(self):
        cards = self.pet.activity.cards
        if self.selected not in cards:
            self.selected = None
        if not cards or not self.pet.notifications or not self.pet.isVisible() or (
            self.pet.chat and self.pet.chat.isVisible()
        ):
            self.hide()
            return
        if self.mode == "ball":
            self.render_ball(cards)
            return
        self.ball.hide()
        self.deck.show()
        keys = (self.pet.activity.ordered_cards() if self.mode == "expanded"
                else [self.selected or next(reversed(cards))])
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
        if self.stack_modes() == ("expanded", "ball"):
            label = f"收成圆球（共 {len(cards)} 条）"
        else:
            label = (f"折叠为单条（共 {len(cards)} 条）" if self.mode == "expanded"
                     else f"收成圆球（共 {len(cards)} 条）")
        self.deck.set_hidden_count(len(cards) - len(keys))
        self.toggle.setAccessibleName(label)
        self.toggle.setToolTip(label)
        self.toggle.glyph = "collapse"
        # 只有一条通知也保留按钮：圆球态能显示条数，鼠标路径不能断在单条上。
        self.toggle.setVisible(True)
        self.toggle.update()
        self.fit_content()
        if self.isHidden():
            self.show()
            self.pet.anchor(self)
            self.pet.pin()
            # macOS 非激活时 Qt 的 tracking area 不投递鼠标进出，hover 按钮
            # 要等点击激活应用才出现；换成 ActiveAlways 才能直接悬浮显示。
            native.track_hover(self)

    def render_ball(self, cards):
        """只留一颗带数字的圆球，颜色跟着整体状态走。"""
        if self.editor:
            # 行会被销毁，编辑器先挂回 content，否则下次追问会摸到已删除的父对象。
            self.editor.hide()
            self.editor.setParent(self.content, Qt.Widget)
        for key in list(self.widgets):
            row = self.widgets.pop(key)
            self.rows.removeWidget(row)
            row.hide()
            row.deleteLater()
        self.deck.hide()
        self.toggle.hide()
        self.ball.set_state(self.summary_tone(cards), len(cards))
        self.ball.show()
        side = self.ball.sizeHint().width()
        self.setFixedSize(side + 2, side + 2)
        self.pet.anchor(self)
        if self.isHidden():
            self.show()
            self.pet.anchor(self)
            self.pet.pin()
            native.track_hover(self)

    def showEvent(self, event):
        super().showEvent(event)
        self.expire_timer.start()

    def hideEvent(self, event):
        super().hideEvent(event)
        self.expire_timer.stop()
        self._clear_feedback()

    def expire_cards(self):
        if self.pet.activity.expire_cards():
            self.refresh()

    def eventFilter(self, obj, event):
        # 追问、附件和审批可在活动推送之后改变行高。
        if obj is self.content and event.type() == QEvent.LayoutRequest and self.isVisible():
            self.fit_content()
        return super().eventFilter(obj, event)

    def fit_content(self):
        area = self.pet.screen_area()
        if self.mode == "ball":
            return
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
        if not self.feedback.isHidden():
            footer += self.feedback.heightForWidth(width) + self.layout_box.spacing()
        self.setFixedHeight(min(height + footer + 2, max(80, area.height() // 2)))
        self.pet.anchor(self)
