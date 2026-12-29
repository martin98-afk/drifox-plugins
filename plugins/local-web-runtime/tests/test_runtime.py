"""只连接本进程创建的回环服务，不访问外网和用户数据。"""

import http.client
import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

spec = importlib.util.spec_from_file_location("test_runtime_ui", Path(__file__).parents[1] / "ui/__init__.py")
sys.modules[spec.name] = package = importlib.util.module_from_spec(spec)
spec.loader.exec_module(package)
from test_runtime_ui import bridge, local  # noqa: E402


class RuntimeTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.cfg = {}
        self.start = Mock()
        self.app = SimpleNamespace(
            NAME="fixture", PORT=8188, PATH="/", MODEL=False,
            capability={"storage.data_dir": tmp.name, "plugin.config.read": self.cfg.get,
                        "process.start": self.start}.get,
            options=lambda read, number: {}, identify=Mock(return_value=True), launch=Mock(),
            validate=Mock(), prepare=Mock(), install=Mock(),
        )

    def test_existing_service_does_not_install(self):
        run = local.Local(self.app)
        self.assertEqual("online", run.connect("install"))
        self.app.install.assert_not_called()
        self.app.launch.assert_not_called()

    def test_occupied_and_protected_ports(self):
        for error, state in ((ValueError(), "occupied"), (PermissionError(), "protected")):
            self.app.identify.side_effect = error
            self.assertEqual(local.Local(self.app).connect("start"), state)
        self.app.launch.assert_not_called()

    def test_no_automatic_download(self):
        self.app.identify.side_effect = ConnectionRefusedError
        self.assertEqual("offline", local.Local(self.app).connect("auto"))
        self.app.install.assert_not_called()
        self.start.assert_not_called()

    def test_refuse_unmarked_or_foreign_copy(self):
        self.app.identify.side_effect = ConnectionRefusedError
        run = local.Local(self.app)
        run.root.mkdir(parents=True)
        for marker in (None, "another-app"):
            if marker:
                (run.root / ".drifox-managed").write_text(marker)
            with self.assertRaises(RuntimeError):
                run.connect("start")
        self.app.prepare.assert_not_called()
        self.app.launch.assert_not_called()

    def test_explicit_dir_is_never_prepared(self):
        self.cfg["install_dir"] = str(local.Local(self.app).base)
        run = local.Local(self.app)
        self.app.identify.side_effect = [ConnectionRefusedError(), ConnectionRefusedError(), True]
        self.app.launch.return_value = 22
        with patch.object(local, "running", return_value=True), patch.object(run.cancel, "wait", return_value=False):
            self.assertEqual("online", run.connect("start"))
        self.assertIsNone(run.bridge)
        self.app.prepare.assert_not_called()
        local.release(self.app)
        self.assertTrue(run.cancel.is_set())

    def test_bad_port_or_relative_path(self):
        for port in (0, 65536, "0.0.0.0", "8000/a"):
            self.cfg["web_port"] = port
            with self.assertRaises(ValueError):
                local.Local(self.app)
        self.cfg.clear()
        self.cfg["install_dir"] = "relative"
        with self.assertRaises(ValueError):
            local.Local(self.app)

    def test_process_access_checked_before_start(self):
        self.app.capability = {"storage.data_dir": "/tmp", "plugin.config.read": self.cfg.get}.get
        with self.assertRaises(RuntimeError):
            local.Local(self.app).start(["never"])


class BridgeTests(unittest.TestCase):
    def setUp(self):
        self.session = Mock()

        def respond(**kwargs):
            kwargs["callbacks"]["content_received"]("早安")
            return SimpleNamespace(ok=True, text="早安")

        self.session.turn.side_effect = respond
        self.server = bridge.Bridge(lambda: self.session, None)
        self.addCleanup(self.server.close)
        self.body = {"model": "drifox-current", "messages": [{"role": "user", "content": "你好"}]}

    def call(self, **headers):
        auth = {"Authorization": "Bearer " + self.server.ticket}
        conn = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=3)
        try:
            conn.request("POST", "/v1/chat/completions", json.dumps(self.body), {**auth, **headers})
            res = conn.getresponse()
            self.retry = res.getheader("x-should-retry")
            return res.status, res.read()
        finally:
            conn.close()

    def test_default_deny_explicit_budget_and_pause(self):
        self.assertEqual(self.call()[0], 403)
        self.server.enable(1)
        code, data = self.call()
        self.assertEqual(code, 200)
        self.assertEqual(json.loads(data)["choices"][0]["message"]["content"], "早安")
        self.assertEqual(self.call()[0], 403)
        self.server.enable(1)
        self.server.pause()
        self.assertEqual(self.call()[0], 403)
        self.assertEqual(self.session.turn.call_count, 1)
        self.assertEqual(self.session.turn.call_args.kwargs["tools"], [])

    def test_no_browser_or_foreign_credentials(self):
        self.server.enable(1)
        self.assertEqual(self.call(Origin="https://invalid.example")[0], 403)
        self.assertEqual(self.call(Authorization="Bearer invalid")[0], 403)
        self.assertEqual(self.server.remaining, 1)

    def test_unlimited_still_pauses(self):
        self.server.enable(0)
        self.assertEqual(self.call()[0], 200)
        self.assertEqual(self.server.remaining, float("inf"))
        self.server.pause()
        self.assertEqual(self.call()[0], 403)

    def test_stream(self):
        self.server.enable(1)
        self.body["stream"] = True
        status, content = self.call()
        self.assertEqual(status, 200)
        self.assertTrue(content.endswith(b"data: [DONE]\n\n"))
        self.assertEqual(json.loads(content.splitlines()[0][6:])["choices"][0]["delta"]["content"], "早安")

    def test_tools_and_remote_images_rejected(self):
        self.server.enable(1)
        self.body["tools"] = [{"type": "function"}]
        self.assertEqual(self.call()[0], 400)
        self.body.pop("tools")
        self.body["messages"][0]["content"] = [{"type": "image_url", "image_url": {"url": "http://example.org"}}]
        self.assertEqual(self.call()[0], 400)
        self.session.turn.assert_not_called()

    def test_first_message_waits_for_permission_and_is_delivered_once(self):
        def confirm():
            self.server.enable(2)

        self.server.authorize = Mock(side_effect=confirm)
        for _ in range(2):
            self.assertEqual(self.call()[0], 200)
        self.server.authorize.assert_called_once()
        self.assertEqual(self.session.turn.call_count, 2)
        self.assertEqual(self.server.remaining, 0)

    def test_declined_permission_never_calls_model(self):
        self.server.authorize = Mock()
        self.assertEqual(self.call()[0], 403)
        self.server.authorize.assert_called_once()
        self.session.turn.assert_not_called()

    def test_auth_failure_does_not_retry_or_leak_details(self):
        self.server.report = Mock()
        self.server.enable(1)
        self.session.turn.side_effect = lambda **_: SimpleNamespace(ok=False, error="HTTP 401 private")
        status, data = self.call()
        self.assertEqual(status, 502)
        self.assertEqual(self.retry, "false")
        message = json.loads(data)["error"]["message"]
        self.assertIn("登录", message)
        self.assertNotIn("private", message)
        self.server.report.assert_called_once_with(message)

    def test_unauthenticated_requests_never_open_consent(self):
        self.server.authorize = Mock()
        self.assertEqual(self.call(Origin="https://invalid.example")[0], 403)
        self.assertEqual(self.call(Authorization="Bearer invalid")[0], 403)
        self.server.authorize.assert_not_called()
