"""只操作临时项目与替身，不启动外部服务，不触发屏幕采集。"""
import importlib.util
import json
import os
import sqlite3
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

ROOT = Path(__file__).resolve().parents[1] / "plugins"


@pytest.fixture
def tool(monkeypatch):
    def load(plugin, file=None):
        pytest.importorskip("plugins.extension_host")
        file = file or plugin.replace("-", "_")
        path = ROOT / plugin / "tools" / f"{file}.py"
        spec = importlib.util.spec_from_file_location(f"_experience_{file}", path)
        mod = importlib.util.module_from_spec(spec)
        monkeypatch.setitem(sys.modules, spec.name, mod)
        monkeypatch.setattr(sys, "path", sys.path.copy())
        spec.loader.exec_module(mod)
        return mod
    return load


def executable(folder, name):
    folder.mkdir(exist_ok=True, parents=True)
    file = folder / name
    file.write_text("#!/bin/sh\necho version\n", encoding="utf-8")
    file.chmod(0o755)
    return file


@pytest.mark.skipif(os.name == "nt", reason="使用 Unix 运行时目录")
@pytest.mark.parametrize("runtime", ["git", "python", "node", "ffmpeg"])
def test_runtime_partial_install(tool, monkeypatch, tmp_path, runtime):
    mod = tool(f"{runtime}-runtime")
    bundle = tmp_path / "bundle"
    system = tmp_path / "system"
    monkeypatch.setenv("PATH", str(system))
    monkeypatch.setattr(mod, "BIN_DIR", bundle)
    if runtime == "git":
        executable(bundle, "git")
        lib = "DYLD_LIBRARY_PATH" if sys.platform == "darwin" else "LD_LIBRARY_PATH"
        monkeypatch.setenv(lib, "previous")
        probe = {}
        mod._apply_runtime_env(probe)
        mod._apply_runtime_env(probe)
        assert probe[lib] == str(bundle) and os.environ[lib] == "previous"
        return
    refresh = Mock()
    monkeypatch.setattr(mod, "invalidate_host_caches", refresh)
    if runtime == "python":
        executable(bundle / "bin", "python3")
        assert mod.ensure_python()
        assert os.environ["PATH"].split(os.pathsep)[0] == str(bundle / "bin")
        assert not mod.system_python_available()
    elif runtime == "node":
        executable(system, "node")
        executable(bundle / "bin", "npx")
        assert mod.ensure_node()
        assert os.environ["PATH"].split(os.pathsep) == [str(system), str(bundle / "bin")]
    else:
        executable(system, "ffmpeg")
        executable(bundle, "ffprobe")
        assert mod.ensure_ffmpeg()
        assert os.environ["PATH"].split(os.pathsep) == [str(system), str(bundle)]
    refresh.assert_called_once()


def test_sticker_paging_and_feedback(tool, monkeypatch, tmp_path):
    mod = tool("biaoqingbao", "manage")
    monkeypatch.setattr(mod.store, "load_stickers", lambda _: [{"id": f"图{i}"} for i in range(3)])
    assert "offset=2" in mod._list(tmp_path, limit=2).content
    assert "图2" in mod._list(tmp_path, offset=2).content
    assert not mod._feedback(tmp_path, dict(id="图1", context="赞")).success


def test_blender_bundle_and_invalid_path(tool, tmp_path):
    mod = tool("blender")
    app = tmp_path / "Blender.app"
    binary = executable(app / "Contents" / "MacOS", "Blender")
    assert mod._find_blender(str(app)) == binary
    assert mod._find_blender(str(app / "missing")) is None


def test_symbol_disambiguation(tool):
    mod = tool("codegraph-tools", "codegraph")
    engine = mod.CodeGraphTools(mod._Owner("."), watch=False)
    nodes = [SimpleNamespace(name="save", file_path="a.py", start_line=line) for line in (5, 22)]
    cg = SimpleNamespace(get_nodes_by_name=lambda name: nodes)
    with pytest.raises(ValueError, match="save@a.py:22"):
        engine._resolve_node("save", cg)
    assert engine._resolve_node("save@a.py:5", cg) is nodes[0]


def test_self_check_real_manifest(tool, tmp_path):
    mod = tool("dsh-super-injector", "plugin_self_test")
    assert not mod._check_plugin(ROOT / "algorithmic-art")[1]
    manifest = tmp_path / ".drifox-plugin" / "plugin.json"
    manifest.parent.mkdir()
    manifest.write_text('{"components":{"skills":true}}')
    assert "skills/*/SKILL.md" in str(mod._check_plugin(tmp_path)[1])


