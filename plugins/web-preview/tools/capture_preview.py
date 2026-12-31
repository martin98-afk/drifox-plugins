"""经会话已授权的 bash 在独立浏览器中预览本地网页，绝不采集桌面。"""

import os
import re
import shlex
import shutil
import sys
import time
from pathlib import Path
from uuid import uuid4

from drifox_zero.sdk import ToolResult

_MEDIA = (
    ("preview.png", "页面预览", b"\x89PNG\r\n\x1a\n"),
    ("motion.mp4", "播放录屏", b"ftyp"),
    ("motion.webm", "播放录屏", b"\x1aE\xdf\xa3"),
    ("motion.gif", "动画预览", b"GIF8"),
)

_SCHEMA = {
    "type": "function",
    "function": {
        "name": "capture_preview",
        "description": (
            "为复杂独立网页或指定要实拍的页面生成截图并登记。简单 UI 方案按 visualization 行内展示即可。"
            "video 额外录约 6 秒，优先 H.264 MP4，不可用时回退 WebM 或 GIF。"
            "仅支持项目内静态 HTML 与本地资源，无登录态、无外网，不录系统桌面。"
            "通过会话 bash 使用 Node.js，缺少浏览器时单独申请下载 Chromium。返回可复用的 Markdown。"
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "path": {
                    "type": "string",
                    "description": "本次交付的本地 HTML 相对路径，如 index.html",
                },
                "mode": {
                    "type": "string",
                    "enum": ["auto", "video", "image"],
                    "description": "默认 auto 自动识别动效",
                },
            },
            "required": ["path"],
            "additionalProperties": False,
        },
    },
}

_ROOT = Path(__file__).resolve().parents[1]
_ADAPTER = _ROOT / "adapter"
_BUNDLED = _ROOT / "deps" / sys.platform / "preview"
_BROWSER_NEEDED = "DRIFOX_PREVIEW_NEEDS_BROWSER"


def _node():
    from drifox_zero.sdk import caps_for

    factory = caps_for("plugin.read", surface="ui")
    plugins = factory() if callable(factory) else None
    info = plugins["get"]("node-runtime") if plugins else None
    if not info or not plugins["is_enabled"]("node-runtime") or getattr(info, "load_blocked", False):
        raise RuntimeError("请在插件市场安装并启用上游插件「Node.js + npm 运行时」。")
    # register 的 PATH 注入可能尚未发生，按上游插件公开的安装目录定位运行时。
    root = Path(info.path).absolute() / "deps" / sys.platform
    bundled = root / ("node.exe" if os.name == "nt" else "bin/node")
    if bundled.is_file() and os.access(bundled, os.X_OK):
        return bundled
    node = shutil.which("node")
    if not node and os.name == "posix":
        node = shutil.which("node", path="/opt/homebrew/bin:/usr/local/bin")
    if not node:
        raise RuntimeError("未找到 Node.js，请在市场重新安装 node-runtime 的完整运行包。")
    return Path(node).absolute()


def _command(*args):
    values = list(map(str, args))
    if os.name == "nt":
        if any(re.search(r'["%!\r\n]', arg) for arg in values):
            raise ValueError("命令路径含不支持的字符")
        return " ".join(f'"{arg}"' if re.search(r"[\s()&^]", arg) else arg for arg in values)
    return shlex.join(values)


def _driver(dispatch, node):
    for base in (_BUNDLED, _ADAPTER):
        cli = base / "node_modules/playwright-core/cli.js"
        if cli.is_file():
            return cli
    # 市场源码回退安装没有 CI 的依赖目录。仅在插件目录按锁文件恢复，不改用户项目。
    npm = node.parent / ("npm.cmd" if os.name == "nt" else "npm")
    if not npm.is_file():
        raise RuntimeError("预览驱动缺失，请从市场重新安装「预览网页」完整包。")
    args = {
        "command": _command(
            npm,
            "ci",
            "--prefix",
            _ADAPTER,
            "--ignore-scripts",
            "--omit=dev",
            "--no-bin-links",
            "--no-audit",
            "--no-fund",
        ),
        "description": "为源码安装的预览网页插件下载锁定的 Node 依赖（仅插件目录）",
        "timeout": 120,
    }
    dispatch("bash", args, time.monotonic() + 130)
    if not cli.is_file():
        raise RuntimeError("未找到安装后的网页预览驱动")
    return cli


