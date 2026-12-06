#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""unix_system.py — 为 git-runtime 准备 Linux / macOS 版 git。

## 协议（见 tools/prepare_deps.py）

    python unix_system.py --platform linux  --dest <plugin>/deps/linux  [--check]
    python unix_system.py --platform darwin --dest <plugin>/deps/darwin [--check]

## 为什么从 runner 自带 git 拷，而不是下载

Linux/macOS 没有 MinGit 那种「解压即用、全自包含」的官方单文件分发：

- macOS：git 由 Xcode Command Line Tools 提供，官方不发布独立二进制包
- Linux：git 通常是发行版包，存在 glibc 版本绑定，跨发行版不可移植

所以做法是：在**同平台 runner** 上拷出 runner 自带的 git + 它的动态库闭包。
GitHub Actions 的 `ubuntu-latest` / `macos-latest` 都预装 git，正好可用。

## 保留什么

- `git` 本体（按真实路径解析符号链接）
- `libexec/git-core/` 里只留远程 helper 与 upload/receive-pack
  （daemon / http-backend 等服务端工具不要）
- 动态库闭包：Linux 用 `ldd`，macOS 用 `otool -L`

## 运行时布局

插件注入 PATH 后，`git` 需要能找到：
- 自带的动态库 → `LD_LIBRARY_PATH` / `DYLD_LIBRARY_PATH` 指向 `deps/<plat>/lib`
- 子命令 helper → `GIT_EXEC_PATH` 指向 `deps/<plat>/libexec/git-core`

这两条由 `tools/git_runtime.py` 的 `_apply_runtime_env()` 在注入时设置。

## 限制

拷出的库与 runner 的 glibc / macOS 版本绑定。目标机需要**不旧于**构建环境：

- Linux：ubuntu-latest 当前是 24.04（glibc 2.39），要求目标机 glibc ≥ 2.39
- macOS：macos-latest 是 macOS 14+，要求目标机 macOS ≥ 14

对老系统（如 CentOS 7 / macOS 12）这些产物可能跑不起来。这类场景用户通常
已自装 git，插件的 `ensure_git()` 会优先用系统的，不受影响。
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import List, Optional, Set

#: 保留的 git-core helper（远程传输 + 打包/解包必需）
KEEP_HELPERS = ("git-upload-pack", "git-receive-pack", "git-upload-archive")
KEEP_HELPER_PREFIX = "git-remote-"

#: 运行时要找的 git-core 子目录名（与 tools/git_runtime.py 约定一致）
EXEC_SUBDIR = Path("libexec") / "git-core"


# ── 强制 UTF-8 输出（必须在任何 print 之前）─────────────────────────
# GitHub Actions 的 windows-latest runner 上 sys.stdout.encoding 是 cp1252，
# 打印中文直接抛 UnicodeEncodeError 让 job 失败；linux/darwin 默认 UTF-8，
# 所以同一份矩阵里只有 win32 炸。
for _stream in ("stdout", "stderr"):
    _s = getattr(sys, _stream, None)
    if _s is not None and hasattr(_s, "reconfigure"):
        try:
            _s.reconfigure(encoding="utf-8", errors="replace")
        except (ValueError, OSError):
            pass


def _log(msg: str) -> None:
    print(f"[git-runtime/unix_system] {msg}", flush=True)


def _which_git() -> Optional[Path]:
    p = shutil.which("git")
    return Path(p).resolve() if p else None


def _ldd_deps(binary: Path) -> List[Path]:
    """解析 ELF 动态库闭包（Linux）。"""
    try:
        r = subprocess.run(["ldd", str(binary)], capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.SubprocessError) as e:
        _log(f"ldd 失败: {e}")
        return []
    out: List[Path] = []
    for line in (r.stdout or "").splitlines():
        line = line.strip()
        # 形态：\tlibz.so.1 => /lib/x86_64-linux-gnu/libz.so.1 (0x...)
        if "=>" not in line:
            continue
        _, _, rest = line.partition("=>")
        path_str = rest.strip().split(" (")[0].strip()
        if not path_str or path_str == "not found":
            continue
        p = Path(path_str)
        if p.is_file():
            out.append(p)
    return out


def _otool_deps(binary: Path) -> List[Path]:
    """解析 Mach-O 动态库闭包（macOS）。"""
    try:
        r = subprocess.run(["otool", "-L", str(binary)], capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.SubprocessError) as e:
        _log(f"otool 失败: {e}")
        return []
    out: List[Path] = []
    for line in (r.stdout or "").splitlines()[1:]:
        line = line.strip()
        if not line:
            continue
        path_str = line.split(" (")[0].strip()
        if not path_str.startswith("/"):
            continue  # @rpath / @loader_path 等相对引用，同目录已有或系统提供
        p = Path(path_str)
        if p.is_file():
            out.append(p)
    return out


def _is_system_lib(name: str) -> bool:
    """系统自带库不收（避免把 macOS 的 libSystem 之类带进包）。"""
    if sys.platform == "darwin":
        # /usr/lib 下的都是系统库，且 macOS 有 SIP，拷出来也不可用
        return name.startswith("libSystem") or name in {
            "libc++.1.dylib",
            "libobjc.A.dylib",
            "libresolv.9.dylib",
        }
    return name.startswith(("libc.so", "libm.so", "libpthread.so", "libdl.so", "librt.so", "ld-linux"))


