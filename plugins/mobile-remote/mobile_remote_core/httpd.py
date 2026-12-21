# -*- coding: utf-8 -*-
"""HTTP + SSE 服务端（仅标准库）。

- 静态：``/``、``/manifest.webmanifest``、``/sw.js``、``/icon.svg``（免鉴权，页面自带 token）
- 配对：``POST /api/pair``（凭 6 位配对码换 token）
- 状态：``GET /api/state``、``GET /api/history``、``GET /api/events``（SSE）
- 动作：``POST /api/send``、``/api/interrupt``、``/api/session/new``、
  ``/api/session/select``、``/api/permission``、``/api/question``

鉴权：``Authorization: Bearer <token>`` 或查询参数 ``token``（EventSource 不能带自定义头）。
"""

from __future__ import annotations

import json
import queue
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict
from urllib.parse import parse_qs, urlparse

from .bridge import change_model, model_choices
from .bridge import history_page, new_project_session, projects
from .bridge import interrupt as _interrupt
from .bridge import windows as _windows
from .bridge import new_session as _new_session
from .bridge import permission_answer as _permission_answer
from .bridge import question_answer as _question_answer
from .bridge import select_session as _select_session
from .bridge import send as _send_message
from .bridge import DEFAULT_TAIL, snapshot
from .uploads import MAX_BYTES, UploadError, send_files

PLUGIN_NAME = "mobile-remote"
WEB_DIR = Path(__file__).resolve().parent.parent / "web"
SSE_HEARTBEAT = 15.0
MAX_BODY = 256 * 1024
MAX_FILE_BODY = (MAX_BYTES + 2) // 3 * 4 + MAX_BODY

_STATIC = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/chat.js": ("chat.js", "application/javascript; charset=utf-8"),
    "/chat.css": ("chat.css", "text/css; charset=utf-8"),
    "/index.html": ("index.html", "text/html; charset=utf-8"),
    "/manifest.webmanifest": ("manifest.webmanifest", "application/manifest+json"),
    "/sw.js": ("sw.js", "application/javascript; charset=utf-8"),
    "/icon.svg": ("icon.svg", "image/svg+xml"),
}


class EventHub:
    """SSE 广播：每个连接一个队列，发布端永不阻塞。"""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._subs: list[queue.Queue] = []

    def subscribe(self) -> queue.Queue:
        q: queue.Queue = queue.Queue(maxsize=256)
        with self._lock:
            self._subs.append(q)
        return q

    def unsubscribe(self, q: queue.Queue) -> None:
        with self._lock:
            if q in self._subs:
                self._subs.remove(q)

    def publish(self, event: Dict[str, Any]) -> None:
        with self._lock:
            subs = list(self._subs)
        for q in subs:
            try:
                q.put_nowait(event)
            except queue.Full:
                try:
                    q.get_nowait()  # 丢最旧，保证新事件能进
                    q.put_nowait(event)
                except Exception:  # noqa: BLE001
                    pass

    def subscriber_count(self) -> int:
        with self._lock:
            return len(self._subs)


