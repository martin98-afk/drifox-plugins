"""只提供固定的嵌入壳，图表和宿主操作不经过 HTTP。"""

import secrets
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


class _Shell(BaseHTTPRequestHandler):
    timeout = 3

    def log_message(self, *_):
        pass

    def do_GET(self):
        if self.path != self.server.route or self.headers.get("Host") != self.server.address:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(self.server.html)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; frame-src https://embed.diagrams.net",
        )
        self.end_headers()
        self.wfile.write(self.server.html)


class EditorShell(ThreadingHTTPServer):
    def __init__(self):
        self.html = Path(__file__).with_name("editor.html").read_bytes()
        super().__init__(("127.0.0.1", 0), _Shell)
        self.address = f"127.0.0.1:{self.server_port}"
        self.route = "/" + secrets.token_urlsafe(24)
        self.url = "http://" + self.address + self.route
        self.timeout = 0.2
        self.closed = threading.Event()
        threading.Thread(target=self._serve, daemon=True, name="drawio-shell").start()

    def _serve(self):
        try:
            while not self.closed.is_set():
                self.handle_request()
        finally:
            self.server_close()

    def stop(self, *_):
        self.closed.set()
