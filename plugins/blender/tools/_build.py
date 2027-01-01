"""DriFox 侧任务管理。建模脚本只在单独的 Blender 进程中执行。"""

import base64
import json
import re
import subprocess
import tempfile
import time
from pathlib import Path

from drifox_zero.sdk import ToolResult

RUNNER = Path(__file__).resolve().parents[1] / "background" / "runner.py"
FORMATS = ("glb", "stl", "obj", "fbx")
VIEWS = ("iso", "front", "right", "top", "back", "left", "bottom", "scene", "side")
INPUTS = (".blend", ".glb", ".gltf", ".obj", ".stl", ".fbx")


def _options(values, choices, default, limit, aliases=None):
    if values is None:
        return default
    if not isinstance(values, list) or not all(isinstance(s, str) for s in values):
        raise ValueError(f"请传入数组，可选 {', '.join(choices)}")
    aliases = aliases or {}
    selected = list(dict.fromkeys(aliases.get(s.lower(), s.lower()) for s in values))
    if len(selected) > limit or any(s not in choices for s in selected):
        raise ValueError(f"最多选择 {limit} 项，可选 {', '.join(choices)}")
    return selected


def _integer(value, low, high, key):
    if type(value) is not int or not low <= value <= high:
        raise ValueError(f"{key} 需要 {low} 到 {high} 之间的整数")
    return value


def _name(raw):
    name = re.sub(r"[^\w -]", "_", raw).strip()[:48].rstrip()
    if not name or re.fullmatch(r"CON|PRN|AUX|NUL|COM\d|LPT\d", name, re.I):
        return "model"
    return name


def _contacts(pairs):
    if pairs is None:
        return []
    if not isinstance(pairs, list) or len(pairs) > 12:
        raise ValueError("contacts 请传入最多 12 对物体名")
    for pair in pairs:
        if (
            not isinstance(pair, list)
            or len(pair) != 2
            or not all(isinstance(s, str) and s.strip() and len(s) <= 256 for s in pair)
            or pair[0] == pair[1]
        ):
            raise ValueError('contacts 每对填写两个不同的物体名，例如 [["左手", "杯子"], ["右手", "杯子"]]')
    return pairs


def _edit_script(code, edits):
    """所有替换先在内存副本上完成，多处命中时不猜测目标位置。"""
    if not isinstance(edits, list):
        raise ValueError("edits 需要由 old、new 字符串组成的数组")
    for index, edit in enumerate(edits, 1):
        key = f"edits 第 {index} 项"
        if not isinstance(edit, dict) or set(edit) != {"old", "new"}:
            raise ValueError(f"{key} 仅填写 old、new 两个字段")
        old, new = edit["old"], edit["new"]
        if not isinstance(old, str) or not old.strip() or not isinstance(new, str):
            raise ValueError(f"{key} 的 old 需包含原文，new 需为字符串，删除时传空字符串")
        old, new = old.replace("\r\n", "\n"), new.replace("\r\n", "\n")
        if old == new:
            raise ValueError(f"{key} 的 old 和 new 相同，请检查要修改的内容")
        start = code.find(old)
        if start < 0:
            raise ValueError(f"{key} 未找到 old。请用 read 核对原文、缩进和前面的修改")
        if code.find(old, start + 1) >= 0:
            raise ValueError(f"{key} 的 old 匹配多处，请补充前后文以唯一定位")
        code = code.replace(old, new, 1)
    return code


def _project_script(root, filename, edits):
    path = (root / Path(filename).expanduser()).resolve()
    if not path.is_relative_to(root):
        raise ValueError("code_file 只接受当前对话工作目录内的脚本")
    if path.suffix.lower() != ".py" or not path.is_file():
        raise ValueError(f"code_file 请提供已存在的 .py 文件。收到 {path}")
    try:
        code = path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ValueError("code_file 需要 UTF-8 编码的 .py 文件") from exc
    if edits is not None:
        code = _edit_script(code, edits)
    if not code.strip():
        raise ValueError("code_file 读入或修改后的脚本为空，请检查脚本和 edits")
    return code


