# -*- coding: utf-8 -*-
"""
微信机器人平台适配器（iLink 官方接口）

通过微信 iLink 官方 Bot 接口通信（纯 HTTP 长轮询，非个人号协议）：
    - 登录: 设置卡「扫码登录」（get_bot_qrcode → get_qrcode_status 长轮询）→ bot_token
    - 收消息: POST /ilink/bot/getupdates（40s 长轮询，get_updates_buf 游标）
    - 回复: POST /ilink/bot/sendmessage（需对方 context_token，TTL 24h）

协议参考: openhanako lib/bridge/wechat-adapter.ts（Apache-2.0）与
https://github.com/Tencent/openclaw-weixin（MIT）。

SDK 延迟导入纪律：模块顶层不 eager import 平台 SDK，复用宿主 httpx。
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import time
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import quote

from loguru import logger

from drifox_zero.sdk import BasePlatformAdapter, ChatInfo, MessageEvent, MessageType, SendResult

DEFAULT_API_BASE = "https://ilinkai.weixin.qq.com"
# 图片 CDN（iLink 图片以 AES-128-ECB 加密存放，需 aeskey 解密）
IMAGE_CDN_BASE = "https://novac2c.cdn.weixin.qq.com/c2c"
MAX_INBOUND_IMAGES = 10
MAX_INBOUND_IMAGE_BYTES = 30 * 1024 * 1024

# 配置常量
LONG_POLL_TIMEOUT = 45.0  # getupdates 长轮询（服务端 hold 35s + 余量）
REQUEST_TIMEOUT = 15.0
MAX_CONSECUTIVE_FAILURES = 3
BACKOFF_DELAYS = [2, 5, 30]
CONTEXT_TOKEN_TTL = 24 * 3600  # context_token 有效期（秒）
MSG_CHUNK_LIMIT = 500  # 单条文本上限（微信阅读舒适区；超出按段落分条）
# ret=-2：context_token 失效（久未互动）或限流；前者需对方重新发消息，后者退避重试
SEND_RETRY_DELAYS = [1.0, 3.0, 8.0]  # 分片限流退避（秒）

# iLink 消息类型
ITEM_TEXT = 1
ITEM_IMAGE = 2
ITEM_VOICE = 3
ITEM_FILE = 4
ITEM_VIDEO = 5
MSG_TYPE_BOT = 2
MSG_STATE_FINISH = 2


# ── Markdown → 微信可读纯文本渲染 ────────────────────
# 参考 openhanako 平台能力分层（Telegram→HTML、飞书→卡片）：
# 微信 iLink 仅收纯文本 item，故 Markdown 转结构化符号排版。

def render_markdown_plain(md: str) -> str:
    """Markdown → 微信纯文本（无依赖逐行状态机）。

    映射：#/##/### →【标题】；--- → ─×16；``` 代码块 → ┈ 围栏+缩进；
    > 引用 →「 前缀；-/* 列表 → •；数字列表 → ①②③；[x] → ☑☐；
    **粗体** →【】；`code` →「」；[文本](url) → 文本（url）；![图](url) → [图片] url
    """
    if not md:
        return ""
    import re as _re

    lines = md.replace("\r\n", "\n").split("\n")
    out: list = []
    in_code = False

    _INLINE_RULES = [
        (_re.compile(r"!\[([^\]]*)\]\(([^)\s]+)[^)]*\)"), r"[图片] \2"),
        (_re.compile(r"\[([^\]]+)\]\(([^)\s]+)[^)]*\)"), r"\1（\2）"),
        (_re.compile(r"\*\*([^*]+)\*\*"), r"【\1】"),
        (_re.compile(r"(?<!\*)\*([^*\n]+)\*(?!\*)"), r"\1"),
        (_re.compile(r"__([^_]+)__"), r"【\1】"),
        (_re.compile(r"(?<!_)_([^_\n]+)_(?!_)"), r"\1"),
        (_re.compile(r"`([^`]+)`"), r"「\1」"),
        (_re.compile(r"~~([^~]+)~~"), r"〜\1〜"),
    ]

    def _inline(text: str) -> str:
        for pat, repl in _INLINE_RULES:
            text = pat.sub(repl, text)
        return text

    circled = "①②③④⑤⑥⑦⑧⑨⑩⑪⑫⑬⑭⑮⑯⑰⑱⑲⑳"

    for line in lines:
        stripped = line.strip()

        if stripped.startswith("```"):
            in_code = not in_code
            out.append("┈" * 12)
            continue
        if in_code:
            out.append("  " + line)
            continue

        if not stripped:
            out.append("")
            continue

        m = _re.match(r"^(#{1,6})\s+(.*)$", stripped)
        if m:
            out.append(f"【{_inline(m.group(2))}】")
            continue

        if _re.match(r"^(-{3,}|\*{3,}|_{3,})$", stripped):
            out.append("─" * 16)
            continue

        if stripped.startswith(">"):
            q = _re.sub(r"^>\s?", "", line)
            out.append("「 " + _inline(q))
            continue

        m = _re.match(r"^[-*+]\s+\[([ xX])\]\s+(.*)$", stripped)
        if m:
            box = "☑" if m.group(1).lower() == "x" else "☐"
            out.append(f"{box} " + _inline(m.group(2)))
            continue

        m = _re.match(r"^[-*+]\s+(.*)$", stripped)
        if m:
            out.append("• " + _inline(m.group(1)))
            continue

        m = _re.match(r"^(\d+)[.)]\s+(.*)$", stripped)
        if m:
            n = int(m.group(1))
            marker = circled[n - 1] if 1 <= n <= 20 else f"{n}."
            out.append(f"{marker} " + _inline(m.group(2)))
            continue

        # 表格：去装饰行（|---|---|），保留数据行
        if "|" in stripped and _re.match(r"^[\s|:-]+$", stripped):
            continue

        out.append(_inline(line))

    # 3+ 连续空行压成 1
    result: list = []
    for ln in out:
        if ln == "" and len(result) >= 2 and result[-1] == "" and result[-2] == "":
            continue
        result.append(ln)
    return "\n".join(result).strip()


def _split_text(text: str, limit: int, *, prefer_paragraph: bool = False) -> List[str]:
    """长文本分片：优先空行/换行/空格边界，切点不早于 55% 上限，否则硬切。

    宿主不再提供文本分片工具（E2 平台迁出方向），网关自包含实现；
    规则与原 ``text_split.split_message`` 一致，保持分片行为不变。
    """
    body = (text or "").strip()
    if not body:
        return []
    if limit <= 0 or len(body) <= limit:
        return [body]

    floor = int(limit * 0.55)
    chunks: List[str] = []
    remaining = body
    while len(remaining) > limit:
        cut = remaining.rfind("\n\n", 0, limit) if prefer_paragraph else -1
        if cut < floor:
            cut = remaining.rfind("\n", 0, limit)
        if cut < floor:
            cut = remaining.rfind(" ", 0, limit)
        if cut < floor:
            cut = limit
        chunk = remaining[:cut].strip()
        if chunk:
            chunks.append(chunk)
        remaining = remaining[cut:].lstrip()
    if remaining:
        chunks.append(remaining)
    return chunks


def check_wechat_requirements() -> bool:
    """检查微信网关依赖是否满足。

    适配器全程只用 httpx（见 connect() 与 _api_post）；aiohttp 是从 gateway-qq
    拷贝时的残留，打包宿主未收集 aiohttp，留着会让检查恒 False、插件直接不加载。
    """
    try:
        import httpx  # noqa: F401

        return True
    except ImportError:
        return False


class WechatAdapter(BasePlatformAdapter):
    """
    微信 iLink 适配器

    通过官方 iLink Bot 接口长轮询收发单聊消息。
    仅被动回复（对方 24h 内发过消息）；token 失效（errcode -14）后停止等重新扫码。

    配置项:
        - bot_token: iLink bot_token（扫码登录工具自动写入）
    """

    platform_id = "wechat"
    name = "微信"
    MAX_MESSAGE_LENGTH = MSG_CHUNK_LIMIT

    @property
    def account_key(self) -> str:
        """供宿主隔离机器人路由，不传递原始凭据。"""
        value = str(self._bot_token or "")
        return hashlib.sha256(value.encode()).hexdigest() if value else ""

    def __init__(self, config=None) -> None:
        super().__init__()
        self._read_config = config or _config
        cfg = self._read_config()
        self._bot_token = cfg["bot_token"]

        # 连接资源
        self._http_client: Optional[Any] = None
        self._poll_task: Optional[asyncio.Task] = None
        self._running = False

        # 长轮询游标（持久化，避免重启重复消费）
        self._get_updates_buf: str = ""
        self._dispatch_tasks = set()
        self._cursor_batches = []

        # context_token 缓存（user_id → {token, ts}）被动回复凭据
        self._context_tokens: Dict[str, Dict[str, Any]] = {}

        # 重连退避
        self._backoff_idx = 0

    # ── 连接生命周期 ─────────────────────────────────────

    async def connect(self) -> bool:
        """启动 iLink 长轮询"""
        try:
            import httpx as _httpx
        except ImportError:
            logger.error("[Wechat] httpx not installed. Run: pip install httpx")
            return False

        if not self._bot_token:
            self._last_error = "缺少 bot_token：请在设置卡点「扫码登录」获取"
            logger.warning(f"[Wechat] {self._last_error}")
            return False

        try:
            self._http_client = _httpx.AsyncClient(timeout=LONG_POLL_TIMEOUT)
            self._load_cursor()

            # 探活：一次 getupdates 空轮询验证 token
            messages, expired, err = await self._poll_once()
            if expired:
                self._last_error = f"bot_token 已失效（errcode -14），请重新扫码登录"
                logger.error(f"[Wechat] {self._last_error}")
                await self._cleanup()
                return False
            if err is not None:
                self._last_error = f"微信首次轮询失败（{type(err).__name__}），请检查网络与登录状态后重试"
                logger.error(f"[Wechat] {self._last_error}")
                await self._cleanup()
                return False

            self._connected = True
            self._running = True
            self._backoff_idx = 0
            # 首批同样等宿主受理后才持久化游标。
            self._poll_task = asyncio.create_task(self._poll_loop(messages))
            logger.info("[Wechat] Connected (iLink long-polling)")
            return True

        except asyncio.CancelledError:
            await self._cleanup()
            raise
        except Exception as e:
            logger.error("[Wechat] 连接失败（{}）", type(e).__name__)
            self._last_error = f"连接失败: {e}"
            await self._cleanup()
            return False

    async def disconnect(self) -> None:
        """断开连接"""
        self._running = False
        if self._poll_task:
            self._poll_task.cancel()
            try:
                await self._poll_task
            except asyncio.CancelledError:
                pass
        await self._cleanup()
        logger.info("[Wechat] Disconnected")

    async def _cleanup(self) -> None:
        """清理资源（幂等）。

        同时停掉轮询：只置 _connected=False 再关 client 时，旧 _poll_loop
        仍在跑 → 每轮 _api_post 撞上 NoneType.post（历史日志
        「Poll failed x3: 'NoneType' object has no attribute 'post'」）。
        """
        self._connected = False
        self._running = False
        task = self._poll_task
        self._poll_task = None
        current = asyncio.current_task()
        if task is not None and not task.done() and task is not current:
            task.cancel()
        # 未受理的批次留给下次轮询。旧连接的任务不能推进新连接的游标。
        self._cursor_batches.clear()
        dispatching = self._dispatch_tasks - {asyncio.current_task()}
        for pending in dispatching:
            pending.cancel()
        if dispatching:
            await asyncio.gather(*dispatching, return_exceptions=True)
        self._dispatch_tasks.clear()
        self._get_updates_buf = ""
        self._context_tokens.clear()
        if self._http_client:
            await self._http_client.aclose()
        self._http_client = None

    # ── iLink HTTP API ──────────────────────────────────

    def _api_headers(self) -> Dict[str, str]:
        """iLink 请求头（UIN 随机数照官方参考实现）"""
        import base64
        import os

        uin = base64.b64encode(str(int.from_bytes(os.urandom(4), "big")).encode()).decode()
        return {
            "Content-Type": "application/json",
            "AuthorizationType": "ilink_bot_token",
            "X-WECHAT-UIN": uin,
            "Authorization": f"Bearer {self._bot_token}",
        }

    async def _api_post(self, endpoint: str, body: Dict[str, Any], timeout: float = REQUEST_TIMEOUT) -> Dict[str, Any]:
        """POST iLink 接口；HTTP 非 2xx 或业务 ret!=0 抛异常"""
        if self._http_client is None:
            raise RuntimeError("微信连接未就绪（http client 未初始化）")
        url = f"{DEFAULT_API_BASE}/{endpoint}"
        resp = await self._http_client.post(url, json=body, headers=self._api_headers(), timeout=timeout)
        if resp.status_code >= 400:
            raise RuntimeError(f"{endpoint} HTTP {resp.status_code}: {resp.text[:200]}")
        data = resp.json()
        ret = data.get("ret")
        errcode = data.get("errcode")
        if (ret is not None and ret != 0) or (errcode is not None and errcode != 0):
            raise RuntimeError(
                f"{endpoint} ret={ret} errcode={errcode} errmsg={data.get('errmsg', '')}"
            )
        return data

    @staticmethod
    def _is_session_expired(err: Exception) -> bool:
        """errcode -14：token 失效，不可恢复"""
        msg = str(err)
        return "=-14" in msg or "=-14 " in msg or "errcode=-14" in msg

    # ── 游标持久化 ──────────────────────────────────────
    def _cursor_path(self) -> Path:
        from drifox_zero.sdk import get_cache_dir

        d = get_cache_dir("wechat")
        account = hashlib.sha256(self._bot_token.encode()).hexdigest()[:20]
        return d / f"cursor-{account}.json"

    def _load_cursor(self) -> None:
        try:
            p = self._cursor_path()
            legacy = p.with_name("cursor.json")
            if not p.exists() and legacy.exists():
                legacy.replace(p)
            if p.exists():
                self._get_updates_buf = json.loads(p.read_text(encoding="utf-8")).get("get_updates_buf", "")
        except Exception as e:
            logger.debug(f"[Wechat] load cursor failed: {e}")

    def _save_cursor(self, cursor: str) -> None:
        try:
            path = self._cursor_path()
            temp = path.with_suffix(".tmp")
            temp.write_text(json.dumps({"get_updates_buf": cursor}), encoding="utf-8")
            temp.replace(path)
        except Exception as e:
            logger.debug(f"[Wechat] save cursor failed: {e}")

    # ── 长轮询主循环 ────────────────────────────────────

    async def _poll_once(self) -> tuple:
        """一次 getupdates 长轮询。返回 (messages, expired, error)"""
        try:
            data = await self._api_post(
                "ilink/bot/getupdates",
                {"get_updates_buf": self._get_updates_buf, "base_info": {"channel_version": "1.0.0"}},
                timeout=LONG_POLL_TIMEOUT,
            )
        except asyncio.TimeoutError:
            # 长轮询超时属正常（服务端 hold 35s 后空响应）
            return ([], False, None)
        except Exception as e:
            return ([], self._is_session_expired(e), e)

        buf = data.get("get_updates_buf")
        if buf:
            self._get_updates_buf = buf

        msgs = data.get("msgs") or []
        if msgs:
            logger.info(f"[Wechat] getupdates 收到 {len(msgs)} 条消息")
        return (msgs, False, None)

    async def _poll_loop(self, first_batch=None) -> None:
        """长轮询循环（指数退避；token 失效即停）"""
        consecutive = 0
        try:
            while self._running:
                if self._http_client is None:
                    logger.warning("[Wechat] http client 已释放，停止轮询")
                    self._running = False
                    return
                if first_batch is not None:
                    msgs, expired, err = first_batch, False, None
                    first_batch = None
                else:
                    msgs, expired, err = await self._poll_once()

                if not self._running:
                    return
                if expired:
                    logger.error("[Wechat] Session expired (errcode -14), polling stopped")
                    self._last_error = "bot_token 已失效，请重新扫码登录"
                    self._connected = False
                    return

                if err is not None:
                    consecutive += 1
                    if consecutive >= MAX_CONSECUTIVE_FAILURES:
                        logger.error(f"[Wechat] Poll failed x{consecutive}: {err}")
                        self._last_error = str(err)[:200]
                    delay = BACKOFF_DELAYS[min(consecutive - 1, len(BACKOFF_DELAYS) - 1)]
                    await asyncio.sleep(delay)
                    continue

                consecutive = 0
                self._backoff_idx = 0
                self._connected = True
                self._last_error = None

                self._dispatch_batch(msgs)
        except asyncio.CancelledError:
            pass
        except Exception as e:
            logger.error(f"[Wechat] Poll loop crashed: {e}", exc_info=True)
            self._last_error = str(e)
            self._connected = False

    # ── 入站消息 ────────────────────────────────────────

    @staticmethod
    def _extract_text(item_list: Optional[List[Dict[str, Any]]]) -> str:
        """提取文本（支持引用回复前缀、语音转文字）"""
        if not item_list:
            return ""
        for item in item_list:
            if item.get("type") == ITEM_TEXT:
                text_item = item.get("text_item") or {}
                text = str(text_item.get("text") or "")
                ref = item.get("ref_msg")
                if not ref:
                    return text
                # 引用消息：拼接 [引用: 标题|正文]
                parts = []
                if ref.get("title"):
                    parts.append(str(ref["title"]))
                ref_item = ref.get("message_item")
                if ref_item:
                    ref_body = WechatAdapter._extract_text([ref_item])
                    if ref_body:
                        parts.append(ref_body)
                if not parts:
                    return text
                return f"[引用: {' | '.join(parts)}]\n{text}"
            if item.get("type") == ITEM_VOICE:
                voice = item.get("voice_item") or {}
                if voice.get("text"):
                    return str(voice["text"])
        return ""

    def _dispatch_batch(self, messages):
        # 各批次可并行下载附件，磁盘游标只跨过已连续受理的批次，不阻塞 /stop 和提问答案。
        if not self._get_updates_buf:
            for msg in messages:
                self._handle_inbound(msg)
            return
        batch = [self._get_updates_buf, len(messages)]
        self._cursor_batches.append(batch)

        def advance():
            cursor = ""
            while self._cursor_batches and not self._cursor_batches[0][1]:
                cursor = self._cursor_batches.pop(0)[0]
            if cursor:
                self._save_cursor(cursor)

        def accepted(ok=True):
            if not ok:
                self._last_error = "宿主未能保存消息，请检查存储并重连"
                self._connected = self._running = False
                return
            batch[1] -= 1
            advance()

        for msg in messages:
            if not self._handle_inbound(msg, accepted):
                accepted()
        advance()

    def _handle_inbound(self, msg: Dict[str, Any], accepted=None) -> bool:
        """处理入站消息 → 标准化 MessageEvent → handle_message"""
        from_user_id = msg.get("from_user_id") or ""
        if not from_user_id or from_user_id.endswith("@im.bot"):
            return False

        logger.info(
            "[Wechat] 收到入站消息，{} 个内容项", len(msg.get("item_list") or [])
        )

        # 被动回复凭据
        ctx = msg.get("context_token")
        if ctx:
            self._context_tokens[from_user_id] = {"token": ctx, "ts": time.time()}

        item_list = msg.get("item_list") or []
        text = self._extract_text(item_list)
        has_image = self._has_image(item_list)
        has_file = self._has_file(item_list)
        if not text.strip() and not has_image and not has_file:
            logger.debug(f"[Wechat] Non-text message skipped (from={from_user_id[:12]})")
            return False

        event = MessageEvent(
            text=text.strip(),
            message_type=(
                MessageType.IMAGE
                if has_image
                else MessageType.FILE
                if has_file
                else MessageType.TEXT
            ),
            message_id=str(msg.get("client_id") or msg.get("message_id") or ""),
            chat_id=f"dm:{from_user_id}",
            user_id=from_user_id,
            user_name=from_user_id.split("@")[0] or "微信用户",
            platform=self.platform,
            chat_type="dm",
        )
        # 事件分发（poll_loop 已在事件循环内，create_task 安全）；
        # 有图时先下载解密再交给宿主，下载失败不阻断文本
        if accepted:
            event.metadata["on_accepted"] = accepted

        async def dispatch():
            try:
                if not self._message_handler:
                    raise RuntimeError("未绑定宿主")
                await self._dispatch_with_media(event, item_list)
                # 旧宿主未消费回调时，等待本轮完成再确认。
                callback = event.metadata.pop("on_accepted", None)
                if callback and self._running:
                    callback()
            except Exception as exc:
                logger.warning("[Wechat] 入站分发失败 {}", type(exc).__name__)
                self._last_error = "消息未交给宿主，请重新连接后恢复"
                self._connected = self._running = False

        task = asyncio.create_task(dispatch())
        self._dispatch_tasks.add(task)
        task.add_done_callback(self._dispatch_tasks.discard)
        return True

    # ── 入站图片 ────────────────────────────────────────

    @staticmethod
    def _has_image(item_list: List[Dict[str, Any]]) -> bool:
        return any(
            item.get("type") == ITEM_IMAGE or isinstance(item.get("image_item"), dict)
            for item in item_list
        )

    @staticmethod
    def _has_file(item_list: List[Dict[str, Any]]) -> bool:
        return any(
            item.get("type") == ITEM_FILE or isinstance(item.get("file_item"), dict)
            for item in item_list
        )

    async def _dispatch_with_media(
        self, event: MessageEvent, item_list: List[Dict[str, Any]]
    ) -> None:
        """下载入站图片/文件并填充 media_urls，再交给宿主 handler。"""
        count = 0
        for item in item_list:
            if count >= MAX_INBOUND_IMAGES:
                break
            for field, kind in (("image_item", "image"), ("file_item", "file")):
                payload = item.get(field)
                if not isinstance(payload, dict):
                    continue
                try:
                    path = await self._download_media(payload, kind)
                except Exception as e:
                    logger.warning(f"[Wechat] 入站 {kind} 下载失败: {e}")
                    path = None
                if path:
                    event.media_urls.append(path)
                    event.media_types.append(kind)
                    count += 1
        logger.info(
            f"[Wechat] 投递宿主: text={bool(event.text)} media={len(event.media_urls)} "
            f"handler={self._message_handler is not None}"
        )
        await self.handle_message(event)

    @staticmethod
    def _parse_aes_key(image_item: Dict[str, Any]) -> Optional[bytes]:
        """解析 iLink 图片 aeskey（16 字节）。两种编码：hex 明文或 base64。"""
        direct = image_item.get("aeskey")
        if isinstance(direct, str) and len(direct) == 32:
            try:
                return bytes.fromhex(direct)
            except ValueError:
                pass
        media = image_item.get("media") or {}
        encoded = media.get("aes_key")
        if isinstance(encoded, str) and encoded:
            try:
                raw = base64.b64decode(encoded)
            except Exception:
                raw = b""
            if len(raw) == 16:
                return raw
            if len(raw) == 32:
                try:
                    return bytes.fromhex(raw.decode("ascii"))
                except (UnicodeDecodeError, ValueError):
                    return None
        return None

    @staticmethod
    def _decrypt_image(data: bytes, key: bytes) -> Optional[bytes]:
        """AES-128-ECB 解密（PKCS7 padding）。依赖缺失或解密失败返回 None。"""
        if not data or len(data) % 16:
            return None
        try:
            from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

            decryptor = Cipher(algorithms.AES(key), modes.ECB()).decryptor()
            plain = decryptor.update(data) + decryptor.finalize()
        except Exception as e:
            logger.warning(f"[Wechat] 图片解密失败: {e}")
            return None
        if plain:
            pad = plain[-1]
            if 1 <= pad <= 16 and plain.endswith(bytes([pad]) * pad):
                plain = plain[:-pad]
        return plain or None

    async def _download_media(self, payload: Dict[str, Any], kind: str = "image") -> Optional[str]:
        """从 iLink CDN 下载并解密媒体，返回本地路径；失败返回 None。"""
        media = payload.get("media") or {}
        query = media.get("encrypt_query_param")
        full_url = media.get("full_url")
        if isinstance(query, str) and query:
            url = f"{IMAGE_CDN_BASE}/download?encrypted_query_param={quote(query)}"
        elif isinstance(full_url, str) and full_url:
            url = full_url
        else:
            return None
        if not self._http_client:
            return None

        response = await self._http_client.get(url, timeout=REQUEST_TIMEOUT)
        if response.status_code != 200 or not response.content:
            logger.warning(f"[Wechat] {kind} 下载失败 HTTP {response.status_code}")
            return None
        data = response.content
        if len(data) > MAX_INBOUND_IMAGE_BYTES:
            logger.warning(f"[Wechat] {kind} 超过 {MAX_INBOUND_IMAGE_BYTES // (1024 * 1024)}MB，跳过")
            return None

        key = self._parse_aes_key(payload)
        if key:
            plain = self._decrypt_image(data, key)
            if plain is None:
                logger.warning(f"[Wechat] {kind} 解密失败，跳过")
                return None
            data = plain

        digest = hashlib.sha1(data).hexdigest()[:16]
        name = payload.get("file_name") or payload.get("filename") or ""
        safe_name = self._safe_name(name)
        if safe_name:
            path = self._cache_dir() / f"{digest[:8]}_{safe_name}"
        else:
            path = self._cache_dir() / f"{digest}{self._image_ext(data)}"
        if not path.exists():
            path.write_bytes(data)
        return str(path)

    def _cache_dir(self) -> Path:
        """入站图片缓存目录（复用宿主 get_cache_dir）。"""
        from drifox_zero.sdk import get_cache_dir

        return get_cache_dir("wechat")

    @staticmethod
    def _safe_name(name: str) -> str:
        """保留扩展名的安全文件名（去掉路径分隔符与控制字符）。"""
        import re as _re

        base = str(name or "").replace("\\", "/").split("/")[-1].strip()
        base = _re.sub(r"[\x00-\x1f\x7f]", "", base)
        return base[:80]

    @staticmethod
    def _image_ext(data: bytes) -> str:
        if data.startswith(b"\x89PNG\r\n\x1a\n"):
            return ".png"
        if data.startswith(b"GIF8"):
            return ".gif"
        if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
            return ".webp"
        return ".jpg"

    # ── 发送 ────────────────────────────────────────────

    def _get_context_token(self, chat_id: str) -> Optional[str]:
        """取有效 context_token（TTL 内）"""
        _, user_id = chat_id.split(":", 1) if ":" in chat_id else ("dm", chat_id)
        entry = self._context_tokens.get(user_id)
        if not entry:
            return None
        if time.time() - entry["ts"] > CONTEXT_TOKEN_TTL:
            self._context_tokens.pop(user_id, None)
            return None
        return entry["token"]

    async def send(self, chat_id: str, content: str, **kwargs) -> SendResult:
        """发送文本消息（被动回复，需对方 24h 内发过消息）。

        - Markdown 自动渲染为微信可读纯文本（render_markdown_plain）
        - 分片间带限流退避（ret=-2 rate limited）
        - ret=-2 prepare failed（context_token 失效）时提示对方重新发消息
        """
        if not self._http_client:
            return SendResult(success=False, error="Not connected", retryable=True)

        try:
            _, user_id = chat_id.split(":", 1) if ":" in chat_id else ("dm", chat_id)
            ctx = self._get_context_token(chat_id)
            if not ctx:
                return SendResult(
                    success=False,
                    error="需要对方先发消息（24h 被动回复窗口）",
                    retryable=False,
                )

            rendered = render_markdown_plain(content)
            ok, err = True, None
            chunks = _split_text(rendered, MSG_CHUNK_LIMIT, prefer_paragraph=True) or [rendered]
            for ci, chunk in enumerate(chunks):
                body = {
                    "msg": {
                        "from_user_id": "",
                        "to_user_id": user_id,
                        "client_id": str(uuid.uuid4()),
                        "message_type": MSG_TYPE_BOT,
                        "message_state": MSG_STATE_FINISH,
                        "item_list": [{"type": ITEM_TEXT, "text_item": {"text": chunk}}],
                        "context_token": ctx,
                    },
                    "base_info": {"channel_version": "1.0.0"},
                }
                sent = False
                for delay in [0.0] + SEND_RETRY_DELAYS:  # 首发直发，失败退避重试
                    if delay:
                        await asyncio.sleep(delay)
                    try:
                        await self._api_post("ilink/bot/sendmessage", body)
                        sent = True
                        break
                    except Exception as e:
                        err = str(e)[:200]
                        msg = str(e)
                        if self._is_session_expired(e):
                            self._last_error = "bot_token 已失效，请重新扫码登录"
                            self._connected = False
                            return SendResult(success=False, error=err, retryable=False)
                        if "prepare failed" in msg or "ret=-2" in msg:
                            # context_token 失效：重试无意义，提示对方重发
                            if "prepare failed" in msg:
                                logger.warning(f"[Wechat] context_token 失效（对方久未发消息），需重新发消息触发")
                                return SendResult(
                                    success=False,
                                    error="回复窗口已失效：请让对方重新发一条消息再试",
                                    retryable=False,
                                )
                            continue  # 真限流：退避重试
                        break  # 其他错误：不重试
                if not sent:
                    ok = False
                    logger.error(f"[Wechat] Send failed: {err}")
                    break
                if ci < len(chunks) - 1:
                    await asyncio.sleep(0.5)  # 分片间隔，降低限流概率

            return SendResult(success=ok, error=None if ok else err, retryable=not ok and "HTTP" in str(err))
        except Exception as e:
            logger.error(f"[Wechat] Send failed: {e}", exc_info=True)
            return SendResult(success=False, error=str(e), retryable=True)

    # ── 媒体发送（图片/文件）──────────────────────────
    # 协议参考 dsh-im weixin-api.mjs：getuploadurl 申请上传参数 → CDN 以
    # AES-128-ECB(PKCS7) 加密上传 → 响应头 x-encrypted-param 作下载凭据 →
    # sendmessage 带 image_item/file_item。media_type: 1=图片 3=文件。
    MEDIA_TYPE_IMAGE = 1
    MEDIA_TYPE_FILE = 3
    MAX_OUTBOUND_MEDIA_BYTES = 30 * 1024 * 1024

    @staticmethod
    def _padded_size(size: int) -> int:
        """AES-ECB + PKCS7 加密后的密文字节数（等价 Node 的 ceil((n+1)/16)*16）。"""
        return (size // 16 + 1) * 16

    async def _upload_media(
        self, raw: bytes, user_id: str, media_type: int
    ) -> Tuple[Dict[str, Any], int]:
        """上传媒体到 iLink CDN，返回 (media 描述, 密文字节数)。失败抛异常。"""
        import os

        from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

        file_key = os.urandom(16).hex()
        aes_key = os.urandom(16)
        cipher_size = self._padded_size(len(raw))
        up = await self._api_post(
            "ilink/bot/getuploadurl",
            {
                "filekey": file_key,
                "media_type": media_type,
                "to_user_id": user_id,
                "rawsize": len(raw),
                "rawfilemd5": hashlib.md5(raw).hexdigest(),
                "filesize": cipher_size,
                "no_need_thumb": True,
                "aeskey": aes_key.hex(),
                "base_info": {"channel_version": "1.0.0"},
            },
            timeout=30.0,
        )
        upload_url = up.get("upload_full_url")
        if not upload_url:
            param = up.get("upload_param")
            if not param:
                raise RuntimeError("getuploadurl 未返回上传地址")
            upload_url = f"{IMAGE_CDN_BASE}/upload?encrypted_query_param={quote(param)}&filekey={file_key}"
        encryptor = Cipher(algorithms.AES(aes_key), modes.ECB()).encryptor()
        # cryptography 的 ECB 不做填充，需手工补 PKCS7（Node createCipheriv 自动填充）
        pad = 16 - (len(raw) % 16)
        padded = raw + bytes([pad]) * pad
        ciphertext = encryptor.update(padded) + encryptor.finalize()
        resp = await self._http_client.post(
            upload_url,
            content=ciphertext,
            headers={
                "Content-Type": "application/octet-stream",
                "Content-Length": str(len(ciphertext)),
            },
            timeout=60.0,
        )
        if resp.status_code != 200:
            raise RuntimeError(f"CDN 上传失败 HTTP {resp.status_code}: {resp.text[:200]}")
        download_param = resp.headers.get("x-encrypted-param")
        if not download_param:
            raise RuntimeError("CDN 上传响应缺少 x-encrypted-param")
        # 参考实现对 aeskey hex 串做 base64（入站 _parse_aes_key 兼容此编码）
        media = {
            "encrypt_query_param": download_param,
            "aes_key": base64.b64encode(aes_key.hex().encode()).decode(),
            "encrypt_type": 1,
        }
        return media, cipher_size

    async def _post_item(self, chat_id: str, item: Dict[str, Any]) -> SendResult:
        """发单条 item 消息（图片/文件共用），带限流退避与会话失效判定。"""
        _, user_id = chat_id.split(":", 1) if ":" in chat_id else ("dm", chat_id)
        ctx = self._get_context_token(chat_id)
        if not ctx:
            return SendResult(
                success=False,
                error="需要对方先发消息（24h 被动回复窗口）",
                retryable=False,
            )
        body = {
            "msg": {
                "from_user_id": "",
                "to_user_id": user_id,
                "client_id": str(uuid.uuid4()),
                "message_type": MSG_TYPE_BOT,
                "message_state": MSG_STATE_FINISH,
                "item_list": [item],
                "context_token": ctx,
            },
            "base_info": {"channel_version": "1.0.0"},
        }
        for delay in [0.0] + SEND_RETRY_DELAYS:
            if delay:
                await asyncio.sleep(delay)
            try:
                await self._api_post("ilink/bot/sendmessage", body)
                return SendResult(success=True)
            except Exception as e:
                msg = str(e)
                if self._is_session_expired(e):
                    self._last_error = "bot_token 已失效，请重新扫码登录"
                    self._connected = False
                    return SendResult(success=False, error=msg[:200], retryable=False)
                if "prepare failed" in msg:
                    logger.warning("[Wechat] context_token 失效（对方久未发消息）")
                    return SendResult(
                        success=False,
                        error="回复窗口已失效：请让对方重新发一条消息再试",
                        retryable=False,
                    )
                if "ret=-2" in msg:
                    continue
                return SendResult(success=False, error=msg[:200], retryable=True)
        return SendResult(success=False, error="发送失败（限流重试耗尽）", retryable=True)

    async def _send_media(self, chat_id: str, file_path: str, media_type: int) -> SendResult:
        if not self._http_client:
            return SendResult(success=False, error="Not connected", retryable=True)
        # 先查回复窗口：没有 context_token 时上传也没用，别白传一遍文件
        if not self._get_context_token(chat_id):
            return SendResult(
                success=False,
                error="需要对方先发消息（24h 被动回复窗口）",
                retryable=False,
            )
        try:
            p = Path(file_path)
            if not p.is_file():
                return SendResult(success=False, error=f"文件不存在: {file_path}", retryable=False)
            raw = p.read_bytes()
            if len(raw) > self.MAX_OUTBOUND_MEDIA_BYTES:
                limit = self.MAX_OUTBOUND_MEDIA_BYTES // (1024 * 1024)
                return SendResult(success=False, error=f"文件超过 {limit}MB 上限", retryable=False)
            _, user_id = chat_id.split(":", 1) if ":" in chat_id else ("dm", chat_id)
            media, cipher_size = await self._upload_media(raw, user_id, media_type)
            if media_type == self.MEDIA_TYPE_IMAGE:
                item = {
                    "type": ITEM_IMAGE,
                    "image_item": {"media": media, "mid_size": cipher_size},
                }
            else:
                item = {
                    "type": ITEM_FILE,
                    "file_item": {
                        "media": media,
                        "file_name": p.name,
                        "len": str(len(raw)),
                    },
                }
            return await self._post_item(chat_id, item)
        except Exception as e:
            logger.error("[Wechat] Send media failed: {}", e, exc_info=True)
            return SendResult(success=False, error=str(e)[:200], retryable=True)

    async def send_image(self, chat_id: str, image_path: str, **kwargs) -> SendResult:
        """发送图片（原生 image_item）"""
        return await self._send_media(chat_id, image_path, self.MEDIA_TYPE_IMAGE)

    async def send_file(self, chat_id: str, file_path: str, **kwargs) -> SendResult:
        """发送文件（原生 file_item）"""
        return await self._send_media(chat_id, file_path, self.MEDIA_TYPE_FILE)

    async def get_chat_info(self, chat_id: str) -> ChatInfo:
        """获取聊天信息（iLink 不提供资料反查，返回占位）"""
        _, user_id = chat_id.split(":", 1) if ":" in chat_id else ("dm", chat_id)
        return ChatInfo(
            name=f"微信用户 {user_id[:10]}…",
            type="dm",
            chat_id=chat_id,
            user_id=user_id,
        )


# IM 注入当前服务实例的配置读写能力。
PLUGIN_NAME = "gateway-wechat"


def _config(read=None) -> dict:
    values = (read() if read else {}) or {}
    return {
        "enabled": bool(values.get("enabled")),
        "bot_token": str(values.get("bot_token") or "").strip(),
    }


def _validate(cfg: dict) -> tuple:
    if not cfg["bot_token"]:
        return False, "缺少 Bot Token，请在设置卡重新扫码登录"
    if any(ch.isspace() for ch in cfg["bot_token"]):
        return False, "Bot Token 中含空格或换行，请在设置卡重新扫码登录"
    return True, ""


def definition(read, write):
    from drifox_zero.sdk import GatewayPlatformDef

    def config():
        return _config(read)

    def set_enabled(enabled):
        if not write("enabled", bool(enabled)):
            raise RuntimeError("保存平台开关失败")

    return GatewayPlatformDef(
        platform_id="wechat",
        display_name="微信",
        adapter_factory=lambda: WechatAdapter(config),
        check_requirements=check_wechat_requirements,
        is_enabled=lambda: config()["enabled"],
        set_enabled=set_enabled,
        validate=lambda: _validate(config()),
        ui_order=10,
    )
