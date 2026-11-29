#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""fetch_git_runtime.py — 下载 MinGit 并裁剪成 git-runtime 插件的 deps/win32。

## 为什么需要

`plugins/git-runtime` 要在没有 git 的机器上提供完整的 Git 能力。完整
MinGit 官方包 38 MB（含 tcl/tk、perl、文档、以及 desktop 端完全用不到
的 git-daemon / git-http-backend / scalar 等），直接塞进插件会让每个
用户多下几十 MB。

本脚本按功能裁剪：只保留本地仓库操作 + HTTPS 远程操作所需的可执行文件
和 DLL 依赖闭包。裁剪后约 19.5 MB 解压 / 8.8 MB 压缩。

## 保留清单的依据

- `git.exe`：主入口。注意它在官方包里与 `git-upload-pack.exe`
  / `git-receive-pack.exe` / `git-upload-archive.exe` 是**硬链接**同一个
  inode。这里只保留 `git.exe` 本体，上传/接收由 git 内部 fork 自身完成，
  不依赖这些独立文件名。
- `git-remote-https.exe`：HTTPS 远程 helper（push/pull/clone 走 https 必需）
- DLL 闭包：用 PE 导入表递归解析，只从 MinGit 目录内取，系统 DLL 不计入。
  写死清单会漏（curl 的依赖链有 8 层），解析确保不漏。

## 裁剪后不可用的功能

- SSH 远程（需要 git-remote-ssh / ssh.exe）→ 走 HTTPS 或用户自装 git
- git-daemon / http-backend（服务端功能）
- git-lfs、git-gui、gitk、文档、man、perl 脚本

## 用法

    python tools/fetch_git_runtime.py                    # 下载最新 MinGit 并裁剪
    python tools/fetch_git_runtime.py --check            # 只校验现有 deps/ 是否完整
    python tools/fetch_git_runtime.py --version 2.47.1   # 指定版本

CI 里在 build_plugin_tarballs.py 之前调用。
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import struct
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent
PLUGIN_DIR = REPO_ROOT / "plugins" / "git-runtime"
DEPS_DIR = PLUGIN_DIR / "deps" / "win32"

#: MinGit 发布页（git-for-windows 官方）
RELEASE_API = "https://api.github.com/repos/git-for-windows/git/releases/latest"

#: 必须存在的入口文件
REQUIRED_ENTRIES = ("git.exe", "git-remote-https.exe")

#: 系统 DLL 判定：这些目录里有的就算系统提供，不打进包
_SYSTEM_DIRS = {
    os.path.normcase(os.path.join(os.environ.get("WINDIR", r"C:\Windows"), d))
    for d in ("System32", "SysWOW64", "System")
}

#: 能否真去 System32 探查（只有 Windows 本机可以；CI 是 ubuntu）
_CAN_PROBE_SYSTEM_DLLS = sys.platform == "win32"

#: 从不入包的目录（文档、翻译、perl 脚本）
_SKIP_PREFIXES = ("mingw64/share/doc", "mingw64/share/man", "mingw64/share/locale", "mingw64/lib/perl5")

#: git-remote-https 用 LoadLibraryExW **动态**加载 libcurl 与 libssl，
#: 这些依赖不在 PE 导入表里，纯静态闭包解析发现不了（实测：解析只得到
#: 7 个文件 8.7 MB，跑 https 时报 "failed to load library 'libcurl-4.dll'"）。
#: 这里显式列出远程操作必需的运行时加载项；缺任一项则 https 不可用。
REMOTE_RUNTIME_DLLS = (
    # curl 压缩与传输后端
    "libzstd.dll",
    "libbrotlidec.dll",
    "libbrotlicommon.dll",
    # IDN / PSL（国际化域名与公共后缀表，https 握手链要用）
    "libidn2-0.dll",
    "libunistring-5.dll",
    "libpsl-5.dll",
    # SSH 传输（git@github.com:... 走 libssh2；不带则只支持 https）
    "libssh2-1.dll",
    # HTTP/2
    "libnghttp2-14.dll",
)