def _run_process(binary, job, log, timeout, ctx):
    args = [
        str(binary),
        "--background",
        "--factory-startup",
        "--offline-mode",
        "--disable-autoexec",
        "--python-exit-code",
        "17",
        "--python",
        str(RUNNER),
        "--",
        str(job),
    ]
    cancelled = ctx.get("is_cancelled")
    if callable(cancelled) and cancelled():
        raise InterruptedError("建模已取消")
    stop = time.monotonic() + timeout
    with (
        log.open("wb") as stream,
        subprocess.Popen(
            args,
            stdin=subprocess.DEVNULL,
            stdout=stream,
            stderr=subprocess.STDOUT,
            cwd=job.parent,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        ) as proc,
    ):
        try:
            while proc.poll() is None:
                if callable(cancelled) and cancelled():
                    raise InterruptedError("建模已取消")
                if time.monotonic() >= stop:
                    raise TimeoutError(f"超过 {timeout} 秒，已停止本次 Blender。可降低 samples 或设 views=[]")
                try:
                    proc.wait(timeout=0.25)
                except subprocess.TimeoutExpired:
                    pass
            return proc.returncode
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()


def _placement(info):
    """把位置反馈给文本模型。只列可验证的现象，重合和分离也可能出自设计。"""
    scale = info["meters_per_unit"]
    lines, seen, gaps, overlaps = [], {}, [], []
    high = info["min"][2]
    tolerance = max(max(info["size"]) * 1e-5, 1e-12)
    for row in sorted(info["items"], key=lambda r: r["min"][2]):
        lo, hi = row["min"], row["max"]
        if lo[2] - high > tolerance:
            gaps.append(f"{high * scale:.5g} 至 {lo[2] * scale:.5g}")
        high = max(high, hi[2])
        bounds = tuple(round(v / tolerance) for v in lo + hi)
        if bounds in seen:
            overlaps.append(f"{seen[bounds]} 与 {row['name']}")
        else:
            seen[bounds] = row["name"]
        if len(lines) < 12:
            spans = " ".join(f"{a * scale:.5g}~{b * scale:.5g}" for a, b in zip(lo, hi))
            lines.append(f"{row['name']} {spans}")
    if overlaps:
        lines.append("请核对包围盒重合的部件：" + "、".join(overlaps[:5]))
    if gaps:
        lines.append("请核对 Z 方向整层空隙（米）：" + "、".join(gaps[:5]))
    return "前 12 件 XYZ 范围（米）\n" + "\n".join(lines)


def _contact_text(row):
    names = f"{row['a']} 与 {row['b']}"
    if row["status"] == "unavailable":
        return f"{names} 未检查，{row['reason']}"
    if row["status"] == "intersect":
        return f"{names} 表面相交，请按需要核对穿插深度"
    if row["status"] == "near":
        return f"{names} 采样点贴近，间距不超过 0.001 mm"
    offset = ", ".join(f"{n:.4g}" for n in row["offset_mm"])
    return (
        f"{names} 未检出表面接触，采样距离 {row['sample_mm']:.4g} mm，"
        f"前者采样点到后者的世界坐标向量 XYZ = ({offset}) mm"
    )


_TOUCH_HINT = (
    "需要贴合独立部件时，用同一次 blender_build 传 source、code_lines 和 contacts。"
    "每对在 code_lines 中写一行 df.touch('移动件名', '目标名')，仅平移前者。"
    "在 contacts 中列出需复查的物体对，无需另写求交脚本。"
)


def _summarize(report, paths):
    info = report["geometry"]
    sizes = " × ".join(f"{n:.6g}" for n in info["size_m"])
    names = "、".join(row["name"] for row in info["items"][:30])
    lines = [
        f"Blender {info['blender']}，{info['objects']} 个几何部件，{info['triangles']} 个三角面，"
        f"{len(info['materials'])} 种材质。世界尺寸 XYZ = {sizes} 米。",
        f"部件{'（前 30 个）' if info['objects'] > 30 else ''}：{names}",
        _placement(info),
        f"边界边 {info['boundary_edges']}，孤立边 {info['loose_edges']}，"
        f"超过两面共边 {info['multi_face_edges']}，零面积面 {info['zero_area_faces']}。"
        "仅检查已求值网格，未检查自交和壁厚。",
    ]
    if "scene" in report.get("skipped_views", []):
        lines.append(
            "未生成 scene.png，工程没有活动相机。已保留其他视角。需要原场景画面时，用已保存的工程作为 source，设置 scene.camera 后再渲染。"
        )
    if info.get("contacts"):
        lines.append("指定部件表面检查，采样距离为上界。包含、相切或共面可能未检出。")
        lines.extend(_contact_text(row) for row in info["contacts"])
        if any(row["status"] == "not_detected" for row in info["contacts"]):
            lines.append(_TOUCH_HINT)
    if any(p.suffix == ".stl" for p in paths):
        lines.append("STL 数值按毫米写出。")
    if report.get("stdout"):
        lines.append("脚本输出\n" + report["stdout"])
    return "\n".join(lines + [str(p) for p in paths])


