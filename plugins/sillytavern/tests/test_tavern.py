"""不依赖 Qt、Node、外部模型或真实的用户数据。"""

import http.client
import importlib.util
import io
import json
import os
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

PLUGIN = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("tavern_test_ui", PLUGIN / "ui/__init__.py")
package = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = package
spec.loader.exec_module(package)
from tavern_test_ui import bridge, install, models, service  # noqa: E402


class InstallationTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.cancel = threading.Event()

    def test_dependency_and_bundled_node(self):
        manifest = json.loads((PLUGIN / ".drifox-plugin/plugin.json").read_text(encoding="utf-8"))
        self.assertIn("node-runtime", manifest["dependencies"]["plugins"])
        info = SimpleNamespace(path=self.root)
        plugins = {"get": lambda name: info, "is_enabled": lambda name: name == "node-runtime"}
        directory = self.root / "deps" / sys.platform
        node = directory / ("node.exe" if os.name == "nt" else "bin/node")
        cli = directory / (
            "node_modules/npm/bin/npm-cli.js" if os.name == "nt" else "lib/node_modules/npm/bin/npm-cli.js"
        )
        for file in [node, cli]:
            file.parent.mkdir(parents=True, exist_ok=True)
            file.touch(mode=0o755)
        with patch.object(install.shutil, "which", return_value=None):
            self.assertEqual(install.node_path(plugins), str(node))
            self.assertEqual(install._npm_command(str(node)), [str(node), str(cli)])
        plugins["is_enabled"] = lambda _: False
        with self.assertRaisesRegex(RuntimeError, "node-runtime"):
            install.node_path(plugins)

    def test_verify_before_extracting(self):
        stream = io.BytesIO(b"bad")
        stream.geturl = lambda: "https://example.invalid"
        with patch.object(install, "urlopen", return_value=stream), patch.object(install, "_SIZE", 3):
            with self.assertRaisesRegex(RuntimeError, "校验失败"):
                install._download(self.root / "release.zip", Mock(), self.cancel)

    def test_source_host_paths_survive_child_working_directory(self):
        # 源码版从 .drifox 发现插件，但启动 npm 和 server.js 时会另设 cwd。
        data = self.root / ".drifox"
        runtime = data / "plugins/node-runtime"
        base = runtime / "deps" / sys.platform
        node = base / ("node.exe" if os.name == "nt" else "bin/node")
        cli = base / (
            "node_modules/npm/bin/npm-cli.js" if os.name == "nt" else "lib/node_modules/npm/bin/npm-cli.js"
        )
        for file in (node, cli):
            file.parent.mkdir(parents=True, exist_ok=True)
            file.touch(mode=0o755)
        info = SimpleNamespace(path=Path(".drifox/plugins/node-runtime"))
        plugins = {"get": lambda _: info, "is_enabled": lambda _: True}
        with (
            patch("os.getcwd", return_value=str(self.root)),
            patch.object(install.shutil, "which", return_value=None),
        ):
            cfg = service.settings({}.get, ".drifox")
            executable = install.node_path(plugins)
            npm = install._npm_command(executable)
        self.assertEqual(cfg.root, data / "plugin_data/sillytavern/server")
        self.assertEqual(service.command(executable, cfg.port)[0], str(node))
        self.assertEqual(npm, [str(node), str(cli)])

    def test_relative_path_fallback(self):
        info = SimpleNamespace(path=self.root / "no-bundle")
        plugins = {"get": lambda _: info, "is_enabled": lambda _: True}
        tools = "local tools"
        with patch.object(install.shutil, "which", side_effect=lambda name, **_: os.path.join(tools, name)):
            node = install.node_path(plugins)
            self.assertEqual(node, str(Path.cwd() / tools / "node"))
            if os.name != "nt":
                self.assertEqual(install._npm_command(node), [str(Path.cwd() / tools / "npm")])

    def test_settings_and_launch(self):
        for value in (0, 65536, -1, "10.5", "8000; echo"):
            with self.assertRaises(ValueError):
                service.settings({"web_port": value}.get, self.root)
        cfg = service.settings({"web_port": "8999", "auto_start": "false"}.get, self.root)
        self.assertFalse(cfg.auto_start)
        self.assertEqual(cfg.origin, "http://127.0.0.1:8999")
        args = service.command("/tmp/local node", cfg.port)
        self.assertEqual(args[:4], ["/tmp/local node", "server.js", "--port", "8999"])
        for flag in ["--listen", "--browserLaunchEnabled", "--enableIPv6"]:
            self.assertEqual(args[args.index(flag) + 1], "false")
        with self.assertRaises(ValueError):
            service.Settings(self.root, directory="../other").root

    def test_reuse_and_no_implicit_download(self):
        cfg = service.Settings(self.root)
        start = Mock()
        for state in service.State:
            if state is service.State.STARTED:
                continue
            with patch.object(service, "probe", return_value=state):
                self.assertEqual(service.connect(cfg, "auto", start, Mock(), self.cancel), state)
        start.assert_not_called()
        self.cancel.set()
        with patch.object(service, "probe", return_value=service.State.OFFLINE):
            with self.assertRaises(InterruptedError):
                service.connect(cfg, "install", start, Mock(), self.cancel)
        start.assert_not_called()

    def test_no_overwrite(self):
        target = self.root / "server"
        target.mkdir()
        (target / "mine").write_text("保留", encoding="utf-8")
        with (
            patch.object(service, "probe", return_value=service.State.OFFLINE),
            patch.object(install, "node_path", return_value="node"),
            patch.object(install, "install") as download,
        ):
            with self.assertRaisesRegex(RuntimeError, "server.js"):
                service.connect(service.Settings(self.root), "install", Mock(), Mock(), self.cancel)
            download.assert_not_called()
        self.assertEqual((target / "mine").read_text(encoding="utf-8"), "保留")

    def test_only_local_manifest(self):
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(self.server.code)
                self.send_header("Location", "/other")
                self.end_headers()
                self.wfile.write(self.server.payload)
                self.server.request_path = self.path

            def log_message(self, *_):
                pass

        with HTTPServer(("127.0.0.1", 0), Handler) as server:
            for code, name, state in [
                (302, "SillyTavern", service.State.OCCUPIED),
                (401, "SillyTavern", service.State.PROTECTED),
                (200, "Other", service.State.OCCUPIED),
                (200, "SillyTavern", service.State.ONLINE),
            ]:
                server.code, server.payload = code, json.dumps({"name": name}).encode()
                thread = threading.Thread(target=server.handle_request, daemon=True)
                thread.start()
                self.assertEqual(service.probe(server.server_port), state)
                thread.join(2)
                self.assertEqual(server.request_path, "/manifest.json")


