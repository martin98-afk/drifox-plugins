"""由独立 Blender 进程执行。每次保存阶段结果，渲染失败时仍能从工程继续。"""

import contextlib
import importlib.util
import io
import json
import math
import shutil
import struct
import sys
import traceback
from pathlib import Path

import bmesh
import bpy
import mathutils

HERE = Path(__file__).resolve().parent


def _module(name):
    # 让 df 包的相对导入始终指向插件自身，避免把工程目录加入搜索路径。
    key = "df" if name == "shapes" else "_drifox_" + name
    spec = importlib.util.spec_from_file_location(
        key, HERE / f"{name}.py", submodule_search_locations=[str(HERE)] if name == "shapes" else None
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[key] = module
    spec.loader.exec_module(module)
    return module


def _check(result, message):
    if "FINISHED" not in result:
        raise RuntimeError(message)


def _load(source):
    if source and source.suffix.lower() == ".blend":
        _check(
            bpy.ops.wm.open_mainfile(filepath=str(source), load_ui=False, use_scripts=False), "打开工程失败"
        )
        return
    _check(bpy.ops.wm.read_factory_settings(use_empty=True), "初始化空场景失败")
    bpy.context.scene.unit_settings.system = "METRIC"
    if not source:
        return
    ext = source.suffix.lower()
    if ext == ".stl":
        result = bpy.ops.wm.stl_import(filepath=str(source), global_scale=0.001)
    elif ext == ".obj":
        result = bpy.ops.wm.obj_import(filepath=str(source))
    elif ext == ".fbx":
        result = bpy.ops.import_scene.fbx(filepath=str(source))
    else:
        result = bpy.ops.import_scene.gltf(filepath=str(source))
    _check(result, f"导入 {source.name} 失败")


@contextlib.contextmanager
def _static_scene(inspector):
    """只向静态导出器传入一次求值后的网格，避免同时导出曲线和它的网格实例。"""
    window = bpy.context.window
    original = window.scene
    scene = bpy.data.scenes.new("静态导出")
    copies = []
    try:
        for obj, world, _ in inspector.geometry():
            mesh = bpy.data.meshes.new_from_object(obj)
            mesh.transform(world)
            if world.to_3x3().determinant() < 0:
                mesh.flip_normals()
            for index, slot in enumerate(obj.material_slots):
                if index < len(mesh.materials) and slot.material:
                    mesh.materials[index] = slot.material
            copies.append(bpy.data.objects.new(obj.name, mesh))
        for obj in copies:
            scene.collection.objects.link(obj)
        window.scene = scene
        yield
    finally:
        window.scene = original
        bpy.data.scenes.remove(scene)
        for obj in copies:
            mesh = obj.data
            bpy.data.objects.remove(obj)
            bpy.data.meshes.remove(mesh)


def _glb_in_meters(path, scale):
    """Blender 的 GLB 导出器忽略场景单位。只给根节点加统一缩放，保留骨骼、动画和实例。"""
    # glTF 2.0 §4.4。只重写首个 JSON 块，后续网格、贴图等二进制块按原样流式复制。
    header = struct.Struct("<4sIII4s")
    temp = path.with_suffix(".scaled.tmp")
    with path.open("rb") as src:
        magic, version, length, size, kind = header.unpack(src.read(header.size))
        if (magic, version, kind) != (b"glTF", 2, b"JSON") or length != path.stat().st_size:
            raise ValueError("导出的 GLB 结构异常，无法转换到米")
        doc = json.loads(src.read(size))
        nodes = doc["nodes"]
        scene = doc["scenes"][doc.get("scene", 0)]
        nodes.append({"name": "场景单位转米", "children": scene["nodes"], "scale": [scale] * 3})
        scene["nodes"] = [len(nodes) - 1]
        data = json.dumps(doc, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8")
        data += b" " * (-len(data) % 4)
        with temp.open("xb") as dest:
            dest.write(header.pack(magic, version, length + len(data) - size, len(data), kind))
            dest.write(data)
            shutil.copyfileobj(src, dest, length=1024**2)
    temp.replace(path)


def _obj_textures(folder, done):
    """MTL 只能引用外部文件。仅解出本次导出网格实际引用的内嵌 PNG 或 JPEG。"""
    seen = set()
    for obj in bpy.context.scene.objects:
        for mat in obj.data.materials:
            if not mat or not mat.node_tree:
                continue
            for node in mat.node_tree.nodes:
                if node.type != "TEX_IMAGE" or not any(output.is_linked for output in node.outputs):
                    continue
                image = node.image
                if not image or image in seen or not image.packed_file or image.library:
                    continue
                data = image.packed_file.data
                if data.startswith(b"\x89PNG\r\n\x1a\n"):
                    ext = "png"
                elif data.startswith(b"\xff\xd8\xff"):
                    ext = "jpg"
                else:
                    continue
                seen.add(image)
                path = folder / f"texture-{len(seen)}.{ext}"
                with path.open("xb") as file:
                    file.write(data)
                image.filepath_raw = str(path)
                done(path)


def _export(path, scale):
    kwargs = dict(filepath=str(path), check_existing=False)
    if path.suffix == ".glb":
        has_keys = any(m.shape_keys for m in bpy.data.meshes)
        result = bpy.ops.export_scene.gltf(
            **kwargs,
            export_format="GLB",
            export_apply=not has_keys,
            use_visible=True,
            use_renderable=True,
            use_active_scene=True,
        )
    elif path.suffix == ".stl":
        result = bpy.ops.wm.stl_export(**kwargs, global_scale=1000 * scale, use_scene_unit=False)
    elif path.suffix == ".obj":
        result = bpy.ops.wm.obj_export(**kwargs, global_scale=scale)
    else:
        visible = [obj for obj in bpy.context.view_layer.objects if not obj.hide_render]
        with bpy.context.temp_override(selected_objects=visible):
            result = bpy.ops.export_scene.fbx(
                **kwargs,
                use_visible=True,
                use_selection=True,
                add_leaf_bones=False,
                path_mode="COPY",
                embed_textures=True,
            )
    _check(result, f"导出 {path.name} 失败")
    if path.suffix == ".glb" and scale != 1.0:
        _glb_in_meters(path, scale)


def _execute(path, report):
    # 只在本次 Blender 子进程里提供同名模块，兼容模型常写的 import df。
    df = _module("shapes")
    namespace = {
        "__name__": "__main__",
        "__file__": str(path),
        "df": df,
        "bpy": bpy,
        "bmesh": bmesh,
        "math": math,
        "mathutils": mathutils,
        "Vector": mathutils.Vector,
        "Matrix": mathutils.Matrix,
    }
    stdout = io.StringIO()
    source = path.read_text(encoding="utf-8")
    try:
        program = compile(source, str(path), "exec")
    except SyntaxError as exc:
        if "\\n" in source and "\n" not in source.strip():
            raise ValueError(
                "code 中的换行被重复转义。请删除 code，改用 code_lines 逐行传入字符串数组，保留缩进。"
                "单次造型可直接传一行 df 调用，无需 import。"
            ) from exc
        raise
    try:
        with contextlib.redirect_stdout(stdout):
            exec(program, namespace)
    finally:
        report["stdout"] = stdout.getvalue()[-4000:]


def main():
    job = Path(sys.argv[sys.argv.index("--") + 1])
    options = json.loads(job.read_text(encoding="utf-8"))
    folder = Path(options["folder"])
    source = Path(options["source"]) if options["source"] else None
    target = folder / options["name"]
    report = {"files": [], "phase": "加载场景", "complete": False}

    def write():
        temp = job.with_name("report.tmp")
        temp.write_text(json.dumps(report, ensure_ascii=False, allow_nan=False, indent=2), encoding="utf-8")
        temp.replace(job.with_name("report.json"))

    def done(path):
        if not path.is_file() or path.stat().st_size == 0:
            raise RuntimeError(f"未写出 {path.name}")
        report["files"].append(path.name)
        write()

    try:
        if bpy.app.version < (4, 2, 0):
            raise RuntimeError(
                "后台建模需要 Blender 4.2 或更新版本。自动查找时请先调用 blender_prepare 跳过旧版本后重试，"
                "手动指定程序时请核对 blender_path 或 BLENDER_EXE"
            )
        _load(source)
        report["phase"] = "执行建模代码"
        if options["has_code"]:
            _execute(folder / "model.py", report)
        if bpy.context.mode != "OBJECT":
            _check(bpy.ops.object.mode_set(mode="OBJECT"), "请退出编辑模式")
        report["phase"] = "检查几何"
        inspector = _module("inspect_scene")
        pairs = options.get("contacts")
        checks = _module("contacts").ContactChecks(pairs) if pairs else None
        info = report["geometry"] = inspector.inspect(checks)
        studio = _module("studio")
        if not source or source.suffix.lower() != ".blend":
            studio.frame_workspace(info)
        report["phase"] = "保存工程"
        blend = target.with_suffix(".blend")
        _check(
            bpy.ops.wm.save_as_mainfile(
                filepath=str(blend), copy=True, check_existing=False, relative_remap=True
            ),
            "保存工程失败",
        )
        done(blend)
        for static in (False, True):
            formats = [f for f in options["formats"] if (f in {"obj", "stl"}) == static]
            if not formats:
                continue
            report["phase"] = "准备导出"
            with _static_scene(inspector) if static else contextlib.nullcontext():
                for fmt in formats:
                    report["phase"] = f"导出 {fmt}"
                    write()
                    path = target.with_suffix("." + fmt)
                    if fmt == "obj":
                        _obj_textures(folder, done)
                    _export(path, info["meters_per_unit"])
                    done(path)
                    if fmt == "obj" and path.with_suffix(".mtl").is_file():
                        done(path.with_suffix(".mtl"))
        views = options["views"]
        if "scene" in views and len(views) > 1 and not bpy.context.scene.camera:
            # 没有工程相机时仍可渲染其他视角，不能把摄影棚预览冒充原工程画面。
            report["skipped_views"] = ["scene"]
            views = [view for view in views if view != "scene"]
        if views:
            report["phase"] = "渲染预览"
            write()
            studio.render(folder, info, views, options["resolution"], options["samples"], done)
        report.update(complete=True, phase="完成")
    except BaseException:
        report["error"] = traceback.format_exc()[-3800:]
        raise
    finally:
        write()


if __name__ == "__main__":
    main()
