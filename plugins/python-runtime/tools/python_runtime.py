# -*- coding: utf-8 -*-
"""python-runtime —— 把随包的 Python 解释器与 uv 注入宿主进程 PATH。

## 为什么需要

宿主是 PyInstaller 打包的 CPython，运行期 ``sys.executable`` 指向
``DriFox.exe`` 而不是 ``python.exe``，``sys.frozen`` 为 True。这意味着：

- 用户机器上没装 Python 时，任何「用 Python 跑个脚本」的需求都会失败
- MCP 服务配置成 ``uvx some-server`` 时，要求用户自己装 uv + Python
- 插件的 ``python -m xxx`` 调用同理

本插件随包分发 standalone CPython（python-build-standalone）+ uv，加载时
注入 PATH，让上述场景在干净机器上也能工作。

## 边界：这个 Python 只当外部工具用

**绝对不能用它 import 宿主模块。** 宿主是 CPython 3.14 + PyQt5 的 frozen
环境，随包解释器的版本/ABI 可能不同，交叉 import 会炸。它只负责：

- 作为子进程运行独立脚本（MCP server、插件工具、用户脚本）
- 提供 uv/pip 安装第三方包的环境

## 优先级：系统已有就不覆盖

与 git-runtime 同款策略：

1. 系统已有 python → 不动 PATH（不覆盖用户自己装的 conda/uv/pyenv 环境）
2. 系统没有、随包完整 → 注入 PATH 并清宿主相关缓存
3. 都没有 → 返回 False

## 为什么只带 stripped 版 CPython

python-build-standalone 有 `install_only` 与 `install_only_stripped` 两种：

- 完整版 49.1 MB（3.14 Windows），含调试符号
- stripped 22.6 MB，功能完全一致，仅去掉符号表

取 stripped 省一半体积，对运行期无影响。

## uv 与 uvx 的作用

uv 不只是包管理器，它还能自举 Python 版本（`uv python install`）。带上
uv 后用户可以：

- `uv pip install xxx` 装包到随包环境
- `uv python list` 看可用解释器

uvx 是 uv 发布包里的**另一个独立二进制**（不是 uv 的别名），等价于
`uv tool run`。本项目 MCP launcher 白名单里有 `uvx`，大量 MCP 配置以
`uvx some-server` 启动；只装 uv 不装 uvx 时这类服务在干净机器上仍然
找不到命令，所以两个二进制都必须落地。

## 注入幂等

``register`` 会被 watcher 在插件热重载时重复调用；注入用「已在 PATH 里
就跳过」判据。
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
_PYTHON_EXE = "python.exe" if _PLATFORM == "win32" else "python3"
_UV_EXE = "uv.exe" if _PLATFORM == "win32" else "uv"
#: uvx 是 uv 发布包里的独立二进制（不是 uv 的子命令别名），MCP 白名单要它
_UVX_EXE = "uvx.exe" if _PLATFORM == "win32" else "uvx"


def _log(msg: str) -> None:
    """不依赖宿主 logger 的兜底日志。"""
    try:
        from loguru import logger

        logger.info(f"[python-runtime] {msg}")
    except Exception:
        print(f"[python-runtime] {msg}", file=sys.stderr)


def _python_path() -> Path:
    """兼容 Unix 标准目录与旧版平铺包。"""
    nested = BIN_DIR / "bin" / _PYTHON_EXE
    return nested if _PLATFORM != "win32" and nested.is_file() else BIN_DIR / _PYTHON_EXE


def bundled_python_available() -> bool:
    """随包 Python 是否完整可用（文件存在性检查）。"""
    return _python_path().is_file()


def bundled_uv_available() -> bool:
    """随包 uv 是否可用。"""
    return (BIN_DIR / _UV_EXE).is_file()

def bundled_uvx_available() -> bool:
    """随包 uvx 是否可用（MCP 配置 ``uvx some-server`` 直接依赖它）。"""
    return (BIN_DIR / _UVX_EXE).is_file()


def _system_has(name: str) -> bool:
    """PATH 里是否已有该可执行文件（**不含**本插件目录）。"""
    bundled = {os.path.normcase(str(p)) for p in _inject_dirs()}
    for entry in os.environ.get("PATH", "").split(os.pathsep):
        if not entry or os.path.normcase(os.path.normpath(entry)) in bundled:
            continue
        cand = os.path.join(entry, name)
        if os.path.isfile(cand) and os.access(cand, os.X_OK):
            return True
    return False


def system_python_available() -> bool:
    """系统是否已有可运行的 Python（Windows 上同时认 python 与 python3）。"""
    names = ("python.exe", "python3.exe") if _PLATFORM == "win32" else ("python3", "python")
    return any(_system_has(n) for n in names)


def system_uv_available() -> bool:
    return _system_has(_UV_EXE)

def system_uvx_available() -> bool:
    return _system_has(_UVX_EXE)


def _inject_dirs() -> list[Path]:
    """需要加入 PATH 的目录。

    Windows：所有东西拍平在 deps/<plat>/ 根
    Unix：python-build-standalone 保持 ``bin/`` + ``lib/`` 结构（解释器按
    exe 相对路径推导 ``sys.prefix``，把 exe 从 bin/ 挪走会找不到标准库），
    所以 ``bin/`` 与插件根都要进 PATH —— 前者提供 python3，后者提供 uv/uvx。
    """
    dirs: list[Path] = [BIN_DIR]
    if _PLATFORM != "win32":
        sub = BIN_DIR / "bin"
        if sub.is_dir():
            dirs.insert(0, sub)
    return dirs


def inject_path(prepend: bool = True) -> bool:
    """把自带运行时目录加入 PATH（幂等）。

    Args:
        prepend: True=前置，让包内命令优先（系统完全没有运行时）；
                 False=追加到末尾，只补缺失命令（系统已有 Python、仅缺 uv），
                 否则 BIN_DIR 里的 python.exe 会顶掉用户自装解释器——与
                 「系统已有就不覆盖」的承诺冲突。

    Returns:
        True = 已就位；False = 包不完整，未改动 PATH
    """
    if not bundled_python_available() and not bundled_uv_available() and not bundled_uvx_available():
        return False

    # 追加模式只给 uv 所在目录：Unix 的 bin/（python3）无需参与，避免任何
    # 情况下改变系统解释器的解析结果
    want = [str(d) for d in (_inject_dirs() if prepend else [BIN_DIR])]
    entries = [p for p in os.environ.get("PATH", "").split(os.pathsep) if p]
    want_norm = {os.path.normcase(str(p)) for p in _inject_dirs()}

    probe = entries[: len(want)] if prepend else entries[len(entries) - len(want):]
    if prepend and [os.path.normcase(p) for p in probe] == [os.path.normcase(p) for p in want]:
        return True

    # 移除历史条目再插入：插件更新换目录后不留重复项
    rest = [p for p in entries if os.path.normcase(p) not in want_norm]
    os.environ["PATH"] = os.pathsep.join([*want, *rest] if prepend else [*rest, *want])
    return True


def invalidate_host_caches() -> None:
    """清宿主里与 Python/uv 可用性相关的缓存。

    宿主目前没有专门的「Python 可用性」缓存（不像 git 有 GitWorktreeDetector），
    但有 MCP launcher 校验与 LSP 服务器探测会 `shutil.which()`。
    `shutil.which` 每次调用实时读 PATH，无需清缓存。

    保留本函数是为了将来宿主新增缓存时的挂钩点，以及记录「注入后宿主应重扫」
    这一语义。
    """
    try:
        # MCP：launcher 白名单校验在建立连接时读 PATH，重插一次让已配置的
        # uvx 服务下次重连时能命中
        from drifox_zero.sdk import get_gateway

        gw = get_gateway()
        if gw is not None and hasattr(gw, "refresh_launcher_paths"):
            gw.refresh_launcher_paths()
    except Exception:
        pass


def _verify(exe: Path, args: list[str], label: str) -> bool:
    """实际跑一次确认可执行。"""
    try:
        r = subprocess.run(
            [str(exe), *args],
            capture_output=True,
            text=True,
            timeout=10,
            errors="replace",
            env={**os.environ, "PATH": str(BIN_DIR) + os.pathsep + os.environ.get("PATH", "")},
        )
    except (OSError, subprocess.SubprocessError) as e:
        _log(f"{label} 无法执行: {e}")
        return False
    if r.returncode != 0:
        _log(f"{label} 自检失败: {(r.stderr or r.stdout).strip()[:200]}")
        return False
    _log(f"{label} 可用: {(r.stdout or '').strip().splitlines()[0] if (r.stdout or '').strip() else ''}")
    return True


def ensure_python() -> bool:
    """按优先级确保有可用 Python + uv，返回「最终有没有 Python」。"""
    has_sys_py = system_python_available()
    has_sys_uv = system_uv_available()
    has_bundle = bundled_python_available()

    if has_sys_py:
        _log("系统已有 Python，跳过注入（不覆盖用户自装环境）")
        # 系统有 Python 但缺 uv / uvx 时只补缺的那个。必须追加而非前置：
        # BIN_DIR 里同时有 python.exe，前置会让 `python` 命中包内版本
        missing = []
        if not has_sys_uv and bundled_uv_available():
            missing.append("uv")
        if not system_uvx_available() and bundled_uvx_available():
            missing.append("uvx")
        if missing and inject_path(prepend=False):
            invalidate_host_caches()
            _log(
                f"系统缺 {'/'.join(missing)}，已把随包版本追加到 PATH 末尾"
                "（不改变 python 的解析优先级）"
            )
        return True

    if not has_bundle:
        _log(f"无系统 Python，且随包 Python 不完整: {BIN_DIR}")
        return False

    if not _verify(_python_path(), ["--version"], "随包 Python"):
        return False

    if not inject_path():
        return False

    invalidate_host_caches()
    _log(f"已注入随包运行时到 PATH: {BIN_DIR}")

    if bundled_uv_available():
        _verify(BIN_DIR / _UV_EXE, ["--version"], "随包 uv")
    if bundled_uvx_available():
        _verify(BIN_DIR / _UVX_EXE, ["--version"], "随包 uvx")
    return True


def register(_registry=None) -> None:
    """tools 组件入口：ToolRegistry 首次消费时被调用。

    本插件不注册任何工具，只完成 PATH 注入这一副作用。
    """
    try:
        ensure_python()
    except Exception as e:  # noqa: BLE001 - 插件加载失败不应拖垮宿主启动
        _log(f"注入失败（不影响宿主其余功能）: {e}")
