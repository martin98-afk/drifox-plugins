# -*- coding: utf-8 -*-
"""频道、成员与消息的本地持久化。

落点：``<app_data>/plugin_data/group-channel/channels.json``。
插件安装目录在升级时会被整体替换，数据不能留在插件目录里。

文件结构::

    {
      "version": 1,
      "channels": [
        {"id": "...", "name": "...", "created_at": "...", "updated_at": "...",
         "members": [{"agent": "build", "name": "Build", "model": ""}]}
      ],
      "messages": {"<channel_id>": [{"id": "...", "role": "user|agent", ...}]}
    }

写入走「临时文件 + os.replace」，避免中途崩溃留下半截 JSON。
"""

from __future__ import annotations

import json
import os
import threading
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional

from loguru import logger

PLUGIN_NAME = "group-channel"
_STORE_FILE = "channels.json"
_MAX_MESSAGES_PER_CHANNEL = 2000
_CHANNEL_SETTING_FIELDS = {
    "workdir",
    "tool_mode",
    "max_rounds",
    "reply_min_chars",
    "reply_max_chars",
    "model_override",
    "proactive_enabled",
    "proactive_interval_minutes",
    "next_proactive_at",
}

_data_root_override: Optional[Path] = None
_lock = threading.RLock()
_shared_store: Optional["ChannelStore"] = None


def set_data_root(path: Optional[Path]) -> None:
    """测试用：把数据根目录指到临时目录。"""
    global _data_root_override, _shared_store
    _data_root_override = Path(path) if path else None
    _shared_store = None


def _app_data_root() -> Path:
    if _data_root_override is not None:
        return _data_root_override
    try:
        from app.plugins.capabilities.resolve import caps_for

        root = caps_for("storage.data_dir")
        if root:
            return Path(str(root)).resolve()
    except Exception as e:  # noqa: BLE001 - 老宿主降级到 ~/.drifox
        logger.debug(f"[{PLUGIN_NAME}] storage.data_dir 不可用: {e}")
    return Path.home() / ".drifox"


def data_dir() -> Path:
    root = _app_data_root() / "plugin_data" / PLUGIN_NAME
    root.mkdir(parents=True, exist_ok=True)
    return root


def _store_path() -> Path:
    return data_dir() / _STORE_FILE


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _new_id() -> str:
    return uuid.uuid4().hex[:12]


@dataclass
class Member:
    # 唯一 key：智能体名 / assistant:<id> / asub:<id>
    agent: str
    name: str = ""
    model: str = ""
    # agent=主程序智能体 / assistant=assistant_hub 助手 / assistant_subagent=助手子代理
    source: str = "agent"
    ref: str = ""  # 来源内 id（智能体名 / 助手 id / 子代理 id）
    avatar: str = ""  # 头像路径快照

    def display_name(self) -> str:
        return self.name or self.agent

    def key(self) -> str:
        return self.agent or self.ref


@dataclass
class Channel:
    id: str = field(default_factory=_new_id)
    name: str = ""
    created_at: str = field(default_factory=_now)
    updated_at: str = field(default_factory=_now)
    members: List[Member] = field(default_factory=list)
    # 留空时继承当前 DriFox 窗口的工作目录。
    workdir: str = ""
    # 群聊设置（对应 HanaAgent 右侧「频道信息」面板）
    tool_mode: str = "off"  # off / read / write
    max_rounds: int = 0  # 一次用户消息最多触发多少条成员回复；0 = 取成员数，最少 3 条、最多 12 条
    reply_min_chars: int = 0
    reply_max_chars: int = 300
    model_override: str = ""  # 频道级模型覆写；成员自己的指定优先
    proactive_enabled: bool = False
    proactive_interval_minutes: int = 30
    next_proactive_at: str = ""

    def member_names(self) -> List[str]:
        return [m.display_name() for m in self.members]

    def effective_max_rounds(self) -> int:
        value = int(self.max_rounds or 0)
        return min(12, value if value > 0 else max(3, len(self.members)))


@dataclass
class Message:
    id: str = field(default_factory=_new_id)
    role: str = "user"  # user / agent / system
    agent: str = ""
    name: str = ""
    text: str = ""
    ts: str = field(default_factory=_now)
    error: bool = False
    avatar: str = ""
    # 模型可选的表情 id。旧数据没有此字段时自动为空。
    sticker: str = ""
    quote: str = ""
    # 被回复消息的稳定 id。quote 保留为快照，兼容旧版数据和已清理的历史消息。
    reply_to: str = ""
    # emoji -> actor id -> actor display name
    reactions: Dict[str, Dict[str, str]] = field(default_factory=dict)

    def speaker(self) -> str:
        if self.role == "user":
            return self.name or "我"
        return self.name or self.agent or "Agent"