class RoutingTests(unittest.TestCase):
    def test_catalog(self):
        providers = [{"id": "a", "API_KEY": "secret"}, {"id": "b"}, {"id": "c", "capability_type": "embedding"}]
        choices, routes = models.catalog(
            lambda: providers, lambda _: [{"name": "m"}, {"name": "m"}, {"name": "x", "capability_type": "image"}]
        )
        self.assertEqual([routes[c["id"]] for c in choices], [None, ("a", "m"), ("b", "m")])
        self.assertNotIn("secret", json.dumps(choices))

    def test_selected_model_and_sampling(self):
        config = Mock(return_value={"config_id": "p", "模型名称": "m"})
        engine = Mock()
        body = {
            "model": "x",
            "max_tokens": 123,
            "temperature": 0.0,
            "top_p": 3,
            "API_KEY": "rogue",
            "tools": [{}],
            "messages": [
                {"role": "system", "content": "角色"},
                {"role": "system", "content": "世界书"},
                {"role": "user", "content": [{"type": "text", "text": "你好"}], "tools": [{}]},
            ],
        }
        _, messages = models.create_turn(body, {"x": ("p", "m")}, config, engine)
        config.assert_called_once_with("p", "m")
        self.assertEqual([m["role"] for m in messages], ["system", "system", "user"])
        self.assertNotIn("tools", messages[-1])
        self.assertEqual(
            engine.call_args.kwargs["model_config_override"],
            {"config_id": "p", "模型名称": "m", "温度": 0, "最大输出": 123, "API_KEY": ""},
        )
        self.assertEqual(engine.call_args.kwargs["permission_strategy"], "auto_deny")
        config.return_value["config_id"] = "other"
        with self.assertRaises(models.InvalidRequest):
            models.create_turn(body, {"x": ("p", "m")}, config, engine)

    def test_private_context_excluded(self):
        rows = models.conversation(
            {
                "messages": [
                    {"role": "system", "content": "hidden"},
                    {"role": "assistant", "content": "hidden", "hidden": True},
                    {
                        "role": "user",
                        "content": [
                            {"type": "text", "text": "正文"},
                            {"type": "image_url", "image_url": "hidden"},
                        ],
                    },
                    {"role": "assistant", "reasoning_content": "hidden", "content": "答复"},
                    {"role": "tool", "content": "hidden"},
                ]
            }
        )
        self.assertEqual(rows, [{"is_user": True, "mes": "正文"}, {"is_user": False, "mes": "答复"}])
        data = {
            "group": True,
            "name": "群聊",
            "messages": [{"name": "甲", "text": "你好"}, {"user": True, "text": "好"}],
        }
        a, b = models.snapshot(data), models.snapshot(data)
        self.assertNotEqual(a["session_id"], b["session_id"])
        self.assertEqual(
            a["messages"], [{"role": "assistant", "content": "甲：你好"}, {"role": "user", "content": "好"}]
        )


