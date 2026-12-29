# -*- coding: utf-8 -*-
"""git-runtime —— 把随包的 Git 运行时注入宿主进程 PATH。

## 为什么需要

DriFox 的工作树管理、回合改动、项目自动 git init 都依赖系统 git。没有
装 git 的机器上这些功能整体不可用，用户也不知道该装什么。

本插件按平台随包分发 Git 运行时：

- **Windows**：裁剪过的 MinGit（git.exe + DLL 依赖闭包）
- **macOS**：官方 Git for macOS 安装包里的 ``/usr/local/git/bin`` 前缀
- **Linux**：静态构建的 git（musl 版，无 glibc 依赖）

插件加载时把它前置到 ``os.environ["PATH"]``，宿主随后启动的任何 git
子进程都能命中。

## 三平台的实际必要性不同

macOS 与多数 Linux 发行版预装 git（Xcode CLT / 包管理器）。但：

- 干净的 macOS 机器在装 Xcode CLT 前没有 git（``git`` 会触发弹窗要求安装）
- 精简容器与部分发行版最小安装不带 git

所以三平台都提供，但有系统 git 时插件**不覆盖**它——注入前先探测，系统
已有 git 就整个跳过，避免用户手动升级的 git 被插件的老版本顶掉。

## 为什么 tools 组件而不是 ui 组件

``tools/*.py`` 的 ``register(registry)`` 由 ``app.tools.plugin_tools_ready()``
在 ToolRegistry 首次被消费时惰性调用——那是主程序启动路径上必然发生的
事件（构建 system prompt 就要读工具 schema）。用它注入不需要往界面挂
任何插槽，用户也看不见插件痕迹。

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
import subprocess
import sys
from pathlib import Path

#: 插件根目录（本文件在 <plugin>/tools/ 下）
PLUGIN_ROOT = Path(__file__).resolve().parent.parent

#: 当前平台的 deps 子目录名（与 build_plugin_tarballs.py 的 PLATFORMS 口径一致）
_PLATFORM = {"win32": "win32", "darwin": "darwin"}.get(sys.platform, "linux")

#: 随包的 git 可执行文件所在目录
BIN_DIR = PLUGIN_ROOT / "deps" / _PLATFORM

#: 各平台的 git 可执行文件名
_GIT_EXE = "git.exe" if _PLATFORM == "win32" else "git"

#: 判定「自带 git 是否真的可用」时需要存在的文件
_REQUIRED = (_GIT_EXE,)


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


def system_git_available() -> bool:
    """PATH 里是否已有可执行的 git（**不含**本插件目录）。

    必须在注入前调用：用当前的 PATH，但拒绝命中 BIN_DIR 自身（否则热重载
    第二次调用会把自己刚注入的当成「系统自带」）。
    """
    bin_norm = os.path.normcase(str(BIN_DIR))
    for entry in os.environ.get("PATH", "").split(os.pathsep):
        if not entry or os.path.normcase(entry) == bin_norm:
            continue
        cand = os.path.join(entry, _GIT_EXE)
        if os.path.isfile(cand) and os.access(cand, os.X_OK):
            return True
    return False


def _apply_runtime_env(env=None) -> None:
    """Unix 平台额外设置动态库与 helper 搜索路径。

    Windows 的 DLL 搜索会先看 exe 所在目录，无需额外变量。Linux/macOS 不会，
    必须显式设：

    - ``LD_LIBRARY_PATH`` / ``DYLD_LIBRARY_PATH`` → ``deps/<plat>/lib``
    - ``GIT_EXEC_PATH`` → ``deps/<plat>/libexec/git-core``（git 用它找
      git-remote-https 等子命令）

    macOS 上 ``DYLD_*`` 对已签名二进制可能被 SIP 清除；自带的 git 是
    未签名拷贝，实测有效。若失效，`--version` 自检会暴露（加载不到 dylib）。
    """
    if _PLATFORM == "win32":
        return

    if env is None:
        env = os.environ
    target = str(BIN_DIR)
    lib_dir = BIN_DIR / "lib"
    lib_var = "DYLD_LIBRARY_PATH" if _PLATFORM == "darwin" else "LD_LIBRARY_PATH"

    paths = [target]
    if lib_dir.is_dir():
        paths.append(str(lib_dir))

    current = env.get(lib_var, "").split(os.pathsep)
    env[lib_var] = os.pathsep.join([*paths, *(item for item in current if item and item not in paths)])

    core = BIN_DIR / "libexec" / "git-core"
    if core.is_dir():
        env["GIT_EXEC_PATH"] = str(core)


def inject_path() -> bool:
    """把自带 git 目录前置到 PATH（幂等）。

    Returns:
        True = 本次确实注入（或已在 PATH 首位）；False = 包不完整，未改动 PATH
    """
    if not bundled_git_available():
        return False

    target = str(BIN_DIR)
    entries = [p for p in os.environ.get("PATH", "").split(os.pathsep) if p]
    if entries and os.path.normcase(entries[0]) == os.path.normcase(target):
        _apply_runtime_env()
        return True

    # 移除历史条目再前置：插件更新换目录后不留重复项
    rest = [p for p in entries if os.path.normcase(p) != os.path.normcase(target)]
    os.environ["PATH"] = os.pathsep.join([target, *rest])
    _apply_runtime_env()
    return True


def invalidate_git_caches() -> None:
    """清掉宿主的 git 探测缓存（PATH 变了，旧结论作废）。"""
    try:
        from drifox_zero.sdk import GitWorktreeDetector as D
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


def _verify_bundled_git() -> bool:
    """实际跑一次自带 git，确认它能执行（防「文件在但跑不起来」）。"""
    exe = BIN_DIR / _GIT_EXE
    probe = dict(os.environ)
    probe["PATH"] = str(BIN_DIR) + os.pathsep + probe.get("PATH", "")
    _apply_runtime_env(probe)
    try:
        r = subprocess.run(
            [str(exe), "--version"],
            capture_output=True,
            text=True,
            timeout=15,
            env=probe,
            errors="replace",
        )
    except (OSError, subprocess.SubprocessError) as e:
        _log(f"自带 git 无法执行: {e}")
        return False
    if r.returncode != 0:
        _log(f"自带 git 自检失败: {(r.stderr or r.stdout).strip()[:200]}")
        return False
    _log(f"自带 git 可用: {(r.stdout or '').strip()}")
    return True


def ensure_git() -> bool:
    """按优先级确保有可用 git，返回「最终有没有 git」。

    优先级：
    1. 系统已有 git → 不动 PATH（不覆盖用户自己装的更新版本）
    2. 随包 git 完整且可执行 → 注入 PATH
    3. 都没有 → 返回 False，由宿主按「无 git」降级
    """
    if system_git_available():
        _log("系统已有 git，跳过注入（不覆盖用户自装版本）")
        return True

    if not bundled_git_available():
        _log(f"无系统 git，且随包 git 不完整: {BIN_DIR}")
        return False

    if not _verify_bundled_git():
        return False

    if not inject_path():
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
