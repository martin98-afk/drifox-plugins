# -*- coding: utf-8 -*-
"""聊天区控件：头像、消息气泡、时间分隔、胶囊输入条、成员行。"""

from __future__ import annotations

from typing import Callable, Optional

from PyQt5.QtCore import QPoint, QSize, Qt, QTimer, pyqtSignal
from PyQt5.QtGui import QFontMetrics, QIcon, QPainter, QPainterPath, QPixmap, QTextCursor
from PyQt5.QtWidgets import (
    QApplication,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPlainTextEdit,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from .theme import Theme, avatar_color, emoji_qss, from_ctx, mention_qss, rgba


def _elide_time(ts: str) -> str:
    text = (ts or "").strip()
    if "T" in text:
        date, _, clock = text.partition("T")
        return f"{date[5:]} {clock[:5]}" if len(date) >= 10 else clock[:5]
    return text


def _human_time(ts: str) -> str:
    text = (ts or "").strip()
    if "T" in text:
        date, _, clock = text.partition("T")
        return f"{date[5:]} {clock[:5]}"
    return text


def _circular_pixmap(pixmap: QPixmap, size: int) -> QPixmap:
    scaled = pixmap.scaled(
        size, size, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation
    )
    out = QPixmap(size, size)
    out.fill(Qt.transparent)
    painter = QPainter(out)
    painter.setRenderHint(QPainter.Antialiasing, True)
    path = QPainterPath()
    path.addEllipse(0, 0, size, size)
    painter.setClipPath(path)
    painter.drawPixmap(
        (size - scaled.width()) // 2, (size - scaled.height()) // 2, scaled
    )
    painter.end()
    return out


class Avatar(QLabel):
    def __init__(
        self,
        name: str,
        size: int = 34,
        image_path: str = "",
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.setFixedSize(size, size)
        self.setAlignment(Qt.AlignCenter)
        if image_path:
            pixmap = QIcon(str(image_path)).pixmap(size, size)
            if not pixmap.isNull():
                self.setPixmap(_circular_pixmap(pixmap, size))
                self.setStyleSheet("QLabel { background: transparent; }")
                return
        label = (name or "?").strip()[:1].upper()
        self.setText(label)
        color = avatar_color(name)
        self.setStyleSheet(
            "QLabel {"
            f"background: {color};"
            "color: #ffffff;"
            f"border-radius: {size // 2}px;"
            f"font-size: {max(11, size // 2)}px;"
            "font-weight: 600;"
            "}"
        )


class TimeDivider(QLabel):
    def __init__(self, ts: str, parent: Optional[QWidget] = None):
        super().__init__(_human_time(ts), parent)
        self.setObjectName("gcTime")
        self.setAlignment(Qt.AlignCenter)


class MessageBubble(QWidget):
    """一条频道消息。role=user 右对齐，role=agent 左对齐。"""

    def __init__(
        self,
        name: str,
        text: str,
        ts: str = "",
        is_user: bool = False,
        is_error: bool = False,
        avatar_path: str = "",
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self._name = name
        self._text = text
        self._ts = ts
        self._is_user = is_user
        self._is_error = is_error
        self._avatar_path = avatar_path
        self._build()

    def _build(self) -> None:
        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 2, 0, 2)
        outer.setSpacing(8)

        bubble = QFrame(self)
        bubble.setObjectName(
            "gcBubbleError"
            if self._is_error
            else ("gcBubbleUser" if self._is_user else "gcBubbleAgent")
        )
        bubble.setMaximumWidth(660)
        bubble.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Minimum)
        inner = QVBoxLayout(bubble)
        inner.setContentsMargins(12, 7, 12, 8)
        inner.setSpacing(2)

        if not self._is_user:
            meta = QHBoxLayout()
            meta.setContentsMargins(0, 0, 0, 0)
            meta.setSpacing(8)
            name_label = QLabel(self._name or "成员", bubble)
            name_label.setObjectName("gcMsgName")
            meta.addWidget(name_label)
            meta.addStretch()
            inner.addLayout(meta)

        text_label = QLabel(self._text or "", bubble)
        text_label.setObjectName("gcMsgTextError" if self._is_error else "gcMsgText")
        text_label.setWordWrap(True)
        text_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        text_label.ensurePolished()
        metrics = QFontMetrics(text_label.font())
        natural = metrics.boundingRect(
            0, 0, 620, 10000, Qt.TextWordWrap, self._text or ""
        ).width()
        text_label.setFixedWidth(max(64, min(620, natural + 6)))
        inner.addWidget(text_label)

        if self._is_user:
            outer.addStretch(1)
            outer.addWidget(bubble, 0, Qt.AlignRight)
        else:
            outer.addWidget(
                Avatar(self._name, 42, image_path=self._avatar_path, parent=self),
                0,
                Qt.AlignTop,
            )
            outer.addWidget(bubble, 0, Qt.AlignLeft)
            outer.addStretch(1)


class TypingBubble(QWidget):
    """成员正在回复的占位气泡（三个点）。"""

    def __init__(self, name: str, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._dots = 0
        self._timer = QTimer(self)
        self._timer.setInterval(380)
        self._timer.timeout.connect(self._tick)

        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 2, 0, 2)
        outer.setSpacing(8)

        bubble = QFrame(self)
        bubble.setObjectName("gcBubbleAgent")
        inner = QVBoxLayout(bubble)
        inner.setContentsMargins(12, 7, 12, 8)
        inner.setSpacing(2)
        name_label = QLabel(name, bubble)
        name_label.setObjectName("gcMsgName")
        inner.addWidget(name_label)
        self._label = QLabel("·", bubble)
        self._label.setObjectName("gcTyping")
        inner.addWidget(self._label)

        outer.addWidget(Avatar(name, 42, self), 0, Qt.AlignTop)
        outer.addWidget(bubble, 0, Qt.AlignLeft)
        outer.addStretch(1)
        self._timer.start()

    def _tick(self) -> None:
        self._dots = (self._dots + 1) % 4
        self._label.setText("·" * (self._dots + 1))

    def stop(self) -> None:
        self._timer.stop()


class _MentionItem(QWidget):
    def __init__(self, member, theme: Theme, parent: Optional[QWidget] = None):
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(6, 4, 6, 4)
        layout.setSpacing(8)
        name = member.display_name()
        layout.addWidget(Avatar(name, 30, image_path=member.avatar or "", parent=self))
        col = QVBoxLayout()
        col.setSpacing(0)
        self._theme = theme
        self._selected = False
        self._name_label = QLabel(name, self)
        self._name_label.setObjectName("gcMentionItemName")
        source = getattr(member, "source", "agent") or "agent"
        kind = {
            "assistant": "助手",
            "assistant_subagent": "助手子代理",
        }.get(source, "智能体")
        self._meta_label = QLabel(f"{kind} · @{name}", self)
        self._meta_label.setObjectName("gcMentionItemMeta")
        col.addWidget(self._name_label)
        col.addWidget(self._meta_label)
        layout.addLayout(col, 1)
        self._paint()

    def _paint(self) -> None:
        theme = self._theme
        ff = theme.font_family.replace("'", "")
        if self._selected:
            name_color = theme.accent_text
            meta_color = rgba(theme.accent_text, 0.75)
        else:
            name_color = theme.text
            meta_color = theme.text_secondary
        self._name_label.setStyleSheet(
            f"color: {name_color}; font-family: '{ff}'; "
            f"font-size: {theme.font_size}px; font-weight: 600;"
        )
        self._meta_label.setStyleSheet(
            f"color: {meta_color}; font-family: '{ff}'; "
            f"font-size: {max(10, theme.font_size - 2)}px;"
        )

    def set_selected(self, selected: bool) -> None:
        if selected == self._selected:
            return
        self._selected = selected
        self._paint()


class MemberPopup(QFrame):
    """输入框上方的成员选择弹层（Qt.Popup，失焦自动关闭）。"""

    selected = pyqtSignal(object)

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent, Qt.Popup | Qt.FramelessWindowHint)
        self.setObjectName("gcMentionPopup")
        # 独立 Popup 窗口不继承主窗口 palette，不设会落到默认深色白字
        self.setPalette(QApplication.palette())
        # 不抢输入框焦点，否则弹层打开后无法继续输入过滤
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.setFocusPolicy(Qt.NoFocus)
        self._theme: Theme = from_ctx({"is_dark": True})
        self.setStyleSheet(mention_qss(self._theme))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.setSpacing(0)
        self.list = QListWidget(self)
        self.list.setObjectName("gcMentionList")
        self.list.setFrameShape(QFrame.NoFrame)
        self.list.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list.itemClicked.connect(lambda _item: self.accept_current())
        self.list.currentRowChanged.connect(self._sync_selection)
        layout.addWidget(self.list)

    def _sync_selection(self, _row: int) -> None:
        current = self.list.currentRow()
        for index in range(self.list.count()):
            widget = self.list.itemWidget(self.list.item(index))
            if isinstance(widget, _MentionItem):
                widget.set_selected(index == current)

    def set_theme(self, theme: Theme) -> None:
        self._theme = theme
        self.setStyleSheet(mention_qss(theme))

    def show_members(self, members, query: str, anchor: QWidget) -> bool:
        self.list.clear()
        needle = (query or "").strip().lower()
        shown = 0
        for member in members:
            name = member.display_name() or ""
            ref = str(getattr(member, "ref", "") or getattr(member, "agent", "") or "")
            if needle and needle not in name.lower() and needle not in ref.lower():
                continue
            item = QListWidgetItem()
            item.setSizeHint(QSize(0, 44))
            item.setData(Qt.UserRole, member)
            self.list.addItem(item)
            self.list.setItemWidget(item, _MentionItem(member, self._theme, self.list))
            shown += 1
        if shown == 0:
            self.hide()
            return False

        width = min(320, max(240, anchor.width()))
        height = min(300, shown * 46 + 18)
        self.setFixedSize(width, height)
        origin = anchor.mapToGlobal(QPoint(0, 0))
        y = origin.y() - height - 6
        if y < 0:
            y = origin.y() + anchor.height() + 6
        self.move(origin.x(), y)
        self.list.setCurrentRow(0)
        self.show()
        anchor.setFocus()
        return True

    def move_selection(self, delta: int) -> None:
        count = self.list.count()
        if count <= 0:
            return
        current = self.list.currentRow()
        self.list.setCurrentRow((current + delta) % count)

    def accept_current(self) -> None:
        item = self.list.currentItem()
        if item is None:
            self.hide()
            return
        member = item.data(Qt.UserRole)
        self.hide()
        if member is not None:
            self.selected.emit(member)


