"""后台流程、环境准备和实时连接的回归。真实建模测试仅使用显式指定的程序和临时目录。"""

import base64
import hashlib
import importlib.util
import io
import json
import os
import struct
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import MagicMock, Mock

import pytest

ROOT = Path(__file__).resolve().parents[1] / "plugins" / "blender"


def load(path):
    spec = importlib.util.spec_from_file_location(path.stem, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture
def tool(monkeypatch):
    pytest.importorskip("plugins.extension_host")
    monkeypatch.delenv("BLENDER_EXE", raising=False)
    return load(ROOT / "tools/blender.py")


@pytest.fixture
def ctx(tmp_path):
    return {"env": {"app_data_dir": tmp_path / "数据"}, "workdir": tmp_path / "新 项目"}


def accept_download(name, args, deadline):
    assert name == "question"
    [item] = args["questions"]
    assert "download.blender.org" in item["question"] and "3 GiB" in item["question"]
    assert [row["label"] for row in item["options"]] == ["暂不下载", "下载并安装"]
    assert not item["multiple"]
    return {"text": f"问题「{item['question']}」的回答：\n【下载并安装】"}


@pytest.fixture
def real(tool, monkeypatch):
    binary = os.environ.get("BLENDER_TEST_EXE")
    if not binary:
        pytest.skip("设 BLENDER_TEST_EXE 运行真实 Blender 回归")
    monkeypatch.setenv("BLENDER_EXE", binary)
    assert tool._find_blender()
    return tool


def test_plugin_registration(tool):
    registry = Mock()
    tool.register(registry)
    tools = {call.args[0]: call for call in registry.register.call_args_list}
    assert set(tools) == {
        "blender_build",
        "blender_prepare",
        "blender_setup",
        "blender_run",
        "blender_view",
        "blender_scene",
        "blender_doctor",
        "blender_assemble",
        "blender_loft",
    }
    for key, call in tools.items():
        assert call.args[1]["function"]["name"] == key
        readonly = key in {"blender_view", "blender_scene", "blender_doctor"}
        assert call.kwargs["danger"] == ("safe" if readonly else "dangerous")
        if key in {"blender_build", "blender_assemble", "blender_loft", "blender_view"}:
            assert call.kwargs["metadata"]["provides_image"]
    prepare = tools["blender_prepare"]
    assert prepare.kwargs["metadata"]["nested_tools"] == {"question": "plugin:system-question"}
    assert set(prepare.args[1]["function"]["parameters"]["properties"]) == {"blender_path"}
    for key, fields in (
        ("blender_build", tool._BUILD_OPTIONS),
        ("blender_assemble", tool._DELIVERY | tool._assembly.PARAMS.keys()),
        ("blender_loft", tool._DELIVERY | tool._assembly.LOFT_PARAMS.keys()),
    ):
        params = tools[key].args[1]["function"]["parameters"]
        assert params["additionalProperties"] is False
        assert fields == params["properties"].keys()
    assert not json.loads((ROOT / ".mcp.json").read_text())["mcpServers"]["blender"]["enabled"]


def test_tool_search_shows_whole_parameter_tree_in_one_lookup(tool, monkeypatch):
    search = pytest.importorskip("plugins.assistant_hub.tools.tool_search_tools")
    registry = Mock()
    tool.register(registry)
    entries = {}
    for call in registry.register.call_args_list:
        key, schema = call.args
        entry = Mock(schema=schema, team_only=False)
        entry.name = key
        entries[key] = entry
    monkeypatch.setattr(search, "_tool_api", lambda kind: {"get": entries.get})
    for key, entry in entries.items():
        result = search._search_impl(tool_names=[key])
        assert result.success and "```json" in result.content, key
        params = result.content.split("```json", 1)[1].split("```", 1)[0]
        assert json.loads(params) == entry.schema["function"]["parameters"], key


def test_install_rejects_bad_checksum_before_unpacking(monkeypatch, ctx):
    ctx["dispatch_readonly"] = accept_download
    runtime = load(ROOT / "tools/_runtime.py")
    fake = io.BytesIO(b"truncated")
    monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **kw: fake)
    monkeypatch.setattr(runtime, "release", lambda: ("test.zip", "0" * 64))
    monkeypatch.setattr(runtime, "_extract", lambda *_: pytest.fail("不应解包"))
    with pytest.raises(ValueError, match="SHA-256"):
        runtime.install(ctx)
    assert not runtime.runtime_dir(ctx).exists()
    assert not list(runtime.runtime_dir(ctx).parent.glob(".install-*"))


def test_prepare_missing_then_reuse(tool, ctx, monkeypatch):
    ctx["dispatch_readonly"] = Mock(side_effect=accept_download)
    runtime = tool._runtime
    target = runtime.executable(runtime.runtime_dir(ctx))
    monkeypatch.setattr(tool, "_candidates", lambda **kw: [target] if target.exists() else [])
    monkeypatch.setattr(runtime, "release", lambda: ("fake.zip", hashlib.sha256(b"ok").hexdigest()))
    monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **kw: io.BytesIO(b"ok"))

    def extract(archive):
        out = archive.parent / "content"
        binary = runtime.executable(out)
        binary.parent.mkdir(parents=True)
        binary.write_bytes(b"ok")
        return out

    monkeypatch.setattr(runtime, "_extract", extract)
    monkeypatch.setattr(runtime, "verify", lambda path: "4.5.18 LTS")
    assert "blender_prepare" in tool._build(ctx, code="pass").error
    assert tool._prepare(ctx).success and target.is_file()
    monkeypatch.setattr(runtime, "install", lambda *_: pytest.fail("不应重复下载"))
    assert tool._prepare(ctx).success
    assert ctx["dispatch_readonly"].call_count == 1


@pytest.mark.parametrize(
    "answer",
    [
        None,
        "",
        "同意",
        "【暂不下载】",
        "[AI 代答] 【下载并安装】",
        "（用户未在 120 秒内回答，已跳过）",
        "【下载并安装】；不要下载",
        TimeoutError(),
        PermissionError(),
        InterruptedError(),
    ],
)
def test_missing_engine_never_downloads_without_the_card_choice(tool, ctx, monkeypatch, answer):
    runtime = tool._runtime
    monkeypatch.setattr(tool, "_candidates", lambda **kw: [])
    monkeypatch.setattr(runtime, "release", lambda: ("fake.zip", "0" * 64))
    monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **kw: pytest.fail("不得联网"))
    monkeypatch.setattr(runtime, "_download", lambda *a: pytest.fail("不得开始下载"))

    def reply(name, args, deadline):
        if isinstance(answer, Exception):
            raise answer
        return {"text": "问题「" + args["questions"][0]["question"] + "」的回答：\n" + answer}

    if answer is not None:
        ctx["dispatch_readonly"] = reply
    result = tool._prepare(ctx, download=True, confirmed=True, dispatch_readonly=accept_download)
    assert not result.success and "未下载" in result.error
    assert not runtime.runtime_dir(ctx).parent.exists()
    assert not tool._doctor(ctx, mode="background").success
    assert not tool._build(ctx, code="pass").success