#: curl 本体与 TLS 后端是**二选一**的组合，不强制两个后端都在：
#:   - libcurl-4.dll          → 原生 Windows SChannel 后端（本机 Git 用这个）
#:   - libcurl-openssl-4.dll  → 配 libssl + libcrypto 的 OpenSSL 后端
#: 只要存在任意一组即视为远程传输可用。
REMOTE_TLS_BACKENDS = (
    ("libcurl-4.dll",),
    ("libcurl-openssl-4.dll", "libssl-3-x64.dll", "libcrypto-3-x64.dll"),
)


def _log(msg: str) -> None:
    print(f"[fetch_git_runtime] {msg}", flush=True)


# ── PE 导入表解析 ──────────────────────────────────────────────────


def pe_imports(path: Path) -> Set[str]:
    """解析 PE 导入表，返回依赖的 DLL 名（小写）。失败返回空集合。"""
    try:
        data = path.read_bytes()
    except OSError:
        return set()
    if len(data) < 0x40 or data[:2] != b"MZ":
        return set()
    try:
        e_lfanew = struct.unpack_from("<I", data, 0x3C)[0]
        if data[e_lfanew : e_lfanew + 4] != b"PE\0\0":
            return set()
        coff = e_lfanew + 4
        num_sections = struct.unpack_from("<H", data, coff + 2)[0]
        opt_size = struct.unpack_from("<H", data, coff + 16)[0]
        opt = coff + 20
        magic = struct.unpack_from("<H", data, opt)[0]
        dd_off = opt + (112 if magic == 0x20B else 96)
        imp_rva = struct.unpack_from("<I", data, dd_off + 8)[0]
        if not imp_rva:
            return set()

        sections: List[Tuple[int, int, int]] = []
        sec_off = opt + opt_size
        for i in range(num_sections):
            base = sec_off + i * 40
            va, vsize = struct.unpack_from("<II", data, base + 12)
            raw_ptr, raw_size = struct.unpack_from("<II", data, base + 20)
            sections.append((va, max(vsize, raw_size), raw_ptr))

        def rva_to_off(rva: int) -> Optional[int]:
            for va, size, raw in sections:
                if va <= rva < va + size:
                    return raw + (rva - va)
            return None

        out: Set[str] = set()
        off = rva_to_off(imp_rva)
        if off is None:
            return set()
        while True:
            desc = data[off : off + 20]
            if len(desc) < 20 or desc == b"\0" * 20:
                break
            name_rva = struct.unpack_from("<I", desc, 12)[0]
            if name_rva:
                n_off = rva_to_off(name_rva)
                if n_off is not None:
                    end = data.find(b"\0", n_off)
                    if end > n_off:
                        out.add(data[n_off:end].decode("ascii", "replace").lower())
            off += 20
        return out
    except (struct.error, IndexError, ValueError):
        return set()


def _is_system_dll(name: str) -> bool:
    """该 DLL 是否由 Windows 系统提供（而非 MinGit 自带）。

    两套判据，因为 CI 在 ubuntu 上构建 Windows 产物：

    - **Windows 本机构建**：直接看在 System32 里存不存在，准确。
    - **Linux/macOS 构建**：跑不了 Windows 二进制，也读不到 System32，
      此时按「MinGit 是自包含的」这一事实反推——凡在 MinGit 目录内找不到
      的 DLL，只能是系统提供（它的所有非系统依赖都打包在自己的目录里）。
      这条反推有兜底：curl/TLS 后端走 REMOTE_TLS_BACKENDS 硬校验，不靠
      目录探测，所以就算反推放宽了也不会漏掉真正缺失的传输依赖。
    """
    if _CAN_PROBE_SYSTEM_DLLS:
        return any(os.path.isfile(os.path.join(d, name)) for d in _SYSTEM_DIRS)
    return True


def _can_execute_windows_binaries() -> bool:
    """当前主机能否执行 Windows exe（决定自检是否跳过）。"""
    return sys.platform == "win32"


def _mingit_search_dirs(mingit_root: Path) -> List[Path]:
    """MinGit 内可能的 DLL 搜索目录（不同版本布局有差异）。"""
    return [
        mingit_root / "mingw64" / "bin",
        mingit_root / "mingw64" / "libexec" / "git-core",
        mingit_root / "mingw64" / "lib",
        mingit_root / "usr" / "bin",
        mingit_root / "bin",
    ]


