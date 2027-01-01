"""原生工具与按需 MCP 共用同一条本机 addon 通道。只使用 Python 标准库。"""

from __future__ import annotations

import base64
import json
import os
import socket
import tempfile
import time
from pathlib import Path

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 9876


def port() -> int:
    try:
        value = int(os.environ.get("BLENDER_PORT") or DEFAULT_PORT)
    except ValueError:
        value = 0
    if not 1 <= value <= 65535:
        raise ValueError("BLENDER_PORT 必须为 1 到 65535 的整数，未连接其他端口")
    return value


def _rpc(cmd_type: str, params: dict | None = None, timeout: float = 30.0) -> dict:
    """发一条命令并等一条应答（一次一连接，避免跨调用残留半帧）。"""
    with socket.create_connection((DEFAULT_HOST, port()), timeout=5.0) as sock:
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


def request(command, params=None, timeout=30):
    return _ok(_rpc(command, params, timeout))


def capture(max_size=900):
    """始终写入私有临时目录。两种调用入口都不给模型指定截图落盘位置。"""
    with tempfile.TemporaryDirectory(prefix="drifox_blender_view_") as folder:
        tmp = Path(folder) / "view.png"
        info = request("get_viewport_screenshot", {"filepath": str(tmp), "max_size": max_size}, timeout=60)
        if not tmp.is_file() or tmp.is_symlink() or not 0 < tmp.stat().st_size <= 16 * 1024**2:
            raise RuntimeError("未得到有效的视口截图，请确认窗口有可见的 3D 视图")
        data = tmp.read_bytes()
        if not data.startswith(bytes.fromhex("89504e470d0a1a0a")):
            raise RuntimeError("视口截图不是 PNG，无法预览")
        summary = f"视口截图 {info.get('width', '?')}x{info.get('height', '?')}（{info.get('method', 'offscreen')}）"
        return summary, base64.b64encode(data).decode("ascii")