def _member_from_dict(raw: dict) -> Member:
    agent = str(raw.get("agent") or "").strip()
    source = str(raw.get("source") or "agent")
    if source not in ("agent", "assistant", "assistant_subagent"):
        source = "agent"
    return Member(
        agent=agent,
        name=str(raw.get("name") or agent),
        model=str(raw.get("model") or ""),
        source=source,
        ref=str(raw.get("ref") or ""),
        avatar=str(raw.get("avatar") or ""),
    )


def _channel_from_dict(raw: dict) -> Channel:
    tool_mode = str(raw.get("tool_mode") or "off")
    if tool_mode not in ("off", "read", "write"):
        tool_mode = "off"
    return Channel(
        id=str(raw.get("id") or _new_id()),
        name=str(raw.get("name") or "未命名频道"),
        created_at=str(raw.get("created_at") or _now()),
        updated_at=str(raw.get("updated_at") or _now()),
        members=[_member_from_dict(m) for m in raw.get("members") or [] if isinstance(m, dict)],
        workdir=str(raw.get("workdir") or ""),
        tool_mode=tool_mode,
        max_rounds=max(0, int(raw.get("max_rounds") or 0)),
        reply_min_chars=max(0, int(raw.get("reply_min_chars") or 0)),
        reply_max_chars=max(0, int(raw.get("reply_max_chars", 300) or 0)),
        model_override=str(raw.get("model_override") or ""),
        proactive_enabled=bool(raw.get("proactive_enabled")),
        proactive_interval_minutes=max(1, int(raw.get("proactive_interval_minutes") or 30)),
        next_proactive_at=str(raw.get("next_proactive_at") or ""),
    )


def _message_from_dict(raw: dict) -> Message:
    raw_reactions = raw.get("reactions")
    if not isinstance(raw_reactions, dict):
        raw_reactions = {}
    return Message(
        id=str(raw.get("id") or _new_id()),
        role=str(raw.get("role") or "agent"),
        agent=str(raw.get("agent") or ""),
        name=str(raw.get("name") or ""),
        text=str(raw.get("text") or ""),
        ts=str(raw.get("ts") or _now()),
        error=bool(raw.get("error")),
        sticker=str(raw.get("sticker") or ""),
        quote=str(raw.get("quote") or ""),
        reply_to=str(raw.get("reply_to") or ""),
        reactions={
            str(emoji): {
                str(actor): str(name or actor)
                for actor, name in (items.items() if isinstance(items, dict) else [])
            }
            for emoji, items in raw_reactions.items()
            if isinstance(items, dict)
        },
        avatar=str(raw.get("avatar") or ""),
    )


