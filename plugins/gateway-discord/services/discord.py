# -*- coding: utf-8 -*-
"""
Discord 平台适配器（社区插件，万物即插件 Phase E）

使用 discord.py 库进行消息收发。

本文件原位于 app/gateway/adapters/discord.py（E2 Task 5 迁入）。
适配器实现保持原状（SDK 延迟导入纪律：模块顶层不 eager import 平台 SDK）。
"""

from __future__ import annotations

import asyncio
import os as _os


# 依赖注入已由宿主统一接管：PluginManager 扫描时注入 deps/ 与 deps/<platform>/
# （平台目录优先，见 app/plugins/deps_loader.py），插件组件不再自理 sys.path。
from typing import Any, Dict, List, Optional

from loguru import logger

from drifox_zero.sdk import BasePlatformAdapter, MessageEvent, MessageType, SendResult

MAX_INBOUND_IMAGES = 10


def _cache_dir():
    """入站图片缓存目录：优先宿主 get_cache_dir，缺失时退回默认数据目录。"""
    try:
        from drifox_zero.sdk import get_cache_dir

        return get_cache_dir("discord")
    except Exception:
        from pathlib import Path

        fallback = Path.home() / ".drifox" / "gateway" / "cache" / "discord"
        fallback.mkdir(parents=True, exist_ok=True)
        return fallback

# 延迟导入
DISCORD_AVAILABLE = False


def check_discord_requirements() -> bool:
    """检查 Discord 依赖是否可用"""
    global DISCORD_AVAILABLE
    if DISCORD_AVAILABLE:
        return True
    try:
        import discord

        DISCORD_AVAILABLE = True
        return True
    except ImportError:
        logger.error("[Discord] discord.py not installed. Run: pip install discord.py")
        return False


