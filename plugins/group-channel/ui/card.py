# -*- coding: utf-8 -*-
"""群聊频道全屏页：聊天主区 + 右侧频道信息抽屉。

布局对照 HanaAgent：左侧频道导航由宿主标题栏列表承担；本页中间是消息流与
胶囊输入条，右侧抽屉放成员、工具权限、轮次/字数、模型覆写、主动发起与删除。
"""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional

from PyQt5.QtCore import Qt, QTimer, pyqtSignal
from PyQt5.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)
from loguru import logger

from . import runtime, state
from .dialogs import ChannelDialog
from .runner import ChannelRunner
from .store import Channel, Member, Message, get_store
from .theme import Theme, from_ctx
from .widgets import ChatInput, MessageBubble, TimeDivider, TypingBubble

PLUGIN_NAME = "group-channel"
MAX_RENDER_MESSAGES = 200
MAX_CHAIN_DEPTH = 3
MAX_CHAIN_SPEAKERS = 3
REPLY_TIMEOUT_SECONDS = 120.0
PROACTIVE_TICK_MS = 30_000


def _fallback_theme() -> Theme:
    try:
        from qfluentwidgets import isDarkTheme

        dark = bool(isDarkTheme())
    except Exception:  # noqa: BLE001
        dark = True
    return from_ctx({"is_dark": dark})


def _parse_ts(value: str) -> Optional[datetime]:
    try:
        return datetime.fromisoformat((value or "").strip())
    except ValueError:
        return None


def _need_divider(previous: Optional[Message], current: Message) -> bool:
    if previous is None:
        return True
    prev_ts = _parse_ts(previous.ts)
    cur_ts = _parse_ts(current.ts)
    if prev_ts is None or cur_ts is None:
        return False
    return (cur_ts - prev_ts).total_seconds() > 600 or prev_ts.date() != cur_ts.date()