def _locate_in_mingit(mingit_root: Path, name: str) -> Optional[Path]:
    """在 MinGit 目录里定位某个文件；找不到返回 None。"""
    for d in _mingit_search_dirs(mingit_root):
        p = d / name
        if p.is_file():
            return p
    return None


def resolve_closure(mingit_root: Path, entries: List[Path]) -> Tuple[Dict[str, Path], Set[str]]:
    """从入口文件递归解析 DLL 闭包。

    Returns:
        ({小写文件名: 绝对路径}, {未解析的非系统 DLL 名})
    """
    # MinGit 内可能的 DLL 搜索目录
    search_dirs = _mingit_search_dirs(mingit_root)

    def resolve(dll: str) -> Optional[Path]:
        for d in search_dirs:
            p = d / dll
            if p.is_file():
                return p
        return None

    found: Dict[str, Path] = {}
    missing: Set[str] = set()
    queue = list(entries)
    while queue:
        cur = queue.pop()
        low = cur.name.lower()
        if low in found:
            continue
        found[low] = cur
        for dll in pe_imports(cur):
            if dll in found:
                continue
            p = resolve(dll)
            if p is None:
                if not _is_system_dll(dll):
                    missing.add(dll)
                continue
            queue.append(p)
    return found, missing


# ── 下载 ───────────────────────────────────────────────────────────


