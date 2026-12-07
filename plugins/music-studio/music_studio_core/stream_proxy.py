# -*- coding: utf-8 -*-
"""本地音频流代理：把「QMediaPlayer 不认的源」转成它能播的样子。

为什么需要：
    B 站 DASH 音频流（upos/mcdn 域名）返回的 `Content-Type` 是
    `application/octet-stream`，Qt 5 在 macOS 上走 AVFoundation，
    它按 MIME 判定容器格式，不认识 octet-stream 就直接
    `InvalidMedia`（播放器报 "Failed to load media"）。
    实测同一份字节：
      - 直连 B 站 URL            → InvalidMedia
      - 裸 HTTP 文件服务          → InvalidMedia（MIME 是 octet-stream）
      - 本地文件 .m4a            → 正常播放
      - 本地代理改 MIME 为 audio/mp4 → 正常播放，时长/进度都对
    所以问题只在 MIME，不在防盗链（带不带 Referer 都是 206）。

设计：
    - 只绑 127.0.0.1，随机端口，随插件生命周期启停；
    - 路径 `/s/<token>`，token 是内存里的映射，不把目标 URL 暴露给外部，
      也不做任意 URL 的开放代理；
    - 透传 Range / Content-Range / Content-Length，拖进度条仍然生效；
    - 域名白名单兜底，即便 token 泄露也只能取到音源站的资源。
"""

from __future__ import annotations

import base64
import secrets
import threading
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Dict, Optional
from urllib.parse import urlparse

from loguru import logger

#: 允许被代理的域名后缀。只放音源 CDN，避免变成开放代理。
ALLOWED_HOST_SUFFIXES = (
    "bilivideo.com",
    "bilivideo.cn",
    "hdslb.com",
    "bilibili.com",
)

#: 目标站返回的 MIME 不可用时，按这个兜底。B 站音频是 fMP4。
DEFAULT_CONTENT_TYPE = "audio/mp4"

_UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
)


def _host_allowed(url: str) -> bool:
    try:
        host = (urlparse(url).hostname or "").lower()
    except ValueError:
        return False
    if not host:
        return False
    return any(host == s or host.endswith("." + s) for s in ALLOWED_HOST_SUFFIXES)


class StreamProxy:
    """单例本地代理。线程安全，可重复 start/stop。"""

    def __init__(self) -> None:
        self._server: Optional[ThreadingHTTPServer] = None
        self._thread: Optional[threading.Thread] = None
        self._lock = threading.Lock()
        #: token -> (target_url, content_type, extra_headers)
        self._routes: Dict[str, tuple] = {}
        self._port = 0
        #: 复用连接：每次请求都新建 TCP 会拖慢起播
        self._opener = urllib.request.build_opener()

    # ── 生命周期 ──────────────────────────────────────────
    @property
    def port(self) -> int:
        return self._port

    def start(self) -> bool:
        """启动监听。已在跑则直接返回 True。"""
        with self._lock:
            if self._server is not None:
                return True
            try:
                server = ThreadingHTTPServer(("127.0.0.1", 0), _make_handler(self))
                server.daemon_threads = True
                self._server = server
                self._port = int(server.server_address[1])
                thread = threading.Thread(
                    target=server.serve_forever,
                    name="music-stream-proxy",
                    daemon=True,
                )
                thread.start()
                self._thread = thread
                logger.info(f"[music-studio] 音频代理已启动 127.0.0.1:{self._port}")
                return True
            except Exception as e:  # noqa: BLE001
                logger.warning(f"[music-studio] 音频代理启动失败: {e}")
                self._server = None
                return False

    def stop(self) -> None:
        with self._lock:
            server, self._server = self._server, None
            self._routes.clear()
            self._port = 0
        if server is not None:
            try:
                server.shutdown()
                server.server_close()
            except Exception:  # noqa: BLE001
                pass

    # ── 路由 ──────────────────────────────────────────────
    def register(self, url: str, content_type: str = "", headers: Optional[Dict[str, str]] = None) -> str:
        """登记一个目标地址，返回可交给 QMediaPlayer 的本地 URL。

        不在白名单的地址原样返回——宁可让调用方按老路走，也不悄悄代理
        任意 URL。
        """
        if not url or not _host_allowed(url):
            return url
        if not self.start():
            return url
        token = secrets.token_urlsafe(12)
        with self._lock:
            self._routes[token] = (url, content_type or "", dict(headers or {}))
            # 只保留最近的 64 条，避免长时间播放累积
            if len(self._routes) > 64:
                for old in list(self._routes.keys())[:-64]:
                    self._routes.pop(old, None)
        return f"http://127.0.0.1:{self._port}/s/{token}"

    def resolve(self, token: str) -> Optional[tuple]:
        with self._lock:
            return self._routes.get(token)


def _make_handler(proxy: StreamProxy):
    class _Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt, *args):  # noqa: A003
            # 每个 Range 请求都打印会刷屏
            return

        def _target(self) -> Optional[tuple]:
            path = self.path.split("?", 1)[0]
            if not path.startswith("/s/"):
                return None
            return proxy.resolve(path[3:])

        def do_HEAD(self):  # noqa: N802
            self._serve(head_only=True)

        def do_GET(self):  # noqa: N802
            self._serve(head_only=False)

        def _serve(self, head_only: bool) -> None:
            route = self._target()
            if route is None:
                self.send_error(404)
                return
            target, content_type, extra = route

            headers = {"User-Agent": _UA, "Referer": "https://www.bilibili.com/"}
            headers.update(extra)
            range_header = self.headers.get("Range")
            if range_header:
                headers["Range"] = range_header

            req = urllib.request.Request(target, headers=headers)
            try:
                upstream = proxy._opener.open(req, timeout=25)  # noqa: SLF001
            except urllib.error.HTTPError as e:
                self.send_response(e.code)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            except Exception:  # noqa: BLE001
                self.send_response(502)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return

            with upstream:
                status = getattr(upstream, "status", 200) or 200
                up_type = (upstream.headers.get("Content-Type") or "").split(";")[0].strip()
                # 上游给 octet-stream 说明它自己也没当音频，按容器兜底
                if not up_type or up_type in ("application/octet-stream", "binary/octet-stream"):
                    up_type = content_type or DEFAULT_CONTENT_TYPE
                length = upstream.headers.get("Content-Length")
                content_range = upstream.headers.get("Content-Range")

                self.send_response(status)
                self.send_header("Content-Type", up_type)
                self.send_header("Accept-Ranges", "bytes")
                if length:
                    self.send_header("Content-Length", length)
                if content_range:
                    self.send_header("Content-Range", content_range)
                self.end_headers()
                if head_only:
                    return
                try:
                    while True:
                        chunk = upstream.read(65536)
                        if not chunk:
                            break
                        self.wfile.write(chunk)
                except (BrokenPipeError, ConnectionResetError):
                    # AVFoundation 缓冲够了就断，属正常
                    return

    return _Handler


#: 模块级单例：整个插件共用一条代理
_PROXY: Optional[StreamProxy] = None


def get_proxy() -> StreamProxy:
    global _PROXY
    if _PROXY is None:
        _PROXY = StreamProxy()
    return _PROXY


def shutdown_proxy() -> None:
    global _PROXY
    if _PROXY is not None:
        _PROXY.stop()
        _PROXY = None
