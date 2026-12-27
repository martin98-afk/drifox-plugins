"""目录批量展示、去重与提前停止。"""

import importlib.util
from pathlib import Path

import pytest

pytest.importorskip("plugins.tool_runtime")
spec = importlib.util.spec_from_file_location("showcase_tool", Path(__file__).parents[1] / "tools/showcase.py")
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


def test_directory_and_explicit_paths(tmp_path):
    for name in ("b.md", "raw.bin", "a.png", "sub/d.mp4", ".hidden.txt", "node_modules/demo.js", ".git/a.txt"):
        path = tmp_path / name
        path.parent.mkdir(exist_ok=True)
        path.touch()
    ctx = {"workdir": str(tmp_path)}
    result = mod._showcase_impl(ctx, paths=[".", str(tmp_path / "b.md"), "missing"])
    assert [a["kind"] for a in result.artifacts] == ["image", "text", "video"]
    assert "missing" in result.content
    assert mod._showcase_impl(ctx, paths="raw.bin", caption="结果").artifacts[0]["caption"] == "结果"
    assert not mod._showcase_impl(ctx, paths=[]).success
    assert not mod._showcase_impl(ctx, paths=["missing"]).success
    assert "a.png" in mod._preview({"paths": ["a.png"]})
    assert "z.png" in mod._summarize("showcase", {"paths": ["x/y/z.png"]}, "")


def test_stops_before_next_folder(tmp_path, monkeypatch):
    names = [f"file-{i}.txt" for i in range(mod.MAX_ITEMS + 1)]
    for name in names:
        (tmp_path / name).touch()

    def walk(path):
        yield path, [], names
        pytest.fail("展示数量已满，仍在读取下一层目录")

    monkeypatch.setattr(mod.os, "walk", walk)
    result = mod._showcase_impl({"workdir": str(tmp_path)}, paths=["."])
    assert len(result.artifacts) == mod.MAX_ITEMS
    assert "超过单次上限" in result.content