class BridgeTests(unittest.TestCase):
    def setUp(self):
        self.session = Mock()
        self.engine = Mock(return_value=self.session)
        self.server = bridge.Bridge({"x": None}, Mock(), self.engine)
        self.addCleanup(self.server.close)
        self.body = {"model": "x", "messages": [{"role": "user", "content": "测试"}]}

    def post(self, **headers):
        conn = http.client.HTTPConnection(*self.server.server_address, timeout=3)
        self.addCleanup(conn.close)
        conn.request(
            "POST",
            "/v1/chat/completions",
            json.dumps(self.body),
            {"X-DriFox-Ticket": self.server.ticket, **headers},
        )
        with conn.getresponse() as resp:
            return resp.status, resp.read().decode()

    def test_reject_unauthorized_requests(self):
        self.assertEqual(self.post(**{"X-DriFox-Ticket": "bad"})[0], 403)
        self.assertEqual(self.post(Origin="https://example.invalid")[0], 403)
        self.body["model"] = "forged"
        self.assertEqual(self.post()[0], 400)
        self.body.update(model="x", messages=[{"role": "tool", "content": "no"}])
        self.assertEqual(self.post()[0], 400)
        self.engine.assert_not_called()

    def test_do_not_leak_engine_exceptions(self):
        self.engine.side_effect = ValueError("private credentials")
        status, data = self.post()
        self.assertEqual(status, 503)
        self.assertNotIn("private", data)

    def test_client_init_failure_ends_stream_without_exposing_diagnostics(self):
        self.body["stream"] = True
        self.session.turn.return_value = SimpleNamespace(
            ok=False, timed_out=False, error="模型客户端初始化失败，private diagnostic"
        )
        status, data = self.post()
        self.assertEqual(status, 200)
        self.assertIn("模型客户端初始化失败", data)
        self.assertIn("重启 DriFox", data)
        self.assertNotIn("private", data)
        self.assertTrue(data.endswith("data: [DONE]\n\n"))

    def test_unknown_engine_error_does_not_blame_quota_or_expose_details(self):
        self.session.turn.return_value = SimpleNamespace(ok=False, timed_out=False, error="private diagnostic")
        status, data = self.post()
        self.assertEqual(status, 502)
        self.assertNotIn("配额", data)
        self.assertNotIn("private", data)

    def test_non_stream(self):
        self.session.turn.return_value = SimpleNamespace(ok=True, text="回复")
        status, data = self.post()
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(data)["choices"][0]["message"]["content"], "回复")
        self.assertEqual(self.session.turn.call_args.kwargs["tools"], [])
        self.session.cleanup.assert_called_once()

    def test_stream(self):
        def turn(callbacks, **kwargs):
            callbacks["content_received"]("回复")
            return SimpleNamespace(ok=True, text="回复")

        self.session.turn.side_effect = turn
        self.body["stream"] = True
        status, data = self.post()
        self.assertEqual(status, 200)
        self.assertEqual(data.count("回复"), 1)
        self.assertTrue(data.endswith("data: [DONE]\n\n"))

    def test_close_cancels_active_turn(self):
        entered, stop, done = threading.Event(), threading.Event(), threading.Event()

        def turn(**kwargs):
            entered.set()
            stop.wait(3)
            return SimpleNamespace(ok=False, timed_out=False)

        self.session.turn.side_effect = turn
        self.session.cancel.side_effect = stop.set
        self.session.cleanup.side_effect = done.set
        self.body["stream"] = True
        thread = threading.Thread(target=self.post, daemon=True)
        thread.start()
        self.assertTrue(entered.wait(2))
        self.server.close()
        self.assertTrue(done.wait(2))
        thread.join(2)
        self.assertFalse(thread.is_alive())
        self.session.cancel.assert_called_once()


if __name__ == "__main__":
    unittest.main()
