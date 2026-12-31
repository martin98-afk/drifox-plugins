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
    assert not json.loads((ROOT / ".mcp.json").read_text())["mcpServers"]["blender"]["enabled"]


def test_install_rejects_bad_checksum_before_unpacking(monkeypatch, ctx):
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
    runtime = tool._runtime
    target = runtime.executable(runtime.runtime_dir(ctx))
    monkeypatch.setattr(tool, "_find_blender", lambda *a: target if target.exists() else None)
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
    connect.assert_not_called()
    assert not tool._doctor(ctx, str(binary), mode="live").success
    assert tool._doctor(ctx, str(binary)).success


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
        {"source": "没有这个工程.blend"},
        {"code": "pass", "views": ["bad"]},
        {"code": "pass", "formats": "glb"},
        {"code": "pass", "resolution": 0},
        {"code": "pass", "samples": True},
        {"code": "pass", "timeout": 6000},
    ],
)
def test_bad_arguments_do_not_start_blender(tool, ctx, tmp_path, bad, monkeypatch):
    binary = tmp_path / "blender"
    binary.touch()
    monkeypatch.setattr(tool._model, "_run_process", lambda *_: pytest.fail("不能启动 Blender"))
    result = tool._build(ctx, blender_path=str(binary), **bad)
    assert not result.success and result.error
    assert not ctx["workdir"].exists()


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
    if key not in ('plain','glass','glaze'):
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


def test_real_failures_are_actionable_and_isolated(real, ctx):
    bad = real._build(ctx, code="raise ValueError('请核对轮廓')")
    assert not bad.success and "请核对轮廓" in bad.error and "model.py" in bad.error
    empty = real._build(ctx, code="pass")
    assert not empty.success and "没有可见的面" in empty.error
    camera = real._build(ctx, code="df.box('A',(1,2,3))", views=["scene"])
    assert not camera.success and "相机" in camera.error
    src = next(Path(a["path"]) for a in camera.artifacts if a["path"].endswith(".blend"))
    assert real._build(ctx, source=str(src), views=[]).success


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