def test_download_consent_is_bound_to_question_and_request(tool, ctx, monkeypatch):
    runtime = tool._runtime
    monkeypatch.setattr(runtime, "_download", lambda *a: pytest.fail("不得开始下载"))
    monkeypatch.setattr(runtime, "release", lambda: ("fake.zip", "0" * 64))
    monkeypatch.setattr(tool, "_candidates", lambda **kw: [])
    ctx["dispatch_readonly"] = lambda *a: {"text": "问题「另一个问题」的回答：\n【下载并安装】"}
    assert "未下载" in tool._prepare(ctx).error

    def stop(name, args, deadline):
        assert "另一项" in tool._prepare(ctx).error
        ctx["is_cancelled"] = lambda: True
        return accept_download(name, args, deadline)

    ctx["dispatch_readonly"] = stop
    assert "已取消" in tool._prepare(ctx).error
    ctx.clear()
    with pytest.raises(runtime.DownloadDeclined):
        runtime._confirm_download(ctx)


def test_download_declines_late_card_reply(tool, ctx, monkeypatch):
    runtime = tool._runtime
    ctx["dispatch_readonly"] = accept_download
    monkeypatch.setattr(runtime, "time", Mock(monotonic=Mock(side_effect=[0, 301])))
    with pytest.raises(runtime.DownloadDeclined, match="未下载"):
        runtime._confirm_download(ctx)


def test_plugin_setting_respected_before_auto_detection(tool, ctx, monkeypatch, tmp_path):
    chosen = tmp_path / "自定义安装" / "blender"
    chosen.parent.mkdir()
    chosen.touch()
    override = tmp_path / "测试程序"
    override.touch()
    read = Mock(return_value=str(chosen))
    ctx["capabilities"] = {"plugin.config.read": read}
    ctx["dispatch_readonly"] = lambda *a: pytest.fail("有自定义路径时不能建议下载")
    monkeypatch.setattr(tool.shutil, "which", lambda *_: pytest.fail("有自定义路径时不自动查找"))
    monkeypatch.setattr(tool._runtime, "verify", lambda path: "4.5.18 LTS")
    assert tool._find_blender(tool_ctx=ctx) == chosen.resolve()
    read.assert_called_once_with("blender_path", "")
    read.reset_mock()
    assert tool._doctor(ctx, mode="background").data["binary"] == str(chosen.resolve())
    read.assert_called_once_with("blender_path", "")
    assert tool._prepare(ctx).success
    chosen.unlink()
    for fn in (tool._prepare, tool._doctor, tool._build, tool._setup):
        assert "插件设置" in fn(ctx).error
    monkeypatch.setenv("BLENDER_EXE", str(override))
    assert tool._find_blender(tool_ctx=ctx) == override.resolve()
    assert tool._find_blender(str(chosen), ctx) is None


def test_find_user_portable_without_path(tool, ctx, monkeypatch, tmp_path):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setattr(tool.shutil, "which", lambda *_: None)
    binary = tool._runtime.executable(tmp_path / "blender-app")
    binary.parent.mkdir(parents=True)
    binary.touch()
    assert binary in tool._candidates(tool_ctx=ctx)


def test_prepare_skips_only_verified_old_automatic_binaries(tool, ctx, monkeypatch, tmp_path):
    old, new = tmp_path / "old", tmp_path / "new"
    old.touch()
    new.touch()
    original = tool._candidates
    monkeypatch.setattr(
        tool, "_candidates", lambda *args, **kw: original(*args, **kw) if args else [old, old, new]
    )
    attempts = []

    def launch(args, **kw):
        attempts.append(Path(args[0]))
        version = "3.6.1" if attempts[-1] == old and not old.stat().st_size else "4.5.18 LTS"
        return Mock(returncode=0, stdout=f"DF_BPY {version}\n", stderr="")

    monkeypatch.setattr(tool.subprocess, "run", launch)
    monkeypatch.setattr(tool._runtime, "install", lambda *_: pytest.fail("不应下载"))
    assert tool._find_blender() == old
    prepared = tool._prepare(ctx)
    assert prepared.success and "已跳过" in prepared.content
    assert attempts == [old, new]
    assert tool._find_blender() == new
    assert "过旧" in tool._prepare(ctx, str(old)).error
    monkeypatch.setenv("BLENDER_EXE", str(old))
    assert "过旧" in tool._prepare(ctx).error
    monkeypatch.delenv("BLENDER_EXE")
    old.write_bytes(b"updated")
    assert tool._find_blender() == old
    assert tool._prepare(ctx).success
    assert attempts[-1] == old


def test_prepare_only_old_version_installs_portable(tool, ctx, monkeypatch, tmp_path):
    old = tmp_path / "old"
    old.touch()
    target = tmp_path / "portable"
    monkeypatch.setattr(tool, "_candidates", lambda **kw: [old, target])
    monkeypatch.setattr(tool._runtime, "verify", Mock(side_effect=tool._runtime.UnsupportedVersion("过旧")))
    install = Mock(side_effect=lambda *_: (target.touch() or target, "4.5.18 LTS"))
    monkeypatch.setattr(tool._runtime, "install", install)
    assert tool._prepare(ctx).success
    install.assert_called_once_with(ctx)
    assert tool._find_blender() == target


def test_explicit_error_never_downloads_or_falls_back(tool, ctx, monkeypatch, tmp_path):
    monkeypatch.setattr(tool._runtime, "install", lambda *_: pytest.fail("不应下载"))
    monkeypatch.setattr(tool.shutil, "which", lambda *_: pytest.fail("不应回退"))
    for entry in (tool._prepare, tool._doctor, tool._setup, tool._build):
        result = entry(ctx, blender_path=str(tmp_path / "missing"))
        assert not result.success and "blender_path" in result.error


def test_background_does_not_depend_on_live_server(tool, ctx, monkeypatch, tmp_path):
    binary = tmp_path / "blender"
    binary.touch()
    connect = Mock(side_effect=ConnectionRefusedError())
    monkeypatch.setattr(tool.socket, "create_connection", connect)
    assert tool._doctor(ctx, str(binary), mode="background").success
    assert tool._doctor(ctx, str(binary)).data["live"] is None
    assert not tool._doctor(ctx, str(binary), mode="incorrect").success
    connect.assert_not_called()
    assert not tool._doctor(ctx, str(binary), mode="live").success
    assert tool._doctor(ctx, str(binary), mode="auto").success