class ChannelStore:
    """单文件存储。所有公开方法自带锁，可跨线程调用。"""

    def __init__(self, path: Optional[Path] = None):
        self._path = Path(path) if path else _store_path()
        self._channels: Dict[str, Channel] = {}
        self._messages: Dict[str, List[Message]] = {}
        self._loaded = False

    # ── 读写 ─────────────────────────────────────────────
    def _load_locked(self) -> None:
        if self._loaded:
            return
        self._loaded = True
        if not self._path.is_file():
            return
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
        except Exception as e:  # noqa: BLE001 - 损坏时备份后重来，别让插件起不来
            logger.warning(f"[{PLUGIN_NAME}] 频道数据损坏，已备份: {e}")
            try:
                self._path.replace(self._path.with_suffix(".json.bak"))
            except OSError:
                pass
            return

        if not isinstance(raw, dict):
            logger.warning(f"[{PLUGIN_NAME}] 频道数据结构非法，按空数据启动")
            return

        for item in raw.get("channels") or []:
            if not isinstance(item, dict):
                continue
            ch = _channel_from_dict(item)
            self._channels[ch.id] = ch
        for cid, items in (raw.get("messages") or {}).items():
            if not isinstance(items, list):
                continue
            self._messages[str(cid)] = [
                _message_from_dict(m) for m in items if isinstance(m, dict)
            ]

    def _save_locked(self) -> None:
        payload = {
            "version": 1,
            "channels": [asdict(c) for c in self._channels.values()],
            "messages": {
                cid: [asdict(m) for m in msgs] for cid, msgs in self._messages.items()
            },
        }
        self._path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self._path.with_suffix(".json.tmp")
        try:
            tmp.write_text(
                json.dumps(payload, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            os.replace(tmp, self._path)
        except Exception as e:  # noqa: BLE001
            logger.error(f"[{PLUGIN_NAME}] 保存频道数据失败: {e}")
            try:
                tmp.unlink(missing_ok=True)
            except OSError:
                pass

    # ── 频道 ─────────────────────────────────────────────
    def list_channels(self) -> List[Channel]:
        with _lock:
            self._load_locked()
            return sorted(
                self._channels.values(), key=lambda c: c.updated_at, reverse=True
            )

    def get_channel(self, channel_id: str) -> Optional[Channel]:
        with _lock:
            self._load_locked()
            return self._channels.get(channel_id)

    def create_channel(self, name: str, members: List[Member]) -> Channel:
        with _lock:
            self._load_locked()
            channel = Channel(name=name.strip() or "未命名频道", members=list(members))
            self._channels[channel.id] = channel
            self._messages.setdefault(channel.id, [])
            self._save_locked()
            return channel

    def update_channel(
        self,
        channel_id: str,
        name: Optional[str] = None,
        members: Optional[List[Member]] = None,
        **settings: Any,
    ) -> Optional[Channel]:
        with _lock:
            self._load_locked()
            channel = self._channels.get(channel_id)
            if channel is None:
                return None
            if name is not None and name.strip():
                channel.name = name.strip()
            if members is not None:
                channel.members = list(members)
            for key, value in settings.items():
                if key not in _CHANNEL_SETTING_FIELDS:
                    continue
                if key == "workdir":
                    channel.workdir = str(value or "").strip()
                elif key == "tool_mode":
                    channel.tool_mode = value if value in ("off", "read", "write") else "off"
                elif key in ("max_rounds", "reply_min_chars", "reply_max_chars"):
                    setattr(channel, key, max(0, int(value or 0)))
                elif key == "proactive_enabled":
                    channel.proactive_enabled = bool(value)
                elif key == "proactive_interval_minutes":
                    channel.proactive_interval_minutes = max(1, int(value or 30))
                elif key == "next_proactive_at":
                    channel.next_proactive_at = str(value or "")
                elif key == "model_override":
                    channel.model_override = str(value or "")
            channel.updated_at = _now()
            self._save_locked()
            return channel

    def delete_channel(self, channel_id: str) -> bool:
        with _lock:
            self._load_locked()
            if channel_id not in self._channels:
                return False
            del self._channels[channel_id]
            self._messages.pop(channel_id, None)
            self._save_locked()
            return True

    def touch_channel(self, channel_id: str) -> None:
        with _lock:
            self._load_locked()
            channel = self._channels.get(channel_id)
            if channel is None:
                return
            channel.updated_at = _now()
            self._save_locked()

    # ── 消息 ─────────────────────────────────────────────
    def messages(self, channel_id: str) -> List[Message]:
        with _lock:
            self._load_locked()
            return list(self._messages.get(channel_id) or [])

    def append_message(self, channel_id: str, message: Message) -> Message:
        with _lock:
            self._load_locked()
            bucket = self._messages.setdefault(channel_id, [])
            bucket.append(message)
            if len(bucket) > _MAX_MESSAGES_PER_CHANNEL:
                del bucket[: len(bucket) - _MAX_MESSAGES_PER_CHANNEL]
            channel = self._channels.get(channel_id)
            if channel is not None:
                channel.updated_at = message.ts
                if channel.proactive_enabled and not message.error:
                    next_at = datetime.now() + timedelta(minutes=channel.proactive_interval_minutes)
                    channel.next_proactive_at = next_at.isoformat(timespec="seconds")
            self._save_locked()
            return message

    def clear_messages(self, channel_id: str) -> None:
        with _lock:
            self._load_locked()
            self._messages[channel_id] = []
            self._save_locked()

    def last_message(self, channel_id: str) -> Optional[Message]:
        msgs = self.messages(channel_id)
        return msgs[-1] if msgs else None

    def message(self, channel_id: str, message_id: str) -> Optional[Message]:
        """按频道和稳定 id 取消息，避免同文或同名消息引用错目标。"""
        if not message_id:
            return None
        with _lock:
            self._load_locked()
            return next(
                (item for item in self._messages.get(channel_id, []) if item.id == message_id),
                None,
            )

    def set_reaction(
        self,
        channel_id: str,
        message_id: str,
        emoji: str,
        actor_id: str,
        actor_name: str = "",
        toggle: bool = True,
    ) -> bool:
        """给当前频道的消息增加或切换一个反应，返回消息是否存在。"""
        emoji = str(emoji or "").strip()
        actor_id = str(actor_id or "").strip()
        if not emoji or not actor_id:
            return False
        with _lock:
            self._load_locked()
            target = next(
                (item for item in self._messages.get(channel_id, []) if item.id == message_id),
                None,
            )
            if target is None:
                return False
            bucket = target.reactions.setdefault(emoji, {})
            if toggle and actor_id in bucket:
                del bucket[actor_id]
                if not bucket:
                    target.reactions.pop(emoji, None)
            else:
                bucket[actor_id] = str(actor_name or actor_id)
            self._save_locked()
            return True


def get_store() -> ChannelStore:
    """进程内共享实例：标题栏列表与聊天页看到同一份频道数据。"""
    global _shared_store
    with _lock:
        if _shared_store is None:
            _shared_store = ChannelStore()
        return _shared_store