def test_office_flags_and_artifacts(tool, tmp_path, monkeypatch):
    mod = tool("gongwen")
    assert mod._build_argv({"extra": "[]"})[1]
    target = tmp_path / "公文.docx"

    def run(*a, **k):
        target.write_bytes(b"fixture")
        return SimpleNamespace(returncode=0, stdout="完成", stderr="")

    monkeypatch.setattr(mod.subprocess, "run", run)
    result = mod._gongwen_impl({"workdir": tmp_path}, command="template", output=target.name)
    assert result.artifacts[0]["path"] == str(target)


def test_presentation_receipts(tool, tmp_path, monkeypatch):
    mod = tool("ppt-deck")
    assert mod._build_argv(dict(title="a", content="x", slides="[]"))[1]
    monkeypatch.setattr(mod, "_find_node", lambda: ("node", (24, 0, 0)))
    for suffix in ("html", "pptx", "json"):
        (tmp_path / f"测试.{suffix}").touch()
    stdout = "  HTML 放映：测试.html\n  PPTX 导出：测试.pptx\n  Manifest ：测试.json"
    monkeypatch.setattr(mod.subprocess, "run", lambda *a, **k: SimpleNamespace(returncode=0, stdout=stdout, stderr=""))
    result = mod._ppt_impl({"workdir": tmp_path}, title="测试", content="正文")
    assert [a["kind"] for a in result.artifacts] == ["html", "file", "text"]


def test_quoted_zero_and_invalid_rate(tool, monkeypatch):
    mod = tool("live-data")
    rate = {"CNY": 7}
    monkeypatch.setattr(mod, "_get_json", lambda url: {"result": "success", "rates": rate})
    result = mod._finance_live_impl(kind="汇率", amount=0, base=" 美元 ", target="人民币")
    assert "0 USD = 0.00 CNY" in result.content
    rate["CNY"] = 0
    assert not mod._finance_live_impl(kind="汇率").success


def test_showcase_page_boundaries(tool, tmp_path, monkeypatch):
    mod = tool("showcase")
    monkeypatch.setattr(mod, "MAX_ITEMS", 2)
    for n in range(3):
        (tmp_path / f"{n}.txt").touch()
    first = mod._showcase_impl({"workdir": tmp_path}, paths=[".", "0.txt"])
    second = mod._showcase_impl({"workdir": tmp_path}, paths=[".", "0.txt"], offset=2)
    assert "offset=2" in first.content
    assert [a["name"] for a in second.artifacts] == ["2.txt"]


def test_tool_cache_and_priority(tool, tmp_path, monkeypatch):
    mod = tool("tool-locator", "find_tool_path")
    monkeypatch.setattr(mod, "_plugin_roots", lambda: [(tmp_path / k, k) for k in ("user", "system")])
    for k in ("system", "user"):
        path = tmp_path / k / "sample/tools/demo.py"
        path.parent.mkdir(parents=True)
        path.write_text('registry.register("demo")')
    assert mod._scan_tools()["demo"][2] == "user"
    assert mod._scan_tools()["demo"][2] == "user"
    assert mod._parse_tools.cache_info().hits == 2
    path.write_text('registry.register("demo_updated")')
    assert "demo_updated" in mod._scan_tools()
    assert "demo_updated" in mod._impl({}, tool_name="updat").error


def test_inspect_skips_dependencies(tool, tmp_path):
    mod = tool("self-evolver", "inspect_plugin")
    (tmp_path / "deps").mkdir()
    (tmp_path / "deps" / "a.py").write_text("# TODO")
    (tmp_path / "b.py").write_text("# TODO\n" * 11)
    assert len(mod._find_todos(tmp_path)) == 10
    assert "deps" not in str(mod._dir_tree(tmp_path))


def test_powershell_timeout_retains_output(tool, monkeypatch):
    mod = tool("win-powershell", "powershell")
    proc = Mock()
    proc.communicate.side_effect = [mod.subprocess.TimeoutExpired("ps", 1), (b"step two", b"")]
    monkeypatch.setattr(mod, "_detect_powershell", lambda: "ps")
    monkeypatch.setattr(mod, "_kill_tree", Mock())
    monkeypatch.setattr(mod.subprocess, "Popen", lambda *a, **k: proc)
    assert "step two" in mod._powershell_impl({}, command="test", timeout=1).error


