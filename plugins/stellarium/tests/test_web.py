"""检查工具到当前工作页的参数、授权、回执和失败路径。"""

import importlib.util
import sys
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

PLUGIN = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("stellarium_tool_test", PLUGIN / "tools" / "stellarium.py")
tool = importlib.util.module_from_spec(spec)
sdk = SimpleNamespace(
    ToolResult=lambda ok, **kwargs: SimpleNamespace(ok=ok, **kwargs),
    caps_for=lambda *args, **kwargs: None,
)
with patch.dict(sys.modules, {"drifox_zero.sdk": sdk}):
    spec.loader.exec_module(tool)
sky = tool.sky


class WebTest(unittest.TestCase):
    def test_timezone_and_city(self):
        params = dict(city="上海", target="猎户座大星云", moment="2026-01-18T21:30:00+08:00", fov=69)
        self.assertEqual(sky.web_command("view", params), {
            "city": {"label": "上海", "name": "Shanghai", "code": "CN"},
            "target": "M42", "mjd": 61058.5625, "running": False, "fov": 69})
        self.assertEqual(sky.web_command("view", {"moment": "now"}), {"mjd": "now", "running": True})

    def test_catalogue(self):
        self.assertEqual(sky.web_place("苏州")["region"], "Jiangsu")
        self.assertEqual(sky.web_place("巴黎")["code"], "FR")
        self.assertEqual(sky.web_place("Paris, Texas, United States")["name"], "Paris")
        self.assertIn(["昴星团", "M45"], sky.web_command("tour", {})["names"])
        self.assertEqual(sky.web_command("info", {"keyword": "天狼星"}), {"keyword": "Sirius"})

    def test_allowlist(self):
        for args in ({}, {"moment": "2026-06-06"}, {"layers": {"星座名": 1}},
                     {"layers": {"任意方法": True}}, {"coordinates": [92, 0]},
                     {"heading": "东", "target": "M31"}, {"fov": float("inf")}, {"running": "false"},
                     {"coordinates": [36, 74], "city": "东京"}, {"target": " "}, {"heading": ["东"]}):
            with self.subTest(args=args), self.assertRaises(ValueError):
                sky.web_command("view", args)
        with self.assertRaises(ValueError):
            sky.web_command("javascript", {})
        self.assertEqual(sky.web_command("view", {"heading": "东", "layers": {"星座名": False}}),
                         {"heading": [90, 25], "layers": {"星座名": False}})

    def test_worker_returns_browser_state(self):
        expected = {"object": {"name": "Ganymede"}, "fov": 3.0}

        def reveal(card, *, reveal, payload):
            self.assertEqual(card, "stellarium:sky")
            self.assertTrue(reveal)
            self.assertEqual(payload["action"], "status")
            payload["reply"].set_result({"data": expected})
            return {"submitted": True}

        ctx = {"capabilities": {"ui.card.show": reveal}}
        with ThreadPoolExecutor(1) as pool:
            result = pool.submit(tool.query, ctx, "status").result(timeout=1)
        self.assertTrue(result.ok)
        self.assertEqual(result.data, expected)

    def test_missing_permission_and_invalid_inputs(self):
        self.assertFalse(tool.query({}).ok)
        show = Mock(return_value=False)
        ctx = {"capabilities": {"ui.card.show": show}}
        self.assertFalse(tool.guide(ctx, city="南京", restore=True).ok)
        self.assertFalse(tool.query(ctx, "view").ok)
        self.assertFalse(tool.guide(ctx, target="月球", backend="other").ok)
        show.assert_not_called()
        self.assertFalse(tool.guide(ctx, target="月球").ok)

    def test_main_thread_can_queue_without_waiting(self):
        show = Mock(return_value={"submitted": True})
        result = tool.guide({"capabilities": {"ui.card.show": show}}, target="月球")
        self.assertTrue(result.ok)
        self.assertEqual(result.data["状态"], "已投递")
        self.assertEqual(show.call_args.kwargs["payload"]["args"], {"target": "Moon"})

    def test_query_cannot_restore(self):
        show = Mock(return_value=True)
        result = tool.query({"capabilities": {"ui.card.show": show}}, "restore")
        self.assertFalse(result.ok)
        show.assert_not_called()

    def test_failure_is_not_reported_as_success(self):
        def reject(*_, **kwargs):
            kwargs["payload"]["reply"].set_result({"error": "页面已关闭"})
            return True

        result = tool.guide({"capabilities": {"ui.card.show": reject}}, target="Moon")
        self.assertFalse(result.ok)
        self.assertEqual(result.error, "页面已关闭")


if __name__ == "__main__":
    unittest.main()