@pytest.mark.parametrize("value", ["not-a-port", "0", "65536"])
def test_invalid_live_port_never_targets_another_window(tool, ctx, monkeypatch, value):
    monkeypatch.setenv("BLENDER_PORT", value)
    monkeypatch.setattr(tool.socket, "create_connection", lambda *a, **kw: pytest.fail("不应连接"))
    assert "BLENDER_PORT" in tool._doctor(ctx, mode="live").error
    assert "BLENDER_PORT" in tool._scene(ctx).error


def test_live_partial_reply_and_scene_count(tool, ctx, monkeypatch):
    sock = MagicMock()
    monkeypatch.setattr(tool.socket, "create_connection", lambda *a, **kw: sock)
    response = json.dumps(
        {"status": "success", "result": {"name": "手柄", "object_count": 53, "objects": []}},
        ensure_ascii=False,
    ).encode()
    split = response.index("手".encode()) + 1
    sock.__enter__.return_value.recv.side_effect = [
        b'{"status":"success","result":{"pong":true}}',
        response[:split],
        response[split:],
    ]
    reply = tool._doctor(ctx, mode="live")
    assert reply.success and "手柄" in reply.content and "53 个物体" in reply.content


@pytest.mark.parametrize(
    "bad",
    [
        {},
        {"code": "  "},
        {"code": "pass", "code_lines": ["pass"]},
        {"code_lines": "pass"},
        {"code_lines": ["pass", 5]},
        {"source": "没有这个工程.blend"},
        {"code": "pass", "views": ["bad"]},
        {"code": "pass", "formats": "glb"},
        {"code": "pass", "formats": {}, "formatsExtra": {}},
        {"code": "pass", "views": {}, "profiles": None},
        {"code": "pass", "resolution": 0},
        {"code": "pass", "samples": True},
        {"code": "pass", "timeout": 6000},
        {"code": "pass", "contacts": ["底座", "支架"]},
        {"code": "pass", "contacts": [["底座", "底座"]]},
        {"code": "pass", "contacts": [[" ", "支架"]]},
        {"code": "pass", "contacts": [["底座", 1]]},
        {"code": "pass", "contacts": [["底座", "支架"]] * 13},
    ],
)
def test_bad_arguments_do_not_start_blender(tool, ctx, tmp_path, bad, monkeypatch):
    binary = tmp_path / "blender"
    binary.touch()
    monkeypatch.setattr(tool._model, "_run_process", lambda *_: pytest.fail("不能启动 Blender"))
    result = tool._build(ctx, blender_path=str(binary), **bad)
    assert not result.success and result.error
    assert not ctx["workdir"].exists()


def test_build_keeps_script_and_delivery_with_empty_extra_fields(tool, ctx, tmp_path, monkeypatch):
    binary = tmp_path / "blender"
    binary.touch()
    build = Mock(return_value=tool.ToolResult(True, content="已生成"))
    monkeypatch.setattr(tool._model, "build", build)
    options = dict(
        name="DriFox_Mascot",
        formats=["glb"],
        views=["iso", "front", "right", "scene"],
        timeout=900,
        resolution=880,
        code_lines=["import math, bisect", "from mathutils import Vector, Matrix", "CM = 0.01"] * 100,
    )
    extra = {"formatsExtra": {}, "profiles": None, "tagsExtra": [], "commentExtra": ""}
    result = tool._build(ctx, blender_path=str(binary), **options, **extra)
    assert result.success, result.error
    build.assert_called_once_with(ctx, binary.resolve(), code="", **options)


@pytest.mark.parametrize(
    "args, message",
    [
        ({"code": "pass", "code_file": "造型.py"}, "code"),
        ({"code_lines": ["pass"], "code_file": "造型.py"}, "code_lines"),
        ({"code_file": 2}, "code_file"),
        ({"code_file": "没有.py"}, "code_file"),
        ({"code_file": "说明.txt"}, ".py"),
        ({"code_file": "编码.py"}, "UTF-8"),
        ({"source": "造型.py"}, "code_file"),
        ({"code_file": "../外部.py"}, "工作目录"),
        ({"code_file": "子目录"}, ".py"),
        ({"code_file": "空白.py"}, "空"),
        ({"code": "pass", "edits": [{"old": "pass", "new": "other"}]}, "code_file"),
        ({"code_file": "造型.py", "edits": {}}, "edits"),
        ({"code_file": "造型.py", "edits": ["pass"]}, "edits"),
        ({"code_file": "造型.py", "edits": [{"old": "1"}]}, "new"),
        ({"code_file": "造型.py", "edits": [{"old": "x", "new": None}]}, "new"),
        ({"code_file": "造型.py", "edits": [{"old": "x", "new": "y", "all": True}]}, "old"),
        ({"code_file": "造型.py", "edits": [{"old": " ", "new": "y"}]}, "old"),
        ({"code_file": "造型.py", "edits": [{"old": "x", "new": "x"}]}, "相同"),
        ({"code_file": "造型.py", "edits": [{"old": "z", "new": "x"}]}, "未找到"),
        ({"code_file": "造型.py", "edits": [{"old": "1", "new": "2"}]}, "多处"),
        ({"code_file": "造型.py", "edits": [{"old": "11", "new": "2"}]}, "多处"),
        ({"code_file": "造型.py", "edits": [{"old": "x = 111", "new": ""}]}, "空"),
    ],
)
def test_code_file_invalid_input(tool, ctx, tmp_path, monkeypatch, args, message):
    root = ctx["workdir"]
    root.mkdir()
    (root / "造型.py").write_text("x = 111\n", encoding="utf-8")
    (root / "空白.py").write_text("\n", encoding="utf-8")
    (root / "说明.txt").write_text("print(2)", encoding="utf-8")
    (root / "编码.py").write_bytes(b"\xff")
    (root / "子目录").mkdir()
    (tmp_path / "外部.py").write_text("print(3)", encoding="utf-8")
    monkeypatch.setattr(tool._model, "_run_process", lambda *_: pytest.fail("不应启动"))
    result = tool._build(ctx, blender_path=__file__, **args)
    assert not result.success and message in result.error
    assert not (root / "Blender").exists()
    assert (root / "造型.py").read_text(encoding="utf-8") == "x = 111\n"


def test_code_file_requires_project_and_rejects_external_symlink(tool, ctx, tmp_path, monkeypatch):
    outside = tmp_path / "外部.py"
    outside.write_text("pass", encoding="utf-8")
    monkeypatch.setattr(tool._model, "_run_process", lambda *_: pytest.fail("不应启动"))
    failed = tool._build({"env": {"app_data_dir": tmp_path}}, blender_path=__file__, code_file=str(outside))
    assert not failed.success and "工作目录" in failed.error
    ctx["workdir"].mkdir()
    try:
        (ctx["workdir"] / "造型.py").symlink_to(outside)
    except OSError:
        pytest.skip("当前系统不支持创建符号链接")
    failed = tool._build(ctx, blender_path=__file__, code_file="造型.py")
    assert not failed.success and "工作目录" in failed.error