class DiscordAdapter(BasePlatformAdapter):
    """
    Discord 机器人适配器

    支持：
    - 私聊和服务器频道
    - 线程 (Threads)
    - 媒体消息
    - Slash Commands
    """

    platform_id = "discord"
    name = "Discord"
    MAX_MESSAGE_LENGTH = 2000  # Discord 消息长度限制

    @property
    def account_key(self) -> str:
        """供宿主隔离机器人路由，不传递原始凭据。"""
        import hashlib

        value = str(self._token or "")
        value = value.partition(".")[0]
        return hashlib.sha256(value.encode()).hexdigest() if value else ""

    def __init__(self, config=None, capture=None) -> None:
        super().__init__()
        self._capture = capture
        self._read_config = config or _config
        cfg = self._read_config()
        self._token = cfg["token"]
        self._client = None
        self._client_task = None
        self._guilds = {}

        # 群组触发配置
        self._require_mention = cfg["require_mention"]

        # 流式回复状态：chat_id -> {channel, message, last_edit, last_text}
        self._stream_states: Dict[str, Dict[str, Any]] = {}

    async def connect(self) -> bool:
        """连接到 Discord"""
        if not check_discord_requirements():
            logger.error("[Discord] Dependencies not available")
            self._last_error = "依赖不可用"
            return False

        if not self._token:
            logger.error("[Discord] No bot token configured")
            self._last_error = "未配置 Bot Token"
            return False

        try:
            import discord
            from discord import Intents

            # 创建意图
            intents = Intents.default()
            intents.message_content = True  # 需要开启 Message Content Intent
            intents.guilds = True
            intents.messages = True

            # 创建客户端
            client = self._client = discord.Client(intents=intents)

            # 注册事件
            @self._client.event
            async def on_message(message):
                await self._handle_message(message)

            @self._client.event
            async def on_ready():
                if self._client is client:
                    self._last_error = None
                    self._connected = True
                    ready.set()

            # start() 在整个登录期持续运行。READY 到达就通知宿主，不能等到断线才返回。
            ready = asyncio.Event()
            self._client_task = asyncio.create_task(self._run_client(self._client, ready))
            await asyncio.wait_for(ready.wait(), timeout=45)
            if self._connected:
                return True
        except asyncio.CancelledError:
            await self.disconnect()
            raise
        except asyncio.TimeoutError:
            self._last_error = "Discord 登录超时，请检查网络和机器人权限"
        except Exception as exc:
            self._last_error = f"Discord 初始化失败（{type(exc).__name__}），请检查插件依赖"
        await self.disconnect()
        return False

    async def _run_client(self, client, ready: asyncio.Event) -> None:
        try:
            await client.start(self._token)
            if self._client is client:
                self._last_error = "Discord 连接已结束，请重新连接"
        except Exception as exc:
            if self._client is client:
                reason = type(exc).__name__
                self._last_error = {
                    "LoginFailure": "Discord 登录失败，请重新检查 Bot Token",
                    "PrivilegedIntentsRequired": "请在 Discord 机器人设置中开启 Message Content Intent",
                }.get(reason, f"Discord 连接失败（{reason}），请检查网络后重试")
                logger.warning("[Discord] {}", self._last_error)
        finally:
            if self._client is client:
                self._connected = False
                self._running = False
            ready.set()

    async def _handle_message(self, message):
        """处理收到的消息"""
        import discord  # 局部导入：模块顶层不 eager import 平台 SDK

        # 忽略机器人消息
        if message.author.bot:
            return

        # 忽略系统消息
        if message.type not in (
            None,
            discord.MessageType.default,
            discord.MessageType.reply,
        ):
            return

        # 群消息先留档（含没 @机器人 的），被叫住时才有前文可参考
        if getattr(message.channel, "guild", None) is not None:
            self._capture_group_message(message)

        # 检查是否需要 @ 机器人
        if self._require_mention and not self._bot_mentioned(message):
            return

        # 确定消息类型
        if message.content and message.content.startswith("/"):
            msg_type = MessageType.COMMAND
        elif message.attachments:
            if any(a.content_type and a.content_type.startswith("image/") for a in message.attachments):
                msg_type = MessageType.IMAGE
            else:
                msg_type = MessageType.FILE
        else:
            msg_type = MessageType.TEXT

        # 构建事件
        event = self._build_message_event(message, msg_type)
        await self._attach_inbound_media(event, message)
        await self.handle_message(event)

    def _capture_group_message(self, message) -> None:
        """群消息留档到宿主存档（失败不影响消息处理）。"""
        try:
            if self._capture is None:
                return

            scoped = getattr(self._capture, "supports_account_key", False) is True
            self._capture(
                "discord",
                str(message.channel.id),
                text=message.content or "",
                user_id=str(message.author.id),
                user_name=message.author.display_name or message.author.name,
                message_id=str(message.id),
                chat_type="group",
                **({"account_key": self.account_key} if scoped else {}),
            )
        except Exception as e:
            logger.debug(f"[Discord] 群消息留档失败: {e}")

    def _bot_mentioned(self, message) -> bool:
        """检查消息是否 @ 机器人"""
        if not self._client or not self._client.user:
            return True  # 没有用户信息，默认处理

        # 检查是否直接回复机器人
        if message.reference:
            replied_msg = message.reference.cached_message
            if replied_msg and replied_msg.author.id == self._client.user.id:
                return True

        # 检查内容是否包含机器人 mention
        if hasattr(message, "mentions") and self._client.user in message.mentions:
            return True

        # 平台 SDK 只在接收消息时加载。
        import discord

        if isinstance(message.channel, discord.DMChannel):
            return True

        return False

    async def _attach_inbound_media(self, event: MessageEvent, message) -> None:
        """把附件下载到本地缓存（宿主只认本地文件，不接受远端 URL）。"""
        paths, kinds = [], []
        for attachment in message.attachments[:MAX_INBOUND_IMAGES]:
            is_image = (getattr(attachment, "content_type", "") or "").startswith("image/")
            try:
                filename = getattr(attachment, "filename", "") or ""
                suffix = _os.path.splitext(filename)[1] or (".png" if is_image else ".bin")
                target = _cache_dir() / f"{getattr(attachment, 'id', 'file')}{suffix}"
                if not target.exists():
                    await attachment.save(target)
                paths.append(str(target))
                kinds.append("image" if is_image else "file")
            except Exception as e:
                logger.warning("[Discord] 入站附件下载失败: {}", e)
        if paths:
            event.media_urls = paths
            event.media_types = kinds

    def _build_message_event(self, message, msg_type: MessageType) -> MessageEvent:
        """构建消息事件"""
        import discord

        # 媒体由 _attach_inbound_media 下载后填本地路径（远端 URL 宿主无法使用）
        media_urls = []
        media_types = []

        # 用户名
        user_name = message.author.display_name or message.author.name

        return MessageEvent(
            text=message.content or "",
            message_type=msg_type,
            message_id=str(message.id),
            chat_id=str(message.channel.id),
            user_id=str(message.author.id),
            user_name=user_name,
            platform="discord",
            chat_type="dm" if isinstance(message.channel, discord.DMChannel) else "group",
            media_urls=media_urls,
            media_types=media_types,
            metadata={
                "guild_id": str(message.guild.id) if message.guild else "",
                "channel_name": getattr(message.channel, "name", "") or "",
            },
        )

    async def disconnect(self) -> None:
        """断开连接"""
        client, self._client = self._client, None
        task, self._client_task = self._client_task, None
        self._connected = False
        self._stream_states.clear()
        if client:
            try:
                await client.close()
            except Exception as exc:
                logger.warning("[Discord] 关闭客户端失败（{}）", type(exc).__name__)
        if task and task is not asyncio.current_task():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    async def send(
        self,
        chat_id: str,
        content: str,
        reply_to: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> SendResult:
        """发送消息"""
        if not self._client:
            return SendResult(success=False, error="Not connected")

        try:
            channel = self._client.get_channel(int(chat_id))
            if not channel:
                return SendResult(success=False, error=f"Channel {chat_id} not found")

            # 分割长消息
            if len(content) > self.MAX_MESSAGE_LENGTH:
                chunks = self._split_message(content)
            else:
                chunks = [content]

            message_ids = []

            for chunk in chunks:
                msg = await channel.send(content=chunk)
                message_ids.append(str(msg.id))

            return SendResult(
                success=True,
                message_id=message_ids[0] if message_ids else None,
            )

        except Exception as e:
            logger.error(f"[Discord] Send failed: {e}", exc_info=True)
            return SendResult(success=False, error=str(e))

    def _split_message(self, content: str) -> List[str]:
        """分割消息"""
        if len(content) <= self.MAX_MESSAGE_LENGTH:
            return [content]

        chunks = []
        while len(content) > self.MAX_MESSAGE_LENGTH:
            cut = content.rfind("\n", 0, self.MAX_MESSAGE_LENGTH) + 1
            if cut < self.MAX_MESSAGE_LENGTH // 2:
                cut = self.MAX_MESSAGE_LENGTH
            chunks.append(content[:cut])
            content = content[cut:]
        if content:
            chunks.append(content)
        return chunks

    async def send_image(
        self,
        chat_id: str,
        image_url: str,
        caption: Optional[str] = None,
        reply_to: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> SendResult:
        """发送图片"""
        if not self._client:
            return SendResult(success=False, error="Not connected")

        try:
            import discord

            channel = self._client.get_channel(int(chat_id))
            if not channel:
                return SendResult(success=False, error=f"Channel {chat_id} not found")

            # Discord embed 格式
            embed = discord.Embed()
            if image_url.startswith("http"):
                embed.set_image(url=image_url)
            else:
                # 本地路径
                embed.set_image(url=f"attachment://{image_url.split('/')[-1]}")

            if caption:
                embed.description = caption

            if image_url.startswith("http"):
                msg = await channel.send(embed=embed)
            else:
                # 本地文件 - 上传为附件
                import discord as dc

                file = dc.File(image_url)
                msg = await channel.send(file=file, embed=embed)

            return SendResult(success=True, message_id=str(msg.id))

        except Exception as e:
            logger.error(f"[Discord] Send image failed: {e}", exc_info=True)
            return SendResult(success=False, error=str(e))

    async def send_file(self, chat_id: str, file_path: str, **kwargs) -> SendResult:
        """发送文件（discord.File 附件上传）"""
        if not self._client:
            return SendResult(success=False, error="Not connected")
        try:
            import discord
            channel = self._client.get_channel(int(chat_id))
            if not channel:
                return SendResult(success=False, error=f"Channel {chat_id} not found")
            msg = await channel.send(file=discord.File(file_path))
            return SendResult(success=True, message_id=str(msg.id))
        except Exception as e:
            logger.error(f"[Discord] Send file failed: {e}", exc_info=True)
            return SendResult(success=False, error=str(e))

    async def send_typing(self, chat_id: str, metadata: Optional[Dict[str, Any]] = None) -> None:
        """发送 typing 状态"""
        if self._client:
            try:
                channel = self._client.get_channel(int(chat_id))
                if channel:
                    async with channel.typing():
                        pass
            except Exception:
                pass  # Typing failures are non-fatal

    # ── 流式回复（编辑占位消息，对齐 dsh-im editable-message-stream） ──

    _STREAM_EDIT_INTERVAL = 1.1  # Discord 编辑限流：5 次/5 秒

    def supports_streaming(self, chat_id: str) -> bool:
        """Discord 可编辑自发的消息，所有频道都支持打字机式输出。"""
        return self._client is not None

    async def start_stream(self, chat_id: str) -> Optional[str]:
        """发占位消息，返回 stream_key=``dc:<chat_id>:<message_id>``；失败返回 None。"""
        if not self._client:
            return None
        try:
            channel = self._client.get_channel(int(chat_id))
            if not channel:
                return None
            msg = await channel.send(content="💭 正在思考…")
        except Exception as e:
            logger.warning(f"[Discord] start_stream failed: {e}")
            return None
        self._stream_states[str(chat_id)] = {
            "channel": channel,
            "message": msg,
            "last_edit": 0.0,
            "last_text": "💭 正在思考…",
        }
        return f"dc:{chat_id}:{msg.id}"

    async def update_stream(self, stream_key: str, snapshot: str) -> bool:
        """把可见快照写进占位消息；单次失败不致命（finish 会补最终全文）。"""
        state = self._stream_state(stream_key)
        if state is None:
            return False
        import time as _time

        now = _time.monotonic()
        if now - float(state.get("last_edit") or 0.0) < self._STREAM_EDIT_INTERVAL:
            return True  # 让宿主继续推，最终由 finish_stream 收口
        text = (snapshot or "").strip()
        if not text or text == state.get("last_text"):
            return True
        text = text[: self.MAX_MESSAGE_LENGTH]
        try:
            await state["message"].edit(content=text)
        except Exception as e:
            logger.debug(f"[Discord] stream edit skipped: {e}")
            return True  # 单次编辑失败不放弃整条流，最终 finish 兜底
        state["last_edit"] = now
        state["last_text"] = text
        return True

    async def finish_stream(self, stream_key: str, final: str) -> SendResult:
        """写入最终全文，超长分段补发，然后清理流状态。"""
        state = self._stream_state(stream_key)
        if state is None:
            return SendResult(success=False, error="unknown stream")
        chat_id = str(stream_key.split(":", 2)[1])
        last_id = None
        message = state["message"]
        channel = state["channel"]
        try:
            parts = []
            for chunk in self._split_message(final or "（无输出）"):
                while len(chunk) > self.MAX_MESSAGE_LENGTH:
                    parts.append(chunk[: self.MAX_MESSAGE_LENGTH])
                    chunk = chunk[self.MAX_MESSAGE_LENGTH:]
                if chunk:
                    parts.append(chunk)
            await message.edit(content=parts[0])
            last_id = message.id
            for part in parts[1:]:
                msg = await channel.send(content=part)
                last_id = msg.id
            return SendResult(success=True, message_id=str(last_id))
        except Exception as e:
            logger.warning(f"[Discord] finish_stream failed: {e}")
            return SendResult(success=False, message_id=str(last_id) if last_id else None, error=str(e))
        finally:
            if self._stream_states.get(chat_id) is state:
                self._stream_states.pop(chat_id, None)

    def _stream_state(self, stream_key: str) -> Optional[Dict[str, Any]]:
        """解析 ``dc:<chat_id>:<message_id>`` 定位流状态。"""
        if not stream_key or not stream_key.startswith("dc:"):
            return None
        parts = stream_key.split(":", 2)
        if len(parts) != 3:
            return None
        state = self._stream_states.get(parts[1])
        return state if state and str(state["message"].id) == parts[2] else None

    async def get_chat_info(self, chat_id: str) -> Dict[str, Any]:
        """获取聊天信息"""
        if not self._client:
            return {"name": "Unknown", "type": "dm"}

        try:
            import discord

            channel = self._client.get_channel(int(chat_id))
            if channel:
                return {
                    "name": channel.name or str(chat_id),
                    "type": "dm" if isinstance(channel, discord.DMChannel) else "group",
                }
        except Exception as e:
            logger.error(f"[Discord] get_chat_info failed: {e}")

        return {"name": str(chat_id), "type": "dm"}


# IM 注入当前服务实例的配置读写能力。
PLUGIN_NAME = "gateway-discord"


def _config(read=None) -> dict:
    values = (read() if read else {}) or {}
    return {
        "enabled": bool(values.get("enabled")),
        "token": str(values.get("token") or "").strip(),
        "require_mention": bool(values.get("require_mention", True)),
    }


def _validate(cfg: dict) -> tuple:
    if not cfg["token"]:
        return False, "缺少 Bot Token，请在插件设置中填写"
    if any(ch.isspace() for ch in cfg["token"]):
        return False, "Bot Token 中含空格或换行，请在插件设置中填写"
    return True, ""


def definition(read, write, capture=None):
    from drifox_zero.sdk import GatewayPlatformDef

    def config():
        return _config(read)

    def set_enabled(enabled):
        if not write("enabled", bool(enabled)):
            raise RuntimeError("保存平台开关失败")

    return GatewayPlatformDef(
        platform_id="discord",
        display_name="Discord",
        adapter_factory=lambda: DiscordAdapter(config, capture),
        check_requirements=check_discord_requirements,
        is_enabled=lambda: config()["enabled"],
        set_enabled=set_enabled,
        validate=lambda: _validate(config()),
        ui_order=40,
    )
