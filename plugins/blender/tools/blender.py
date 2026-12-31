# -*- coding: utf-8 -*-
"""对话直接调用后台 Blender 建模。实时编辑仍通过随包 addon 排队回 GUI 主线程。"""

from __future__ import annotations

import base64
import importlib.util
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from drifox_zero.sdk import ToolResult

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 9876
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


# ---------------------------------------------------------------- 通道


def _port() -> int:
    try:
        port = int(os.environ.get("BLENDER_PORT") or DEFAULT_PORT)
        return port if 1 <= port <= 65535 else DEFAULT_PORT
    except ValueError:
        return DEFAULT_PORT


def _rpc(cmd_type: str, params: dict | None = None, timeout: float = 30.0) -> dict:
    """发一条命令并等一条应答（一次一连接，避免跨调用残留半帧）。"""
    with socket.create_connection((DEFAULT_HOST, _port()), timeout=5.0) as sock:
        stop = time.monotonic() + timeout
        sock.sendall(json.dumps({"type": cmd_type, "params": params or {}}).encode("utf-8"))
        buf = bytearray()
        while True:
            remaining = stop - time.monotonic()
            if remaining <= 0:
                raise TimeoutError("等待 Blender 应答超时")
            sock.settimeout(remaining)
            chunk = sock.recv(65536)
            if not chunk:
                raise ConnectionError("addon 关闭了连接（Blender 退出或 addon 被停用）")
            buf.extend(chunk)
            if len(buf) > 16 * 1024**2:
                raise ValueError("Blender 应答超过 16 MiB，请缩小查询范围")
            if not chunk.rstrip().endswith(b"}"):
                continue
            try:
                return json.loads(buf.decode("utf-8"))
            except (json.JSONDecodeError, UnicodeDecodeError):
                # 半帧：多字节字符被 recv 边界劈开也会走到这里，继续读
                continue


def _ok(resp: dict) -> dict:
    """把 addon 应答归一化成 result dict；error 抛异常。"""
    if not isinstance(resp, dict):
        raise ValueError("addon 应答格式不正确")
    if resp.get("status") != "success":
        raise RuntimeError(resp.get("message") or "addon 返回失败但没带原因")
    result = resp.get("result")
    if isinstance(result, dict) and result.get("error"):
        raise RuntimeError(str(result["error"]))
    return result if isinstance(result, dict) else {"result": result}


# ---------------------------------------------------------------- Blender 定位


def _version_key(path: Path) -> tuple:
    import re

    nums = re.findall(r"\d+", str(path))
    return tuple(int(n) for n in nums[-4:]) if nums else (0,)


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


def _find_blender(explicit: str = "", tool_ctx=None) -> Path | None:
    if explicit or os.environ.get("BLENDER_EXE"):
        return next(_candidates(explicit, tool_ctx), None)
    return next((path for path, _ in _automatic(tool_ctx)), None)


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
        return "指定的 blender_path 或 BLENDER_EXE 无效。请检查路径，未切换到其他安装。"
    return "未找到 Blender。请用 blender_prepare 准备官方便携版后重试，也可用 blender_path 指定本机安装。"


def _prepare(tool_ctx, blender_path="", **kwargs):
    try:
        state = "复用本机安装"
        skipped = []
        if blender_path or os.environ.get("BLENDER_EXE"):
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
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
        return ToolResult(
            False,
            error=f"准备 Blender 失败。{exc}。也可从 https://www.blender.org/download/ 安装后指定 blender_path",
        )


def _build(tool_ctx, code="", blender_path="", **kwargs):
    try:
        binary = _find_blender(blender_path, tool_ctx)
        if not binary:
            return ToolResult(False, error=_missing(blender_path))
        return _model.build(tool_ctx or {}, binary, code=code, **kwargs)
    except (TypeError, ValueError, OSError, RuntimeError, subprocess.SubprocessError) as exc:
        return ToolResult(False, error=f"后台建模失败。{exc}")


def _parametric(tool_ctx, make_script, params, options):
    if set(options) - {
        "name",
        "formats",
        "views",
        "resolution",
        "samples",
        "output_dir",
        "timeout",
        "blender_path",
    }:
        return ToolResult(False, error="只接受几何、材质与交付参数。修改已有文件或写代码请用 blender_build")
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
    blob = _find_blender(blender_path, tool_ctx)
    if not blob:
        return ToolResult(False, error=_missing(blender_path))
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
            "2. 跑 blender_doctor 确认 TCP → addon → bpy 三级通过。\n"
            "3. 用 blender_scene 读取现场，blender_run 修改，blender_view 截图。"
        ),
    )