def build(platform: str, dest: Path) -> int:
    if platform == "linux" and sys.platform != "linux":
        raise RuntimeError(f"平台不匹配：在 {sys.platform} 上构建 linux 产物")
    if platform == "darwin" and sys.platform != "darwin":
        raise RuntimeError(f"平台不匹配：在 {sys.platform} 上构建 darwin 产物")

    git_bin = _which_git()
    if git_bin is None:
        raise RuntimeError("当前环境未安装 git，无法准备该平台产物（runner 需预装 git）")

    _log(f"系统 git: {git_bin}")
    r = subprocess.run([str(git_bin), "--version"], capture_output=True, text=True, timeout=30)
    _log(f"版本: {(r.stdout or '').strip()}")

    exec_r = subprocess.run(
        [str(git_bin), "--exec-path"], capture_output=True, text=True, timeout=30
    )
    exec_path = Path((exec_r.stdout or "").strip())
    _log(f"exec-path: {exec_path}")

    if dest.exists():
        shutil.rmtree(dest)
    dest.mkdir(parents=True)

    # 1) git 本体
    dst_git = dest / "git"
    shutil.copy2(git_bin, dst_git)
    dst_git.chmod(0o755)
    total = dst_git.stat().st_size

    # 2) git-core helper（子命令分发靠 GIT_EXEC_PATH）
    if exec_path.is_dir():
        dst_core = dest / EXEC_SUBDIR
        dst_core.mkdir(parents=True)
        kept = 0
        for f in sorted(exec_path.iterdir()):
            if not f.is_file():
                continue
            if not (f.name.startswith(KEEP_HELPER_PREFIX) or f.name in KEEP_HELPERS):
                continue
            out = dst_core / f.name
            shutil.copy2(f, out)
            out.chmod(0o755)
            total += out.stat().st_size
            kept += 1
        _log(f"拷出 helper {kept} 个")
        if kept == 0:
            raise RuntimeError(f"exec-path 内未找到任何 helper: {exec_path}")

    # 3) 动态库闭包
    libs = _ldd_deps(git_bin) if platform == "linux" else _otool_deps(git_bin)
    lib_dir = dest / "lib"
    lib_dir.mkdir()
    seen: Set[str] = set()
    for lib in libs:
        if _is_system_lib(lib.name) or lib.name in seen:
            continue
        seen.add(lib.name)
        out = lib_dir / lib.name
        try:
            shutil.copy2(lib, out)
            out.chmod(0o644)
            total += out.stat().st_size
        except OSError as e:
            _log(f"  跳过库 {lib.name}: {e}")
    _log(f"拷贝动态库 {len(seen)} 个")

    _log(f"写入 → {dest}（{total / 1048576:.2f} MB）")
    return 0


def check(platform: str, dest: Path) -> int:
    if not dest.is_dir():
        _log(f"FAIL: {dest} 不存在")
        return 1
    git_path = dest / "git"
    if not git_path.is_file():
        _log(f"FAIL: 缺 {git_path}")
        return 1

    files = [p for p in dest.rglob("*") if p.is_file()]
    total = sum(p.stat().st_size for p in files)
    _log(f"结构 OK: {len(files)} 个文件 / {total / 1048576:.2f} MB")

    core = dest / EXEC_SUBDIR
    if not core.is_dir() or not any(core.glob("git-remote-*")):
        _log(f"FAIL: 缺远程 helper（{core} 内无 git-remote-*）→ push/pull 不可用")
        return 1
    _log("远程 helper 齐全")

    if platform != {"linux": "linux", "darwin": "darwin"}.get(sys.platform, ""):
        _log(f"当前主机非 {platform}，跳过可执行自检")
        return 0

    env = _runtime_env(dest)
    r = subprocess.run(
        [str(git_path), "--version"], capture_output=True, text=True, env=env, timeout=60
    )
    if r.returncode != 0:
        _log(f"FAIL: git 无法运行: {(r.stderr or r.stdout).strip()[:300]}")
        return 1
    _log(f"自检通过: {(r.stdout or '').strip()}")

    probe = subprocess.run(
        [str(git_path), "ls-remote", "https://github.com/git/git", "HEAD"],
        capture_output=True,
        text=True,
        env=env,
        timeout=300,
    )
    blob = f"{probe.stdout}\n{probe.stderr}"
    if "not a git command" in blob or "error while loading shared libraries" in blob:
        _log(f"FAIL: 远程传输不可用: {blob.strip()[:400]}")
        return 1
    if probe.returncode == 0:
        _log("https 传输自检通过")
    else:
        _log("https 传输自检未连通（网络受限，依赖已就位则不算失败）")
    return 0


def _runtime_env(dest: Path) -> dict:
    """构造与插件运行时一致的加载环境。"""
    env = dict(os.environ)
    lib_var = "DYLD_LIBRARY_PATH" if sys.platform == "darwin" else "LD_LIBRARY_PATH"
    paths = [str(dest)]
    lib_dir = dest / "lib"
    if lib_dir.is_dir():
        paths.append(str(lib_dir))
    env[lib_var] = os.pathsep.join(paths + [env.get(lib_var, "")]).strip(os.pathsep)
    env["PATH"] = os.pathsep.join(paths + [env.get("PATH", "")])
    core = dest / EXEC_SUBDIR
    if core.is_dir():
        env["GIT_EXEC_PATH"] = str(core)
    return env


def main(argv: Optional[List[str]] = None) -> int:
    import argparse

    ap = argparse.ArgumentParser(description="准备 Linux / macOS 版 git（从系统 git 拷出）")
    ap.add_argument("--platform", required=True, choices=["linux", "darwin"])
    ap.add_argument("--dest", required=True, help="产物目录（<plugin>/deps/<platform>）")
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args(argv)

    dest = Path(args.dest)
    if args.check:
        return check(args.platform, dest)
    try:
        return build(args.platform, dest)
    except Exception as e:  # noqa: BLE001 - CI 要看到明确失败原因
        _log(f"失败: {e}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
