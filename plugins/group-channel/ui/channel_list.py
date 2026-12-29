# -*- coding: utf-8 -*-
"""标题栏「频道」tab 的配套列表。

样式对照 HanaAgent：顶部标题 + 新建按钮，每行圆角头像、频道名、
最后一条消息摘要与时间。点击只切共享选中态，详情页由宿主 card_id 绑定显示。
"""

from __future__ import annotations

from datetime import date
from typing import Any, Callable, Dict, List, Optional

from PyQt5.QtCore import Qt, QTimer
from PyQt5.QtGui import QKeySequence
from PyQt5.QtWidgets import (
    QLineEdit, QShortcut,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)
from loguru import logger

from . import runtime, state, stickers
from .dialogs import ChannelDialog, show_form
from .store import Channel, get_store
from .theme import Theme, from_ctx

PLUGIN_NAME = "group-channel"
_SUMMARY_LIMIT = 40
_MAX_BASE_FONT = 15


def list_qss(theme: Theme) -> str:
    ff = theme.font_family.replace("'", "")
    fs = theme.font_size
    return f"""
#gcListRoot {{ background: {"#1b1b1b" if theme.is_dark else "#f6f7f8"}; }}
#gcListTitle {{
    color: {theme.text};
    font-size: {fs + 2}px;
    font-weight: 700;
    font-family: '{ff}';
}}
#gcListAdd {{
    background: {theme.bubble_user};
    border: 1px solid transparent;
    border-radius: 8px;
    color: {theme.text};
    font-weight: 600;
    padding: 4px 10px;
    font-family: '{ff}';
    font-size: {fs - 1}px;
}}
#gcListAdd:hover {{
    border-color: {theme.accent};
    color: {theme.accent};
}}
#gcSearch {{
    color: {theme.text};
    background: {theme.card_bg};
    border: 1px solid {theme.border};
    border-radius: 6px;
    padding: 5px;
    font-size: {fs - 1}px;
}}
#gcSearch:focus {{ border-color: {theme.accent}; }}
#gcListScroll {{ background: transparent; border: none; }}
#gcListScroll > QWidget > QWidget {{ background: transparent; }}
#gcRow {{
    background: transparent;
    border-radius: 10px;
}}
#gcRow:hover {{ background: {theme.hover}; }}
#gcRow[selected="true"] {{ background: {theme.bubble_user}; }}
#gcRowAvatar {{
    background: {theme.bubble_user};
    border-radius: 16px;
    color: {theme.text_secondary};
    font-size: {fs + 1}px;
    font-weight: 600;
}}
#gcRowName {{
    color: {theme.text};
    font-size: {fs}px;
    font-weight: 600;
    font-family: '{ff}';
}}
#gcRowMeta {{
    color: {theme.text_secondary};
    font-size: {fs - 3}px;
    font-family: '{ff}';
}}
#gcRowTime {{
    color: {theme.text_secondary};
    font-size: {fs - 3}px;
    font-family: '{ff}';
}}
#gcListEmpty {{
    color: {theme.text_secondary};
    font-size: {fs - 1}px;
    font-family: '{ff}';
}}
"""


def _short_time(value: str) -> str:
    text = (value or "").strip()
    if "T" in text:
        day, _, clock = text.partition("T")
        if day[5:] == date.today().strftime("%m-%d"):
            return clock[:5]
        return day[5:]
    return ""


def _summary(channel: Channel) -> str:
    last = get_store().last_message(channel.id)
    if last is None:
        return "还没有消息"
    text = stickers.summary(last.text, last.sticker).replace("\n", " ").strip()
    if len(text) > _SUMMARY_LIMIT:
        text = text[:_SUMMARY_LIMIT] + "…"
    return f"{last.speaker()}：{text}" if text else "还没有消息"


