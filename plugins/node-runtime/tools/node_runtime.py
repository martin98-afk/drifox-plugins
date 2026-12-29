# -*- coding: utf-8 -*-
"""node-runtime —— 把随包的 Node.js 运行时注入宿主进程 PATH。

## 为什么需要

宿主不内置 Node.js，但依赖 Node 的功能面很宽：

- MCP 服务配置成 ``npx -y some-server``（宿主 MCP launcher 白名单里
  ``node/npx/npm/pnpm/yarn/bun/bunx/deno`` 全在，市场里 context7、
  superclaude 系列等 MCP 都靠 npx 启动）
- LSP 服务器（tailwind-pro 等）用 ``npx`` 拉起
- 插件脚本、前端工具链、``npx skills``（技能安装 CLI）都是 npm 包

用户机器没装 Node 时这些功能整体不可用。本插件按平台随包分发官方
Node.js（含 npm/npx），加载时注入 PATH。

## 三平台的实际必要性不同

Windows 与精简 Linux 容器经常不带 Node；macOS 默认也没有（装 Xcode CLT
只带 git，不带 node）。三平台都提供，但系统已有 Node 时插件**不覆盖**它
——注入前先探测，避免把用户手动安装/升级的版本顶掉。

## 注入策略与 python-runtime 同款

1. 系统已有 node → 不动 PATH；若系统缺 npm/npx，只把包内目录**追加**到
   末尾补齐（不改变 ``node`` 的解析优先级）
2. 系统没有 node、随包完整 → 前置注入
3. 都没有 → 返回 False

## 布局差异

- Windows：``deps/<plat>/`` 根下直接是 node.exe / npm.cmd / npx.cmd，
  注入根目录
- Unix：``deps/<plat>/bin/`` 下是 node / npm / npx，注入 bin/

## 注入幂等

``register`` 会被 watcher 在插件热重载时重复调用；注入用「已在本进程
PATH 里就跳过」判据，重复调用是安全的。
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

#: 插件根目录（本文件在 <plugin>/tools/ 下）
PLUGIN_ROOT = Path(__file__).resolve().parent.parent

#: 当前平台的 deps 子目录名（与 build_plugin_tarballs.PLATFORMS 一致）
_PLATFORM = {"win32": "win32", "darwin": "darwin"}.get(sys.platform, "linux")

#: 随包运行时所在目录
BIN_DIR = PLUGIN_ROOT / "deps" / _PLATFORM

#: 各平台可执行文件名
_NODE_EXE = "node.exe" if _PLATFORM == "win32" else "node"
_NPM_EXE = "npm.cmd" if _PLATFORM == "win32" else "npm"
_NPX_EXE = "npx.cmd" if _PLATFORM == "win32" else "npx"


def _log(msg: str) -> None:
    """不依赖宿主 logger 的兜底日志。"""
    try:
        from loguru import logger

        logger.info(f"[node-runtime] {msg}")
    except Exception:
        print(f"[node-runtime] {msg}", file=sys.stderr)


def _path_dir() -> Path:
    """需要加入 PATH 的目录。Unix 的 node/npm/npx 都在 bin/ 下。"""
    if _PLATFORM == "win32":
        return BIN_DIR
    return BIN_DIR / "bin"


def bundled_node_available() -> bool:
    """随包 Node 是否完整可用（文件存在性检查）。"""
    return (_path_dir() / _NODE_EXE).is_file()


def bundled_npm_available() -> bool:
    return (_path_dir() / _NPM_EXE).is_file()


def bundled_npx_available() -> bool:
    return (_path_dir() / _NPX_EXE).is_file()


def _system_has(name: str) -> bool:
    """PATH 里是否已有该可执行文件（**不含**本插件目录）。"""
    bin_norm = os.path.normcase(str(_path_dir()))
    for entry in os.environ.get("PATH", "").split(os.pathsep):
        if not entry or os.path.normcase(entry) == bin_norm:
            continue
        cand = os.path.join(entry, name)
        if os.path.isfile(cand) and os.access(cand, os.X_OK):
            return True
    return False


def system_node_available() -> bool:
    return _system_has(_NODE_EXE)


def system_npm_available() -> bool:
    return _system_has(_NPM_EXE)


def system_npx_available() -> bool:
    return _system_has(_NPX_EXE)


def inject_path(prepend: bool = True) -> bool:
    """把自带运行时目录加入 PATH（幂等）。

    Args:
        prepend: True=前置，让包内命令优先（系统完全没有 Node）；
                 False=追加到末尾，只补缺失命令（系统已有 node、仅缺
                 npm/npx），否则包内 node 会顶掉用户自装版本——与
                 「系统已有就不覆盖」的承诺冲突。

    Returns:
        True = 已就位；False = 包不完整，未改动 PATH
    """
    if not (bundled_node_available() or bundled_npm_available() or bundled_npx_available()):
        return False

    want = [str(_path_dir())]
    entries = [p for p in os.environ.get("PATH", "").split(os.pathsep) if p]
    want_norm = {os.path.normcase(p) for p in want}

    probe = entries[: len(want)] if prepend else entries[len(entries) - len(want) :]
    if [os.path.normcase(p) for p in probe] == [os.path.normcase(p) for p in want]:
        return True

    # 移除历史条目再插入：插件更新换目录后不留重复项
    rest = [p for p in entries if os.path.normcase(p) not in want_norm]
    os.environ["PATH"] = os.pathsep.join([*want, *rest] if prepend else [*rest, *want])
    return True


def invalidate_host_caches() -> None:
    """清宿主里与 Node 可用性相关的缓存。

    宿主目前没有专门的「Node 可用性」缓存，但 MCP launcher 校验与 LSP
    服务器探测会 ``shutil.which()``，每次调用实时读 PATH，无需清缓存。
    保留本函数作为将来宿主新增缓存时的挂钩点。
    """
    try:
        from drifox_zero.sdk import get_gateway

        gw = get_gateway()
        if gw is not None and hasattr(gw, "refresh_launcher_paths"):
            gw.refresh_launcher_paths()
    except Exception:
        pass


def _verify(exe: Path, args: list[str], label: str, *, append: bool = False) -> bool:
    """实际跑一次确认可执行。Windows 的 .cmd 必须经 cmd /c。"""
    try:
        cmd = [str(exe), *args]
        if _PLATFORM == "win32" and str(exe).lower().endswith((".cmd", ".bat")):
            cmd = ["cmd", "/c", *cmd]
        paths = [entry for entry in os.environ.get("PATH", "").split(os.pathsep)
                 if entry and os.path.normcase(entry) != os.path.normcase(str(_path_dir()))]
        paths.insert(len(paths) if append else 0, str(_path_dir()))
        r = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=10,
            errors="replace",
            env={**os.environ, "PATH": os.pathsep.join(paths)},
        )
    except (OSError, subprocess.SubprocessError) as e:
        _log(f"{label} 无法执行: {e}")
        return False
    if r.returncode != 0:
        _log(f"{label} 自检失败: {(r.stderr or r.stdout).strip()[:200]}")
        return False
    _log(f"{label} 可用: {(r.stdout or '').strip().splitlines()[0] if (r.stdout or '').strip() else ''}")
    return True


def ensure_node() -> bool:
    """按优先级确保有可用 Node.js，返回「最终有没有 node」。"""
    has_sys_node = system_node_available()
    has_sys_npm = system_npm_available()
    has_sys_npx = system_npx_available()
    has_bundle = bundled_node_available()

    if has_sys_node:
        _log("系统已有 Node.js，跳过注入（不覆盖用户自装环境）")
        # 系统有 node 但缺 npm/npx 时只补缺的那个。必须追加而非前置：
        # 包内目录里同时有 node，前置会让 `node` 命中包内版本
        missing = []
        if not has_sys_npm and bundled_npm_available():
            missing.append("npm")
        if not has_sys_npx and bundled_npx_available():
            missing.append("npx")
        verified = [
            name for name in missing
            if _verify(_path_dir() / (_NPM_EXE if name == "npm" else _NPX_EXE),
                       ["--version"], f"随包 {name}", append=True)
        ]
        if verified and inject_path(prepend=False):
            invalidate_host_caches()
            _log(
                f"系统缺 {'/'.join(verified)}，已把随包版本追加到 PATH 末尾"
                "（不改变 node 的解析优先级）"
            )
        return True

    if not has_bundle:
        _log(f"无系统 Node.js，且随包 Node 不完整: {BIN_DIR}")
        return False
    if not _verify(_path_dir() / _NODE_EXE, ["--version"], "随包 Node"):
        return False
    if not inject_path(prepend=not (has_sys_npm or has_sys_npx)):
        return False
    invalidate_host_caches()
    _log(f"已注入随包运行时到 PATH: {_path_dir()}")
    if not has_sys_npm and bundled_npm_available():
        _verify(_path_dir() / _NPM_EXE, ["--version"], "随包 npm")
    if not has_sys_npx and bundled_npx_available():
        _verify(_path_dir() / _NPX_EXE, ["--version"], "随包 npx")
    return True


def register(_registry=None) -> None:
    """tools 组件入口：ToolRegistry 首次消费时被调用。

    本插件不注册任何工具，只完成 PATH 注入这一副作用。
    """
    try:
        ensure_node()
    except Exception as e:  # noqa: BLE001 - 插件加载失败不应拖垮宿主启动
        _log(f"注入失败（不影响宿主其余功能）: {e}")
