"""仅允许持有本次凭据的本机后端调用，网页没有模型接口。"""

import json
import queue
import secrets
import select
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


def model_error(result):
    # 只上报可操作的分类，不向网页和提示栏回显服务商返回的原始请求。
    detail = str(getattr(result, "error", "")).lower()
    if "401" in detail or "unauthorized" in detail or "authenticationerror" in detail:
        return "当前模型认证失败，请在 DriFox 供应商设置中检查登录或密钥。"
    if "429" in detail or "ratelimit" in detail:
        return "当前模型请求受限，请检查可用额度或稍后重试。"
    if getattr(result, "timed_out", False) or "timeout" in detail:
        return "当前模型回复超时，请检查网络或切换模型。"
    return "DriFox 模型请求失败，请检查当前模型和网络。"


def messages(body):
    items = body.get("messages")
    if not isinstance(items, list) or not items or body.get("tools") or body.get("functions"):
        raise ValueError
    clean = []
    for item in items:
        if not isinstance(item, dict) or item.get("role") not in ("system", "assistant", "user"):
            raise ValueError
        value = item.get("content")
        if isinstance(value, list):
            if not all(isinstance(part, dict) and (part.get("type") == "text" or (
                    part.get("type") == "image_url" and isinstance(part.get("image_url"), dict)
                    and str(part["image_url"].get("url", "")).startswith("data:image/"))) for part in value):
                raise ValueError
        elif not isinstance(value, str):
            raise ValueError
        clean.append({"role": item["role"], "content": value})
    return clean


class Bridge(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, create, embedding):
        super().__init__(("127.0.0.1", 0), Handler)
        self.origin = f"http://127.0.0.1:{self.server_port}"
        self.ticket = secrets.token_urlsafe(36)
        self.create = create
        self.embedding = embedding
        self.lock = threading.Lock()
        self.slots = threading.BoundedSemaphore(2)
        self.remaining = 0
        self.sessions = set()
        self.closed = False
        self.authorize = None
        self.report = None
        self.prompt_lock = threading.Lock()
        threading.Thread(target=self.serve_forever, args=(.12,), daemon=True).start()

    def enable(self, amount):
        with self.lock:
            if not self.closed:
                self.remaining = amount or float("inf")

    def pause(self):
        with self.lock:
            self.remaining = 0
            sessions = list(self.sessions)
        for session in sessions:
            try:
                session.cancel()
            except RuntimeError:
                pass

    def close(self):
        if not self.closed:
            self.closed = True
            self.pause()
            self.shutdown()
            self.server_close()


class Handler(BaseHTTPRequestHandler):
    timeout = 15

    def log_message(self, *_):
        pass

    def reply(self, status, value):
        raw = json.dumps(value, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        if status >= 400:
            # 模型端已自行处理重试，外层 SDK 不应再次扣次数或弹授权框。
            self.send_header("x-should-retry", "false")
        self.end_headers()
        self.wfile.write(raw)

    def error(self, code, message):
        report = self.server.report
        if report and code >= 500:
            report(message)
        self.reply(code, {"error": {"message": message}})

    def do_POST(self):
        server = self.server
        if self.headers.get("Origin") or not secrets.compare_digest(
            self.headers.get("Authorization", "").encode(), ("Bearer " + server.ticket).encode()
        ):
            return self.error(403, "连接凭据无效。")
        if not server.slots.acquire(False):
            return self.error(429, "模型繁忙。")
        try:
            try:
                size = int(self.headers.get("Content-Length", "0"))
                if not 0 < size <= 16 * 1024**2:
                    raise ValueError
                body = json.loads(self.rfile.read(size))
                if not isinstance(body, dict):
                    raise ValueError
                if self.path == "/v1/embeddings" and server.embedding:
                    return self.reply(200, server.embedding(body.get("input")))
                if self.path != "/v1/chat/completions" or body.get("model") != "drifox-current":
                    raise ValueError
                clean = messages(body)
            except (TypeError, ValueError, RecursionError):
                return self.error(400, "请求格式不支持。")
            self.turn(clean, body.get("stream") is True)
        except OSError:
            pass
        finally:
            server.slots.release()

    def turn(self, clean, stream):
        server = self.server
        # 仅已验证凭据和请求体的聊天才可触发确认，等待界面时不占用会话锁。
        if not server.remaining and not server.closed and server.authorize:
            with server.prompt_lock:
                ask = server.authorize
                if ask and not server.remaining and not server.closed:
                    ask()
        with server.lock:
            if server.closed or server.remaining <= 0:
                return self.error(403, "请在工作页连接 DriFox 模型。")
        try:
            session = server.create()
        except Exception:
            return self.error(503, "当前模型不可用。")
        with server.lock:
            if server.closed or server.remaining <= 0:
                session.cleanup()
                return self.error(403, "本轮授权已结束。")
            server.remaining -= 1
            server.sessions.add(session)
        events = queue.SimpleQueue()
        ident = "chatcmpl-" + secrets.token_hex(10)

        def run():
            try:
                result = session.turn(messages=clean, tools=[], timeout=180,
                                      callbacks={"content_received": lambda s: events.put(("text", s))})
                events.put(("done", result.text) if result.ok else ("error", model_error(result)))
            except Exception:
                events.put(("error", "DriFox 模型会话异常，请检查当前模型配置。"))
            finally:
                with server.lock:
                    server.sessions.discard(session)
                session.cleanup()

        def chunk(content, stop=False):
            part = {"content": content} if not stop else {}
            data = {"object": "chat.completion.chunk", "id": ident, "created": int(time.time()),
                    "model": "drifox-current", "choices": [{"index": 0, "delta": part,
                    "finish_reason": "stop" if stop else None}]}
            self.wfile.write(b"data: " + json.dumps(data).encode() + b"\n\n")

        sent = done = False
        threading.Thread(target=run, daemon=True).start()
        try:
            while True:
                try:
                    kind, text = events.get(timeout=.25)
                except queue.Empty:
                    if server.closed or select.select([self.connection], [], [], 0)[0]:
                        return
                    continue
                if kind == "error":
                    if not sent:
                        return self.error(502, text)
                    report = server.report
                    if report:
                        report(text)
                    self.wfile.write(b'data: {"error":{"message":"DriFox generation failed"}}\n\n')
                    return
                done = kind == "done"
                if stream:
                    if not sent:
                        self.send_response(200)
                        self.send_header("Content-Type", "text/event-stream")
                        self.end_headers()
                    if not done or not sent:
                        chunk(text)
                    sent = True
                    if done:
                        chunk("", True)
                        self.wfile.write(b"data: [DONE]\n\n")
                        return
                elif done:
                    return self.reply(200, {"id": ident, "object": "chat.completion",
                        "created": int(time.time()), "model": "drifox-current",
                        "choices": [{"index": 0, "message": {"role": "assistant", "content": text},
                                     "finish_reason": "stop"}]})
        finally:
            if not done:
                session.cancel()
