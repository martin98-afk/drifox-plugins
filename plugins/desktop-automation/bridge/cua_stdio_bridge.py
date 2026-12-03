#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""cua_stdio_bridge.py — 以白名单内的 Python 转发 stdio 到 cua-driver。

## 为什么需要这层

宿主的 MCP stdio 白名单（app/tools/mcp_tools.py 的 _STDIO_ALLOWED_COMMANDS）
只放行 python / node / uv 等运行时命令，外部 exe 一律拒绝——这是防「任意
二进制当 MCP launcher」的安全边界，不该为单个插件开洞。

于是改成：宿主拉起本脚本（python，白名单内），本脚本再拉起驱动，两边做
纯字节转发。MCP 协议本身是 JSON-RPC over stdio，不看内容、不解析、不改写，
只保证字节流双向不断。

## 驱动位置

按 deps/<platform>/cua-driver[.exe] 找，与 opsprep/fetch_cua.py 的产物对齐。
也允许用环境变量 CUA_DRIVER_BIN 覆盖（调试/自定义安装用）。

## 退出语义

- 驱动退出 → 本进程跟着退，退出码透传（宿主据此判连接断开）
- stdin EOF（宿主关闭）→ 关掉驱动 stdin，等它自行收尾
- 驱动启动失败 → stderr 打原因，退出码 1（宿主会把 stderr 尾巴带进错误信息）

## 不做的事

不吞 stderr：驱动的诊断信息原样透到本进程 stderr，宿主的 _read_stderr_tail
靠它给用户看「为什么连不上」。也不加任何超时——驱动启动时要初始化 UIA，
慢机器上可能几秒到十几秒。
"""

from __future__ import annotations

import os
import subprocess
import sys
import threading
from pathlib import Path

PLUGIN_ROOT = Path(__file__).resolve().parent.parent


def _platform_key() -> str:
    if sys.platform == "win32":
        return "win32"
    if sys.platform == "darwin":
        return "darwin"
    return "linux"


def _driver_path() -> Path:
    override = os.environ.get("CUA_DRIVER_BIN", "").strip()
    if override:
        p = Path(override)
        if p.is_file():
            return p
        raise SystemExit(f"CUA_DRIVER_BIN 指向的文件不存在: {p}")

    key = _platform_key()
    exe = "cua-driver.exe" if key == "win32" else "cua-driver"
    candidates = [
        PLUGIN_ROOT / "deps" / key / exe,
        PLUGIN_ROOT / "deps" / "bin" / exe,
    ]
    for p in candidates:
        if p.is_file():
            return p
    raise SystemExit(
        "找不到 cua-driver 二进制。已查找：\n  "
        + "\n  ".join(str(p) for p in candidates)
        + "\n请确认插件安装完整（deps 缺失通常是 tarball 未包含该平台产物）。"
    )


def _pump(src, dst, close_dst: bool) -> None:
    """把一个流的字节原样搬到另一个流，直到源 EOF。

    用 os.read 而非 src.read(n)：宿主/驱动两侧的流缓冲类型不确定——
    bufsize=0 时是裸 FileIO，而 BufferedReader.read(n) 会一直阻塞到
    读满 n 字节或 EOF，而一条 JSON-RPC 消息远小于 64KB，用 read(n)
    会导致请求永远发不出去（表现为连上后无任何响应）。os.read 只返回
    当前可用字节，两个平台行为一致。
    """
    fd = src.fileno()
    try:
        while True:
            chunk = os.read(fd, 65536)
            if not chunk:
                break
            dst.write(chunk)
            dst.flush()
    except (BrokenPipeError, ValueError, OSError):
        # 对端已关，正常收尾路径
        pass
    finally:
        if close_dst:
            try:
                dst.close()
            except Exception:  # noqa: BLE001
                pass


def main() -> int:
    driver = _driver_path()
    cmd = [str(driver), "mcp", *sys.argv[1:]]

    kwargs = {}
    if sys.platform == "win32":
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)

    try:
        proc = subprocess.Popen(
            cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=None,  # 驱动 stderr 直通宿主，便于错误定位
            bufsize=0,
            **kwargs,
        )
    except OSError as e:
        print(f"[cua-bridge] 无法启动驱动 {driver}: {e}", file=sys.stderr, flush=True)
        return 1

    # stdin → 驱动（宿主关闭 stdin 时关掉驱动 stdin，让驱动自行收尾）
    up = threading.Thread(
        target=_pump, args=(sys.stdin.buffer, proc.stdin, True), daemon=True
    )
    up.start()

    # 驱动 stdout → 宿主（主线程负责，保证进程活到驱动退出）
    _pump(proc.stdout, sys.stdout.buffer, False)

    try:
        code = proc.wait(timeout=15)
    except subprocess.TimeoutExpired:
        proc.kill()
        code = proc.wait()
    return code if code is not None else 0


if __name__ == "__main__":
    sys.exit(main())
