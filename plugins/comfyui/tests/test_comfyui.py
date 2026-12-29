"""验证应用适配层，不启动第三方服务。"""

import importlib.util
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock

spec = importlib.util.spec_from_file_location("comfyui_test_ui", Path(__file__).parents[1] / "ui/__init__.py")
sys.modules[spec.name] = package = importlib.util.module_from_spec(spec)
spec.loader.exec_module(package)
from comfyui_test_ui import app  # noqa: E402


class ComfyTests(unittest.TestCase):
    def test_multiple_outputs_ignore_previews(self):
        images = [{"type": kind, "filename": name} for kind, name in (
            ("temp", "preview"), ("output", "a.png"), ("output", "b.png"))]
        records = {"first": {"outputs": {"11": {"images": images}}}}
        self.assertEqual([o["filename"] for _, o in app.outputs(records)], ["a.png", "b.png"])

    def test_image_name_never_controls_local_path(self):
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            run = Mock(base=Path(tmp))
            run.get.return_value = b"\x89PNG\r\n\x1a\n" + b"demo"
            path = app.save_image(run, {"filename": "../../bad?.png"})
            self.assertEqual(path.parent, Path(tmp) / "results")
            self.assertNotIn("bad", path.name)
            self.assertIn("%3F", run.get.call_args.args[0])
            run.get.return_value = b"<html>not an image"
            with self.assertRaises(RuntimeError):
                app.save_image(run, {})

    def test_identification(self):
        run = Mock()
        run.json.return_value = {"system": {}, "devices": []}
        self.assertFalse(app.identify(run))
        run.json.return_value["system"]["comfyui_version"] = "0.50.0"
        self.assertTrue(app.identify(run))