def _capture_impl(tool_ctx, path="", mode="auto", **kwargs):
    dispatch = tool_ctx.get("dispatch_tool")
    if not dispatch or not tool_ctx.get("workdir"):
        return ToolResult(False, error="当前会话无可用的命令执行通道或工作目录")
    if mode not in ("auto", "image", "video") or not isinstance(path, str):
        return ToolResult(False, error="需要本地 HTML 路径和有效的预览模式")
    root = Path(tool_ctx["workdir"]).resolve()
    try:
        source = (root / path).resolve(strict=True)
        relative = source.relative_to(root).as_posix()
        if (
            source.suffix.lower() not in (".html", ".htm")
            or not source.is_file()
            or not re.fullmatch(r"[\w ./()-]+", relative)
            or any(p.startswith(".") for p in Path(relative).parts)
        ):
            raise ValueError
    except OSError, ValueError:
        return ToolResult(False, error="只能预览当前项目内可读的普通 HTML 成品")
    folder = "preview-" + uuid4().hex[:12]
    try:
        node = _node()
        cli = _driver(dispatch, node)
        args = {
            "command": _command(node, _ADAPTER / "preview.cjs", relative, folder, mode),
            "description": f"在独立浏览器预览 {relative}，保存页面截图" + ("与动效录屏" if mode != "image" else ""),
            "timeout": 45,
        }
        run = dispatch("bash", args, time.monotonic() + 55)
        if _BROWSER_NEEDED in str(run.get("text", "")).splitlines():
            install = {
                "command": _command(node, cli, "install", "chromium", "--only-shell"),
                "description": "本机未找到可用浏览器，下载 Chromium 无头浏览器至 Playwright 用户缓存",
                "timeout": 240,
            }
            dispatch("bash", install, time.monotonic() + 250)
            run = dispatch("bash", args, time.monotonic() + 55)
    except (InterruptedError, PermissionError, TimeoutError) as exc:
        return ToolResult(False, error=str(exc))
    except Exception as exc:
        return ToolResult(False, error=f"预览失败：{str(exc)[:320]}")
    items = []
    lines = []
    for name, label, header in _MEDIA:
        f = root / folder / name
        try:
            if f.resolve() != f or not f.is_file() or (size := f.stat().st_size) <= len(header):
                continue
            with f.open("rb") as media:
                if name.endswith(".mp4"):
                    # ISO BMFF 的第一个 box 以 4 字节长度开头，后面才是 ftyp。
                    box_size = int.from_bytes(media.read(4), "big")
                    if not 16 <= box_size < size:
                        continue
                if media.read(len(header)) != header:
                    continue
        except OSError:
            continue
        items.append({"path": str(f), "description": label, "size": size})
        prefix = "" if name.endswith((".mp4", ".webm")) else "!"
        lines.append(f"{prefix}[{label}]({f.as_uri()})")
        if name == "motion.webm":
            lines.append("H.264 MP4 编码不可用，已保留 WebM。可配置支持 libx264 的 FFmpeg。")
        if name != "preview.png":
            break
    if not items or not items[0]["path"].endswith(".png"):
        return ToolResult(False, error="未找到本轮预览文件，请检查浏览器环境和页面路径")
    output = str(run.get("text", ""))
    if (mode == "video" or "video:" in output) and len(items) == 1:
        lines.append("本次只生成了截图。浏览器视频和 GIF 编码均不可用。")
    if re.search(r"page errors: [1-9]", output):
        return ToolResult(False, error="页面运行时报错，先检查控制台并修正，再生成交付预览")
    return ToolResult(
        True,
        content="已生成并登记页面预览，可按需引用以下成果。\n" + "\n".join(lines),
        artifacts=items,
    )


def register(pool):
    pool["tool.provider.register"](
        "capture_preview",
        _SCHEMA,
        impl=_capture_impl,
        danger="safe",  # 真正的命令仍由 nested dispatch 逐次审批
        icon="folder",
        cn_name="预览网页",
        group="工具编排",
        description="在独立浏览器中生成本地网页截图和动效录屏",
        preview=lambda args: args.get("path", ""),
        metadata={
            "nested_tools": {"bash": "plugin:system-core"},
            "nested_mode": "session",
            "legacy_services": (),
            "ordered_calls": True,
            "discovery_terms": (
                "网页预览",
                "网页截图",
                "动画录屏",
                "HTML",
                "Playwright",
            ),
            "permission_arg": "path",
        },
    )