def _doctor(tool_ctx, blender_path: str = "", mode="auto", **kwargs):
    blob = _find_blender(blender_path, tool_ctx)
    if not blob and (blender_path or os.environ.get("BLENDER_EXE")):
        return ToolResult(False, error=_missing(blender_path))
    lines = [
        f"后台建模：已找到 {blob}，规则装配用 blender_assemble，连续轮廓和空心器皿用 blender_loft，自由建模用 blender_build"
        if blob
        else _missing(blender_path)
    ]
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
        stage = f"TCP {DEFAULT_HOST}:{_port()}"
        try:
            with socket.create_connection((DEFAULT_HOST, _port()), timeout=2):
                lines.append(stage + " 已连通")
            stage = "addon ping"
            if not _ok(_rpc("ping", timeout=5)).get("pong"):
                raise RuntimeError("未收到 pong")
            lines.append("addon ping 正常")
            stage = "bpy 场景"
            scene = _ok(_rpc("get_scene_info", timeout=15))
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
            data = _ok(_rpc("get_object_info", {"name": name}))
        elif query:
            data = _ok(_rpc("list_scene_items", {"query": query, "limit": 50}))
        else:
            data = _ok(_rpc("get_scene_info"))
        return ToolResult(True, content=json.dumps(data, ensure_ascii=False), data=data)
    except (OSError, ValueError, RuntimeError) as exc:
        return ToolResult(False, error=f"读取实时场景失败。{exc}。用 blender_doctor(mode='live') 检查连接")


def _run(tool_ctx, code: str = "", **kwargs):
    if not code.strip():
        return ToolResult(False, error="code 为空")
    try:
        result = _ok(_rpc("execute_code", {"code": code}, timeout=120))
    except Exception as exc:  # noqa: BLE001
        return ToolResult(False, error=f"{exc}")
    output = (result.get("result") or "").strip()
    return ToolResult(True, content=output or "执行完成（无 stdout）")


def _view(tool_ctx, max_size: int = 900, **kwargs):
    try:
        max_size = max(120, min(int(max_size or 900), 1600))
    except (TypeError, ValueError):
        max_size = 900
    folder = tempfile.TemporaryDirectory(prefix="drifox_blender_view_")
    tmp = Path(folder.name) / "view.png"
    try:
        info = _ok(_rpc("get_viewport_screenshot", {"filepath": str(tmp), "max_size": max_size}, timeout=60))
        if not tmp.is_file() or not tmp.stat().st_size:
            return ToolResult(False, error="addon 说拍到了，但文件没落盘")
        data = tmp.read_bytes()
        return ToolResult(
            True,
            content=f"视口截图 {info.get('width', '?')}x{info.get('height', '?')}（{info.get('method', 'offscreen')}）",
            image_data={"mime": "image/png", "data": base64.b64encode(data).decode("ascii")},
        )
    except Exception as exc:  # noqa: BLE001
        return ToolResult(False, error=f"截图失败：{exc}")
    finally:
        folder.cleanup()


# ---------------------------------------------------------------- 注册


def register(registry):
    def entry(
        name, title, description, impl, fields, *, danger="dangerous", required=(), aliases=(), images=False
    ):
        parameters = dict(type="object", properties=fields, additionalProperties=False)
        if required:
            parameters["required"] = list(required)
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
            metadata={
                "provides_image": images,
                "cancellable": name
                in ("blender_prepare", "blender_build", "blender_assemble", "blender_loft"),
                "legacy_services": (),
            },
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
            "description": "最多四个视角。默认 [iso]，三视图 [front,right,top]，scene 使用工程相机与灯光，[] 跳过渲染",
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
        "新建传单行 code 或多行 code_lines，续改再传 source，仅预览或导出可只传 source。自动另存 .blend、检查尺寸和拓扑、回传预览。"
        "缺少程序时用 blender_prepare。执行真实 Python，请先审查代码。",
        _build,
        {
            "code_lines": {
                "type": "array",
                "items": {"type": "string"},
                "description": "多行 Python 优先用此参数。每行一个字符串，保留缩进。与 code 二选一。已提供 df 和 bpy。",
            },
            "code": {
                "type": "string",
                "description": "简短的 Python 源码，单句直接写调用。无需注释和导入。已提供 bpy、bmesh、math、mathutils、Vector、Matrix、df。"
                "米制，材质 mat 可直接填 '#RRGGBB'。可用 df.box(name,size,at,mat,bevel)、df.between(name,start,end,radius,mat)、"
                "df.tube(name,points,radius,mat)、df.helix(name,radius,pitch,turns,wire_radius,mat=颜色)、"
                "df.hole(target,start,end,radius)、df.boolean(target,operand)。无需保存或渲染。",
            },
            "source": {
                "type": "string",
                "description": "已有 .blend/.glb/.gltf/.obj/.stl/.fbx 的绝对路径或工作目录相对路径。STL 按毫米读取",
            },
            **delivery,
        },
        images=True,
    )
    entry(
        "blender_prepare",
        "Blender 环境准备",
        "验证本机 Blender 的 bpy。自动查找时跳过低于 4.2 的版本。未找到可用版本时，联网下载并校验数百 MB 的官方 4.5 LTS 便携版到插件数据目录。"
        "无需管理员权限，不安装 addon。",
        _prepare,
        path,
    )
    entry(
        "blender_doctor",
        "Blender 体检",
        "只读检查 Blender 程序路径和可选的实时连接。后台建模用 mode=background。",
        _doctor,
        {
            **path,
            "mode": {
                "type": "string",
                "enum": ["auto", "background", "live"],
                "description": "auto 任一通道可用即可，live 要求 TCP、addon 和 bpy 场景都正常",
            },
        },
        danger="safe",
    )
    entry(
        "blender_setup",
        "Blender 安装",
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