def _result(folder, report, options, error, code="", project=None):
    expected = {options["name"] + "." + fmt for fmt in ["blend", *options["formats"]]}
    expected.update(view + ".png" for view in options["views"])
    if len(options["views"]) > 1 and report.get("skipped_views") == ["scene"]:
        expected.discard("scene.png")
    actual = set(report.get("files", []))
    if not expected.issubset(actual) and not error:
        error = "未生成 " + "、".join(sorted(expected - actual))
    allowed = expected | {options["name"] + ".mtl"}
    if "obj" in options["formats"]:
        allowed.update(name for name in actual if re.fullmatch(r"texture-\d+\.(png|jpg)", name))
    saved = []
    for name in report.get("files", []):
        path = folder / name
        if name not in allowed or path.is_symlink() or not path.is_file() or not path.stat().st_size:
            error = error or f"产物校验失败 {name}"
            continue
        saved.append(path)
    if options["has_code"]:
        saved.append(folder / "model.py")
    if report:
        summary = folder / "report.json"
        summary.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        saved.append(summary)
    images, artifacts = [], []
    budget = 8 * 1024**2
    for path in saved:
        if path.is_symlink() or not path.is_file():
            continue
        size = path.stat().st_size
        kind = "file"
        if path.suffix == ".png" and path.stem in options["views"]:
            kind = "image"
            if size <= budget:
                images.append(
                    {"mime": "image/png", "data": base64.b64encode(path.read_bytes()).decode("ascii")}
                )
                budget -= size
        artifacts.append({"kind": kind, "path": str(path), "name": path.name, "size": size})
    if error or not report.get("complete") or "geometry" not in report:
        detail = report.get("error") or error or "缺少完成标记"
        text = f"Blender {report.get('phase', '启动')}失败\n{detail}"
        if ("KeyError" in detail and "bpy_prop_collection" in detail) or (
            not options.get("source") and "场景中没有可见的面" in detail
        ):
            if not options.get("source"):
                text += (
                    "\n这次调用没有填写 source，每次调用都会从空场景开始。"
                    "要检查或修改已有物体，请在 arguments 中先填 source 为原工程或上一版 .blend 的路径，"
                    "再传 code_lines。不要只重复代码。新建物体时请核对创建顺序和实际名称。"
                )
            else:
                text += "\n已加载 source，请先用相同的 source 和 views=[] 不传代码核对真实物体名，再修改。"
        elif "AttributeError" in detail and "Curve" in detail and "vertices" in detail:
            text += (
                "\n曲线没有网格顶点。检查部件接触可直接传 contacts，无需另写求交脚本。"
                "若要读取曲线的求值网格，用 obj.evaluated_get(bpy.context.evaluated_depsgraph_get())，"
                "在求值对象上调用 to_mesh()，完成后调用 to_mesh_clear()。"
            )
        if "BVHTree" in code:
            text += "\n" + _TOUCH_HINT
        if saved:
            if any(path.suffix == ".blend" for path in saved):
                text += "\n已保留文件，修复时可复用工程\n"
            else:
                text += "\n本次未生成工程，请修正后重试。"
                if options["has_code"] and project and folder.is_relative_to(project):
                    text += (
                        "\n用 blender_build 重试，code_file 填下方 model.py 路径，"
                        'edits 传 [{"old":"唯一原文","new":"修正内容"}]。'
                        "保留交付参数，不再传 code 或 code_lines，无需重写或用 Bash。"
                    )
                    if options.get("source"):
                        text += f"\n本次为增量脚本，重试仍需传 source 为 {options['source']}"
                text += "\n已保留文件\n"
            text += "\n".join(map(str, saved))
        return ToolResult(False, error=text, artifacts=artifacts, image_data=images)
    info = report["geometry"]
    return ToolResult(
        True,
        content=_summarize(report, saved)
        + ("\n继续检查或修改时，每次都要传 source 为目标 .blend 路径。" if options.get("source") else ""),
        image_data=images or None,
        artifacts=artifacts,
        data=dict(
            folder=str(folder),
            blend=str(folder / (options["name"] + ".blend")),
            size_m=info["size_m"],
            objects=info["objects"],
            triangles=info["triangles"],
            contacts=info.get("contacts", []),
            skipped_views=report.get("skipped_views", []),
        ),
    )