class ChannelPage(QWidget):
    closed = pyqtSignal()

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setObjectName("gcPage")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self._context_provider: Optional[Callable[[], dict]] = None
        self._theme = _fallback_theme()
        self._store = get_store()
        self._runner: Optional[ChannelRunner] = None
        self._typing: Optional[TypingBubble] = None
        self._channel_id = ""
        self._active_speaker = ""
        self._pending_chain: List[Member] = []
        self._chain_depth = 0
        self._round_member_keys: set = set()
        # 定时器先于 _build 创建：构造期容器可能触发 hideEvent
        self._proactive_timer = QTimer(self)
        self._proactive_timer.setInterval(PROACTIVE_TICK_MS)
        self._proactive_timer.timeout.connect(self._check_proactive)
        self._build()
        state.subscribe(self._on_state_channel)
        state.subscribe_refresh(self._on_channels_changed)

    # ── 宿主接口 ─────────────────────────────────────────
    def set_context_provider(self, provider: Callable[[], dict]) -> None:
        self._context_provider = provider

    def show_card(self) -> None:
        self._apply_theme()
        self._ensure_channel()
        self.setVisible(True)
        self._proactive_timer.start()
        if self._input.edit.isEnabled():
            QTimer.singleShot(0, self._input.edit.setFocus)

    def refresh_style(self) -> None:
        self._apply_theme()

    def showEvent(self, event):  # noqa: N802
        super().showEvent(event)
        timer = getattr(self, "_proactive_timer", None)
        if timer is not None:
            timer.start()

    def hideEvent(self, event):  # noqa: N802
        timer = getattr(self, "_proactive_timer", None)
        if timer is not None:
            timer.stop()
        super().hideEvent(event)

    def _context(self) -> Dict[str, Any]:
        if self._context_provider is None:
            return {}
        try:
            return self._context_provider() or {}
        except Exception as e:  # noqa: BLE001
            logger.debug(f"[{PLUGIN_NAME}] 取上下文失败: {e}")
            return {}

    def _apply_theme(self) -> None:
        self._theme = from_ctx(self._context())
        self.setStyleSheet(self._theme.style())
        self._input.set_theme(self._theme)

    # ── 构建 ─────────────────────────────────────────────
    def _build(self) -> None:
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        main = QWidget(self)
        main_layout = QVBoxLayout(main)
        main_layout.setContentsMargins(22, 16, 22, 12)
        main_layout.setSpacing(10)

        header = QHBoxLayout()
        header.setSpacing(6)
        self._hash = QLabel("#", main)
        self._hash.setObjectName("gcChannelHash")
        self._title = QLabel("群聊频道", main)
        self._title.setObjectName("gcChannelName")
        self._subtitle = QLabel("", main)
        self._subtitle.setObjectName("gcMemberCount")
        header.addWidget(self._hash, 0, Qt.AlignBottom)
        header.addWidget(self._title, 0, Qt.AlignBottom)
        header.addSpacing(8)
        header.addWidget(self._subtitle, 0, Qt.AlignBottom)
        header.addStretch(1)
        self._info_btn = QPushButton("频道信息", main)
        self._info_btn.setObjectName("gcInfoBtn")
        self._info_btn.clicked.connect(self._toggle_panel)
        header.addWidget(self._info_btn, 0, Qt.AlignVCenter)
        main_layout.addLayout(header)

        line = QFrame(main)
        line.setObjectName("gcHeader")
        line.setFixedHeight(1)
        main_layout.addWidget(line)

        self._scroll = QScrollArea(main)
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.NoFrame)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._scroll.setAutoFillBackground(False)
        self._scroll.viewport().setAutoFillBackground(False)
        body = QWidget(self._scroll)
        body.setAutoFillBackground(False)
        self._msg_layout = QVBoxLayout(body)
        self._msg_layout.setContentsMargins(2, 6, 10, 4)
        self._msg_layout.setSpacing(6)
        self._msg_layout.addStretch(1)
        self._scroll.setWidget(body)
        main_layout.addWidget(self._scroll, 1)

        self._empty = QWidget(main)
        empty_layout = QVBoxLayout(self._empty)
        empty_layout.setContentsMargins(0, 0, 0, 0)
        empty_layout.setSpacing(8)
        empty_layout.addStretch(1)
        empty_title = QLabel("还没有频道", self._empty)
        empty_title.setObjectName("gcEmptyTitle")
        empty_title.setAlignment(Qt.AlignCenter)
        empty_text = QLabel(
            "新建一个频道，把几个智能体拉进来，像群聊一样讨论。", self._empty
        )
        empty_text.setObjectName("gcEmptyText")
        empty_text.setAlignment(Qt.AlignCenter)
        empty_text.setWordWrap(True)
        self._empty_new_btn = QPushButton("新建频道", self._empty)
        self._empty_new_btn.setObjectName("gcSend")
        self._empty_new_btn.setFixedWidth(140)
        self._empty_new_btn.clicked.connect(self._create_channel)
        empty_layout.addWidget(empty_title)
        empty_layout.addWidget(empty_text)
        empty_layout.addWidget(self._empty_new_btn, 0, Qt.AlignHCenter)
        empty_layout.addStretch(1)
        main_layout.addWidget(self._empty, 1)

        self._input = ChatInput(main)
        self._input.send_requested.connect(self._send)
        main_layout.addWidget(self._input)

        self._hint = QLabel("Enter 发送，Shift+Enter 换行；@成员名 可指定回复者", main)
        self._hint.setObjectName("gcHint")
        main_layout.addWidget(self._hint)

        root.addWidget(main, 1)

    # ── 频道加载 ─────────────────────────────────────────
    def select_channel(self, channel_id: str) -> None:
        if channel_id == state.current_channel_id():
            self._load_channel(channel_id)
        else:
            state.set_current_channel(channel_id)

    def _on_state_channel(self, channel_id: str) -> None:
        self._stop_runner()
        self._load_channel(channel_id)

    def _on_channels_changed(self) -> None:
        if self._runner is not None:
            return
        current = state.current_channel_id()
        if current and self._store.get_channel(current) is None:
            channels = self._store.list_channels()
            state.set_current_channel(channels[0].id if channels else "")
            return
        self._load_channel(current)

    def _ensure_channel(self) -> None:
        current = state.current_channel_id()
        if current and self._store.get_channel(current) is not None:
            self._load_channel(current)
            return
        channels = self._store.list_channels()
        if channels:
            self.select_channel(channels[0].id)
        else:
            state.set_current_channel("")
            self._load_channel("")

    def _update_header(self, channel: Optional[Channel]) -> None:
        if channel is None:
            self._hash.setVisible(False)
            self._title.setText("群聊频道")
            self._subtitle.setText("")
            self._info_btn.setVisible(False)
            return
        self._hash.setVisible(True)
        self._title.setText(channel.name)
        self._subtitle.setText(f"{len(channel.members)} 位成员")
        self._info_btn.setVisible(True)

    def _load_channel(self, channel_id: str) -> None:
        self._channel_id = channel_id or ""
        channel = self._store.get_channel(self._channel_id) if self._channel_id else None
        if channel is None:
            self._channel_id = ""
            self._update_header(None)
            self._input.set_members([])
            self._input.setEnabled(False)
            self._input.setVisible(False)
            self._hint.setVisible(False)
            self._clear_messages()
            self._scroll.setVisible(False)
            self._empty.setVisible(True)
            return

        self._update_header(channel)
        self._input.set_members(channel.members)
        self._input.setVisible(True)
        self._hint.setVisible(True)
        self._scroll.setVisible(True)
        self._empty.setVisible(False)
        self._render_messages()
        running = self._runner is not None
        self._input.setEnabled(not running)
        self._input.set_busy(running)
        if not running:
            self._hint.setText("Enter 发送，Shift+Enter 换行；@成员名 可指定回复者")

    # ── 消息渲染 ─────────────────────────────────────────
    def _clear_messages(self) -> None:
        self._typing = None
        while self._msg_layout.count():
            item = self._msg_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

    def _render_messages(self) -> None:
        self._clear_messages()
        if not self._channel_id:
            return
        messages = self._store.messages(self._channel_id)
        total = len(messages)
        shown = messages[-MAX_RENDER_MESSAGES:]
        if total > len(shown):
            tip = QLabel(f"仅显示最近 {len(shown)} 条消息（共 {total} 条）", self)
            tip.setObjectName("gcHint")
            tip.setAlignment(Qt.AlignCenter)
            self._msg_layout.addWidget(tip)
        previous: Optional[Message] = None
        for msg in shown:
            if _need_divider(previous, msg):
                self._msg_layout.addWidget(TimeDivider(msg.ts, self))
            self._msg_layout.addWidget(self._bubble_for(msg))
            previous = msg
        self._msg_layout.addStretch(1)
        self._schedule_scroll()

    def _bubble_for(self, msg: Message) -> MessageBubble:
        text = msg.text
        if msg.role == "agent":
            cleaned = re.sub(r"<plan>.*?</plan>\s*", "", text, flags=re.S).strip()
            text = cleaned or text
        return MessageBubble(
            name=msg.speaker(),
            text=text,
            ts=msg.ts,
            is_user=msg.role == "user",
            is_error=bool(msg.error),
            avatar_path=msg.avatar or "",
            parent=self,
        )

    def _append_bubble(self, msg: Message) -> None:
        self._msg_layout.insertWidget(
            max(0, self._msg_layout.count() - 1), self._bubble_for(msg)
        )
        self._schedule_scroll()

    def _schedule_scroll(self) -> None:
        QTimer.singleShot(30, self._scroll_to_bottom)

    def _scroll_to_bottom(self) -> None:
        bar = self._scroll.verticalScrollBar()
        bar.setValue(bar.maximum())

    def _show_typing(self, name: str) -> None:
        self._remove_typing()
        self._typing = TypingBubble(name, self)
        self._msg_layout.insertWidget(max(0, self._msg_layout.count() - 1), self._typing)
        self._schedule_scroll()

    def _remove_typing(self) -> None:
        if self._typing is not None:
            self._typing.stop()
            self._typing.deleteLater()
            self._typing = None

    # ── 发送与回复 ───────────────────────────────────────
    def _send(self) -> None:
        if self._runner is not None:
            self._hint.setText("成员正在回复，稍等…")
            return
        if not self._channel_id:
            return
        channel = self._store.get_channel(self._channel_id)
        if channel is None:
            return
        text = self._input.text()
        if not text:
            return
        self._store.append_message(
            self._channel_id, Message(role="user", name="我", text=text)
        )
        self._pending_chain = []
        self._chain_depth = 0
        self._input.clear()
        self._render_messages()
        self._start_round(channel, user_text=text)

    def _mentioned_members(self, channel: Channel, text: str) -> List[Member]:
        hits: List[Member] = []
        for member in channel.members:
            if (
                f"@{member.display_name()}" in text
                or f"@{member.agent}" in text
                or (member.ref and f"@{member.ref}" in text)
            ):
                hits.append(member)
        return hits

    def _start_round(
        self,
        channel: Channel,
        user_text: str,
        proactive: bool = False,
        only_members: Optional[List[Member]] = None,
        chain: bool = False,
    ) -> None:
        ctx = self._context()
        services = ctx.get("services") or {}
        create = services.get("create_engine_session")
        if not callable(create):
            create = (ctx.get("capabilities") or {}).get("engine.session")
        if not callable(create):
            self._hint.setText("宿主未提供 engine.session，请升级 DriFox 后重试")
            return

        allow_tools_global = runtime.allow_tools()
        tool_mode = channel.tool_mode if allow_tools_global else "off"
        default_spec = runtime.default_model()
        limit = channel.effective_max_rounds()

        base_members = list(only_members) if only_members else list(channel.members)
        mentions = self._mentioned_members(channel, user_text) if not proactive else []
        mention_keys = {item.key() for item in mentions}
        if base_members and not proactive and not chain:
            # 每次发言顺序轮转，避免总是同一成员先开口
            offset = len(self._store.messages(channel.id)) % len(base_members)
            rotated = base_members[offset:] + base_members[:offset]
        else:
            rotated = base_members
        if mentions:
            ordered = mentions + [
                item for item in rotated if item.key() not in mention_keys
            ]
        else:
            ordered = rotated
        # 每个候选成员都有一次自主判断机会；被 @ 的排最前
        members = ordered[: max(1, limit)]
        self._round_member_keys = {item.key() for item in members}

        speakers: List[Dict[str, Any]] = []
        for member in members:
            profile = runtime.member_profile(
                member, services=services, tool_mode=tool_mode
            )
            if profile is None:
                self._store.append_message(
                    channel.id,
                    Message(
                        role="agent",
                        agent=member.agent,
                        name=member.display_name(),
                        text="该成员对应的助手或智能体已不存在，已跳过。",
                        error=True,
                    ),
                )
                continue
            others = "、".join(
                item.display_name()
                for item in channel.members
                if item.key() != member.key()
            )
            system = (
                f"{profile.get('system') or ''}\n\n"
                "你正在一个多智能体群聊频道里，频道里有用户和其他成员。"
                + (f"频道其他成员：{others}。" if others else "")
                + "保持你自己的人格与专长，直接参与讨论。"
                "需要别人补充时可以 @成员名 邀请对方发言，一次最多 @ 两人；不要替别人发言。"
                "如果用户让你组织讨论或征求大家意见，请 @ 至少一位其他成员。"
            )
            spec = (
                member.model
                or channel.model_override
                or default_spec
                or str(profile.get("model") or "")
            )
            speakers.append(
                {
                    "agent": member.agent,
                    "name": member.display_name(),
                    "system": system,
                    "model_cfg": runtime.resolve_model_config(spec) if spec else {},
                    "tools": profile.get("tools") or [],
                    "avatar": profile.get("avatar") or member.avatar or "",
                    "must_reply": member.key() in mention_keys or chain,
                }
            )

        if not speakers:
            self._render_messages()
            self._hint.setText("频道里没有可用的成员，请编辑频道重新选择")
            return

        history = [
            {"name": msg.speaker(), "text": msg.text}
            for msg in self._store.messages(channel.id)[-30:]
        ]
        runner = ChannelRunner(
            channel_name=channel.name,
            speakers=speakers,
            history=history,
            user_text=user_text,
            create_session=create,
            timeout=REPLY_TIMEOUT_SECONDS,
            reply_min_chars=channel.reply_min_chars,
            reply_max_chars=channel.reply_max_chars,
            proactive=proactive,
            max_spoken=min(4, max(1, len(speakers))),
            max_silent=2,
            parent=self,
        )
        runner.member_started.connect(self._on_member_started)
        runner.reply.connect(self._on_reply)
        runner.round_finished.connect(self._on_round_finished)
        self._runner = runner
        self._input.set_busy(True)
        self._hint.setText("成员正在依次回复…")
        runner.start()

    def _on_member_started(self, name: str) -> None:
        if self._runner is None:
            return
        self._active_speaker = name or "成员"
        state.set_active_speaker(self._active_speaker)
        self._show_typing(name or "成员")

    def _on_reply(self, payload: Dict[str, Any]) -> None:
        self._remove_typing()
        if payload.get("pass"):
            return
        if not self._channel_id:
            return
        raw_text = str(payload.get("text") or "")
        # 频道消息里不展示 DriFox 的 <plan> 过程块
        cleaned = re.sub(r"<plan>.*?</plan>\s*", "", raw_text, flags=re.S).strip()
        text = cleaned or raw_text
        message = Message(
            role="agent",
            agent=str(payload.get("agent") or ""),
            name=str(payload.get("name") or ""),
            text=text,
            error=bool(payload.get("error")),
            avatar=str(payload.get("avatar") or ""),
        )
        self._store.append_message(self._channel_id, message)
        self._append_bubble(message)

        channel = self._store.get_channel(self._channel_id)
        if channel is None or self._chain_depth >= MAX_CHAIN_DEPTH:
            return
        speaker = str(payload.get("agent") or "")
        for member in self._mentioned_members(channel, text):
            if member.key() == speaker:
                continue
            # 本轮已经有机会发言的成员不再重复触发
            if member.key() in self._round_member_keys:
                continue
            if all(item.key() != member.key() for item in self._pending_chain):
                self._pending_chain.append(member)
        self._pending_chain = self._pending_chain[:MAX_CHAIN_SPEAKERS]

    def _on_round_finished(self) -> None:
        self._remove_typing()
        runner = self._runner
        self._runner = None
        if runner is not None:
            runner.deleteLater()
        self._active_speaker = ""
        state.set_active_speaker("")
        channel = self._store.get_channel(self._channel_id) if self._channel_id else None
        if (
            channel is not None
            and self._pending_chain
            and self._chain_depth < MAX_CHAIN_DEPTH
        ):
            pending = self._pending_chain
            self._pending_chain = []
            self._chain_depth += 1
            self._start_round(
                channel, user_text="", only_members=pending, chain=True
            )
            return
        self._chain_depth = 0
        self._input.set_busy(False)
        if self._channel_id:
            self._hint.setText("Enter 发送，Shift+Enter 换行；@成员名 可指定回复者")
            state.notify_channels_changed()

    def _stop_runner(self) -> None:
        runner = self._runner
        if runner is None:
            return
        runner.stop()
        runner.wait(3000)
        self._runner = None
        self._remove_typing()
        self._input.set_busy(False)

    # ── 主动发起 ─────────────────────────────────────────
    def _check_proactive(self) -> None:
        if self._runner is not None:
            return
        channel = self._store.get_channel(self._channel_id)
        if channel is None or not channel.proactive_enabled:
            return
        now = datetime.now().replace(microsecond=0)
        next_at = _parse_ts(channel.next_proactive_at)
        if next_at is None:
            next_at = now
            self._store.update_channel(
                channel.id, next_proactive_at=next_at.isoformat()
            )
        if now < next_at:
            return
        if not channel.members:
            return
        messages = self._store.messages(channel.id)
        member = channel.members[len(messages) % len(channel.members)]
        next_time = now.timestamp() + channel.proactive_interval_minutes * 60
        self._store.update_channel(
            channel.id,
            next_proactive_at=datetime.fromtimestamp(next_time).isoformat(timespec="seconds"),
        )
        self._start_round(
            channel, user_text="", proactive=True, only_members=[member]
        )

    def _toggle_panel(self) -> None:
        ctx = self._context()
        if not runtime.toggle_floating_card(
            runtime.INFO_CARD_ID, main_widget=ctx.get("main_widget")
        ):
            self._hint.setText("宿主未提供工作台右侧卡片入口")

    # ── 频道操作 ─────────────────────────────────────────
    def _agents(self) -> List[Dict[str, str]]:
        try:
            return runtime.list_agents()
        except Exception as e:  # noqa: BLE001
            logger.warning(f"[{PLUGIN_NAME}] 枚举智能体失败: {e}")
            return []

    def _create_channel(self) -> None:
        dialog = ChannelDialog(self._theme, self._agents(), None, self)
        if dialog.exec_() != QDialog.Accepted:
            return
        channel = self._store.create_channel(dialog.channel_name(), dialog.selected_members())
        state.set_current_channel(channel.id)
        state.notify_channels_changed()
        self._load_channel(channel.id)

    def _delete_channel(self) -> None:
        channel = self._store.get_channel(self._channel_id)
        if channel is None:
            return
        ret = QMessageBox.question(
            self,
            "删除频道",
            f"确定删除「{channel.name}」及其全部消息？",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if ret != QMessageBox.Yes:
            return
        self._stop_runner()
        self._store.delete_channel(channel.id)
        state.set_current_channel("")
        channels = self._store.list_channels()
        state.set_current_channel(channels[0].id if channels else "")
        state.notify_channels_changed()
        self._load_channel(state.current_channel_id())

    # ── 生命周期 ─────────────────────────────────────────
    def closeEvent(self, event):  # noqa: N802
        timer = getattr(self, "_proactive_timer", None)
        if timer is not None:
            timer.stop()
        self._stop_runner()
        self.closed.emit()
        super().closeEvent(event)

    def deleteLater(self):
        try:
            timer = getattr(self, "_proactive_timer", None)
            if timer is not None:
                timer.stop()
            self._stop_runner()
            if self._typing is not None:
                self._typing.stop()
        except Exception:  # noqa: BLE001
            pass
        super().deleteLater()
