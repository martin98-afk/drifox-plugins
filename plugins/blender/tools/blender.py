# -*- coding: utf-8 -*-
"""对话直接调用后台 Blender 建模。实时编辑仍通过随包 addon 排队回 GUI 主线程。"""

from __future__ import annotations

import importlib.util
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
from pathlib import Path

from drifox_zero.sdk import ToolResult

ADDON_MODULE = "blender_mcp_addon"
PLUGIN_DIR = Path(__file__).resolve().parent.parent
ADDON_SRC = PLUGIN_DIR / "addon" / "blender_mcp_addon.py"


def _helper(name):
    path = PLUGIN_DIR / "tools" / f"_{name}.py"
    spec = importlib.util.spec_from_file_location(f"_drifox_blender_{name}", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


_runtime = _helper("runtime")
_model = _helper("build")
_assembly = _helper("assembly")
_live = _helper("live")


# ---------------------------------------------------------------- Blender 定位


def _version_key(path: Path) -> tuple:
    import re

    nums = re.findall(r"\d+", str(path))
    return tuple(int(n) for n in nums[-4:]) if nums else (0,)


def _preferred(explicit, tool_ctx):
    """单次指定、环境变量和设置路径均不能静默换成另一份安装。"""
    if explicit or os.environ.get("BLENDER_EXE"):
        return explicit or os.environ["BLENDER_EXE"]
    caps = (tool_ctx or {}).get("capabilities") or {}
    read = caps.get("plugin.config.read")
    return str(read("blender_path", "") or "").strip() if callable(read) else ""


def _candidates(explicit="", tool_ctx=None):
    """显式指定和环境变量不回退，自动发现时优先复用系统程序。"""
    for raw in (explicit, os.environ.get("BLENDER_EXE", "")):
        if not raw:
            continue
        candidate = Path(raw.strip().strip('"')).expanduser()
        if candidate.suffix.lower() == ".app":
            candidate = candidate / "Contents" / "MacOS" / "Blender"
        if candidate.is_file():
            yield candidate.resolve()
        return

    found = shutil.which("blender")
    if found:
        yield Path(found)

    home = Path.home()
    roots = [
        (
            Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Blender Foundation",
            "Blender */blender.exe",
        ),
        (
            Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"))
            / "Steam"
            / "steamapps"
            / "common"
            / "Blender",
            "blender.exe",
        ),
        (home / "AppData" / "Local" / "Programs" / "Blender Foundation", "Blender */blender.exe"),
        (Path("D:/tools/blender"), "blender-*/blender.exe"),
        (Path("C:/tools/blender"), "blender-*/blender.exe"),
    ]
    if sys.platform == "darwin":
        roots = [
            (base, "Blender*.app/Contents/MacOS/Blender")
            for base in (Path("/Applications"), home / "Applications")
        ]
        roots.append((home / "blender-app", "Blender.app/Contents/MacOS/Blender"))
        roots.append(
            (
                home / "Library/Application Support/Steam/steamapps/common/Blender",
                "Blender.app/Contents/MacOS/Blender",
            )
        )
    elif sys.platform.startswith("linux"):
        roots = [
            (base, "blender*/blender") for base in (Path("/opt"), home / "Applications", home / ".local/opt")
        ]
        roots.extend((Path(base), "blender") for base in ("/usr/bin", "/usr/local/bin", "/snap/bin"))
        roots.append((home / ".local/share/Steam/steamapps/common/Blender", "blender"))
    if sys.platform != "darwin":
        exe = "blender.exe" if sys.platform == "win32" else "blender"
        roots.extend((home / "blender-app", pattern) for pattern in (exe, f"blender-*/{exe}"))
    hits: list[Path] = []
    for root, pattern in roots:
        if root.exists():
            hits.extend(p for p in root.glob(pattern) if p.is_file())
    hits.sort(key=_version_key, reverse=True)
    yield from hits
    folder = _runtime.runtime_dir(tool_ctx)
    if folder:
        binary = _runtime.executable(folder)
        if binary.is_file():
            yield binary


# 只记住经实际启动确认过旧的二进制，程序更新后自动恢复候选资格。
_outdated = set()


def _automatic(tool_ctx):
    seen = set()
    for path in _candidates(tool_ctx=tool_ctx):
        try:
            stamp = path.stat()
        except OSError:
            continue
        ident = (path.resolve(), stamp.st_mtime_ns, stamp.st_size)
        if ident in seen or ident in _outdated:
            continue
        seen.add(ident)
        yield path, ident


def _locate(explicit, tool_ctx):
    """一次读取设置，返回程序路径和用户指定的值。"""
    explicit = _preferred(explicit, tool_ctx)
    if explicit:
        return next(_candidates(explicit, tool_ctx), None), explicit
    return next((path for path, _ in _automatic(tool_ctx)), None), ""


def _find_blender(explicit: str = "", tool_ctx=None) -> Path | None:
    return _locate(explicit, tool_ctx)[0]


def _user_addons_dir(blender: Path) -> Path:
    """用户级 addons 目录（Blender 4.x：%APPDATA%\\Blender Foundation\\Blender\\<ver>\\scripts\\addons）。"""
    import re

    if custom := os.environ.get("BLENDER_USER_SCRIPTS"):
        return Path(custom).expanduser() / "addons"
    hit = re.search(r"(\d+)\.(\d+)", blender.parent.name)
    if sys.platform == "darwin":
        resources = blender.parent.parent / "Resources"
        versions = sorted(
            (p for p in resources.glob("*") if re.fullmatch(r"\d+\.\d+", p.name)),
            key=_version_key,
            reverse=True,
        )
        if versions:
            hit = re.match(r"(\d+)\.(\d+)", versions[0].name)
    version = f"{hit.group(1)}.{hit.group(2)}" if hit else "4.2"
    if sys.platform == "win32":
        root = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
    elif sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "Blender" / version / "scripts" / "addons"
    else:
        return (
            Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
            / "blender"
            / version
            / "scripts"
            / "addons"
        )
    return root / "Blender Foundation" / "Blender" / version / "scripts" / "addons"


# ---------------------------------------------------------------- 工具实现


def _missing(explicit):
    if explicit or os.environ.get("BLENDER_EXE"):
        return "指定的 blender_path、BLENDER_EXE 或插件设置中的程序路径无效。请检查路径，未切换到其他安装。"
    return (
        "未找到本机 Blender。可在插件设置填写已有程序的路径，或调用 blender_prepare 显示下载提问卡。"
        "未经用户在卡片上明确选择不得下载，勿改用命令行、pip 或 MCP 安装。"
    )


def _prepare(tool_ctx, blender_path="", **kwargs):
    try:
        blender_path = _preferred(blender_path, tool_ctx)
        state = "复用本机安装"
        skipped = []
        if blender_path:
            binary = _find_blender(blender_path, tool_ctx)
            if not binary:
                return ToolResult(False, error=_missing(blender_path))
            version = _runtime.verify(binary)
        else:
            for binary, ident in _automatic(tool_ctx):
                _runtime.check_cancel(tool_ctx)
                try:
                    version = _runtime.verify(binary)
                    break
                except _runtime.UnsupportedVersion:
                    _outdated.add(ident)
                    skipped.append(str(binary))
            else:
                binary, version = _runtime.install(tool_ctx)
                state = "已校验并安装官方便携版"
        if skipped:
            state = "已跳过低于 4.2 的安装 " + "、".join(skipped) + "。\n" + state
        return ToolResult(
            True,
            content=f"{state}，Blender {version} 的 bpy 已验证。可直接调用 blender_assemble、blender_loft 或 blender_build。\n{binary}",
            data=dict(binary=str(binary), version=version),
        )
    except _runtime.DownloadDeclined as exc:
        return ToolResult(False, error=f"{exc} 请停止安装，不要重试或改用命令行下载。")
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
        return ToolResult(
            False,
            error=f"准备 Blender 失败。{exc}。也可从 https://www.blender.org/download/ 安装后指定 blender_path",
        )


_DELIVERY = frozenset(
    {"name", "formats", "views", "resolution", "samples", "output_dir", "timeout", "blender_path"}
)
_BUILD_OPTIONS = _DELIVERY | {"source", "code", "code_lines", "code_file", "edits", "contacts"}


def _checked_options(options, allowed):
    """只忽略模型附加的空占位。正式字段交给各自的校验器，保留 []、0 和 False 的原意。"""
    unexpected = []
    for key in options.keys() - allowed:
        value = options[key]
        if value is None or (isinstance(value, (dict, list, str)) and not value):
            del options[key]
        else:
            unexpected.append(key)
    if unexpected:
        return "、".join(sorted(unexpected))
    return ""


def _build(tool_ctx, code="", blender_path="", **kwargs):
    if extra := _checked_options(kwargs, _BUILD_OPTIONS):
        return ToolResult(
            False,
            error=f"blender_build 不支持参数 {extra}。导出格式用 formats，视角用 views。"
            "请保留原来的 code、code_lines 或 code_file 和有效参数，只修正多余字段后重试。尚未启动 Blender。",
        )
    try:
        binary, preferred = _locate(blender_path, tool_ctx)
        if not binary:
            return ToolResult(False, error=_missing(preferred))
        return _model.build(tool_ctx or {}, binary, code=code, **kwargs)
    except (TypeError, ValueError, OSError, RuntimeError, subprocess.SubprocessError) as exc:
        return ToolResult(False, error=f"后台建模失败。{exc}")


def _parametric(tool_ctx, make_script, params, options):
    if extra := _checked_options(options, _DELIVERY):
        return ToolResult(
            False,
            error=f"不支持参数 {extra}。只接受几何、材质与交付参数。导出格式用 formats，修改文件或写代码请用 blender_build。",
        )
    try:
        code = make_script(**params)
    except (TypeError, ValueError, OverflowError) as exc:
        return ToolResult(False, error=f"请修正部件参数。{exc}")
    options.setdefault("formats", ["glb"])
    return _build(tool_ctx, code=code, **options)


def _assemble(tool_ctx, bottom_to_top, unit="cm", total_height=None, **options):
    params = dict(layers=bottom_to_top, unit=unit, height=total_height)
    return _parametric(tool_ctx, _assembly.script, params, options)


def _loft(tool_ctx, sections, **options):
    params = {k: options.pop(k) for k in _assembly.LOFT_PARAMS if k in options}
    params.update(sections=sections, name=options.get("name", ""))
    return _parametric(tool_ctx, _assembly.loft_script, params, options)


def _setup(tool_ctx, blender_path: str = "", **kwargs):
    blob, preferred = _locate(blender_path, tool_ctx)
    if not blob:
        return ToolResult(False, error=_missing(preferred))
    if not ADDON_SRC.exists():
        return ToolResult(False, error=f"随包 addon 缺失：{ADDON_SRC}")

    with tempfile.NamedTemporaryFile(prefix="drifox_blender_", suffix=".py", delete=False) as handle:
        script = Path(handle.name)
    script.write_text(
        "import bpy, json\n"
        f"src = {str(ADDON_SRC)!r}\n"
        f"mod = {ADDON_MODULE!r}\n"
        "prefs = bpy.context.preferences.addons\n"
        "before = mod in prefs\n"
        "if not before:\n"
        "    bpy.ops.preferences.addon_install(filepath=src, overwrite=True)\n"
        "    bpy.ops.preferences.addon_enable(module=mod)\n"
        "    bpy.ops.wm.save_userpref()\n"
        'print("DF_SETUP " + json.dumps({"already_enabled": before, '
        '"enabled": mod in bpy.context.preferences.addons}))\n',
        encoding="utf-8",
    )
    try:
        proc = subprocess.run(
            [
                str(blob),
                "--background",
                "--disable-autoexec",
                "--python-exit-code",
                "17",
                "--python",
                str(script),
            ],
            capture_output=True,
            text=True,
            errors="replace",
            timeout=180,
        )
    except OSError as exc:
        return ToolResult(False, error=f"无法启动 Blender，请核对程序路径和执行权限：{exc}")
    except subprocess.TimeoutExpired:
        return ToolResult(False, error=f"Blender 装 addon 超时（{blob}）")
    finally:
        script.unlink(missing_ok=True)

    out = (proc.stdout or "") + (proc.stderr or "")
    line = next((ln for ln in out.splitlines() if ln.startswith("DF_SETUP ")), "")
    if not line or proc.returncode:
        tail = "\n".join(out.strip().splitlines()[-12:])
        return ToolResult(False, error=f"addon 安装失败，Blender 输出：\n{tail}")

    info = json.loads(line[len("DF_SETUP ") :])
    if not info.get("enabled"):
        return ToolResult(False, error="addon 未启用。请从 Blender 偏好设置检查安装和启用状态")
    state = "之前已启用" if info.get("already_enabled") else "已装并启用"
    return ToolResult(
        True,
        content=(
            f"Blender: {blob}\n"
            f"addon: {state}（模块 {ADDON_MODULE}）\n\n"
            "下一步：\n"
            "1. 打开 Blender（GUI）。addon 启用时会自起本地服务，端口默认 9876。\n"
            "2. 用 blender_doctor(mode=live) 检查端口、addon 和场景。\n"
            "3. 用 mcp_manage 查询并按需连接 blender-live，先读取场景再操作。"
        ),
    )


def _doctor(tool_ctx, blender_path: str = "", mode="background", **kwargs):
    if mode not in ("background", "auto", "live"):
        return ToolResult(False, error="mode 必须是 background、live 或 auto")
    blob, blender_path = _locate(blender_path, tool_ctx)
    if not blob and blender_path and mode != "live":
        return ToolResult(False, error=_missing(blender_path))
    lines = []
    if mode != "live":
        lines.append(
            f"后台建模：已找到 {blob}，规则装配用 blender_assemble，连续轮廓和空心器皿用 blender_loft，自由建模用 blender_build"
            if blob
            else _missing(blender_path)
        )
    if blob and mode != "live":
        lines.append(
            "按层装配时，先列一行从地面往上的部件清单，按此顺序填 bottom_to_top。"
            "顺序示例：脚或底座 → 支撑件 → 面板。若指定了总高 total_height，"
            "未知层高填 height=0，其余填实际高度。所有层默认已居中，省略 x、y、z。"
            "仅水平椭圆截面放样按 z 填绝对高度。圆柱或椭圆柱只用等径的底、顶两个截面。"
            "开孔时在部件内填 holes，不要添加孔层。斜孔、凹槽、斜杆、曲线和螺旋用 blender_build。"
        )
    live = False
    if mode != "background":
        if blob:
            addon = _user_addons_dir(blob) / f"{ADDON_MODULE}.py"
            lines.append(
                f"实时 addon：{addon}"
                if addon.is_file()
                else "默认目录未发现实时 addon，仅编辑已打开窗口时需要 blender_setup。"
            )
        stage = "端口配置"
        try:
            port = _live.port()
            stage = f"TCP {_live.DEFAULT_HOST}:{port}"
            with socket.create_connection((_live.DEFAULT_HOST, port), timeout=2):
                lines.append(stage + " 已连通")
            stage = "addon ping"
            if not _live.request("ping", timeout=5).get("pong"):
                raise RuntimeError("未收到 pong")
            lines.append("addon ping 正常")
            stage = "bpy 场景"
            scene = _live.request("get_scene_info", timeout=15)
            objects = scene.get("objects") or []
            names = "、".join(o.get("name", "?") for o in objects[:8])
            count = scene.get("object_count", len(objects))
            lines.append(f"实时场景 {scene['name']} 共 {count} 个物体，示例 {names}")
            live = True
        except (OSError, ValueError, RuntimeError, KeyError) as exc:
            lines.append(f"实时模式 {stage} 未就绪（{exc}）。检查窗口、端口与 addon。后台建模无需实时连接。")
    ok = live if mode == "live" else bool(blob or live)
    text = "\n".join(lines)
    return ToolResult(
        ok,
        content=text,
        error=None if ok else text,
        data=dict(binary=str(blob or ""), live=live if mode != "background" else None),
    )


def _scene(tool_ctx, name="", query="", **kwargs):
    try:
        if name:
            data = _live.request("get_object_info", {"name": name})
        elif query:
            data = _live.request("list_scene_items", {"query": query, "limit": 50})
        else:
            data = _live.request("get_scene_info")
        return ToolResult(True, content=json.dumps(data, ensure_ascii=False), data=data)
    except (OSError, ValueError, RuntimeError) as exc:
        return ToolResult(False, error=f"读取实时场景失败。{exc}。用 blender_doctor(mode='live') 检查连接")


def _run(tool_ctx, code: str = "", **kwargs):
    if not code.strip():
        return ToolResult(False, error="code 为空")
    try:
        result = _live.request("execute_code", {"code": code}, timeout=120)
    except Exception as exc:  # noqa: BLE001
        return ToolResult(False, error=f"{exc}")
    output = (result.get("result") or "").strip()
    return ToolResult(True, content=output or "执行完成（无 stdout）")


def _view(tool_ctx, max_size: int = 900, **kwargs):
    try:
        max_size = max(120, min(int(max_size or 900), 1600))
    except (TypeError, ValueError):
        max_size = 900
    try:
        text, png = _live.capture(max_size)
        return ToolResult(True, content=text, image_data={"mime": "image/png", "data": png})
    except (OSError, ValueError, RuntimeError) as exc:
        return ToolResult(False, error=f"截图失败：{exc}")


# ---------------------------------------------------------------- 注册


def register(registry):
    def entry(
        name, title, description, impl, fields, *, danger="dangerous", required=(), aliases=(), images=False
    ):
        parameters = dict(type="object", properties=fields, additionalProperties=False)
        if required:
            parameters["required"] = list(required)
        metadata = {
            "provides_image": images,
            "cancellable": name in ("blender_prepare", "blender_build", "blender_assemble", "blender_loft"),
            "legacy_services": (),
        }
        if name == "blender_prepare":
            # 仅用宿主的只读提问通道。模型参数不能伪造这次审批。
            metadata.update(nested_tools={"question": "plugin:system-question"}, ordered_calls=True)
        registry.register(
            name,
            {"type": "function", "function": dict(name=name, description=description, parameters=parameters)},
            impl=impl,
            danger=danger,
            icon="blender",
            cn_name=title,
            group="Blender",
            description=description,
            aliases=list(aliases),
            metadata=metadata,
        )

    path = {
        "blender_path": {
            "type": "string",
            "description": "可选的本机 Blender 可执行文件或 .app 路径，默认自动探测",
        }
    }
    delivery = {
        "name": {"type": "string", "description": "简短的作品名。每次新建独立版本目录"},
        "formats": {
            "type": "array",
            "items": {"type": "string", "enum": ["blend", *_model.FORMATS]},
            "maxItems": 5,
            "description": "除 .blend 外的交付格式。装配和放样默认 [glb]，自由建模默认 []。传 [] 只保存工程，STL 按毫米导出",
        },
        "views": {
            "type": "array",
            "items": {"type": "string", "enum": list(_model.VIEWS)},
            "maxItems": 4,
            "description": "最多四个视角。默认 [iso]，三视图 [front,right,top]，仅已设置 scene.camera 时选 scene。[] 跳过渲染",
        },
        "resolution": {
            "type": "integer",
            "minimum": 128,
            "maximum": 2048,
            "description": "预览长边像素，默认 800",
        },
        "samples": {
            "type": "integer",
            "minimum": 1,
            "maximum": 128,
            "description": "Cycles 采样，默认 12，定稿可用 32",
        },
        "output_dir": {"type": "string", "description": "成果父目录，默认工作目录下的 Blender"},
        "timeout": {
            "type": "integer",
            "minimum": 10,
            "maximum": 1800,
            "description": "任务超时秒数，默认 300",
        },
        **path,
    }
    entry(
        "blender_assemble",
        "Blender 按尺寸装配",
        "按尺寸加工板件、钻孔或自动叠放多个部件，返回工程与预览。板件内填 holes，四角孔用 corner_inset。"
        "只填已知尺寸，不要自行计算总高。同层多件用 count 和分布半径 spread。空心器皿用 blender_loft。",
        _assemble,
        {**_assembly.PARAMS, **delivery},
        required=["bottom_to_top"],
        images=True,
    )
    entry(
        "blender_loft",
        "Blender 截面放样",
        "每一水平截面为单个圆或椭圆的实体、花瓶、碗、灯罩。按从下到上的绝对高度 z 和外直径 diameter 放样。"
        "需要顶部开口、内壁和内底时填 wall_mm 和 base_mm。支持椭圆和偏心截面，无需代码。",
        _loft,
        {**_assembly.LOFT_PARAMS, **delivery},
        required=["total_height", "max_diameter", "sections"],
        images=True,
    )
    entry(
        "blender_build",
        "Blender 建模",
        "曲线、螺旋、斜杆、钻孔、布尔、自由网格、组合场景和改版。由当前对话模型编写 bpy，在独立后台 Blender 建模、改模型或转格式。"
        "每次独立运行。检查或修改已有场景每次都先填 source。仅预览或导出可只传 source。代码出错用 code_file 加 edits 修订副本。自动另存 .blend、检查尺寸和拓扑、回传预览。"
        "缺少程序时用 blender_prepare。执行真实 Python，请先审查代码。",
        _build,
        {
            "source": {
                "type": "string",
                "description": "检查或改版每次必填已有 .blend/.glb/.gltf/.obj/.stl/.fbx 的路径。省略会从空场景开始。STL 按毫米读取",
            },
            "code_lines": {
                "type": "array",
                "items": {"type": "string"},
                "description": "多行 Python 优先用此参数。每行一个字符串，保留缩进。code、code_lines、code_file 三选一。已提供 df 和 bpy。",
            },
            "code_file": {
                "type": "string",
                "description": "当前工作目录内已审阅的 UTF-8 .py 路径，如上次返回的 model.py。读取副本后执行，原件不变。增量脚本仍需原 source。",
            },
            "edits": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "old": {"type": "string", "minLength": 1},
                        "new": {"type": "string"},
                    },
                    "required": ["old", "new"],
                    "additionalProperties": False,
                },
                "description": "仅与 code_file 同用。按顺序精确替换，每次 old 在当前副本中须唯一。保留缩进，new 为空字符串表示删除。",
            },
            "code": {
                "type": "string",
                "description": "简短的 Python 源码，单句直接写调用。无需注释和导入。已提供 bpy、bmesh、math、mathutils、Vector、Matrix、df。"
                "米制，材质 mat 可直接填 '#RRGGBB'。可用 df.box(name,size,at,mat,bevel)、df.between(name,start,end,radius,mat)、"
                "df.tube(name,points,radius,mat)、df.helix(name,radius,pitch,turns,wire_radius,mat=颜色)、"
                "df.hole(target,start,end,radius)、df.boolean(target,operand)、df.touch(移动件名,目标名,overlap_mm=0) 让部件接触。无需保存或渲染。",
            },
            "contacts": {
                "type": "array",
                "maxItems": 12,
                "items": {
                    "type": "array",
                    "minItems": 2,
                    "maxItems": 2,
                    "items": {"type": "string", "minLength": 1, "maxLength": 256},
                },
                "description": '按名称成对检查接触，如 [["左手","杯子"],["右手","杯子"]]。只检查。要贴合用代码 df.touch("左手","杯子")，再用 contacts 复查。',
            },
            **delivery,
        },
        images=True,
    )
    entry(
        "blender_prepare",
        "Blender 环境准备",
        "验证和复用本机 Blender 4.2+。只有缺少可用引擎且用户在 DriFox 提问卡选择下载时，"
        "才下载并校验官方 4.5 LTS 便携版。用户拒绝或提问不可用就停止，禁止改用命令行安装。",
        _prepare,
        path,
    )
    entry(
        "blender_doctor",
        "Blender 体检",
        "只读检查本机 Blender。默认只检查程序路径，不连接窗口。实时场景连接排错用 mode=live。",
        _doctor,
        {
            **path,
            "mode": {
                "type": "string",
                "enum": ["auto", "background", "live"],
                "default": "background",
                "description": "background 只查程序，live 检查端口、addon 与场景，auto 检查两者，任一可用即可",
            },
        },
        danger="safe",
    )
    entry(
        "blender_setup",
        "Blender 启用实时扩展",
        "仅实时编辑已打开的 Blender 窗口时，安装并启用随包 addon。它会在 GUI 中启动无鉴权的本机服务。"
        "普通后台建模用 blender_build。",
        _setup,
        path,
    )
    entry(
        "blender_scene",
        "Blender 场景",
        "读取实时 Blender 窗口中的场景概况与前十个物体，可按关键词查找或用精确物体名获取详情。",
        _scene,
        {
            "query": {"type": "string", "description": "查找物体、集合或材质名的关键词"},
            "name": {"type": "string", "description": "获取一个物体详情的精确名称，优先于 query"},
        },
        danger="safe",
    )
    entry(
        "blender_run",
        "Blender 执行",
        "在已连接的 GUI Blender 主线程执行 Python 并返回 stdout，会直接改变现场。独立新建优先 blender_build。",
        _run,
        {
            "code": {"type": "string", "description": "Python 源码，已提供 bpy。mathutils 需自行导入"},
        },
        required=["code"],
        aliases=["BlenderRun"],
    )
    entry(
        "blender_view",
        "Blender 视口",
        "抓取已连接的实时 Blender 3D 视口截图。",
        _view,
        {
            "max_size": {"type": "integer", "description": "最长边像素，默认 900，上限 1600"},
        },
        danger="safe",
        aliases=["BlenderView"],
        images=True,
    )
