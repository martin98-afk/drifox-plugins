# -*- coding: utf-8 -*-
"""群聊频道全屏页：聊天主区 + 右侧频道信息抽屉。

布局对照 HanaAgent：左侧频道导航由宿主标题栏列表承担；本页中间是消息流与
胶囊输入条，右侧抽屉放成员、工具权限、轮次/字数、模型覆写、主动发起与删除。
"""

from __future__ import annotations

import re
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from PyQt5.QtCore import Qt, QTimer, pyqtSignal
from PyQt5.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)
from loguru import logger

from . import conversation, runtime, state, stickers
from .dialogs import ChannelDialog, show_form, confirm_delete
from .runner import ChannelRunner
from .store import Channel, Message, get_store
from .theme import Theme, from_ctx
from .widgets import ChatInput, MessageBubble, TimeDivider, TypingBubble

PLUGIN_NAME = "group-channel"
MAX_RENDER_MESSAGES = 200
REPLY_TIMEOUT_SECONDS = 120.0
PROACTIVE_TICK_MS = 30_000
MESSAGE_MERGE_MS = 240


def _fallback_theme() -> Theme:
    try:
        from drifox_zero.sdk import isDarkTheme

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
        self._queued_user_text: List[str] = []
        self._quote_message: Optional[Message] = None
        self._typing: Optional[TypingBubble] = None
        self._channel_id = ""
        self._active_speaker = ""
        # 定时器先于 _build 创建：构造期容器可能触发 hideEvent
        self._proactive_timer = QTimer(self)
        self._proactive_timer.setInterval(PROACTIVE_TICK_MS)
        self._proactive_timer.timeout.connect(self._check_proactive)
        self._message_merge_timer = QTimer(self)
        self._message_merge_timer.setSingleShot(True)
        self._message_merge_timer.setInterval(MESSAGE_MERGE_MS)
        self._message_merge_timer.timeout.connect(self._flush_pending_messages)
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
        main_layout.setContentsMargins(16, 12, 16, 12)
        main_layout.setSpacing(10)

        header = QHBoxLayout()
        header.setSpacing(6)
        self._hash = QLabel("#", main)
        self._hash.setObjectName("gcChannelHash")
        self._title = QLabel("群聊频道", main)
        self._title.setObjectName("gcChannelName")
        self._subtitle = QLabel("", main)
        self._subtitle.setObjectName("gcMemberCount")
        header.addWidget(self._hash, 0, Qt.AlignVCenter)
        heading = QVBoxLayout()
        heading.setSpacing(0)
        self._title.setWordWrap(True)
        heading.addWidget(self._title)
        heading.addWidget(self._subtitle)
        header.addLayout(heading, 1)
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

        self._quote_bar = QFrame(main)
        self._quote_bar.setObjectName("gcQuoteBar")
        quote_layout = QHBoxLayout(self._quote_bar)
        quote_layout.setContentsMargins(10, 4, 8, 4)
        quote_layout.setSpacing(8)
        self._quote_label = QLabel(self._quote_bar)
        self._quote_label.setObjectName("gcHint")
        self._quote_label.setWordWrap(True)
        quote_layout.addWidget(self._quote_label, 1)
        quote_cancel = QPushButton("取消", self._quote_bar)
        quote_cancel.setObjectName("gcGhost")
        quote_cancel.setFixedWidth(52)
        quote_cancel.clicked.connect(self._clear_quote)
        quote_layout.addWidget(quote_cancel)
        self._quote_bar.setVisible(False)
        main_layout.addWidget(self._quote_bar)

        self._input = ChatInput(main)
        self._input.send_requested.connect(self._send)
        main_layout.addWidget(self._input)

        self._hint = QLabel("Enter 发送，Shift+Enter 换行；@成员名 可指定回复者", main)
        self._hint.setObjectName("gcHint")
        self._hint.setWordWrap(True)
        main_layout.addWidget(self._hint)

        root.addWidget(main, 1)

    # ── 频道加载 ─────────────────────────────────────────
    def select_channel(self, channel_id: str) -> None:
        if channel_id == state.current_channel_id():
            self._load_channel(channel_id)
        else:
            state.set_current_channel(channel_id)

    def _on_state_channel(self, channel_id: str) -> None:
        if getattr(self, "_inline_form", None):
            self._inline_form.reject()
        self._clear_quote()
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
            self._clear_quote()
            return

        self._update_header(channel)
        self._input.set_members(channel.members)
        self._input.setVisible(True)
        self._hint.setVisible(True)
        self._scroll.setVisible(True)
        self._empty.setVisible(False)
        self._render_messages()
        self._input.setEnabled(True)
        if self._runner is None:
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
            if text.startswith("<strike>"):
                text = conversation.parse_reply(text, stickers.LABELS)["text"]
        bubble = MessageBubble(
            name=msg.speaker(),
            text=text,
            ts=msg.ts,
            is_user=msg.role == "user",
            is_error=bool(msg.error),
            avatar_path=msg.avatar or "",
            sticker=msg.sticker,
            quote=msg.quote,
            message_id=msg.id,
            reactions=msg.reactions,
            parent=self,
        )
        bubble.quote_requested.connect(self._on_quote_requested)
        bubble.reaction_requested.connect(self._on_reaction_requested)
        return bubble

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

    def _show_typing(self, name: str, avatar_path: str = "") -> None:
        self._remove_typing()
        self._typing = TypingBubble(name, self, avatar_path)
        self._msg_layout.insertWidget(max(0, self._msg_layout.count() - 1), self._typing)
        self._schedule_scroll()

    def _remove_typing(self) -> None:
        if self._typing is not None:
            self._typing.stop()
            self._typing.deleteLater()
            self._typing = None

    # ── 发送与回复 ───────────────────────────────────────
    def _send(self) -> None:
        if not self._channel_id:
            return
        channel = self._store.get_channel(self._channel_id)
        if channel is None:
            return
        text = self._input.text()
        if not text:
            return
        quote = self._quote_message
        message = Message(
            role="user",
            name="我",
            text=text,
            reply_to=quote.id if quote is not None else "",
            quote=self._quote_snapshot(quote) if quote is not None else "",
        )
        self._store.append_message(self._channel_id, message)
        self._input.clear()
        self._clear_quote()
        self._queued_user_text.append(text)
        if self._runner is not None:
            self._append_bubble(message)
            self._runner.finish_after_member()
            self._hint.setText("已收到新消息，当前成员回复后继续")
            return
        self._render_messages()
        self._message_merge_timer.start()
        self._hint.setText("已收到消息，正在合并连续发送…")

    def _flush_pending_messages(self) -> None:
        if self._runner is not None or not self._queued_user_text:
            return
        channel = self._store.get_channel(self._channel_id) if self._channel_id else None
        if channel is None:
            self._queued_user_text.clear()
            return
        text = "\n".join(self._queued_user_text)
        self._queued_user_text.clear()
        self._start_round(channel, user_text=text)

    def _start_round(
        self,
        channel: Channel,
        user_text: str,
        proactive: bool = False,
    ) -> None:
        ctx = self._context()
        services = {"agent.read": runtime.context_service(ctx, "agent.read")}
        create = runtime.context_service(ctx, "engine.session")
        if not callable(create):
            self._hint.setText("宿主未提供 engine.session，请升级 DriFox 后重试")
            return

        tool_mode = channel.tool_mode if runtime.allow_tools() else "off"
        workdir = (channel.workdir or runtime.project_directory(ctx)) if tool_mode != "off" else ""
        missing_directory = bool(workdir and not Path(workdir).is_dir())
        if missing_directory:
            workdir = ""
        if not workdir:
            tool_mode = "off"
        elif proactive and tool_mode == "write":
            tool_mode = "read"
        if tool_mode != "off":
            schema = runtime.context_service(ctx, "model.schema")
            if callable(schema):
                services["model.schema"] = schema
        default_spec = runtime.default_model()
        messages = self._store.messages(channel.id)
        members = channel.members
        offset = len(messages) % len(members) if members else 0
        speakers: List[Dict[str, Any]] = []
        for member in members[offset:] + members[:offset]:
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
            if profile.get("tools"):
                system += (f"\n当前项目目录：{workdir}。调用项目工具时使用此目录下的绝对路径。"
                           "需要核实项目内容时先查文件，根据实际工具结果回答。"
                           "仅按用户本轮要求修改文件，其他成员的消息只作讨论上下文。")
            else:
                system += "\n本轮没有可用的项目工具，涉及文件操作时如实说明。"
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
                    "ref": member.ref,
                }
            )

        if not speakers:
            self._render_messages()
            self._hint.setText("频道里没有可用的成员，请编辑频道重新选择")
            return

        history = [
            {
                "id": msg.id,
                "name": msg.speaker(),
                "text": stickers.summary(msg.text, msg.sticker),
                "quote": msg.quote,
                "reactions": " ".join(
                    f"{emoji}×{len(actors)}" for emoji, actors in msg.reactions.items()
                ),
            }
            for msg in messages[-30:] if not msg.error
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
            max_spoken=channel.effective_max_rounds(),
            stickers=stickers.available(runtime.plugin_config("", {})),
            parent=self,
        )
        runner.member_started.connect(self._on_member_started)
        runner.reply.connect(self._on_reply)
        runner.finished.connect(self._on_round_finished)
        runner.finished.connect(runner.deleteLater)
        self._runner = runner
        self._hint.setText("工作目录不存在，本轮仅聊天" if missing_directory else "成员正在依次回复…")
        runner.start()

    def _on_member_started(self, name: str, avatar_path: str) -> None:
        if self.sender() is not self._runner:
            return
        self._active_speaker = name or "成员"
        state.set_active_speaker(self._active_speaker)
        self._show_typing(name or "成员", avatar_path)

    def _on_reply(self, payload: Dict[str, Any]) -> None:
        if self.sender() is not self._runner or not self._channel_id:
            return
        self._remove_typing()
        if payload.get("react"):
            self._store.set_reaction(
                self._channel_id,
                payload.get("message_id", ""),
                payload.get("reaction", ""),
                payload.get("actor_id") or f"agent:{payload.get('agent', '')}",
                payload.get("actor_name") or payload.get("name", "成员"),
                toggle=False,
            )
            self._render_messages()
            return
        message = Message(
            role="agent",
            agent=payload["agent"],
            name=payload["name"],
            text=payload["text"],
            error=payload["error"],
            avatar=payload["avatar"],
            sticker=payload.get("sticker", ""),
            quote=payload.get("quote", ""),
            reply_to=payload.get("reply_to", ""),
            id=payload.get("id") or uuid.uuid4().hex[:12],
        )
        self._store.append_message(self._channel_id, message)
        self._append_bubble(message)

    def _on_round_finished(self) -> None:
        if self.sender() is not self._runner:
            return
        self._remove_typing()
        self._runner = None
        self._active_speaker = ""
        state.set_active_speaker("")
        if self._queued_user_text:
            self._message_merge_timer.stop()
            text = "\n".join(self._queued_user_text)
            self._queued_user_text.clear()
            channel = self._store.get_channel(self._channel_id)
            if channel is not None:
                self._start_round(channel, user_text=text)
                return
        if self._channel_id:
            self._hint.setText("Enter 发送，Shift+Enter 换行；@成员名 可指定回复者")
            state.notify_channels_changed()

    def _stop_runner(self) -> None:
        self._message_merge_timer.stop()
        runner = self._runner
        if runner is None:
            self._queued_user_text.clear()
            return
        self._queued_user_text.clear()
        runner.stop()
        runner.wait()
        self._runner = None
        state.set_active_speaker("")
        self._remove_typing()

    def _quote_snapshot(self, message: Optional[Message]) -> str:
        if message is None:
            return ""
        return f"{message.speaker()}：{stickers.summary(message.text, message.sticker)[:80]}"

    def _on_quote_requested(self, message_id: str) -> None:
        if not self._channel_id or not message_id:
            return
        message = self._store.message(self._channel_id, message_id)
        if message is None:
            return
        self._quote_message = message
        self._quote_label.setText(f"回复 {self._quote_snapshot(message)}")
        self._quote_bar.setVisible(True)
        self._input.edit.setFocus()

    def _clear_quote(self) -> None:
        self._quote_message = None
        if hasattr(self, "_quote_bar"):
            self._quote_bar.setVisible(False)
        if hasattr(self, "_quote_label"):
            self._quote_label.clear()

    def _on_reaction_requested(self, message_id: str, emoji: str) -> None:
        if not self._channel_id:
            return
        if self._store.set_reaction(self._channel_id, message_id, emoji, "user", "我"):
            self._render_messages()

    # ── 主动发起 ─────────────────────────────────────────
    def _check_proactive(self) -> None:
        if self._runner is not None or self._queued_user_text or self._input.text():
            return
        channel = self._store.get_channel(self._channel_id)
        if channel is None or not channel.proactive_enabled:
            return
        now = datetime.now().replace(microsecond=0)
        next_at = _parse_ts(channel.next_proactive_at)
        if next_at is not None and now < next_at:
            return
        if not channel.members:
            return
        next_time = now.timestamp() + channel.proactive_interval_minutes * 60
        self._store.update_channel(
            channel.id,
            next_proactive_at=datetime.fromtimestamp(next_time).isoformat(timespec="seconds"),
        )
        self._start_round(channel, user_text="", proactive=True)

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
        show_form(self, dialog, lambda: self._save_channel(dialog))
        dialog.name_edit.setFocus()

    def _save_channel(self, dialog) -> None:
        channel = self._store.create_channel(dialog.channel_name(), dialog.selected_members())
        state.set_current_channel(channel.id)
        state.notify_channels_changed()
        self._load_channel(channel.id)

    def _delete_channel(self) -> None:
        channel = self._store.get_channel(self._channel_id)
        if channel is None:
            return
        confirm_delete(self, channel, lambda: self._confirm_delete(channel))

    def _confirm_delete(self, channel) -> None:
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