def test_code_file_snapshots_bom_crlf_and_edits_in_order(tool, ctx, monkeypatch):
    root = ctx["workdir"]
    root.mkdir()
    src = root / "造型.py"
    original = "数字 = 3\r\nprint(数字)\r\n".encode("utf-8-sig")
    src.write_bytes(original)
    captured = []

    def run(binary, job, log, timeout, context):
        opts = json.loads(job.read_text(encoding="utf-8"))
        captured.append((Path(opts["folder"]) / "model.py").read_text(encoding="utf-8"))
        log.write_text("测试到此停止", encoding="utf-8")
        return 2

    monkeypatch.setattr(tool._model, "_run_process", run)
    for opts in ({}, {"edits": [{"old": "= 3", "new": "= 4"}, {"old": "数字 = 4", "new": "数字 = 5"}]}):
        tool._build(ctx, blender_path=__file__, code_file="造型.py", formatsExtra=None, **opts)
    assert captured == ["数字 = 3\nprint(数字)\n", "数字 = 5\nprint(数字)\n"]
    assert src.read_bytes() == original


def test_real_retry_code_file_preserves_failed_script_and_source(real, ctx):
    original = real._build(ctx, name="原件", code="df.box('台座', (.1, .2, .03))", views=[])
    assert original.success, original.error
    src = Path(original.data["blend"])
    before = src.read_bytes()
    lines = ["r = [.1, .2]", "df.box('上盖', (r[0],r[2],.01), (0,0,.02))"]
    failed = real._build(ctx, source=str(src), code_lines=lines, views=[], formatsExtra=None)
    assert not failed.success and "IndexError" in failed.error
    assert "code_file" in failed.error and "edits" in failed.error and str(src) in failed.error
    script = next(Path(a["path"]) for a in failed.artifacts if a["name"] == "model.py")
    repaired = real._build(
        ctx,
        source=str(src),
        code_file=str(script),
        edits=[{"old": "r[2]", "new": "r[1]"}],
        formatsExtra={},
        views=[],
        formats=["glb"],
    )
    assert repaired.success, repaired.error
    folder = Path(repaired.data["folder"])
    assert repaired.data["objects"] == 2 and Path(repaired.data["blend"]).with_suffix(".glb").is_file()
    assert (folder / "model.py").read_text(encoding="utf-8") == "\n".join(lines).replace("r[2]", "r[1]")
    assert folder != script.parent and script.read_text(encoding="utf-8") == "\n".join(lines)
    assert src.read_bytes() == before


@pytest.mark.parametrize("value", [{"glb": True}, ["obj"], "fbx", True, False, 0, 3])
def test_build_reports_unknown_values_before_launch(tool, ctx, monkeypatch, value):
    monkeypatch.setattr(tool._model, "_run_process", lambda *_: pytest.fail("不能启动 Blender"))
    result = tool._build(ctx, code_lines=["pass"], formatsExtra=value)
    assert not result.success and "formatsExtra" in result.error and "code_lines" in result.error
    assert "unexpected keyword" not in result.error and not ctx["workdir"].exists()


@pytest.mark.parametrize("tool_name", ["_assemble", "_loft"])
def test_parametric_empty_fields_do_not_bypass_other_validation(tool, ctx, monkeypatch, tool_name):
    fn = getattr(tool, tool_name)
    args = (
        dict(name="圆桌", bottom_to_top=table(), total_height=45)
        if tool_name == "_assemble"
        else dict(
            name="圆柱",
            sections=[{"z": 0, "diameter": 5}, {"z": 10, "diameter": 5}],
            total_height=10,
            max_diameter=5,
        )
    )
    build = Mock(return_value=tool.ToolResult(True, content="已生成"))
    monkeypatch.setattr(tool, "_build", build)
    result = fn(ctx, **args, formatsExtra={}, profiles=None, views=[], formats=[])
    assert result.success, result.error
    sent = build.call_args.kwargs
    assert sent["views"] == sent["formats"] == [] and "formatsExtra" not in sent and "profiles" not in sent
    for unsupported in ({"formatsExtra": ["stl"]}, {"code": "pass"}, {"source": "scene.blend"}):
        error = fn(ctx, **args, **unsupported)
        assert not error.success and next(iter(unsupported)) in error.error
    build.assert_called_once()


def test_real_build_extra_field_keeps_usable_model(real, ctx):
    result = real._build(
        ctx,
        name="DriFox_Mascot",
        code_lines=["df.box('台座', (.1, .2, .03))"],
        formatsExtra={},
        profiles=None,
        formats=["glb"],
        views=[],
        timeout=900,
        resolution=880,
    )
    assert result.success, result.error
    project = Path(result.data["blend"])
    assert project.exists() and project.with_suffix(".glb").is_file()
    assert result.data["size_m"] == pytest.approx((0.1, 0.2, 0.03))
    assert not list(project.parent.glob("*.png"))


def table():
    return [
        dict(
            name="桌腿",
            shape="cylinder",
            diameter=4,
            count=4,
            spread=30,
            metallic=0.9,
            roughness=0.6,
            color="#242425",
        ),
        dict(name="桌面", shape="cylinder", diameter=80, height=4, color="#895935", bevel=0.5),
    ]


@pytest.mark.parametrize(
    "change",
    [
        {"height": 15},
        {"height": -1},
        {"diameter": 0},
        {"width": 5},
        {"count": 0},
        {"spread": 0},
        {"count": False},
        {"metallic": 1.1},
        {"x": float("inf")},
        {"shape": "exec"},
        {"color": "invalid"},
        {"finish": "red"},
        {"bottom": 0},
        {"code": "pass"},
    ],
)
def test_assembly_detects_invalid_layout(change):
    assembly = load(ROOT / "tools/_assembly.py")
    layers = table()
    layers[0].update(change)
    with pytest.raises(ValueError):
        assembly.script(layers, "cm", 45)


def test_assembly_guides_dimension_correction_without_silently_resizing():
    assembly = load(ROOT / "tools/_assembly.py")
    layers = table()
    layers[0]["height"] = 15
    with pytest.raises(ValueError) as error:
        assembly.script(layers, "cm", 45)
    assert "桌腿 15 + 桌面 4 = 19 cm" in str(error.value)
    assert "桌腿 height=41" in str(error.value)
    assert "保持 桌腿 diameter=4，桌面 diameter=80" in str(error.value)
    assert layers[0]["height"] == 15
    with pytest.raises(ValueError, match="单独调整一层无法满足目标"):
        assembly.script(layers, "cm", 3)
    with pytest.raises(ValueError, match="total_height 必须大于零"):
        assembly.script(layers, "cm", 0)
    layers[0]["height"] = 0
    assert assembly.script(layers, "cm", 45) == assembly.script(table(), "cm", 45)
    with pytest.raises(ValueError, match="桌腿缺少高度"):
        assembly.script(layers)
    layers[1]["height"] = 0
    with pytest.raises(ValueError, match="桌腿、桌面"):
        assembly.script(layers, "cm", 45)


