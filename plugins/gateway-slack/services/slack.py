# -*- coding: utf-8 -*-
"""
Slack 平台适配器（社区插件，万物即插件 Phase E）

使用 Slack Web API 进行消息收发。

本文件原位于 app/gateway/adapters/extra.py（E2 Task 5 迁入）。
适配器实现保持原状（SDK 延迟导入纪律：模块顶层不 eager import 平台 SDK）。
"""

from __future__ import annotations


import asyncio
from contextvars import ContextVar
import os
import sys
from typing import Any, Dict, List, Optional

from loguru import logger

from drifox_zero.sdk import BasePlatformAdapter, MessageEvent, MessageType, SendResult

_reply = ContextVar("slack_reply", default=None)


# ── 插件自包含依赖注入：优先加载本插件 deps/ 目录 ────────────────
# 平台 SDK（slack-sdk 及传递依赖）vendor 到插件根 deps/（即 services/ 的上一级）：
# 本插件为社区插件，依赖自包含于 <plugin>/deps/；顶层只注入路径，SDK 本体仍在
# 函数内延迟导入。注意：__file__ 在 services/ 内，需 .. 回退到插件根再进 deps。
_deps = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', 'deps'))
if _deps not in sys.path:
    sys.path.insert(0, _deps)


class SlackAdapter(BasePlatformAdapter):
    """
    Slack 适配器

    使用 Slack WebSocket 模式进行消息收发。
    """

    platform_id = "slack"
    name = "Slack"
    MAX_MESSAGE_LENGTH = 4000

    @property
    def account_key(self) -> str:
        """供宿主隔离机器人路由，不传递原始凭据。"""
        import hashlib

        value = str(getattr(self, "_bot_user", "") or self._bot_token or "")
        return hashlib.sha256(value.encode()).hexdigest() if value else ""

    def __init__(self, config=None) -> None:
        super().__init__()
        self._read_config = config or _config
        cfg = self._read_config()
        self._bot_token = cfg["bot_token"] or os.getenv("SLACK_BOT_TOKEN")
        self._app_token = cfg["app_token"] or os.getenv("SLACK_APP_TOKEN")
        self._client = None
        self._socket = None
        self._incoming = set()
        # 流式状态：chat_id -> {ts, last_edit, last_text}
        self._stream_states: Dict[str, Dict[str, Any]] = {}

    async def connect(self) -> bool:
        """连接到 Slack"""
        if self._socket or self._client:
            await self.disconnect()
        if not self._bot_token:
            logger.error("[Slack] bot_token is required")
            return False

        try:
            from slack_sdk import WebClient

            # 创建 Web API 客户端
            client = WebClient(token=self._bot_token)

            # 验证 token
            identity = await asyncio.to_thread(client.auth_test)
            self._client = client
            if self._app_token:
                from slack_sdk.socket_mode import SocketModeClient
                from slack_sdk.socket_mode.response import SocketModeResponse

                loop = asyncio.get_running_loop()
                socket = SocketModeClient(app_token=self._app_token, web_client=client)
                self._socket = socket
                self._bot_user = identity.get("user_id", "")

                def listen(sender, request):
                    if sender is not self._socket or loop.is_closed():
                        return
                    sender.send_socket_mode_response(SocketModeResponse(envelope_id=request.envelope_id))
                    if request.type == "events_api":
                        loop.call_soon_threadsafe(self._schedule, sender, request.payload)

                socket.socket_mode_request_listeners.append(listen)
                opening = asyncio.create_task(asyncio.to_thread(socket.connect))
                try:
                    await asyncio.shield(opening)
                except asyncio.CancelledError:
                    # 必须在建连线程退出后关闭，否则旧连接会重新启用自动重连。
                    await asyncio.gather(opening, return_exceptions=True)
                    await self.disconnect()
                    raise
            self._last_error = None

            self._connected = True
            logger.info("[Slack] Connected successfully")
            return True

        except Exception as e:
            await self.disconnect()
            self._last_error = f"Slack 验证失败（{type(e).__name__}），请检查 Bot Token、工作区授权与网络"
            logger.warning("[Slack] {}", self._last_error)
            return False

    def _schedule(self, socket, payload):
        if socket is not self._socket:
            return
        task = asyncio.create_task(self._receive(payload))
        self._incoming.add(task)
        task.add_done_callback(self._incoming.discard)

    async def _receive(self, payload):
        event = payload.get("event") or {}
        direct = event.get("channel_type") == "im"
        if event.get("type") != ("message" if direct else "app_mention"):
            return
        user, channel = event.get("user"), event.get("channel")
        if not user or not channel or event.get("bot_id") or event.get("subtype") or user == self._bot_user:
            return
        text = (event.get("text") or "").replace(f"<@{self._bot_user}>", "", 1).strip()
        if not text:
            return
        token = _reply.set((channel, event.get("thread_ts") or event.get("ts"), user, payload.get("team_id")))
        try:
            await self.handle_message(MessageEvent(
                text=text, message_type=MessageType.TEXT, platform="slack", chat_id=channel,
                chat_type="dm" if direct else "group", user_id=user, user_name=user,
                message_id=str(payload.get("event_id") or event.get("client_msg_id") or event.get("ts") or ""),
            ))
        except Exception as exc:
            logger.warning("[Slack] 入站分发失败 {}", type(exc).__name__)
        finally:
            _reply.reset(token)

    async def disconnect(self) -> None:
        socket, self._socket = self._socket, None
        if socket:
            await asyncio.to_thread(socket.close)
        tasks = [task for task in self._incoming if task is not asyncio.current_task()]
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        self._client = None
        self._stream_states.clear()
        self._connected = False

    # ── 流式回复（Slack 官方 chat.startStream / appendStream / stopStream） ──

    _STREAM_EDIT_INTERVAL = 1.0

    def supports_streaming(self, chat_id: str) -> bool:
        """Slack 原生流式 API，需要 chat:write；调用失败由宿主回退普通消息。"""
        return self._client is not None

    async def start_stream(self, chat_id: str) -> Optional[str]:
        """开流，返回 stream_key=``sl:<chat_id>:<ts>``；失败返回 None。"""
        if not self._client:
            return None
        context = _reply.get()
        params = {"channel": chat_id}
        if context and context[0] == chat_id:
            params.update(thread_ts=context[1], recipient_user_id=context[2])
            if context[3]:
                params["recipient_team_id"] = context[3]
        try:
            response = await asyncio.to_thread(self._client.api_call, "chat.startStream", json=params)
            ts = response.get("ts") if response else None
        except Exception as e:
            logger.debug("[Slack] startStream 不可用，回退普通消息: {}", e)
            return None
        if not ts:
            return None
        self._stream_states[chat_id] = {
            "ts": ts,
            "last_edit": 0.0,
            "last_text": "",
        }
        return f"sl:{chat_id}:{ts}"

    async def update_stream(self, stream_key: str, snapshot: str) -> bool:
        """只追加快照新增的文字，最终内容变化时在收尾阶段校正。"""
        state = self._stream_state(stream_key)
        if state is None or not self._client:
            return False
        import time as _time

        now = _time.monotonic()
        if now - float(state.get("last_edit") or 0.0) < self._STREAM_EDIT_INTERVAL:
            return True
        text = snapshot or ""
        prefix = state["last_text"]
        if not text.startswith(prefix) or len(text) <= len(prefix) or len(text) > self.MAX_MESSAGE_LENGTH:
            return True
        try:
            await asyncio.to_thread(
                self._client.api_call,
                "chat.appendStream",
                json={
                    "channel": str(stream_key.split(":", 2)[1]),
                    "ts": state["ts"],
                    "markdown_text": text[len(prefix):],
                },
            )
        except Exception as e:
            logger.debug("[Slack] appendStream 跳过: {}", e)
            return True
        state["last_edit"] = now
        state["last_text"] = text
        return True

    async def finish_stream(self, stream_key: str, final: str) -> SendResult:
        """收流并落最终内容，然后清理状态。"""
        state = self._stream_state(stream_key)
        if state is None or not self._client:
            return SendResult(success=False, error="unknown stream")
        chat_id = str(stream_key.split(":", 2)[1])
        first, *rest = self._split_message(final or "（无输出）")
        prefix = state["last_text"]
        rewrite = not first.startswith(prefix) and hasattr(self._client, "chat_update")
        suffix = first if not first.startswith(prefix) else first[len(prefix):]
        args = {"channel": chat_id, "ts": state["ts"]}
        try:
            if suffix and not rewrite:
                args["markdown_text"] = suffix
            await asyncio.to_thread(self._client.api_call, "chat.stopStream", json=args)
            if rewrite:
                await asyncio.to_thread(self._client.chat_update, **args, text=first)
            for part in rest:
                result = await self.send(chat_id, part)
                if not result.success:
                    return SendResult(success=False, message_id=state["ts"], error="部分正文未送达")
            return SendResult(success=True, message_id=state["ts"])
        except Exception as e:
            logger.warning("[Slack] stopStream failed: {}", e)
            return SendResult(success=False, error=str(e))
        finally:
            if self._stream_states.get(chat_id) is state:
                self._stream_states.pop(chat_id, None)

    def _stream_state(self, stream_key: str) -> Optional[Dict[str, Any]]:
        """解析 ``sl:<chat_id>:<ts>`` 定位流状态。"""
        if not stream_key or not stream_key.startswith("sl:"):
            return None
        parts = stream_key.split(":", 2)
        if len(parts) != 3:
            return None
        state = self._stream_states.get(parts[1])
        return state if state and str(state["ts"]) == parts[2] else None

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
            # 格式化内容 (使用 Block Kit 格式)
            formatted = self._format_slack_text(content)

            # 分割长消息
            if len(formatted) > self.MAX_MESSAGE_LENGTH:
                chunks = self._split_message(formatted)
            else:
                chunks = [formatted]

            message_ids = []

            for chunk in chunks:
                kwargs = {
                    "channel": chat_id,
                    "text": chunk,
                }

                # 添加线程回复
                context = _reply.get()
                thread = reply_to or (context[1] if context and context[0] == chat_id else None)
                if thread:
                    kwargs["thread_ts"] = thread

                response = await asyncio.to_thread(self._client.chat_postMessage, **kwargs)
                message_ids.append(response["ts"])

            return SendResult(
                success=True,
                message_id=message_ids[0] if message_ids else None,
            )

        except Exception as e:
            logger.error("[Slack] Send failed: {}", e)
            return SendResult(success=False, error=str(e))

    def _format_slack_text(self, content: str) -> str:
        """格式化 Slack 文本"""
        if not content:
            return content

        # Slack 文本格式
        result = content
        # 转换 Markdown 到 Slack 格式
        result = result.replace("**", "*")  # 粗体
        result = result.replace("__", "_")  # 斜体

        return result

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
            # 上传图片到 Slack
            if image_url.startswith("http"):
                # 下载并上传
                import os
                import tempfile

                import httpx

                async with httpx.AsyncClient() as client:
                    response = await client.get(image_url, timeout=30.0)
                    response.raise_for_status()
                    with tempfile.NamedTemporaryFile(delete=False, suffix=".png") as f:
                        f.write(response.content)
                        temp_path = f.name

                try:
                    response = await asyncio.to_thread(
                        self._client.files_upload_v2,
                        channel=chat_id,
                        file=temp_path,
                        title=caption or "Image",
                    )
                    return SendResult(
                        success=True,
                        message_id=response.get("file", {}).get("id", ""),
                    )
                finally:
                    os.unlink(temp_path)
            else:
                # 本地文件
                response = await asyncio.to_thread(
                    self._client.files_upload_v2,
                    channel=chat_id,
                    file=image_url,
                    title=caption or "Image",
                )
                return SendResult(
                    success=True,
                    message_id=response.get("file", {}).get("id", ""),
                )

        except Exception as e:
            logger.error("[Slack] Send image failed: {}", e)
            return SendResult(success=False, error=str(e))

    async def send_file(self, chat_id: str, file_path: str, **kwargs) -> SendResult:
        """发送文件（files_upload_v2）"""
        if not self._client:
            return SendResult(success=False, error="Not connected")
        try:
            response = await asyncio.to_thread(
                self._client.files_upload_v2,
                channel=chat_id,
                file=file_path,
                title=kwargs.get("caption") or None,
            )
            return SendResult(
                success=bool(response.get("ok", True)),
                message_id=(response.get("file") or {}).get("id", ""),
            )
        except Exception as e:
            logger.error("[Slack] Send file failed: {}", e)
            return SendResult(success=False, error=str(e))

    async def send_typing(self, chat_id: str, metadata: Optional[Dict[str, Any]] = None) -> None:
        """Web API 不模拟输入状态，避免在频道留下多条省略号。"""
        return None

    async def get_chat_info(self, chat_id: str) -> Dict[str, Any]:
        """获取聊天信息"""
        if not self._client:
            return {"name": "Unknown", "type": "dm"}

        try:
            response = await asyncio.to_thread(self._client.conversations_info, channel=chat_id)
            channel = response.get("channel", {})
            return {
                "name": channel.get("name", chat_id),
                "type": "dm" if channel.get("is_im") else "group",
            }
        except Exception as e:
            logger.error("[Slack] get_chat_info failed: {}", e)
            return {"name": str(chat_id), "type": "dm"}


