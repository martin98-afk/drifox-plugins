"""使用本地模拟应用，验证地址、命名接口、上传和下载边界。"""

import importlib.util
import json
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("gradio_test_ui", ROOT / "ui/__init__.py")
pkg = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = pkg
spec.loader.exec_module(pkg)
from gradio_test_ui import client  # noqa: E402


class App(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def send(self, data, kind="application/json"):
        data = data if isinstance(data, bytes) else json.dumps(data).encode()
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path in ["/gradio_api/info", "/legacy/info"]:
            self.send({"named_endpoints": {"/echo": {"parameters": []}, "/../bad": {"parameters": []}}})
        elif self.path == "/gradio_api/call/echo/ticket":
            self.send(
                b'event: heartbeat\ndata: null\n\nevent: generating\ndata: ["x"]\n\nevent: complete\ndata: ["ok"]\n\n',
                "text/event-stream",
            )
        elif self.path == "/gradio_api/file=/out/img.png":
            self.send(b"result", "application/octet-stream")
        else:
            self.send_error(404)

    def do_POST(self):
        body = self.rfile.read(int(self.headers["Content-Length"]))
        if self.path == "/gradio_api/upload":
            self.server.upload = body
            self.send(["/tmp/test.png"])
        elif self.path == "/gradio_api/call/echo":
            self.server.payload = json.loads(body)
            self.send({"event_id": "ticket"})
        else:
            self.send_error(404)


class TestGradio(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        server = cls.server = ThreadingHTTPServer(("127.0.0.1", 0), App)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        cls.base = f"http://127.0.0.1:{server.server_port}"
        cls.api = cls.base + "/gradio_api"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self):
        self.stop = threading.Event()

    def test_space_id_or_direct_url(self):
        self.assertEqual(client.normalize("https://huggingface.co/spaces/owner/demo/"), "owner/demo")
        self.assertEqual(client.normalize("some-name/fun.1"), "some-name/fun.1")
        self.assertEqual(client.resolve(self.base + "/mount/", self.stop), self.base + "/mount")
        for value in (
            "file:///tmp/x",
            "https://u:p@localhost",
            "http://localhost:999999",
            "https://x/?key=123",
            "https://huggingface.co/foo",
            "not a URL",
        ):
            with self.assertRaises(ValueError):
                client.normalize(value)

    def test_modern_and_legacy_prefix(self):
        for key, expect in [(self.base, self.api), (self.base + "/legacy", self.base + "/legacy")]:
            url, methods = client.describe(key, self.stop)
            self.assertEqual(url, expect)
            self.assertEqual(list(methods), ["/echo"])

    def test_file_roundtrip(self):
        with tempfile.TemporaryDirectory() as work:
            source = Path(work) / "in.png"
            source.write_bytes(b"uploaded")
            events = []
            result = client.predict(self.api, "/echo", ["你好", source, False], self.stop, events.append)
            self.assertEqual(result, ["ok"])
            self.assertIn(b"uploaded", self.server.upload)
            self.assertEqual(self.server.payload["data"][1]["meta"]["_type"], "gradio.FileData")
            self.assertEqual(self.server.payload["data"][0], "你好")
            self.assertIn("应用正在生成结果…", events)
            path = Path(work) / "out.png"
            url = self.api + "/file=/out/img.png"
            self.assertEqual(client.download(url, path, self.stop).read_bytes(), b"result")

    def test_only_same_service_file_routes(self):
        unsafe = [
            {"path": "local", "url": url}
            for url in [
                "file:///tmp/a",
                "https://example.invalid/gradio_api/file=a",
                self.base + "/other",
                self.base + "/gradio_api/upload",
            ]
        ]
        self.assertEqual(client.files(self.api, unsafe), {})
        output = [
            "ok",
            {"path": "/tmp/file with space", "orig_name": "../ok.png", "meta": {"_type": "gradio.FileData"}},
        ]
        self.assertEqual(client.files(self.api, output), {self.api + "/file=/tmp/file%20with%20space": "ok.png"})
        self.assertNotIn("/tmp/", client.summary(output, []))

    def test_mixed_results_skip_bad_file_descriptors(self):
        url = self.api + "/file=/out/img.png"
        result = [
            {"path": "无效", "meta": "文本"},
            {"path": "无效", "url": "http://["},
            {"path": "img.png", "url": url},
        ]
        self.assertEqual(client.files(self.api, result), {url: "img.png"})

    def test_stop_error_and_disconnect(self):
        for lines in [["event: error", "data: null"], ["event: heartbeat", "data: null"]]:
            with self.assertRaises(ValueError):
                client.events(lines, self.stop, lambda _: None)
        self.stop.set()
        with self.assertRaises(InterruptedError):
            client.events(["event: complete", "data: []"], self.stop, lambda _: None)
        with tempfile.TemporaryDirectory() as work:
            dest = Path(work) / "keep.txt"
            dest.write_text("原文", encoding="utf-8")
            with self.assertRaises(InterruptedError):
                client.download(self.api + "/file=/out/img.png", dest, self.stop)
            self.assertEqual(dest.read_text(encoding="utf-8"), "原文")
            self.assertEqual(list(Path(work).iterdir()), [dest])