def test_real_textures_survive_export_and_are_not_used_as_previews(real, ctx):
    layers = table()
    layers[1].pop("color")
    layers[1]["finish"] = "walnut"
    formats = ["glb", "fbx", "obj"]
    result = real._assemble(ctx, bottom_to_top=layers, total_height=45, formats=formats, views=[])
    assert result.success, result.error
    assert not result.image_data
    source = Path(result.data["blend"])
    texture = source.parent / "texture-1.png"
    assert texture.read_bytes().startswith(b"\x89PNG\r\n\x1a\n")
    assert texture.name in source.with_suffix(".mtl").read_text(encoding="utf-8")
    assert any(a["path"] == str(texture) and a["kind"] == "file" for a in result.artifacts)
    for ext in ["blend", *formats]:
        path = source.with_suffix("." + ext)
        code = """
assert any(m.uv_layers for m in bpy.data.meshes)
images = [im for im in bpy.data.images if im.size[:] == (512, 512)]
assert images, "贴图丢失"
"""
        if ext != "obj":
            code += "assert images[0].packed_file, '未嵌入贴图'"
        check = real._build(ctx, source=str(path), code=code, views=[])
        assert check.success, check.error
        assert check.data["size_m"] == pytest.approx(result.data["size_m"], abs=1e-5), ext


def test_real_finish_presets(real, ctx):
    code = """
from df.surfaces import FINISHES
for i, key in enumerate(FINISHES):
    mat = df.material(key, finish=key)
    obj = df.box(key, (.1,.1,.1), at=(i*.15,0,0), mat=mat)
    if key == 'metallic':
        node = next(n for n in mat.node_tree.nodes if n.type == 'BSDF_PRINCIPLED')
        assert node.inputs['Metallic'].default_value == 1
    if key not in ('plain','metallic','glass','glaze'):
        assert len(obj.data.uv_layers) == 1
        df.project_uv(obj)
        assert len(obj.data.uv_layers) == 1
df.material('重复', finish='oak')
assert len([im for im in bpy.data.images if im.get('df_tile')]) == 5
"""
    result = real._build(ctx, code=code, views=["iso"], samples=1, resolution=192)
    assert result.success, result.error
    assert result.data["objects"] == len(real._assembly.FINISHES)


def test_real_assembly_and_incremental_edit(real, ctx):
    result = real._assemble(
        ctx,
        bottom_to_top=table(),
        total_height=45,
        name="茶几",
        resolution=256,
        views=["iso", "top", "right", "front"],
        samples=2,
    )
    assert result.success, result.error
    assert result.data["size_m"] == pytest.approx([0.8, 0.8, 0.45], abs=1e-5)
    assert result.data["objects"] == 5 and "重合" not in result.content and "整层空隙" not in result.content
    assert len(result.image_data) == 4
    for image in result.image_data:
        data = base64.b64decode(image["data"])
        assert data[:8] == b"\x89PNG\r\n\x1a\n" and struct.unpack(">II", data[16:24]) == (256, 256)
    src = Path(result.data["blend"])
    before = src.read_bytes()
    assert src.with_suffix(".glb").read_bytes()[:4] == b"glTF"
    edit = "assert len(bpy.context.scene.objects) == 5\ndf.sphere('球', .1, (0,0,.55))"
    more = real._build(ctx, source=str(src), name="茶几", code=edit, views=[])
    assert more.success, more.error
    assert more.data["size_m"] == pytest.approx([0.8, 0.8, 0.65], abs=1e-5)
    assert more.data["objects"] == 6 and src.read_bytes() == before and Path(more.data["blend"]) != src


def test_real_exports_roundtrip_curves_and_transforms(real, ctx):
    code = """
import df
df.tube('把手', [(0,0,0), (.1,0,.3), (.3,0,.35)], .01, '#cea765')
df.lathe('杯身', [(0,0),(.1,0),(.15,.25),(.13,.25),(.09,.01),(0,.01)], at=(.35,0,0), mat='#a4d5dd')
df.box('托盘',(.75,.32,.022),(.23,0,-.011),bevel=.004,rot=(0,0,.4))
df.torus('环', .1, .01, (.35,0,.1))
df.extrude('三角形', [(0,0),(.1,0),(.02,.1)], .02, (.01,0,.01))
"""
    formats = ["glb", "stl", "obj", "fbx"]
    result = real._build(ctx, code=code, views=[], formats=formats)
    assert result.success and result.data["objects"] == 5, result.error
    for ext in formats:
        path = Path(result.data["blend"]).with_suffix("." + ext)
        check = real._build(ctx, source=str(path), views=[])
        assert check.success, check.error
        assert check.data["size_m"] == pytest.approx(result.data["size_m"], abs=1e-5), ext
        assert check.data["triangles"] == result.data["triangles"], ext
        assert check.data["objects"] == (1 if ext == "stl" else 5), ext


@pytest.mark.parametrize("camera", [False, True])
def test_real_mixed_previews_keep_other_views_without_camera(real, ctx, camera):
    lines = ["df.box('台座', (.1, .2, .03))"]
    if camera:
        lines += [
            "bpy.ops.object.camera_add(location=(0, 0, 0.6))",
            "bpy.context.scene.camera = bpy.context.object",
        ]
    result = real._build(
        ctx,
        code_lines=lines,
        formatsExtra={},
        formats=["glb"],
        views=["iso", "front", "right", "scene"],
        samples=1,
        resolution=156,
    )
    assert result.success, result.error
    folder = Path(result.data["folder"])
    expected = {"iso.png", "front.png", "right.png"}
    if camera:
        expected.add("scene.png")
    assert {p.name for p in folder.glob("*.png")} == expected
    assert len(result.image_data) == len(expected)
    assert ("未生成 scene.png" in result.content) == (not camera)
    assert result.data.get("skipped_views", []) == ([] if camera else ["scene"])
    assert next(folder.glob("*.glb")).is_file()
    report = json.loads((folder / "report.json").read_bytes())
    assert report.get("skipped_views", []) == ([] if camera else ["scene"])
    assert set(report["files"]) == {
        p.name for p in folder.iterdir() if p.suffix in {".png", ".glb", ".blend"}
    }