class _ChannelRow(QFrame):
    def __init__(
        self,
        channel: Channel,
        on_click: Callable[[str], None],
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.setObjectName("gcRow")
        self.setCursor(Qt.PointingHandCursor)
        self._channel_id = channel.id
        self._on_click = on_click
        self.setProperty("selected", "false")

        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 7, 8, 7)
        layout.setSpacing(9)

        avatar = QLabel(channel.name.strip()[:1].upper() or "#", self)
        avatar.setObjectName("gcRowAvatar")
        avatar.setFixedSize(32, 32)
        avatar.setAlignment(Qt.AlignCenter)
        layout.addWidget(avatar, 0, Qt.AlignTop)

        text_col = QVBoxLayout()
        text_col.setSpacing(1)
        self._name_full = channel.name
        self.search_text = " ".join([channel.name, *channel.member_names()]).casefold()
        self._name_label = QLabel(self._name_full, self)
        self._name_label.setObjectName("gcRowName")
        self._name_label.setTextInteractionFlags(Qt.NoTextInteraction)
        self._name_label.setMinimumWidth(0)
        self._name_label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        text_col.addWidget(self._name_label)
        last = get_store().last_message(channel.id)
        self._meta_full = _summary(channel) if last else " · ".join(channel.member_names()) or "还没有消息"
        self._name_label.setTextFormat(Qt.PlainText)
        self._meta_label = QLabel(self._meta_full, self)
        self._meta_label.setObjectName("gcRowMeta")
        self._meta_label.setTextFormat(Qt.PlainText)
        self._meta_label.setTextInteractionFlags(Qt.NoTextInteraction)
        self._meta_label.setWordWrap(False)
        self._meta_label.setMinimumWidth(0)
        self._meta_label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        text_col.addWidget(self._meta_label)
        layout.addLayout(text_col, 1)

        time_label = QLabel(_short_time(last.ts) if last else "", self)
        time_label.setObjectName("gcRowTime")
        time_label.setFixedWidth(36)
        time_label.setAlignment(Qt.AlignRight | Qt.AlignTop)
        layout.addWidget(time_label, 0, Qt.AlignTop)
        QTimer.singleShot(0, self._apply_elide)

    def _apply_elide(self) -> None:
        for label, full in (
            (self._name_label, self._name_full),
            (self._meta_label, self._meta_full),
        ):
            width = label.width()
            if width <= 8:
                continue
            label.setText(label.fontMetrics().elidedText(full, Qt.ElideRight, width))

    def resizeEvent(self, event):  # noqa: N802
        super().resizeEvent(event)
        self._apply_elide()

    def set_selected(self, selected: bool) -> None:
        self.setProperty("selected", "true" if selected else "false")
        self.style().unpolish(self)
        self.style().polish(self)
        self.update()

    def mouseReleaseEvent(self, event):  # noqa: N802
        if event.button() == Qt.LeftButton:
            self._on_click(self._channel_id)
        super().mouseReleaseEvent(event)


