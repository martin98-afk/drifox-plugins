# -*- coding: utf-8 -*-
"""git-runtime —— 把随包的 Git 运行时注入宿主进程 PATH。

## 为什么需要

DriFox 的工作树管理、回合改动、项目自动 git init 都依赖系统 git。没有
装 git 的机器上这些功能整体不可用，而用户往往不知道该装什么。

本插件把一份裁剪过的 Windows Git 运行时（git.exe + 其 DLL 依赖）随包分发，
插件加载时把它前置到 ``os.environ["PATH"]``，宿主随后启动的任何 git
子进程都能命中。

## 为什么 tools 组件而不是 ui 组件

``tools/*.py`` 的 ``register(registry)`` 由 ``app.tools.plugin_tools_ready()``
在 ToolRegistry 首次被消费时惰性调用——那是主程序启动路径上必然发生的
事件（构建 system prompt 就要读工具 schema）。用它注入不需要往界面挂
任何插槽，用户也看不见插件痕迹。

ui 组件同样可行但会引入浮动卡/设置卡之类的注册面，纯后台场景没必要。

## 注入幂等与重入

``register`` 会被 watcher 在插件热重载时重复调用；注入用「已在本进程
PATH 里就跳过」判据，重复调用是安全的。

## 缓存失效

``app.utils.git_worktree.GitWorktreeDetector`` 有五层结果缓存。宿主启动时
若判定「没装 git」，``_git_available`` 会缓存 False；结果缓存里也会留下
「这个目录不是仓库」的负结果。仅改 PATH 不足以让已探测过的目录立刻
恢复正常，故注入成功后主动清一次结果缓存。

`_git_available` 也重置为 None：虽然当前 pure-file 探测路径不依赖它，
但后续新增的任何走子进程的分支都会读它，提前重置可避免留下一颗地雷。
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

#: 插件根目录（本文件在 <plugin>/tools/ 下）
PLUGIN_ROOT = Path(__file__).resolve().parent.parent

#: 当前平台的二进制目录名（与 build_plugin_tarballs.py 的 deps 分包口径一致）
_PLATFORM = {"win32": "win32", "darwin": "darwin"}.get(sys.platform, "linux")

#: 随包的 git 可执行文件所在目录
BIN_DIR = PLUGIN_ROOT / "deps" / _PLATFORM

#: 判定「自带 git 是否真的可用」时需要存在的文件（缺任一即视为包不完整）
_REQUIRED = {
    "win32": ("git.exe",),
    "darwin": ("git",),
    "linux": ("git",),
}.get(_PLATFORM, ("git",))


def _log(msg: str) -> None:
    """不依赖宿主 logger 的兜底日志（register 可能在宿主 logger 就绪前跑）。"""
    try:
        from loguru import logger

        logger.info(f"[git-runtime] {msg}")
    except Exception:
        print(f"[git-runtime] {msg}", file=sys.stderr)


def bundled_git_available() -> bool:
    """随包的 git 是否完整可用（文件存在性检查，零子进程）。"""
    return all((BIN_DIR / name).is_file() for name in _REQUIRED)


def _path_entries() -> list[str]:
    return [p for p in os.environ.get("PATH", "").split(os.pathsep) if p]


def inject_path() -> bool:
    """把自带 git 目录前置到 PATH（幂等）。

    Returns:
        True = 本次确实注入（或已在 PATH 首位）；False = 包不完整，未改动 PATH
    """
    if not bundled_git_available():
        return False

    target = str(BIN_DIR)
    entries = _path_entries()
    if entries and os.path.normcase(entries[0]) == os.path.normcase(target):
        return True

    # 移除历史条目再前置：插件更新换目录后不留重复项
    rest = [p for p in entries if os.path.normcase(p) != os.path.normcase(target)]
    os.environ["PATH"] = os.pathsep.join([target, *rest])
    return True


def invalidate_git_caches() -> None:
    """清掉宿主的 git 探测缓存（PATH 变了，旧结论作废）。"""
    try:
        from app.utils.git_worktree import GitWorktreeDetector as D
    except Exception as e:
        _log(f"清理 git 缓存跳过（无法导入宿主模块）: {e}")
        return

    D._git_available = None
    for cache in (
        D._detect_cache,
        D._info_cache,
        D._branch_cache,
        D._worktrees_cache,
        D._is_worktree_cache,
    ):
        cache.clear()


def ensure_git() -> bool:
    """注入 PATH + 清宿主缓存。返回「自带 git 是否已就位」。"""
    if not inject_path():
        _log(f"随包 git 不完整，未注入: {BIN_DIR}")
        return False
    invalidate_git_caches()
    _log(f"已注入随包 git 到 PATH: {BIN_DIR}")
    return True


def register(_registry=None) -> None:
    """tools 组件入口：ToolRegistry 首次消费时被调用。

    本插件不注册任何工具，只在加载时完成 PATH 注入这一副作用。
    ``_registry`` 参数是加载器契约要求，这里不使用。
    """
    try:
        ensure_git()
    except Exception as e:  # noqa: BLE001 - 插件加载失败不应拖垮宿主启动
        _log(f"注入失败（不影响宿主其余功能）: {e}")
