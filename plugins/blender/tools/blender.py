# -*- coding: utf-8 -*-
"""Blender 插件工具：装 addon、三级体检、直连执行（MCP 不可用时的备用通道）。

## 为什么要有这个文件

Blender 的所有 ``bpy`` 操作只能在主线程执行，外部进程直接调会崩或静默失效。
随包的 addon（``addon/blender_mcp_addon.py``，上游 MIT）在 Blender 里起一个
本地 TCP 服务，把命令排队扔回主线程执行；本文件是它的客户端。

主工具面由 ``.mcp.json`` 的 ``uvx mcp-for-blender`` 提供（execute_blender_code /
get_viewport_screenshot / get_scene_info ...）。这里只补三件 MCP 给不了的事：

- ``blender_setup``  把随包 addon 装进用户 Blender 并启用（省掉 Install from Disk）
- ``blender_doctor`` TCP → addon → bpy 三级体检（连不上时第一句话就靠它）
- ``blender_run`` / ``blender_view``  直连通道：幂等、离线可用，产图直接进成果栏

## 协议要点（照 addon 实现抄的，别按直觉改）

- 应答**没有帧分隔符**：读到「bytes 能 json.loads」才算一帧结束
- addon 侧命令全局串行（单个 command_queue），一次一连接最省心
- 命令体：``{"type": "...", "params": {...}}``，应答：``{"status","result"|"message"}``
- ``blender -b`` 下 addon 拒绝起服务，所以必须对着开着的 GUI Blender
"""

from __future__ import annotations

import base64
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
        sock.settimeout(timeout)
        sock.sendall(json.dumps({"type": cmd_type, "params": params or {}}).encode("utf-8"))
        buf = b""
        while True:
            chunk = sock.recv(65536)
            if not chunk:
                raise ConnectionError("addon 关闭了连接（Blender 退出或 addon 被停用）")
            buf += chunk
            try:
                return json.loads(buf.decode("utf-8"))
            except (json.JSONDecodeError, UnicodeDecodeError):
                # 半帧：多字节字符被 recv 边界劈开也会走到这里，继续读
                continue


def _ok(resp: dict) -> dict:
    """把 addon 应答归一化成 result dict；error 抛异常。"""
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