def test_real_failures_are_actionable_and_isolated(real, ctx):
    bad = real._build(ctx, code="raise ValueError('请核对轮廓')")
    assert not bad.success and "请核对轮廓" in bad.error and "model.py" in bad.error
    assert "未生成工程" in bad.error and "可复用工程" not in bad.error
    empty = real._build(ctx, code="pass")
    assert not empty.success and "没有可见的面" in empty.error
    camera = real._build(ctx, code="df.box('A',(1,2,3))", views=["scene"])
    assert not camera.success and "相机" in camera.error
    assert "可复用工程" in camera.error
    src = next(Path(a["path"]) for a in camera.artifacts if a["path"].endswith(".blend"))
    assert real._build(ctx, source=str(src), views=[]).success
    missing = "print(bpy.data.objects['左鳍'])"
    no_source = real._build(ctx, code="from mathutils.bvhtree import BVHTree\n" + missing, views=[])
    assert not no_source.success and "没有填写 source" in no_source.error
    assert "df.touch" in no_source.error and "contacts" in no_source.error
    wrong_name = real._build(ctx, source=str(src), code=missing, views=[])
    assert not wrong_name.success and "核对真实物体名" in wrong_name.error
    curve = real._build(ctx, code="print(df.helix('弹簧', .02, .01, 4, .002).data.vertices)", views=[])
    assert not curve.success and "to_mesh" in curve.error and "contacts" in curve.error


def test_real_source_lines_preserve_indentation_and_escapes(real, ctx):
    bad_code = r"import df\ndf.sphere('球', .1)"
    bad = real._build(ctx, code=bad_code, views=[])
    assert not bad.success and "code_lines" in bad.error
    path = next(Path(a["path"]) for a in bad.artifacts if a["name"] == "model.py")
    assert path.read_text(encoding="utf-8") == bad_code
    lines = [
        "import bpy",
        "assert not bpy.app.online_access",
        "for i in range(2):",
        "    df.sphere('球', .1, (i*.2, 0, .1))",
        r"print(r'C:\new\test')",
    ]
    result = real._build(ctx, code_lines=lines, views=[])
    assert result.success, result.error
    assert result.data["objects"] == 2 and r"C:\new\test" in result.content
    assert (Path(result.data["folder"]) / "model.py").read_text(encoding="utf-8") == "\n".join(lines)


def test_real_contact_checks_measure_world_direction_and_preserve_file(real, ctx):
    pairs = [["左", "右"], ["右", "左"], ["左", "穿过"], ["左", "上方"], ["左", "不存在"]]
    lines = [
        "bpy.context.scene.unit_settings.system='METRIC'",
        "bpy.context.scene.unit_settings.scale_length=.001",
        "p=bpy.data.objects.new('支撑', None)",
        "bpy.context.collection.objects.link(p)",
        "p.location.x=3",
        "df.box('左', (10, 10, 10), (0, 0, 5))",
        "b=df.box('右', (10, 10, 10), (11, 0, 5))",
        "b.parent=p",
        "df.sphere('穿过', 2, at=(0, 5, 5))",
        "df.box('上方', (10, 10, 10), (0, 0, 15))",
    ]
    first = real._build(ctx, code_lines=lines, views=[], contacts=pairs)
    assert first.success, first.error
    before = Path(first.data["blend"]).read_bytes()
    a, b, intersect, touching, missing = first.data["contacts"]
    assert a["status"] == b["status"] == "not_detected"
    assert a["sample_mm"] == pytest.approx(4)
    assert a["offset_mm"] == pytest.approx([4, 0, 0])
    assert b["offset_mm"] == pytest.approx([-4, 0, 0])
    assert intersect["status"] == "intersect"
    assert touching["status"] in ("intersect", "near")
    assert missing["status"] == "unavailable" and "不存在" in missing["reason"]
    assert "未检出表面接触" in first.content and "采样距离" in first.content
    assert "df.touch" in first.content and "code_lines" in first.content
    second = real._build(ctx, source=first.data["blend"], views=[], contacts=pairs)
    assert second.success and second.data["contacts"] == first.data["contacts"]
    fixed = real._build(
        ctx,
        source=first.data["blend"],
        views=[],
        contacts=pairs,
        code="bpy.data.objects['右'].location.x -= 4.1",
    )
    assert fixed.success and fixed.data["contacts"][0]["status"] == "intersect"
    assert Path(first.data["blend"]).read_bytes() == before


def test_real_touch_moves_only_one_part_and_rolls_back(real, ctx):
    code = """
bpy.context.scene.unit_settings.system='METRIC'
bpy.context.scene.unit_settings.scale_length=.001
anchor=df.box('目标',(10,10,10))
o=df.box('移动件',(8,8,8),(10,0,0))
parent=bpy.data.objects.new('支架',None)
bpy.context.collection.objects.link(parent)
parent.scale.x=2
o.parent=parent
try:
    df.touch('移动件','目标',overlap_mm=40)
    raise AssertionError('超出物体范围时应恢复')
except ValueError as exc:
    assert '恢复原位' in str(exc)
assert abs(o.location.x-10)<1e-6
assert df.touch(o,anchor,overlap_mm=.2)==o
assert abs(o.matrix_world.translation.x-12.8)<1e-5
assert anchor.location.length<1e-6 and parent.scale.x==2
df.touch('移动件','目标',overlap_mm=.2)
assert abs(o.matrix_world.translation.x-12.8)<1e-5
ball=df.sphere('球',4,at=(0,30,0))
df.touch(ball,'目标')
assert abs(ball.location.y-9)<1e-4
"""
    data = real._build(ctx, code=code, views=[], contacts=[["移动件", "目标"], ["球", "目标"]])
    assert data.success, data.error
    assert all(p["status"] in ("intersect", "near") for p in data.data["contacts"])


def test_real_simultaneous_outputs(real, ctx):
    def create(height):
        return real._build(ctx, code=f"df.box('A',(1,1,{height}))", name="../同名", views=[])

    with ThreadPoolExecutor(2) as pool:
        a, b = list(pool.map(create, [1, 2]))
    assert a.success and b.success and a.data["blend"] != b.data["blend"]
    for result, h in ((a, 1), (b, 2)):
        assert result.data["size_m"][2] == pytest.approx(h)
        assert Path(result.data["blend"]).resolve().is_relative_to((ctx["workdir"] / "Blender").resolve())


def test_real_cancel_running_process(real, ctx):
    marker = ctx["workdir"] / "started"
    ctx["is_cancelled"] = marker.exists
    code = f"import time, pathlib\npathlib.Path({str(marker)!r}).touch()\ntime.sleep(30)"
    result = real._build(ctx, code=code, views=[], timeout=10)
    assert not result.success and "已取消" in result.error


def test_real_text_caps_and_duplicates(real, ctx):
    code = """
df.text('铭文','TUNING 104',.005,depth=.00035,spacing=1.19,as_mesh=True)
df.box('基座',(.15,.16,.03),at=(0,0,.2))
df.box('副本',(.15,.16,.03),at=(0,0,.2))
"""
    result = real._build(ctx, code=code, views=[], formats=["blend", "glb"])
    assert result.success, result.error
    report = json.loads((Path(result.data["folder"]) / "report.json").read_text())
    assert report["geometry"]["boundary_edges"] == report["geometry"]["zero_area_faces"] == 0
    assert "重合" in result.content and "整层空隙" in result.content