EMOJIS = [
    "😀", "😂", "🥹", "😅", "😊", "😍", "🤔", "😐",
    "😴", "😭", "😡", "👍", "👎", "👏", "🙏", "💪",
    "🎉", "🔥", "✅", "❌", "🍜", "🍚", "☕", "🌙",
    "❤️", "💔", "🤝", "👀", "🤣", "😮", "🫠", "🙃",
]


class EmojiPopup(QFrame):
    """输入框旁的 emoji 面板（Qt.Popup，向上弹出）。"""

    selected = pyqtSignal(str)

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent, Qt.Popup | Qt.FramelessWindowHint)
        self.setObjectName("gcEmojiPopup")
        self.setPalette(QApplication.palette())
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.setFocusPolicy(Qt.NoFocus)
        layout = QGridLayout(self)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.setSpacing(4)
        for index, emoji in enumerate(EMOJIS):
            btn = QPushButton(emoji, self)
            btn.setObjectName("gcEmojiBtn")
            btn.setFixedSize(32, 32)
            btn.setFlat(True)
            btn.clicked.connect(lambda _checked, value=emoji: self._pick(value))
            layout.addWidget(btn, index // 8, index % 8)
        self.setFixedSize(8 * 36 + 12, 4 * 36 + 12)

    def _pick(self, emoji: str) -> None:
        self.hide()
        self.selected.emit(emoji)

    def show_at(self, anchor: QWidget) -> None:
        origin = anchor.mapToGlobal(QPoint(0, 0))
        y = origin.y() - self.height() - 6
        if y < 0:
            y = origin.y() + anchor.height() + 6
        self.move(origin.x(), y)
        self.show()
        anchor.setFocus()


class _InputBox(QPlainTextEdit):
    send_requested = pyqtSignal()

    def __init__(self, owner=None, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._owner = owner

    def keyPressEvent(self, event):  # noqa: N802 - Qt 命名
        if self._owner is not None and self._owner.handle_mention_key(event):
            return
        if event.key() in (Qt.Key_Return, Qt.Key_Enter) and not (
            event.modifiers() & (Qt.ShiftModifier | Qt.ControlModifier | Qt.AltModifier)
        ):
            self.send_requested.emit()
            return
        super().keyPressEvent(event)


class ChatInput(QFrame):
    """底部胶囊输入条：输入区 + 圆形发送按钮 + @ 成员弹层。"""

    send_requested = pyqtSignal()

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setObjectName("gcInputBar")
        self._members = []
        self._theme: Theme = from_ctx({"is_dark": True})
        self._mention_start = -1
        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 4, 6, 4)
        layout.setSpacing(6)

        self.edit = _InputBox(self, self)
        self.edit.setObjectName("gcInput")
        self.edit.setPlaceholderText("发消息…  输入 @ 选择成员")
        self.edit.setFixedHeight(46)
        self.edit.send_requested.connect(self.send_requested)
        self.edit.textChanged.connect(self._on_text_changed)
        layout.addWidget(self.edit, 1)

        self.emoji_btn = QPushButton("☺", self)
        self.emoji_btn.setObjectName("gcEmojiToggle")
        self.emoji_btn.setFixedSize(34, 34)
        self.emoji_btn.setToolTip("表情")
        self.emoji_btn.clicked.connect(self._toggle_emoji)
        layout.addWidget(self.emoji_btn, 0, Qt.AlignBottom)

        self.send_btn = QPushButton("↑", self)
        self.send_btn.setObjectName("gcSendRound")
        self.send_btn.setFixedSize(36, 36)
        self.send_btn.setToolTip("发送")
        self.send_btn.clicked.connect(self.send_requested)
        layout.addWidget(self.send_btn, 0, Qt.AlignBottom)

        self._popup = MemberPopup(self)
        self._popup.selected.connect(self._insert_member)
        self._emoji_popup = EmojiPopup(self)
        self._emoji_popup.selected.connect(self._insert_emoji)

    def set_members(self, members) -> None:
        self._members = list(members or [])

    def set_theme(self, theme: Theme) -> None:
        self._theme = theme
        self._popup.set_theme(theme)
        self._emoji_popup.setStyleSheet(emoji_qss(theme))

    def text(self) -> str:
        return self.edit.toPlainText().strip()

    def clear(self) -> None:
        self.edit.clear()

    def set_busy(self, busy: bool) -> None:
        self.edit.setEnabled(not busy)
        self.send_btn.setEnabled(not busy)
        self.send_btn.setText("…" if busy else "↑")

    def _mention_context(self):
        cursor = self.edit.textCursor()
        pos = cursor.position()
        prefix = self.edit.toPlainText()[:pos]
        index = prefix.rfind("@")
        if index < 0:
            return None
        if index > 0 and not prefix[index - 1].isspace():
            return None
        token = prefix[index + 1 :]
        if any(ch.isspace() for ch in token):
            return None
        return index, token

    def _on_text_changed(self) -> None:
        if not self._members:
            self._popup.hide()
            return
        context = self._mention_context()
        if context is None:
            self._popup.hide()
            return
        start, query = context
        self._mention_start = start
        self._popup.set_theme(self._theme)
        self._popup.show_members(self._members, query, self.edit)

    def _toggle_emoji(self) -> None:
        if self._emoji_popup.isVisible():
            self._emoji_popup.hide()
            return
        self._emoji_popup.setStyleSheet(emoji_qss(self._theme))
        self._emoji_popup.show_at(self.emoji_btn)

    def _insert_emoji(self, emoji: str) -> None:
        cursor = self.edit.textCursor()
        cursor.insertText(emoji)
        self.edit.setTextCursor(cursor)
        self.edit.setFocus()

    def _insert_member(self, member) -> None:
        cursor = self.edit.textCursor()
        end = cursor.position()
        text = self.edit.toPlainText()
        start = self._mention_start
        if start < 0 or start > end or start > len(text):
            return
        cursor.setPosition(start)
        cursor.setPosition(end, QTextCursor.KeepAnchor)
        cursor.insertText(f"@{member.display_name()} ")
        self.edit.setTextCursor(cursor)
        self.edit.setFocus()

    def handle_mention_key(self, event) -> bool:
        if not self._popup.isVisible():
            return False
        key = event.key()
        if key == Qt.Key_Down:
            self._popup.move_selection(1)
            return True
        if key == Qt.Key_Up:
            self._popup.move_selection(-1)
            return True
        if key in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Tab):
            self._popup.accept_current()
            return True
        if key == Qt.Key_Escape:
            self._popup.hide()
            return True
        return False