class ChannelList(QWidget):
    def __init__(self, parent: QWidget, context: Dict[str, Any]):
        super().__init__(parent)
        self.setAttribute(Qt.WA_StyledBackground, True)
        self._context = context or {}
        self._store = get_store()
        self._theme = self._make_theme()
        self._rows: List[_ChannelRow] = []
        self._build()
        state.subscribe(self._on_state_channel)
        state.subscribe_refresh(self.refresh)

    def _make_theme(self) -> Theme:
        ctx = self._context
        provider = ctx.get("context_provider")
        if callable(provider):
            try:
                ctx = provider() or ctx
            except Exception:  # noqa: BLE001
                pass
        theme = from_ctx(ctx)
        # 侧栏 context 的 font_size 可能是侧边栏大标题基准；列表必须更紧凑，
        # 否则标题/摘要会撑出可视区域
        if theme.font_size > _MAX_BASE_FONT:
            theme.font_size = _MAX_BASE_FONT
        return theme

    def _build(self) -> None:
        self.setStyleSheet(list_qss(self._theme))
        root = QVBoxLayout(self)
        root.setContentsMargins(12, 10, 12, 10)
        root.setSpacing(8)
        self.setObjectName("gcListRoot")

        title = self._title = QLabel("频道", self)
        title.setObjectName("gcListTitle")
        root.addWidget(title)

        self._add_btn = QPushButton("+ 新建频道", self)
        self._add_btn.setObjectName("gcListAdd")
        self._add_btn.setFixedHeight(30)
        self._add_btn.clicked.connect(self._create_channel)
        root.addWidget(self._add_btn)
        self._search = QLineEdit(self)
        self._search.setObjectName("gcSearch")
        self._search.setPlaceholderText("查找频道或成员")
        self._search.setClearButtonEnabled(True)
        self._search.textChanged.connect(self._filter_channels)
        self._search.returnPressed.connect(self._open_match)
        self._escape = QShortcut(QKeySequence(Qt.Key_Escape), self._search)
        self._escape.setContext(Qt.WidgetShortcut)
        self._escape.activated.connect(self._search.clear)
        root.addWidget(self._search)

        # 列表与空态放进堆叠页：无频道时隐藏滚动区不会再让拉伸空间把标题挤到中间
        self._stack = QStackedWidget(self)

        self._list_page = QWidget(self._stack)
        list_layout = QVBoxLayout(self._list_page)
        list_layout.setContentsMargins(0, 0, 0, 0)
        list_layout.setSpacing(0)
        self._scroll = QScrollArea(self._list_page)
        self._scroll.setObjectName("gcListScroll")
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.NoFrame)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        body = QWidget(self._scroll)
        self._body_layout = QVBoxLayout(body)
        self._body_layout.setContentsMargins(0, 2, 2, 0)
        self._body_layout.setSpacing(3)
        self._body_layout.addStretch(1)
        self._scroll.setWidget(body)
        list_layout.addWidget(self._scroll, 1)
        self._stack.addWidget(self._list_page)

        self._empty_page = QWidget(self._stack)
        empty_layout = QVBoxLayout(self._empty_page)
        empty_layout.setContentsMargins(4, 10, 4, 10)
        empty_layout.setSpacing(0)
        self._empty = QLabel("暂无频道，点上方「+ 新建频道」开始", self._empty_page)
        self._empty.setObjectName("gcListEmpty")
        self._empty.setAlignment(Qt.AlignCenter)
        self._empty.setWordWrap(True)
        empty_layout.addWidget(self._empty, 0, Qt.AlignTop)
        empty_layout.addStretch(1)
        self._stack.addWidget(self._empty_page)
        root.addWidget(self._stack, 1)

    def refresh(self) -> None:
        self._theme = self._make_theme()
        self.setStyleSheet(list_qss(self._theme))
        self._rebuild()

    def refresh_style(self) -> None:
        self.refresh()

    def _rebuild(self) -> None:
        current = state.current_channel_id()
        while self._body_layout.count():
            item = self._body_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        self._rows = []

        channels = self._store.list_channels()
        for channel in channels:
            row = _ChannelRow(channel, self._on_row_clicked, self)
            if channel.id == current:
                row.set_selected(True)
            self._rows.append(row)
            self._body_layout.addWidget(row)
        self._body_layout.addStretch(1)
        self._filter_channels()

    def _filter_channels(self):
        words = self._search.text().casefold().split()
        visible = 0
        for row in self._rows:
            match = all(word in row.search_text for word in words)
            row.setVisible(match)
            visible += int(match)
        total = len(self._rows)
        self._title.setText(f"频道  {visible} / {total}" if words else f"频道  {total}")
        self._empty.setText("没有匹配的频道，按 Esc 清除筛选" if self._rows
                            else "暂无频道，点上方「+ 新建频道」开始")
        self._stack.setCurrentWidget(self._list_page if visible else self._empty_page)

    def _open_match(self):
        for row in self._rows:
            if not row.isHidden():
                self._on_row_clicked(row._channel_id)
                self._scroll.ensureWidgetVisible(row)
                return

    def _on_row_clicked(self, channel_id: str) -> None:
        for row in self._rows:
            row.set_selected(row._channel_id == channel_id)
        state.set_current_channel(channel_id)

    def _on_state_channel(self, channel_id: str) -> None:
        for row in self._rows:
            row.set_selected(row._channel_id == channel_id)

    def _agents(self) -> List[Dict[str, str]]:
        try:
            return runtime.list_agents()
        except Exception as e:  # noqa: BLE001
            logger.warning(f"[{PLUGIN_NAME}] 枚举智能体失败: {e}")
            return []

    def _create_channel(self) -> None:
        dialog = ChannelDialog(self._theme, self._agents(), None, self)
        show_form(self, dialog, lambda: self._save_channel(dialog))
        dialog.name_edit.setFocus()

    def _save_channel(self, dialog) -> None:
        channel = self._store.create_channel(dialog.channel_name(), dialog.selected_members())
        self._search.clear()
        self.refresh()
        state.set_current_channel(channel.id)

    def showEvent(self, event):  # noqa: N802
        super().showEvent(event)
        self.refresh()