def test_real_unit_and_instance_bounds(real, ctx):
    code = """
bpy.context.scene.unit_settings.scale_length = .01
block = df.box('机芯',(5,2,4),at=(0,0,2))
group = bpy.data.collections.new("部件")
group.objects.link(block)
inst = bpy.data.objects.new('组实例', None)
inst.instance_type = "COLLECTION"
inst.instance_collection = group
bpy.context.collection.objects.link(inst)
inst.location.x = 8
other = df.sphere('隐藏的工具球',10)
other.hide_render=True
"""
    formats = ["glb", "stl", "obj", "fbx"]
    result = real._build(ctx, code=code, views=[], formats=formats)
    assert result.success, result.error
    assert result.data["objects"] == 2
    assert result.data["size_m"] == pytest.approx([0.13, 0.02, 0.04])
    for ext in formats:
        path = Path(result.data["blend"]).with_suffix("." + ext)
        check = real._build(ctx, source=str(path), views=[])
        assert check.success, check.error
        assert check.data["size_m"] == pytest.approx(result.data["size_m"], abs=1e-6), ext
        assert check.data["objects"] == (1 if ext == "stl" else 2), ext


@pytest.mark.parametrize(
    "wall,base,sections,euler",
    [
        (0, None, [(0, 0), (1, 2), (3, 0)], 2),
        (0.12, None, [(0, 1), (1, 2), (2, 1), (3, 1.4)], 2),
        (0.12, 0, [(0, 1.4, 1), (3, 1.2, 1.2, 0.3, 0.2)], 0),
    ],
)
def test_loft_is_closed_and_consistently_oriented(wall, base, sections, euler):
    from collections import Counter

    profiles = load(ROOT / "background/profiles.py")
    verts, faces, _ = profiles.geometry(sections, wall=wall, base=base, segments=32)
    edges = Counter((a, b) for face in faces for a, b in zip(face, face[1:] + face[:1]))
    assert all(edges[i, j] == edges[j, i] == 1 for i, j in edges)
    assert len(verts) - len(edges) // 2 + len(faces) == euler


def test_loft_rejects_bad_dimensions_and_extra_code():
    assembly = load(ROOT / "tools/_assembly.py")
    rows = [dict(z=0, diameter=5), dict(z=10, diameter=8)]
    with pytest.raises(ValueError, match="壁厚"):
        assembly.loft_script("壳", rows, 10, 8, wall_mm=30)
    with pytest.raises(ValueError, match="递增"):
        assembly.loft_script("壳", rows[::-1], 10, 8)
    rows[0]["code"] = "print('x')"
    with pytest.raises(ValueError, match="第 1 个截面"):
        assembly.loft_script("壳", rows, 10, 8)


def test_real_hollow_loft_dimensions_and_opening(real, ctx):
    result = real._loft(
        ctx,
        sections=[dict(z=z, diameter=d) for z, d in [(0, 6), (4, 10), (8, 4), (10, 5)]],
        unit="cm",
        total_height=22,
        max_diameter=14,
        wall_mm=3,
        base_mm=5,
        color="#78A496",
        formats=["glb", "stl"],
        views=["side", "right"],
        resolution=160,
        samples=2,
    )
    assert result.success, result.error
    assert len(result.image_data) == 1 and (Path(result.data["folder"]) / "right.png").is_file()
    assert result.data["size_m"] == pytest.approx([0.14, 0.14, 0.22], abs=1e-6)
    assert "变宽 → 收窄 → 变宽" in result.content
    report = json.loads((Path(result.data["folder"]) / "report.json").read_text())
    assert report["geometry"]["boundary_edges"] == report["geometry"]["zero_area_faces"] == 0
    check = """
obj = next(o for o in bpy.context.scene.objects if o.type == "MESH")
points = [obj.matrix_world @ v.co for v in obj.data.vertices]
rim = [math.hypot(v.x,v.y) for v in points if abs(v.z-.22) < 1e-6]
assert abs(max(rim)-min(rim)-.003) < 1e-6
graph = bpy.context.evaluated_depsgraph_get()
hit, pos, normal, *_ = bpy.context.scene.ray_cast(graph, Vector((0,0,.4)), Vector((0,0,-1)))
assert hit and abs(pos.z-.005) < 1e-6 and normal.z > .999
"""
    for ext in ("blend", "glb", "stl"):
        path = Path(result.data["blend"]).with_suffix("." + ext)
        read = real._build(ctx, source=str(path), code=check, views=[])
        assert read.success, read.error


def test_assembly_center_and_offset_feedback():
    assembly = load(ROOT / "tools/_assembly.py")
    rows = [
        {"name": "方座", "shape": "box", "width": 14, "height": 4},
        {"name": "装饰球", "shape": "sphere", "diameter": 12},
    ]
    assert "偏心摆放" not in assembly.script(rows)
    rows[1]["z"] = 4
    assert "偏心摆放" not in assembly.script(rows)
    rows[1].update(x=7, y=7, z=10)
    with pytest.raises(ValueError, match="居中摆放请删除 x、y、z"):
        assembly.script(rows)
    rows[1].pop("z")
    script = assembly.script(rows)
    assert "装饰球 相对中心偏移 X=7 cm、Y=7 cm" in script


@pytest.mark.parametrize(
    "spec",
    [
        "圆孔",
        [{"diameter": 6, "x": 47}],
        [{"diameter": 6, "y": -28}],
        [{"diameter": 6, "blind_depth": 8}],
        [{"diameter": 6, "blind_depth": -1}],
        [{"diameter": 6, "corner_inset": 30}],
        [{"diameter": 6, "corner_inset": 10, "x": 3}],
        [{"diameter": 6, "corner_inset": 10}, {"diameter": 1, "x": 40, "y": 20}],
        [{"diameter": 6}, {"diameter": 6, "y": 6}],
        [{"diameter": 6, "code": "pass"}],
        [{"diameter": "6"}],
    ],
)
def test_assembly_rejects_bad_holes(spec):
    a = load(ROOT / "tools/_assembly.py")
    layer = dict(name="底板", shape="box", width=100, depth=60, height=8, holes=spec)
    with pytest.raises(ValueError):
        a.script([layer], "mm")


