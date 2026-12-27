"""真实成果栏归一化与落库序列化。"""

import importlib
from pathlib import Path

import pytest

content = pytest.importorskip("plugins.conversation_engine.core.conversation.message_content")


def test_artifact_roundtrip(tmp_path):
    panel = importlib.import_module("plugins.artifacts-manager.ui.artifact_panel")
    spec = importlib.util.spec_from_file_location("showcase_e2e", Path(__file__).parents[1] / "tools/showcase.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    paths = ["poster.png", "page.html", "clip.mp4", "data.bin"]
    for name in paths:
        (tmp_path / name).write_bytes(b"test")
    result = mod._showcase_impl({"workdir": str(tmp_path)}, paths=paths, caption="测试批次")
    raw = result.to_dict()["artifacts"]
    assert result.success and raw == result.artifacts
    assert [a["kind"] for a in raw] == ["image", "html", "video", "file"]
    normalized = content.normalize_artifact_items(raw)
    assert normalized == raw
    for item in normalized:
        view = panel._normalize_item(item)
        assert view["kind"] in panel._KIND_META and view["path"] == item["path"]
    dirty = [{"path": ""}, "bad", {"path": str(tmp_path / "poster.png"), "kind": "weird"}]
    cleaned = content.normalize_artifact_items(dirty)
    assert len(cleaned) == 1 and panel._normalize_item(cleaned[0])["kind"] == "image"
