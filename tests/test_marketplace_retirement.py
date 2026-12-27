"""确保归档源码和开发模板不会再次进入市场。"""

import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = Path(".drifox-plugin/plugin.json")


@pytest.fixture
def catalog_tools(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "tools"))
    import generate_marketplace
    import validate_plugins

    return generate_marketplace, validate_plugins


def test_archived_plugins_are_inactive_and_have_no_consumers(catalog_tools):
    generate, validate = catalog_tools
    archive = ROOT / "archive"
    guide = (archive / "README.md").read_text(encoding="utf-8")
    inactive = set()
    for path in archive.glob(f"*/{MANIFEST.as_posix()}"):
        manifest = json.loads(path.read_bytes())
        name = path.parent.parent.name
        assert manifest["name"] == name and f"]({name}/)" in guide
        assert not any(manifest["components"].values()), name
        inactive.add(name)
    assert inactive
    example = ROOT / "examples/example-plugin"
    assert validate.validate_one(example).ok
    inactive.add(example.name)

    active = {path.name for path in validate.discover_plugins()}
    assert active.isdisjoint(inactive)
    catalog = generate.generate_marketplace()
    assert inactive.isdisjoint(entry["name"] for entry in catalog["plugins"])
    for name in active:
        manifest = json.loads((ROOT / "plugins" / name / MANIFEST).read_bytes())
        assert inactive.isdisjoint(manifest.get("dependencies", {})), name


def test_ignore_only_system_files_left_by_removal(catalog_tools, tmp_path, monkeypatch):
    _, validate = catalog_tools
    monkeypatch.setattr(validate, "PLUGINS_DIR", tmp_path)
    stale = tmp_path / "removed"
    (stale / "__pycache__").mkdir(parents=True)
    (stale / "__pycache__/ui.cpython-314.pyc").touch()
    (stale / ".DS_Store").touch()
    (stale / "Thumbs.db").touch()
    assert validate.discover_plugins() == []

    (stale / "ui.py").touch()
    assert validate.discover_plugins() == [stale]
    assert not validate.validate_one(stale).ok
