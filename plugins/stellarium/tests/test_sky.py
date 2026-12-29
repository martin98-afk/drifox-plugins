"""本地回归测试。仅使用临时目录、模拟天文馆及回环地址。"""

import base64
import configparser
import importlib.util
import json
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import Mock, call, patch

PLUGIN = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("stellarium_test_ui", PLUGIN / "ui" / "__init__.py")
package = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = package
spec.loader.exec_module(package)
from stellarium_test_ui import desktop, sky  # noqa: E402

LOCATION = dict(name="Nanjing", latitude=32.06, longitude=118.78, region="Eastern Asia")
CLOCK = dict(utc="2000-01-01T12:00:00Z", jday=2451545, timerate=0)
STATUS = dict(location=LOCATION, time=CLOCK, view=dict(fov=80))


class SkyTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.client = sky.Sky(lambda k, default: default, directory.name)
        self.stop = threading.Event()

    def test_julian(self):
        for value in ("2000-01-01T20:00:00+08:00", "2000-01-01T12:00:00Z"):
            self.assertEqual(sky.julian(value), 2451545.0)
        with self.assertRaises(ValueError):
            sky.julian("2000-01-01T20:00:00")

    def test_check_port_and_connection(self):
        for port in (0, 65536, 7.5, "localhost:8090"):
            with self.assertRaises(ValueError):
                sky.Sky(lambda k, default: port, self.client.root)
        with self.assertRaises(RuntimeError):
            self.client.toggle("大气")
        with self.assertRaises(RuntimeError):
            self.client._validate({"status": True})

    def test_validate_before_post(self):
        self.client._post = Mock()
        self.client.body = Mock(return_value={})
        for args in (dict(fov=float("nan")), dict(coordinates=[0, 190]), dict(running=1),
                     dict(coordinates=[0, 0], city="苏州"), dict(target="月球", heading="东"),
                     dict(target="无此天体", moment="now"), dict(city="上海", moment="2066-01-01")):
            with self.subTest(args=args), self.assertRaises(ValueError):
                self.client.set_view(**args)
        self.client._post.assert_not_called()

    def test_focus_in_order(self):
        self.client._post = Mock(return_value=True)
        self.client.body = Mock(return_value={"name": "Orion Nebula"})
        self.client.search = Mock(return_value=["Shanghai, Eastern Asia"])
        self.client.set_view(city="上海", target="猎户座大星云", moment="2000-01-01T20:00:00+08:00", fov=4)
        self.assertEqual(self.client._post.call_args_list, [
            call("location/setlocationfields", id="Shanghai, Eastern Asia"),
            call("main/time", time=2451545.0, timerate=0),
            call("main/focus", target="M42", mode="center"), call("main/fov", fov=4)])

    def test_ambiguous_location(self):
        self.client._post = Mock()
        self.client.search = Mock(return_value=["Paris, Western Europe", "Paris, Northern America"])
        with self.assertRaisesRegex(ValueError, "完整地点"):
            self.client.set_view(city="Paris")
        self.client._post.assert_not_called()
        self.client.set_view(city="巴黎")
        self.client._post.assert_called_once_with("location/setlocationfields", id="Paris, Western Europe")

    def test_heading_clears_selection(self):
        self.client._post = Mock()
        self.client.set_view(heading="东")
        self.assertEqual(self.client._post.call_args_list[0], call("main/focus"))
        x, y, z = json.loads(self.client._post.call_args.kwargs["altAz"])
        self.assertAlmostEqual(x, 0)
        self.assertGreater(y, 0)
        self.assertAlmostEqual(y * y + z * z, 1)

    def test_tour_filters_and_sorts(self):
        objects = {"木星": (24, True), "火星": (5, False), "月球": (-1, True), "土星": (55, True)}
        def info(target):
            if target not in objects:
                return {}
            alt, above = objects[target]
            return {"altitude": alt, "azimuth": 0, "above-horizon": above}
        self.client.body = info
        self.assertEqual([x["target"] for x in self.client.tour()], ["土星", "木星"])
        self.stop.set()
        with self.assertRaises(InterruptedError):
            self.client.tour(self.stop)

    def test_restore_id_and_layers(self):
        self.client._post = Mock()
        self.client.search = Mock(return_value=["Nanjing, Eastern Asia"])
        self.client.snapshot = Mock(return_value={"layers": {"星座线": False, "地景": True}})
        state = dict(location=LOCATION, time=CLOCK, direction="[1,0,0]", fov=80,
                     object={"name": "Moon"}, layers={"星座线": True, "地景": True})
        self.client.restore(state)
        self.assertEqual(self.client._post.call_args_list, [
            call("location/setlocationfields", id="Nanjing, Eastern Asia"),
            call("main/time", time=2451545, timerate=0), call("main/focus"),
            call("main/view", j2000="[1,0,0]"), call("main/fov", fov=80),
            call("main/focus", target="Moon", mode="mark"),
            call("stelaction/do", id="actionShow_Constellation_Lines")])
        self.assertIn("Moon", sky.observation(state))

    def test_capture_only_new_managed_png(self):
        self.client._post = Mock()
        self.assertIsNone(desktop.capture(self.client, self.stop))
        self.client._post.assert_not_called()
        self.client.managed = True
        frames = self.client.profile / "frames"
        frames.mkdir(parents=True)
        old = frames / "stellarium-001.png"
        old.write_bytes(b"old")
        new = frames / "stellarium-002.png"
        png = b"\x89PNG\r\n\x1a\nIEND\xaeB\x60\x82"
        self.client._post.side_effect = lambda *a, **kw: new.write_bytes(png)
        self.assertEqual(desktop.capture(self.client, self.stop), png)
        self.assertEqual(old.read_bytes(), b"old")
        self.assertFalse(new.exists())

    def test_launch_only_offline_and_explicit(self):
        start = Mock()
        self.client.connect = Mock(side_effect=RuntimeError("端口占用"))
        with self.assertRaises(RuntimeError):
            desktop.launch(self.client, start, self.stop)
        start.assert_not_called()
        self.client.connect = Mock(side_effect=[sky.Offline(), None])
        with patch.object(desktop, "executable", return_value=Path(sys.executable)):
            desktop.launch(self.client, start, self.stop)
        args = start.call_args.args[0]
        self.assertEqual(args[2], str(self.client.profile))
        cfg = configparser.ConfigParser()
        cfg.read(self.client.profile / "config.ini")
        self.assertTrue(cfg.getboolean("RemoteControl", "use_password"))
        self.assertFalse(cfg.getboolean("RemoteControl", "enable_cors"))
        self.assertGreaterEqual(len(self.client._session_key()), 40)
        self.assertNotIn(self.client._session_key(), " ".join(args))

    def test_http_challenge_redirect_and_no_selection(self):
        requests = []
        response = [(302, sky.REALM), (401, "Basic"), (401, sky.REALM), (200, ""), (404, "")]

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def do_GET(self):
                requests.append(self.headers.get("Authorization"))
                code, challenge = response.pop(0)
                self.send_response(code)
                self.send_header("WWW-Authenticate", challenge)
                self.send_header("Location", "/redirect")
                self.end_headers()
                if code == 200:
                    self.wfile.write(json.dumps(STATUS).encode())

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.addCleanup(server.server_close)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)
        self.client.port = server.server_port
        self.client.password = "临时"
        for code in (302, 401):
            with self.assertRaisesRegex(RuntimeError, str(code)):
                self.client.connect()
        self.assertEqual(self.client.connect(), STATUS)
        self.assertFalse(self.client.managed)
        self.assertEqual(self.client.body(), {})
        key = "Basic " + base64.b64encode(":临时".encode()).decode()
        self.assertEqual(requests, [None, None, None, key, key])


if __name__ == "__main__":
    unittest.main()