def build(
    ctx,
    binary,
    code="",
    name="",
    source="",
    formats=None,
    views=None,
    resolution=800,
    samples=12,
    output_dir="Blender",
    timeout=300,
    code_lines=None,
    contacts=None,
    code_file="",
    edits=None,
):
    if not all(isinstance(x, str) for x in (code, name, source, output_dir)):
        raise ValueError("code、name、source、output_dir 必须是字符串")
    if not isinstance(code_file, str):
        raise ValueError("code_file 请填写当前工作目录下的 .py 路径")
    project = Path(ctx["workdir"]).resolve() if ctx.get("workdir") else None
    if code_file:
        if code.strip() or code_lines is not None:
            raise ValueError("code、code_lines、code_file 只能选择一种源码")
        if not project:
            raise ValueError("使用 code_file 需要当前对话有工作目录")
        code = _project_script(project, code_file, edits)
    elif edits is not None and edits != []:
        raise ValueError("edits 需要同时填写 code_file，请传入要修订的脚本路径")
    if code_lines is not None:
        if (
            code.strip()
            or not isinstance(code_lines, list)
            or not all(isinstance(s, str) for s in code_lines)
        ):
            raise ValueError("code_lines 请传入逐行源码字符串数组，不能与 code 同时使用")
        code = "\n".join(code_lines)
    if not code.strip() and not source:
        raise ValueError(
            "新建模型请提供 code、code_lines 或 code_file，继续建模、预览或转格式请传 source 路径"
        )
    workdir = project or (ctx.get("env") or {}).get("app_data_dir")
    if not workdir:
        raise ValueError("当前对话没有工作目录，请先打开一个项目")
    root = Path(workdir).resolve()
    src = (root / Path(source).expanduser()).resolve() if source else None
    if src and src.suffix.lower() == ".py":
        raise ValueError("source 只接受模型。工作目录内已审阅的 .py 脚本请改用 code_file")
    if src and (not src.is_file() or src.suffix.lower() not in INPUTS):
        raise ValueError(f"请提供存在的模型文件，支持 {', '.join(INPUTS)}。收到 {src}")
    label = _name(name or (src.stem if src else "model"))
    options = dict(
        name=label,
        source=str(src) if src else "",
        has_code=bool(code.strip()),
        contacts=_contacts(contacts),
        formats=[fmt for fmt in _options(formats, ("blend", *FORMATS), [], 5) if fmt != "blend"],
        views=_options(views, VIEWS, ["iso"], 4, {"side": "right"}),
        resolution=_integer(resolution, 128, 2048, "resolution"),
        samples=_integer(samples, 1, 128, "samples"),
    )
    _integer(timeout, 10, 1800, "timeout")
    parent = (root / Path(output_dir or "Blender").expanduser()).resolve()
    parent.mkdir(parents=True, exist_ok=True)
    folder = Path(tempfile.mkdtemp(prefix=label + "-", dir=parent))
    options["folder"] = str(folder)
    if options["has_code"]:
        (folder / "model.py").write_text(code, encoding="utf-8")
    with tempfile.TemporaryDirectory(prefix="drifox-blender-") as tmp:
        job, log, report_path = [Path(tmp) / s for s in ("job.json", "run.log", "report.json")]
        job.write_text(json.dumps(options, ensure_ascii=False), encoding="utf-8")
        error = ""
        try:
            status = _run_process(binary, job, log, timeout, ctx)
            if status or not report_path.is_file():
                with log.open("rb") as stream:
                    stream.seek(max(0, log.stat().st_size - 2400))
                    error = f"退出码 {status}\n" + stream.read().decode("utf-8", "replace")
        except OSError as exc:
            error = str(exc)
        report = json.loads(report_path.read_text(encoding="utf-8")) if report_path.is_file() else {}
        return _result(folder, report, options, error, code, project)
