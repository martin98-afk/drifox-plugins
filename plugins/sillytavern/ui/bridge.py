"""仅供当前酒馆页面的回环接口，支持流式、非流式和停止生成。"""

from __future__ import annotations

import json
import queue
import secrets
import select
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .models import InvalidRequest, create_turn


def _failure_message(result):
    # 宿主异常可能带服务商响应、请求地址和凭据，只将已识别的原因映射到固定提示。
    if result.timed_out:
        return "生成超时。"
    error = getattr(result, "error", None)
    if isinstance(error, str) and error.startswith("模型客户端初始化失败"):
        return "模型客户端初始化失败，请重启 DriFox 后重新生成。"
    return "DriFox 生成失败，请在主窗口确认当前模型可用后重试。"


class Bridge(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False

    def __init__(self, routes, config, engine):
        super().__init__(("127.0.0.1", 0), _Handler)
        self.ticket = secrets.token_urlsafe(32)
        self.endpoint = f"http://127.0.0.1:{self.server_port}/v1"
        self.routes, self.config, self.engine = routes, config, engine
        self.closed = threading.Event()
        self.slots = threading.BoundedSemaphore(4)
        self.timeout = 0.25
        threading.Thread(target=self._serve, daemon=True, name="sillytavern-api").start()

    def _serve(self):
        try:
            while not self.closed.is_set():
                self.handle_request()
        finally:
            self.server_close()

    def close(self, *_):
        self.closed.set()


class _Handler(BaseHTTPRequestHandler):
    timeout = 15

    def log_message(self, *_):
        pass  # 不记录请求头、聊天正文或用户数据

    def _json(self, status, data):
        payload = json.dumps(data, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def _error(self, status, message):
        self._json(status, {"error": {"message": message}})

    def do_POST(self):
        server = self.server
        if self.path != "/v1/chat/completions" or self.headers.get("Origin"):
            return self._error(403, "只接受本机酒馆后端请求。")
        ticket = self.headers.get("X-DriFox-Ticket", "")
        if not secrets.compare_digest(ticket.encode(), server.ticket.encode()) or server.closed.is_set():
            return self._error(403, "酒馆连接已过期，请重新连接 DriFox。")
        if not server.slots.acquire(blocking=False):
            return self._error(429, "正在处理其他请求，请稍后重试。")
        try:
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= 32 * 1024 * 1024:
                    return self._error(413, "请求为空或超过 32 MB。")
                body = json.loads(self.rfile.read(length))
                if not isinstance(body, dict):
                    raise ValueError
            except (ValueError, RecursionError):
                return self._error(400, "请求格式无效。")
            try:
                session, messages = create_turn(body, server.routes, server.config, server.engine)
            except InvalidRequest as exc:
                return self._error(400, str(exc))
            except Exception:
                return self._error(503, "DriFox 独立会话不可用，请检查插件权限。")
            self._reply(session, messages, bool(body.get("stream")))
        except OSError:
            pass  # 酒馆停止生成或窗口已关闭
        finally:
            server.slots.release()

    def _event(self, data):
        text = data if isinstance(data, str) else json.dumps(data, ensure_ascii=False)
        self.wfile.write(f"data: {text}\n\n".encode())

    def _reply(self, session, messages, stream):
        events = queue.SimpleQueue()
        stopped = threading.Event()

        def run():
            try:
                callbacks = {}
                if stream:
                    callbacks = {
                        "content_received": lambda text: events.put(("content", text)),
                        "reasoning_content_received": lambda text: events.put(("reasoning_content", text)),
                    }
                if stopped.is_set():
                    return
                result = session.turn(messages=messages, tools=[], callbacks=callbacks, timeout=300)
                if result.ok:
                    events.put(("done", result.text))
                else:
                    events.put(("error", _failure_message(result)))
            except Exception:
                events.put(("error", "DriFox 请求失败，请检查模型连接。"))
            finally:
                session.cleanup()

        threading.Thread(target=run, daemon=True, name="sillytavern-turn").start()
        finished = sent = False
        try:
            if stream:
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
            while not self.server.closed.is_set():
                if select.select([self.connection], [], [], 0)[0]:
                    return
                try:
                    kind, text = events.get(timeout=0.15)
                except queue.Empty:
                    continue
                finished = kind in ("done", "error")
                if kind == "error" or (kind == "done" and not text and not sent):
                    reason = text or "模型未返回文字。"
                    if not stream:
                        return self._error(502, reason)
                    self._event({"error": {"message": reason}})
                    return self._event("[DONE]")
                if not stream:
                    message = {"role": "assistant", "content": text}
                    return self._json(
                        200, {"choices": [{"index": 0, "message": message, "finish_reason": "stop"}]}
                    )
                if kind == "done":
                    if not sent:
                        self._event({"choices": [{"index": 0, "delta": {"content": text}}]})
                    self._event({"choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}]})
                    return self._event("[DONE]")
                if isinstance(text, str) and text:
                    sent |= kind == "content"
                    self._event({"choices": [{"index": 0, "delta": {kind: text}}]})
        finally:
            if not finished:
                stopped.set()
                session.cancel()
