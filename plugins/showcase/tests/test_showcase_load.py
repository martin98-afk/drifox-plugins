"""通过桌面加载器装配单个插件，避免扫描测试机上其他插件。"""

from pathlib import Path

import pytest

loader = pytest.importorskip("plugins.tool_runtime.loaders.plugin_tool_loader")
from plugins.tool_runtime.toolkit.registry import ToolRegistry


def test_registration(monkeypatch):
    root = Path(__file__).resolve().parents[1]
    monkeypatch.setattr(loader, "_is_item_enabled", lambda *_: True)
    mod = loader._load_module(root.name, root / "tools/showcase.py", "user", strict=True)
    registry = ToolRegistry()
    assert loader._register_module(registry, root.name, mod, root.parent, {}) == {"showcase"}
    entry = registry.get("showcase")
    assert entry.source == "plugin:showcase" and entry.danger == "safe"
    assert any(item["function"]["name"] == "showcase" for item in registry.schemas())
    assert callable(entry.impl) and callable(entry.preview) and callable(entry.summarize)