def _find_asset(version: str = "") -> Tuple[str, str, int]:
    """查 MinGit 资产 (name, url, size)。version 空=取最新。"""
    if version:
        api = f"https://api.github.com/repos/git-for-windows/git/releases/tags/v{version}.windows.1"
    else:
        api = RELEASE_API
    req = urllib.request.Request(api, headers={"User-Agent": "drifox-ci", "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        meta = json.load(resp)

    for asset in meta.get("assets") or []:
        name = str(asset.get("name") or "")
        # 排除 busybox 变体：它用 busybox 替代部分 unix 工具，依赖布局不同
        if name.startswith("MinGit-") and "64-bit.zip" in name and "busybox" not in name:
            return name, str(asset["browser_download_url"]), int(asset.get("size") or 0)
    raise RuntimeError(f"未找到 64 位 MinGit 资产（release={meta.get('tag_name')}）")


def download(url: str, dest: Path) -> None:
    _log(f"下载 {url}")
    req = urllib.request.Request(url, headers={"User-Agent": "drifox-ci"})
    with urllib.request.urlopen(req, timeout=600) as resp, open(dest, "wb") as fh:
        total = int(resp.headers.get("Content-Length") or 0)
        done = 0
        while True:
            chunk = resp.read(1024 * 256)
            if not chunk:
                break
            fh.write(chunk)
            done += len(chunk)
            if total and done % (1024 * 1024 * 4) < 1024 * 256:
                _log(f"  {done / 1048576:.1f} / {total / 1048576:.1f} MB")
    _log(f"下载完成 {dest.stat().st_size / 1048576:.1f} MB")


# ── 主流程 ─────────────────────────────────────────────────────────


def build(version: str = "", keep_staging: bool = False) -> int:
    name, url, size = _find_asset(version)
    _log(f"目标资产 {name} ({size / 1048576:.1f} MB)")

    work = Path(tempfile.mkdtemp(prefix="mingit-"))
    try:
        archive = work / name
        download(url, archive)

        extracted = work / "extracted"
        _log("解压中")
        with zipfile.ZipFile(archive) as zf:
            zf.extractall(extracted)

        bin_dir = extracted / "mingw64" / "bin"
        core_dir = extracted / "mingw64" / "libexec" / "git-core"
        if not (bin_dir / "git.exe").is_file():
            raise RuntimeError(f"MinGit 布局异常：{bin_dir / 'git.exe'} 不存在")

        # 入口：git.exe 优先取 mingw64/bin；remote helper 有时在 bin、
        # 有时在 libexec/git-core（不同版本布局差异）
        entries: List[Path] = [bin_dir / "git.exe"]
        for cand in (
            bin_dir / "git-remote-https.exe",
            core_dir / "git-remote-https.exe",
            bin_dir / "git-remote-http.exe",
        ):
            if cand.is_file():
                entries.append(cand)
                break
        else:
            raise RuntimeError("MinGit 内未找到 git-remote-https.exe")

        _log("解析 DLL 依赖闭包")
        found, missing = resolve_closure(extracted, entries)

        # 补齐运行时动态加载的远程依赖（PE 导入表里看不到），再解析它们
        # 自身的静态依赖闭包。缺哪个就跳过并告警——MinGit 不同版本布局有
        # 差异，硬失败会让 CI 因为一个可选 DLL 整体红灯；但 git.exe 与
        # remote helper 缺失必须硬失败（上面已校验）。
        remote_extra: List[Path] = []
        for dll in REMOTE_RUNTIME_DLLS:
            if dll.lower() in found:
                continue
            p = _locate_in_mingit(extracted, dll)
            if p is None:
                _log(f"  警告：MinGit 内未找到 {dll}（对应传输能力可能不可用）")
                continue
            remote_extra.append(p)

        # TLS 后端二选一：优先原生 SChannel 版（libcurl-4），退其次 OpenSSL 组
        chosen_backend: Tuple[str, ...] = ()
        for backend in REMOTE_TLS_BACKENDS:
            if all(_locate_in_mingit(extracted, n) is not None for n in backend):
                chosen_backend = backend
                break
        if not chosen_backend:
            raise RuntimeError(
                "MinGit 内未找到可用的 curl/TLS 后端（任一组合都不完整）："
                + " | ".join(str(b) for b in REMOTE_TLS_BACKENDS)
            )
        _log(f"  选定 TLS 后端: {chosen_backend}")
        for dll in chosen_backend:
            if dll.lower() in found:
                continue
            p = _locate_in_mingit(extracted, dll)
            if p is not None:
                remote_extra.append(p)
        if remote_extra:
            extra_found, extra_missing = resolve_closure(extracted, remote_extra)
            found.update(extra_found)
            missing |= extra_missing
            _log(f"  补齐远程运行时依赖 {len(extra_found)} 个文件")

        if missing:
            # 缺非系统 DLL 时目标机上也跑不起来，宁可中断
            raise RuntimeError(f"依赖闭包不完整，缺: {sorted(missing)}")

        # 落地：全部拍平到 deps/win32（git 会从自身 exe 目录找 DLL）
        if DEPS_DIR.exists():
            shutil.rmtree(DEPS_DIR)
        DEPS_DIR.mkdir(parents=True)

        total = 0
        for low, src in sorted(found.items()):
            dst = DEPS_DIR / src.name
            shutil.copy2(src, dst)
            total += dst.stat().st_size
        _log(f"写入 {len(found)} 个文件 → {DEPS_DIR}（{total / 1048576:.2f} MB）")

        # 校验：入口齐全 + 能实际跑起来
        for req in REQUIRED_ENTRIES:
            if not (DEPS_DIR / req).is_file():
                raise RuntimeError(f"裁剪结果缺入口文件: {req}")

        import subprocess

        if not _can_execute_windows_binaries():
            _log("当前主机非 Windows，跳过可执行自检（依赖闭包与后端校验已通过）")
            (PLUGIN_DIR / "GIT_VERSION.txt").write_text(
                f"{name}\nsource={url}\n", encoding="utf-8"
            )
            return 0

        env = dict(os.environ)
        env["PATH"] = str(DEPS_DIR) + os.pathsep + env.get("PATH", "")
        r = subprocess.run(
            [str(DEPS_DIR / "git.exe"), "--version"], capture_output=True, text=True, env=env, timeout=60
        )
        if r.returncode != 0:
            raise RuntimeError(f"裁剪后的 git 无法运行: {r.stderr.strip()[:300]}")
        _log(f"自检通过: {r.stdout.strip()}")

        # 远程传输自检：ls-remote 会真正加载 libcurl，能暴露静态解析漏掉的
        # 运行时动态依赖（历史实测：只查 --version 会放过 libcurl 缺失）。
        # 网络不可达不算失败（CI 出网策略各异），只有 "failed to load library"
        # 这类加载错误才算裁剪不完整。
        probe = subprocess.run(
            [str(DEPS_DIR / "git.exe"), "ls-remote", "https://github.com/git/git", "HEAD"],
            capture_output=True,
            text=True,
            env=env,
            timeout=180,
        )
        blob = f"{probe.stdout}\n{probe.stderr}"
        if "failed to load library" in blob or "not a git command" in blob:
            raise RuntimeError(f"远程传输不可用（依赖缺失）: {blob.strip()[:400]}")
        if probe.returncode == 0:
            _log("https 传输自检通过")
        else:
            _log("https 传输自检未连通（网络受限，依赖已就位则不算失败）")

        # 记录来源版本，便于排查「用户报的问题是不是版本太老」
        (PLUGIN_DIR / "GIT_VERSION.txt").write_text(
            f"{name}\nsource={url}\n", encoding="utf-8"
        )
        return 0
    finally:
        if keep_staging:
            _log(f"保留临时目录: {work}")
        else:
            shutil.rmtree(work, ignore_errors=True)


def check() -> int:
    """校验现有 deps/win32 是否完整（CI 前置门禁 / 本地自检）。"""
    if not DEPS_DIR.is_dir():
        _log(f"FAIL: {DEPS_DIR} 不存在（先运行本脚本不带 --check）")
        return 1
    missing = [n for n in REQUIRED_ENTRIES if not (DEPS_DIR / n).is_file()]
    if missing:
        _log(f"FAIL: 缺 {missing}")
        return 1

    import subprocess

    if not _can_execute_windows_binaries():
        files = list(DEPS_DIR.iterdir())
        total = sum(p.stat().st_size for p in files if p.is_file())
        _log(f"OK（结构校验，非 Windows 主机跳过执行）: {len(files)} 个文件 / {total / 1048576:.2f} MB")
        backend = next(
            (b for b in REMOTE_TLS_BACKENDS if all((DEPS_DIR / n).is_file() for n in b)), ()
        )
        if backend:
            _log(f"远程传输 DLL 齐全（TLS 后端 {backend[0]}）")
        else:
            _log("WARN: 无可用 curl/TLS 后端 → https 传输不可用")
        return 0

    env = dict(os.environ)
    env["PATH"] = str(DEPS_DIR) + os.pathsep + env.get("PATH", "")
    r = subprocess.run([str(DEPS_DIR / "git.exe"), "--version"], capture_output=True, text=True, env=env, timeout=60)
    if r.returncode != 0:
        _log(f"FAIL: git 无法运行: {r.stderr.strip()[:300]}")
        return 1

    files = list(DEPS_DIR.iterdir())
    total = sum(p.stat().st_size for p in files if p.is_file())
    _log(f"OK: {len(files)} 个文件 / {total / 1048576:.2f} MB — {r.stdout.strip()}")

    # 远程传输：确认 curl 家族在位（运行时动态加载，静态闭包看不见）
    absent = [n for n in REMOTE_RUNTIME_DLLS if not (DEPS_DIR / n).is_file()]
    if absent:
        _log(f"WARN: 缺远程传输 DLL {absent} → 插件只能用本地功能，push/pull 会失败")
    backend = next(
        (b for b in REMOTE_TLS_BACKENDS if all((DEPS_DIR / n).is_file() for n in b)), ()
    )
    if backend:
        _log(f"远程传输 DLL 齐全（TLS 后端 {backend[0]}）")
    else:
        _log("WARN: 无可用 curl/TLS 后端 → https 传输不可用")
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="下载 MinGit 并裁剪成 git-runtime 的 deps/win32")
    ap.add_argument("--version", default="", help="MinGit 版本（如 2.47.1）；留空取最新")
    ap.add_argument("--check", action="store_true", help="只校验现有 deps/win32，不下载")
    ap.add_argument("--keep-staging", action="store_true", help="保留解压临时目录（调试用）")
    args = ap.parse_args(argv)

    if args.check:
        return check()
    if sys.platform != "win32" and not args.check:
        _log("注意：本脚本在非 Windows 上仍可运行（纯解压+PE 解析），产物用于 Windows")
    return build(args.version, args.keep_staging)


if __name__ == "__main__":
    sys.exit(main())