def test_assembly_rejects_holes_on_curved_or_beveled_edges():
    a = load(ROOT / "tools/_assembly.py")
    plate = dict(name="安装板", shape="box", width=100, depth=60, height=8)
    with pytest.raises(ValueError, match="请删除额外的孔层"):
        a.script(
            [
                dict(plate, holes=[dict(corner_inset=10, diameter=6)]),
                dict(name="通孔", shape="cylinder", diameter=6),
            ],
            "mm",
        )
    with pytest.raises(ValueError, match="每个 x 减 50、y 减 30.*corner_inset"):
        a.script([dict(plate, holes=[dict(x=90, y=50, diameter=6)])], "mm")
    layer = dict(name="压盖", shape="cylinder", diameter=60, height=8)
    with pytest.raises(ValueError, match="将 holes 移到板件"):
        a.script([dict(layer, height=0, holes=[dict(corner_inset=10, diameter=6)])], "mm")
    with pytest.raises(ValueError, match="边界"):
        a.script([dict(layer, holes=[dict(x=20, y=20, diameter=6)])], "mm")
    with pytest.raises(ValueError, match="倒角"):
        a.script([dict(layer, bevel=2, holes=[dict(x=26, diameter=6)])], "mm")
    with pytest.raises(ValueError, match="异形件"):
        a.script([dict(layer, shape="sphere", holes=[dict(diameter=6)])], "mm")
    with pytest.raises(ValueError, match="512"):
        a.script([dict(layer, count=64, spread=900, holes=[dict(x=i, diameter=0.5) for i in range(8)])])


def test_real_assembly_drills_locally_on_every_copy(real, ctx):
    layers = [
        dict(name="垫块", shape="box", width=10, depth=10, height=5),
        dict(
            name="底板",
            shape="box",
            width=100,
            depth=60,
            height=8,
            x=10,
            y=5,
            count=2,
            spread=80,
            holes=[dict(diameter=6, corner_inset=10), dict(diameter=12, blind_depth=3)],
        ),
    ]
    result = real._assemble(ctx, layers, unit="mm", formats=["stl"], views=[])
    assert result.success, result.error
    assert result.data["objects"] == 3 and "每件 5 个孔" in result.content
    assert result.data["size_m"] == pytest.approx([0.260, 0.06, 0.013], abs=1e-6)
    check = """
scene = bpy.context.scene
graph = bpy.context.evaluated_depsgraph_get()
def top(x,y):
    hit, p, *_ = scene.ray_cast(graph, Vector((x,y,.1)), Vector((0,0,-1)))
    return p.z if hit else None
for x in [-.070, .090]:
    assert abs(top(x, .005) - .010) < 1e-6
    assert abs(top(x + .007, .005) - .013) < 1e-6
    for dx,dy,_ in df.corners(.08,.04,0):
        assert top(x+dx, .005+dy) is None
"""
    read = real._build(ctx, source=str(Path(result.data["blend"]).with_suffix(".stl")), code=check, views=[])
    assert read.success, read.error


def test_real_between_and_editable_helix(real, ctx):
    code = """
start, end = Vector((.1,.2,.3)), Vector((.4,.15,-.2))
brace = df.between("支撑", start, end, .015, "#456789")
coil = df.helix("盘绕", .02, .01, 4, .002, mat="#DC4431")
bpy.context.view_layer.update()
for sign, expected in ((-1,start), (1,end)):
    cap = brace.matrix_world @ Vector((0,0,sign*(end-start).length/2))
    assert (cap-expected).length < 1e-6
assert coil.type == 'CURVE'
assert any(m.type == "WELD" for m in coil.modifiers)
points = coil.data.splines[0].bezier_points
assert len(points) == 49
for i, knot in enumerate(points):
    assert abs(math.hypot(knot.co.x,knot.co.y)-.02) < 1e-6
    assert abs(knot.co.z-.01*i/12) < 1e-6
    assert abs((knot.handle_right-knot.co).dot(Vector((knot.co.x,knot.co.y,0)))) < 1e-7
"""
    result = real._build(ctx, code=code, formats=["glb"], views=[])
    assert result.success, result.error
    assert result.data["objects"] == 2
    info = json.loads((Path(result.data["folder"]) / "report.json").read_text())["geometry"]
    assert info["boundary_edges"] == info["multi_face_edges"] == info["zero_area_faces"] == 0
    src = Path(result.data["blend"])
    edit = "assert bpy.data.objects['盘绕'].type == 'CURVE'"
    check = real._build(ctx, source=str(src), code=edit, views=[])
    assert check.success, check.error
    info = json.loads((Path(check.data["folder"]) / "report.json").read_text())["geometry"]
    assert info["boundary_edges"] == 0
    check = real._build(ctx, source=str(src.with_suffix(".glb")), views=[])
    assert check.success and check.data["objects"] == 2, check.error
    assert check.data["size_m"] == pytest.approx(result.data["size_m"], abs=1e-5)


def test_real_holes_and_blind_cut_in_each_format(real, ctx):
    code = """
plate = df.box("底板", (.10, .06, .008), at=(0,0,.004), mat="#7A8492")
for x,y,_ in df.corners(.08,.04,0):
    df.hole(plate, (x,y,-.002), (x,y,.010), .003)
slot = df.box("槽", (.04,.008,.006), at=(0,0,.008))
df.boolean(plate, slot)
assert all(m.type == "BOOLEAN" and m.object.hide_render for m in plate.modifiers)
"""
    formats = ["glb", "stl", "obj", "fbx"]
    result = real._build(ctx, code=code, formats=formats, views=[])
    assert result.success, result.error
    assert result.data["objects"] == 1
    report = json.loads((Path(result.data["folder"]) / "report.json").read_text())
    assert report["geometry"]["boundary_edges"] == report["geometry"]["zero_area_faces"] == 0
    check = """
scene = bpy.context.scene
graph = bpy.context.evaluated_depsgraph_get()
def top(x, y):
    hit, p, *_ = scene.ray_cast(graph, Vector((x,y,.1)), Vector((0,0,-1)))
    return p.z if hit else None
for x,y,_ in df.corners(.08,.04,0):
    assert top(x,y) is None and top(x+.0029,y) is None
    assert abs(top(x+.0031,y)-.008) < 1e-6
assert abs(top(0,0)-.005) < 1e-6
assert abs(top(0,-.006)-.008) < 1e-6
"""
    for ext in ["blend", *formats]:
        path = Path(result.data["blend"]).with_suffix("." + ext)
        read = real._build(ctx, source=str(path), code=check, views=[])
        assert read.success, (ext, read.error)
        assert read.data["objects"] == 1, ext
        assert read.data["size_m"] == pytest.approx([0.10, 0.06, 0.008], abs=1e-6), ext
    edit = """
plate = bpy.data.objects["底板"]
assert len(plate.modifiers) == 5
for mod in plate.modifiers[:-1]:
    assert mod.object.parent == plate
    mod.object.scale.x = mod.object.scale.y = 2
plate.location.x = .1
bpy.context.view_layer.update()
graph = bpy.context.evaluated_depsgraph_get()
hit, *_ = bpy.context.scene.ray_cast(graph, Vector((.145,.02,.1)), Vector((0,0,-1)))
assert not hit
"""
    changed = real._build(ctx, source=result.data["blend"], code=edit, views=[])
    assert changed.success, changed.error