def _find_blender(explicit: str = "") -> Path | None:
    """按 显式参数 → 环境变量 → PATH → 常见安装目录 的顺序找 blender.exe。"""
    for raw in (explicit, os.environ.get("BLENDER_EXE", "")):
        if not raw:
            continue
        candidate = Path(raw.strip().strip('"')).expanduser()
        if candidate.suffix.lower() == ".app":
            candidate = candidate / "Contents" / "MacOS" / "Blender"
        if candidate.is_file():
            return candidate
        if explicit:
            return None

    found = shutil.which("blender")
    if found:
        return Path(found)

    home = Path.home()
    roots = [
        (Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Blender Foundation", "Blender */blender.exe"),
        (Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Steam" / "steamapps" / "common" / "Blender", "blender.exe"),
        (home / "AppData" / "Local" / "Programs" / "Blender Foundation", "Blender */blender.exe"),
        (Path("D:/tools/blender"), "blender-*/blender.exe"),
        (Path("C:/tools/blender"), "blender-*/blender.exe"),
    ]
    if sys.platform == "darwin":
        roots = [(base, "Blender*.app/Contents/MacOS/Blender")
                 for base in (Path("/Applications"), home / "Applications")]
    hits: list[Path] = []
    for root, pattern in roots:
        if root.exists():
            hits.extend(root.glob(pattern))
    hits.sort(key=_version_key, reverse=True)
    return hits[0] if hits else None


def _user_addons_dir(blender: Path) -> Path:
    """用户级 addons 目录（Blender 4.x：%APPDATA%\\Blender Foundation\\Blender\\<ver>\\scripts\\addons）。"""
    import re

    hit = re.search(r"(\d+)\.(\d+)", blender.parent.name)
    if sys.platform == "darwin":
        resources = blender.parent.parent / "Resources"
        versions = sorted((p for p in resources.glob("*") if re.fullmatch(r"\d+\.\d+", p.name)),
                          key=_version_key, reverse=True)
        if versions:
            hit = re.match(r"(\d+)\.(\d+)", versions[0].name)
    version = f"{hit.group(1)}.{hit.group(2)}" if hit else "4.2"
    if sys.platform == "win32":
        root = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
    elif sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "Blender" / version / "scripts" / "addons"
    else:
        return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "blender" / version / "scripts" / "addons"
    return root / "Blender Foundation" / "Blender" / version / "scripts" / "addons"


# ---------------------------------------------------------------- 工具实现


def _setup(tool_ctx, blender_path: str = "", **kwargs):
    blob = _find_blender(blender_path)
    if not blob:
        return ToolResult(
            False,
            error=(
                "没找到 Blender 程序。装 Blender 后重试，或用 blender_path 参数指定，"
                "或设环境变量 BLENDER_EXE。"
            ),
        )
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
            [str(blob), "--background", "--python", str(script)],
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
    if not line:
        tail = "\n".join(out.strip().splitlines()[-12:])
        return ToolResult(False, error=f"addon 安装失败，Blender 输出：\n{tail}")

    info = json.loads(line[len("DF_SETUP "):])
    state = "之前已启用" if info.get("already_enabled") else ("已装并启用" if info.get("enabled") else "已安装但未启用")
    return ToolResult(
        True,
        content=(
            f"Blender: {blob}\n"
            f"addon: {state}（模块 {ADDON_MODULE}）\n\n"
            "下一步：\n"
            "1. 打开 Blender（GUI）。addon 启用时会自起本地服务，端口默认 9876。\n"
            "2. 跑 blender_doctor 确认 TCP → addon → bpy 三级通过。\n"
            "3. 之后用 MCP 的 execute_blender_code / get_viewport_screenshot 建模。"
        ),
    )


def _doctor(tool_ctx, blender_path: str = "", **kwargs):
    lines: list[str] = []
    level1 = level2 = level3 = False

    blob = _find_blender(blender_path)
    addons_dir = _user_addons_dir(blob) if blob else None
    lines.append(f"[0] Blender  {'✓ ' + str(blob) if blob else '✗ 未找到（设 BLENDER_EXE 或传 blender_path）'}")
    if addons_dir:
        installed = (addons_dir / f"{ADDON_MODULE}.py").exists()
        lines.append(f"[0] addon 文件    {'✓ ' + str(addons_dir / (ADDON_MODULE + '.py')) if installed else '✗ 未安装，先跑 blender_setup'}")

    started = time.time()
    try:
        with socket.create_connection((DEFAULT_HOST, _port()), timeout=3.0):
            level1 = True
        lines.append(f"[1] TCP {DEFAULT_HOST}:{_port()}  ✓ {int((time.time() - started) * 1000)}ms")
    except OSError as exc:
        lines.append(f"[1] TCP {DEFAULT_HOST}:{_port()}  ✗ {exc}")
        lines.append("    → Blender 没开、addon 没启用，或端口改过。GUI 启动 Blender 后重试。")
        return ToolResult(False, error="\n".join(lines))

    try:
        pong = _ok(_rpc("ping", timeout=5))
        level2 = bool(pong.get("pong"))
        lines.append(f"[2] addon ping    {'✓' if level2 else '✗ 无 pong'}")
    except Exception as exc:  # noqa: BLE001
        lines.append(f"[2] addon ping    ✗ {exc}")
        lines.append("    → 9876 被别的程序占着，或 addon 版本不匹配。重启 Blender 再试。")
        return ToolResult(False, error="\n".join(lines))

    try:
        scene = _ok(_rpc("get_scene_info", timeout=15))
        level3 = True
        objects = scene.get("objects") or []
        names = ", ".join(o.get("name", "?") for o in objects[:8])
        lines.append(f"[3] bpy 场景      ✓ {scene.get('name', '?')}：{len(objects)} 个物体 {('— ' + names) if names else ''}")
    except Exception as exc:  # noqa: BLE001
        lines.append(f"[3] bpy 场景      ✗ {exc}")
        lines.append("    → 通道活着但主线程没执行命令，多半是 Blender 卡在模态对话框。")

    ok = level1 and level2 and level3
    return ToolResult(ok, content="\n".join(lines), error=None if ok else "\n".join(lines))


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
        info = _ok(_rpc("get_viewport_screenshot",
                        {"filepath": str(tmp), "max_size": max_size}, timeout=60))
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
    registry.register(
        "blender_setup",
        {
            "type": "function",
            "function": {
                "name": "blender_setup",
                "description": "把随包的 Blender addon 装进本机 Blender 并启用。用户第一次用 Blender、或 doctor 报 addon 未安装时调它。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "blender_path": {"type": "string", "description": "可选的 Blender 可执行文件或 .app 路径；不填则自动探测"},
                    },
                },
            },
        },
        impl=_setup,
        danger="dangerous",
        icon="blender",
        cn_name="Blender 安装",
        group="Blender",
        description="安装并启用 Blender 侧 addon",
    )

    registry.register(
        "blender_doctor",
        {
            "type": "function",
            "function": {
                "name": "blender_doctor",
                "description": "Blender 通道三级体检：TCP → addon ping → bpy 场景。连不上 Blender 或 bpy 工具报错时先跑它。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "blender_path": {"type": "string", "description": "可选的 Blender 可执行文件或 .app 路径"},
                    },
                },
            },
        },
        impl=_doctor,
        danger="safe",
        icon="blender",
        cn_name="Blender 体检",
        group="Blender",
        description="诊断 Blender 连接与 bpy 通道",
    )

    registry.register(
        "blender_run",
        {
            "type": "function",
            "function": {
                "name": "blender_run",
                "description": "直连在 Blender 主线程执行 bpy 代码并回 stdout（备用通道：MCP 的 execute_blender_code 不可用时用）。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "code": {"type": "string", "description": "Python 代码，可直接用 bpy / mathutils"},
                    },
                    "required": ["code"],
                },
            },
        },
        impl=_run,
        danger="dangerous",
        icon="blender",
        cn_name="Blender 执行",
        group="Blender",
        description="在 Blender 里执行 bpy 代码",
        aliases=["BlenderRun"],
    )

    registry.register(
        "blender_view",
        {
            "type": "function",
            "function": {
                "name": "blender_view",
                "description": "直连抓当前 3D 视口截图并直接显示（备用通道：MCP 的 get_viewport_screenshot 不可用时用）。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "max_size": {"type": "integer", "description": "最长边像素，默认 900，上限 1600"},
                    },
                },
            },
        },
        impl=_view,
        danger="safe",
        icon="blender",
        cn_name="Blender 视口",
        group="Blender",
        description="抓 Blender 视口截图",
        aliases=["BlenderView"],
    )