# IM 注入当前服务实例的配置读写能力。
PLUGIN_NAME = "gateway-slack"


def _config(read=None) -> dict:
    values = (read() if read else {}) or {}
    return {
        "enabled": bool(values.get("enabled")),
        "bot_token": str(values.get("bot_token") or "").strip(),
        "app_token": str(values.get("app_token") or "").strip(),
    }


def _validate(cfg: dict) -> tuple:
    if not cfg["bot_token"]:
        return False, "缺少 Bot Token，请在插件设置中填写"
    if any(ch.isspace() for ch in cfg["bot_token"]):
        return False, "Bot Token 中含空格或换行，请在插件设置中填写"
    if cfg["bot_token"].startswith("xapp-"):
        return False, "Bot Token 栏填入了 App Token，请改用机器人令牌"
    return True, ""


def definition(read, write):
    from drifox_zero.sdk import GatewayPlatformDef

    def config():
        return _config(read)

    def set_enabled(enabled):
        if not write("enabled", bool(enabled)):
            raise RuntimeError("保存平台开关失败")

    return GatewayPlatformDef(
        platform_id="slack",
        display_name="Slack",
        adapter_factory=lambda: SlackAdapter(config),
        check_requirements=lambda: True,
        is_enabled=lambda: config()["enabled"],
        set_enabled=set_enabled,
        validate=lambda: _validate(config()),
        ui_order=60,
    )