class MemberLine(QWidget):
    """右侧频道信息抽屉里的一行成员。"""

    def __init__(
        self,
        agent: str,
        name: str,
        model_label: str,
        on_model: Callable[[], None],
        on_remove: Callable[[], None],
        avatar: str = "",
        avatar_size: int = 30,
        remove_size: int = 22,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.setObjectName("gcMemberLine")
        self.setAttribute(Qt.WA_StyledBackground, True)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.setSpacing(8)
        layout.addWidget(
            Avatar(name, avatar_size, image_path=avatar, parent=self), 0, Qt.AlignVCenter
        )

        text = QVBoxLayout()
        text.setSpacing(max(2, avatar_size // 12))
        name_label = QLabel(name, self)
        name_label.setObjectName("gcMemberLineName")
        text.addWidget(name_label)
        model_btn = QPushButton(model_label or "默认模型", self)
        model_btn.setObjectName("gcMemberLineModel")
        model_btn.setToolTip("为这个成员指定模型")
        model_btn.clicked.connect(lambda _checked=False: on_model())
        text.addWidget(model_btn, 0, Qt.AlignLeft)
        layout.addLayout(text, 1)

        remove = QPushButton("×", self)
        remove.setObjectName("gcMemberRemove")
        remove.setFixedSize(remove_size, remove_size)
        remove.setToolTip("移出频道")
        remove.clicked.connect(lambda _checked=False: on_remove())
        layout.addWidget(remove, 0, Qt.AlignTop)