def test_workflow_archive_recovery(tool, monkeypatch, tmp_path):
    mod = tool("workflow", "workflow_tool")
    monkeypatch.setattr(mod, "wf_root", lambda: tmp_path)
    path = mod.save_workflow(tmp_path, "demo", {"name": "demo"}, "a = 1", {})
    result = mod._workflow_impl({}, action="save", save_as="demo", meta={"name": "demo"}, script="def (")
    assert not result.success and mod.load_workflow(tmp_path, "demo")["script"] == "a = 1"
    path.write_text("first = 1\nlast = 0")
    assert mod.load_workflow(tmp_path, "demo")["script"].startswith("first")
    path.write_text("# workflow-meta: {")
    assert not mod._workflow_impl({}, action="load", name="demo").success


def test_screen_cancel_does_not_capture(tool, monkeypatch):
    mod = tool("see-now")
    loop = Mock()
    monkeypatch.setattr(mod, "_get_loop", lambda: pytest.fail("不应启动采集"))
    assert not mod._see_now_impl({"is_cancelled": lambda: True}).success
    assert mod._watch(loop, 2, cancelled=lambda: True) is None
    loop.take.assert_not_called()


def test_sag_search_scope(tool, monkeypatch, tmp_path):
    mod = tool("sag-wiki", "sag_tools")
    run = Mock(return_value=({"results": []}, ""))
    monkeypatch.setattr(mod, "_run", run)
    result = mod._sag_search({"workdir": tmp_path}, query="工具", paths="文档")
    assert result.success and run.call_args.args[0][-2:] == ["--path", "文档"]
    assert run.call_args.kwargs["cwd"] == tmp_path
    run.return_value = (None, "运行时缺失")
    assert "运行时缺失" in mod._sag_grep({}, pattern="实例").error


def test_generation_query_uses_per_task_folders(tool, monkeypatch, tmp_path):
    mod = tool("jimeng")
    monkeypatch.setattr(mod, "_require_cli", lambda: ("demo", None))

    def download(cmd, cwd, **kw):
        (Path(cwd) / "same.png").write_bytes(b"fixture")
        return (0, '{"status":"success"}'), ""

    monkeypatch.setattr(mod, "_run", download)
    context = {"env": {"app_data_dir": str(tmp_path)}}
    files = [mod._query_impl(context, {"submit_id": sid}).artifacts[0]["path"] for sid in ("task1", "task2")]
    assert files[0] != files[1]
    monkeypatch.setattr(mod, "_run", lambda *a, **k: ((1, "failed"), ""))
    assert not mod._query_impl(context, {"submit_id": "task3"}).success


def test_session_paging_and_ambiguity(tool):
    mod = tool("openhanako-adapter", "sessions")
    with sqlite3.connect(":memory:") as db:
        db.row_factory = sqlite3.Row
        db.execute("CREATE TABLE sessions (session_id, title, project, message_count, created_at, updated_at, preview, messages)")
        messages = [{"role": "user", "content": "123456789"}, {"role": "assistant", "content": "reply"}]
        for sid in ("sample-a", "sample-b"):
            db.execute("INSERT INTO sessions VALUES (?, 'title','proj',2,'','', '',?)", (sid, json.dumps(messages)))
        assert not mod._read_impl(db, {"session_id": "sample-"}).success
        first = mod._read_impl(db, {"session_id": "sample-a", "max_chars": 4})
        assert "1234" in first.content and "char_offset=4" in first.content
        second = mod._read_impl(db, {"session_id": "sample-a", "char_offset": 4})
        assert "56789" in second.content and "reply" in second.content
        assert "2 个会话" in mod._list_impl(db, {"days": 0, "limit": 1}).content


def test_real_text_deck_and_check(tool, tmp_path):
    import zipfile

    mod = tool("ppt-deck")
    _, version = mod._find_node()
    if not version or version < mod._NODE_MIN:
        pytest.skip("当前环境缺少生成器所用的 Node.js")
    ctx = {"workdir": str(tmp_path)}
    result = mod._ppt_impl(ctx, title="项目周报", content="# 进展\n- 完成看板筛选\n# 下周计划\n- 验收移动端")
    assert result.success, result.error
    paths = {item["kind"]: Path(item["path"]) for item in result.artifacts}
    assert "项目周报" in paths["html"].read_text(encoding="utf-8")
    with zipfile.ZipFile(paths["file"]) as presentation:
        assert "ppt/slides/slide3.xml" in presentation.namelist()
    assert mod._ppt_impl(ctx, action="check", deck=str(paths["text"])).success


def test_real_office_types(tool, tmp_path):
    mod = tool("gongwen")
    result = mod._gongwen_impl({"workdir": str(tmp_path)}, command="list-types")
    assert result.success, result.error
    assert "notice" in result.content and "report" in result.content
