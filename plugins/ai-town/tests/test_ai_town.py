"""验证应用适配层，不启动第三方服务。"""

import importlib.util
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock

spec = importlib.util.spec_from_file_location("ai_town_test_ui", Path(__file__).parents[1] / "ui/__init__.py")
sys.modules[spec.name] = package = importlib.util.module_from_spec(spec)
spec.loader.exec_module(package)
from ai_town_test_ui import app  # noqa: E402


class TownTests(unittest.TestCase):
    def test_memory_vectors(self):
        vectors = app.embedding(["咖啡店", "咖啡店", "瀑布"])["data"]
        a, b, c = [row["embedding"] for row in vectors]
        self.assertEqual(len(a), 1024)
        self.assertAlmostEqual(sum(x*x for x in a), 1)
        self.assertEqual(a, b)
        self.assertNotEqual(a, c)
        with self.assertRaises(ValueError):
            app.embedding([3])

    def test_ports(self):
        for port in (5173, 5172, 0, 65535):
            with self.assertRaises(ValueError):
                app.options({"backend_port": port}.get, 5173)

    def test_news_and_external_world(self):
        run = Mock(bridge=None, options={"backend": 3333})
        run.json.side_effect = [
            {"status": "success", "value": {"worldId": "w", "status": "running"}},
            {"status": "success", "value": {"world": {"players": [
                {"id": 2, "position": {"x": 4.5, "y": 2}}], "conversations": []}}},
            {"status": "success", "value": {"playerDescriptions": [{"playerId": 2, "name": "Lucky"}]}},
        ]
        self.assertIn("Lucky · (4.5, 2.0)", app.news(run))
        app.play(run, True)
        self.assertEqual(run.json.call_count, 3)
        self.assertTrue(all(call.kwargs["number"] == 3333 for call in run.json.call_args_list))

    def test_disconnect_only_turns_off_ai(self):
        run = Mock(bridge=Mock(remaining=0), options={"backend": 3210})
        run.json.return_value = {"status": "success"}
        app.play(run, False)
        body = run.json.call_args.args[1]
        self.assertEqual(body["path"], "testing:drifoxChat")
        self.assertEqual(body["args"], {"enabled": False})
        run.json.assert_called_once()

    def test_authorize_resumes_world_and_enables_chat(self):
        run = Mock(bridge=Mock(remaining=3), options={"backend": 3210})
        run.json.return_value = {"status": "success"}
        app.play(run, True)
        self.assertEqual([call.args[1]["path"] for call in run.json.call_args_list],
                         ["testing:resume", "testing:drifoxChat"])
        self.assertEqual(run.json.call_args.args[1]["args"], {"enabled": True})

    def test_stale_resume_never_turns_chat_back_on(self):
        run = Mock(bridge=Mock(remaining=0), options={"backend": 3210})
        run.json.return_value = {"status": "success"}
        app.play(run, True)
        run.json.assert_not_called()

    def test_patch_only_managed_and_never_partially(self):
        import tempfile
        from ai_town_test_ui import managed

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            marker = root / ".drifox-managed"
            marker.write_text("external")
            with self.assertRaises(RuntimeError):
                managed.adapt(root)
            marker.write_text("ai-town")
            (root / "convex/aiTown").mkdir(parents=True)
            schema = root / "convex/aiTown/schema.ts"
            before = "    isDefault: v.boolean(),"
            schema.write_text(before)
            (root / "convex/testing.ts").write_text("不兼容版本")
            with self.assertRaises(RuntimeError):
                managed.adapt(root)
            self.assertEqual(schema.read_text(), before)