class _Handler(BaseHTTPRequestHandler):
    server_version = "DriFoxMobileRemote/0.5"
    protocol_version = "HTTP/1.1"

    # ── 基础工具 ──

    def log_message(self, fmt: str, *args: Any) -> None:  # noqa: A003
        return  # 静默，避免刷宿主 stderr

    @property
    def service(self) -> Any:
        return self.server.service  # type: ignore[attr-defined]

    def _json(self, payload: Dict[str, Any], status: int = 200) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _static(self, name: str, ctype: str) -> None:
        path = WEB_DIR / name
        try:
            body = path.read_bytes()
        except Exception:  # noqa: BLE001
            self._json({"ok": False, "error": "not found"}, 404)
            return
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(body)

    def _token(self) -> str:
        auth = self.headers.get("Authorization") or ""
        if auth.lower().startswith("bearer "):
            return auth[7:].strip()
        if urlparse(self.path).path != "/api/events":
            return ""
        query = parse_qs(urlparse(self.path).query)
        return (query.get("token") or [""])[0]

    def _authed(self) -> bool:
        record = self.service.auth.verify(self._token())
        if not record:
            if self.command == "POST":
                self.close_connection = True
            self._json({"ok": False, "error": "unauthorized"}, 401)
            return False
        self.service.auth.touch(str(record.get("device_id") or ""))
        return True

    def _body(self, limit: int = MAX_BODY) -> Dict[str, Any] | None:
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except (TypeError, ValueError):
            length = -1
        if not 0 < length <= limit:
            self.close_connection = True
            self._json({"ok": False, "error": "请求过大，请减少附件或文字" if length > limit else "请求长度无效"},
                       413 if length > limit else 400)
            return None
        try:
            raw = self.rfile.read(length)
            data = json.loads(raw.decode("utf-8"))
        except Exception:  # noqa: BLE001
            data = None
        if not isinstance(data, dict):
            self._json({"ok": False, "error": "请求内容无效"}, 400)
            return None
        return data

    # ── 路由 ──

    def do_GET(self) -> None:  # noqa: N802
        self._safe(self._handle_get)

    def _handle_get(self) -> None:
        route = urlparse(self.path).path
        if route in _STATIC:
            name, ctype = _STATIC[route]
            self._static(name, ctype)
            return
        if route == "/api/state":
            if not self._authed():
                return
            self._json(self.service.host_call(self.service.state, self._query_one("window_id"),
                                              self._query_one("session_id")))
            return
        if route == "/api/models":
            if not self._authed():
                return
            result = self.service.host_call(model_choices, self._query_one("window_id"),
                                            self._query_one("session_id"), self._query_one("provider"))
            self._json(result, 200 if result["ok"] else 409)
            return
        if route == "/api/messages":
            if not self._authed():
                return
            before = self._query_one("before")
            window_id = self._query_one("window_id")
            session_id = self._query_one("session_id")
            if not window_id or not session_id or not before.isascii() or not before.isdigit() or len(before) > 9:
                self._json({"ok": False, "error": "会话或消息位置无效"}, 400)
                return
            page = self.service.host_call(snapshot, window_id, DEFAULT_TAIL, int(before), session_id)
            if page["session_id"] != session_id:
                self._json({"ok": False, "error": "窗口已切换会话，请刷新"}, 409)
                return
            self._json({"ok": True, "messages": page["messages"]})
            return
        if route == "/api/history":
            if not self._authed():
                return
            raw = self._query_one("offset") or "0"
            if not raw.isascii() or not raw.isdigit() or len(raw) > 9:
                self._json({"ok": False, "error": "分页位置无效"}, 400)
                return
            page = self.service.host_call(history_page, self._query_one("project"), self._query_one("q"), int(raw))
            self._json({"ok": True, **page})
            return
        if route == "/api/projects":
            if not self._authed():
                return
            self._json({"ok": True, "projects": self.service.host_call(projects)})
            return
        if route == "/api/events":
            if not self._authed():
                return
            self._sse()
            return
        self._json({"ok": False, "error": "not found"}, 404)

    def do_POST(self) -> None:  # noqa: N802
        self._safe(self._handle_post)

    def _handle_post(self) -> None:
        route = urlparse(self.path).path
        if route == "/api/pair":
            body = self._body()
            if body is None:
                return
            result = self.service.auth.pair(str(body.get("code") or ""), str(body.get("device_name") or ""))
            if not result:
                self._json({"ok": False, "error": "配对码无效或已过期"}, 403)
                return
            self._json({"ok": True, **result})
            return

        if not self._authed():
            return
        body = self._body(MAX_FILE_BODY if route == "/api/send-files" else MAX_BODY)
        if body is None:
            return
        if route == "/api/unpair":
            record = self.service.auth.verify(self._token())
            self._json({"ok": bool(record and self.service.auth.revoke(record["device_id"]))})
            return
        window_id = str(body.get("window_id") or "")
        session_id = str(body.get("session_id") or "")

        call = self.service.host_call
        if not window_id or not session_id:
            self._json({"ok": False, "error": "窗口或会话信息已过期，请刷新手机页面"}, 409)
            return

        if route == "/api/model":
            result = call(change_model, window_id, session_id, str(body.get("provider") or ""),
                          str(body.get("model") or ""))
            self._json(result, 200 if result["ok"] else 409)
            return

        if route == "/api/send-files":
            try:
                ok = send_files(self.service.auth.data_dir(), body.get("files"),
                                lambda paths: call(_send_message, window_id, session_id, str(body.get("text") or ""), paths))
            except UploadError as exc:
                self._json({"ok": False, "error": str(exc)}, 400)
                return
            except OSError:
                self._json({"ok": False, "error": "电脑无法保存附件，请检查磁盘空间与目录权限"}, 500)
                return
            error = "附件未发送，请确认桌面会话仍在此窗口，并检查宿主是否支持附件"
        elif route == "/api/send":
            ok = call(_send_message, window_id, session_id, str(body.get("text") or ""))
            error = "发送失败，窗口或会话已变化"
        elif route == "/api/interrupt":
            ok = call(_interrupt, window_id, session_id)
            error = "当前会话已停止生成，或窗口已经切换"
        elif route == "/api/session/new":
            project = str(body.get("project") or "")
            if project:
                ok = call(new_project_session, window_id, session_id, project)
            else:
                ok = call(_new_session, window_id, session_id, str(body.get("title") or ""))
            error = "无法新建会话，请刷新后重试"
        elif route == "/api/session/select":
            ok = call(_select_session, window_id, session_id)
            if ok:
                rows = call(_windows)
                target = next((r["window_id"] for r in rows if r["session_id"] == session_id), window_id)
                self._json({"ok": True, "window_id": target, "session_id": session_id})
                return
            error = "无法恢复该会话，请检查历史记录和桌面窗口"
        elif route == "/api/permission":
            ok = call(_permission_answer, window_id, session_id, str(body.get("call_id") or ""), str(body.get("decision") or ""))
            error = "授权未提交，请确认桌面请求仍在等待"
        elif route == "/api/question":
            answer = str(body.get("text") or "").strip()
            ok = bool(answer) and call(_question_answer, window_id, session_id, str(body.get("call_id") or ""), answer)
            error = "请填写答案，并确认提问仍在等待"
        else:
            self._json({"ok": False, "error": "not found"}, 404)
            return
        self._json({"ok": ok, "error": "" if ok else error}, 200 if ok else 409)

    def _query_one(self, key: str) -> str:
        return (parse_qs(urlparse(self.path).query).get(key) or [""])[0]

    def _safe(self, handler) -> None:
        """路由异常兜底：不能让 handler 抛出去把连接直接掐掉。"""
        try:
            handler()
        except Exception as exc:  # noqa: BLE001
            try:
                self._json({"ok": False, "error": f"服务端异常：{exc}"}, 500)
            except Exception:  # noqa: BLE001
                pass

    # ── SSE ──

    def _sse(self) -> None:
        hub = self.service.hub
        q = hub.subscribe()
        try:
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "keep-alive")
            self.send_header("X-Accel-Buffering", "no")
            self.end_headers()
            self._sse_send({"type": "hello", "ts": time.time()})
            last_beat = time.time()
            token = self._token()
            while self.service.running() and self.service._httpd is self.server:
                try:
                    event = q.get(timeout=1.0)
                except queue.Empty:
                    event = None
                if not self.service.auth.is_valid(token):
                    break
                if event is not None:
                    self._sse_send(event)
                now = time.time()
                if now - last_beat >= SSE_HEARTBEAT:
                    self.wfile.write(b": ping\n\n")
                    self.wfile.flush()
                    last_beat = now
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass
        finally:
            self.close_connection = True
            hub.unsubscribe(q)

    def _sse_send(self, event: Dict[str, Any]) -> None:
        payload = json.dumps(event, ensure_ascii=False, default=str)
        self.wfile.write(f"data: {payload}\n\n".encode("utf-8"))
        self.wfile.flush()


def build_server(host: str, port: int, service: Any) -> ThreadingHTTPServer:
    """建服务实例（不启动）。端口被占用时抛 OSError。"""
    httpd = ThreadingHTTPServer((host, port), _Handler)
    httpd.daemon_threads = True
    httpd.service = service  # type: ignore[attr-defined]
    return httpd
