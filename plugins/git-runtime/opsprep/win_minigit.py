#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""win_minigit.py — 为 git-runtime 准备 Windows 版 git（MinGit 裁剪）。

## 协议（见 tools/prepare_deps.py）

    python win_minigit.py --platform win32 --dest <plugin>/deps/win32 [--version 2.56.1]
    python win_minigit.py --platform win32 --dest <plugin>/deps/win32 --check

## 为什么需要裁剪

官方 MinGit 压缩包 38 MB，含 tcl/tk、perl 脚本、文档、翻译，以及桌面端完全
用不到的服务端工具（git-daemon / git-http-backend / scalar / git-lfs）。
裁剪后 19.5 MB 解压 / 9.13 MB tarball，覆盖本地全部操作 + HTTPS 传输。

## 保留什么

- `git.exe`：主入口。官方包里它与 `git-upload-pack.exe` / `git-receive-pack.exe`
  / `git-upload-archive.exe` 是**硬链接**同一 inode。这里只留 `git.exe` 本体，
  上传/接收由 git 内部 fork 自身完成。
- `git-remote-https.exe`：HTTPS 远程 helper（push/pull/clone 走 https 必需）
- DLL 闭包：用 PE 导入表递归解析。

## 一个必踩的坑（本脚本存在的核心理由）

`git-remote-https.exe` 的 `libcurl` 是**运行时用 `LoadLibraryExW` 动态加载**的，
不在 PE 导入表里。纯静态闭包只解析出 7 个文件（8.7 MB），`git --version` 正常，
但一执行 push/pull 就报 `failed to load library 'libcurl-4.dll'`。

两道防线：

1. `REMOTE_RUNTIME_DLLS` 显式列出运行时加载项（curl 家族 / IDN / SSH / HTTP2）
2. `REMOTE_TLS_BACKENDS` 二选一校验 TLS 后端，任一组合完整才算通过

外加自检真跑一次 `git ls-remote`：出现 `failed to load library` 一律失败。
"""

from __future__ import annotations

import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

MINIGIT_RELEASE_API = "https://api.github.com/repos/git-for-windows/git/releases/latest"

#: 系统 DLL 判定：这些目录里有的就算系统提供，不打进包
_SYSTEM_DIRS = {
    os.path.normcase(os.path.join(os.environ.get("WINDIR", r"C:\Windows"), d))
    for d in ("System32", "SysWOW64", "System")
}

#: 能否真去 System32 探查。Linux runner 上构建 Windows 产物时读不到，
#: 此时按「MinGit 自包含」反推：目录内找不到的只能是系统提供。
_CAN_PROBE_SYSTEM_DLLS = sys.platform == "win32"

#: 运行时通过 LoadLibraryExW 动态加载的依赖（PE 导入表里看不到）
REMOTE_RUNTIME_DLLS = (
    "libzstd.dll",
    "libbrotlidec.dll",
    "libbrotlicommon.dll",
    "libidn2-0.dll",
    "libunistring-5.dll",
    "libpsl-5.dll",
    "libssh2-1.dll",
    "libnghttp2-14.dll",
)

#: curl 本体与 TLS 后端二选一
REMOTE_TLS_BACKENDS = (
    ("libcurl-4.dll",),
    ("libcurl-openssl-4.dll", "libssl-3-x64.dll", "libcrypto-3-x64.dll"),
)

#: 必须存在的入口
REQUIRED_ENTRIES = ("git.exe", "git-remote-https.exe")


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
    print(f"[git-runtime/win_minigit] {msg}", flush=True)


# ── PE 导入表 ──────────────────────────────────────────────────────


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

    三类判据，按先后：

    1. **API Set 虚拟名**：``api-ms-win-*`` / ``ext-ms-win-*`` 是 Windows 的
       API Set，磁盘上不存在实体文件，由加载器在运行时映射到真实实现
       （如 ``ucrtbase.dll``）。必须无条件视为系统提供，否则闭包解析会把
       它们当成缺失依赖（实测 UCRT 会报 13 个 ``api-ms-win-crt-*``）。
    2. **Windows 本机**：直接看 System32 里有没有实体文件。
    3. **非 Windows 主机**（在 Linux 上构建 Windows 产物）：读不到 System32，
       按「MinGit 自包含」反推——目录内找不到的只能是系统提供。兜底靠
       ``REMOTE_TLS_BACKENDS`` 硬校验，不依赖目录探测。
    """
    low = name.lower()
    if low.startswith(("api-ms-win-", "ext-ms-win-")):
        return True
    if _CAN_PROBE_SYSTEM_DLLS:
        return any(os.path.isfile(os.path.join(d, name)) for d in _SYSTEM_DIRS)
    return True


def _search_dirs(root: Path) -> List[Path]:
    """MinGit 内可能的文件搜索目录。

    布局随版本变化，实测两代：

    - MinGit 2.56.1：顶层是 ``cmd/`` + ``ucrt64/`` + ``usr/``
      （git.exe 在 ``cmd/git.exe`` 与 ``ucrt64/bin/git.exe``，
      工具链在 ``ucrt64/bin``、``ucrt64/libexec/git-core``）
    - 旧版（2.4x 及更早）：``mingw64/`` 代替 ``ucrt64/``

    ``cmd/`` 里的 git.exe 是转发到 ucrt64 的薄壳，DLL 闭包仍在 ucrt64 下，
    所以目录顺序把 ucrt64 放前面，cmd 作为兜底入口。
    """
    return [
        root / "ucrt64" / "bin",
        root / "ucrt64" / "libexec" / "git-core",
        root / "ucrt64" / "lib",
        root / "mingw64" / "bin",
        root / "mingw64" / "libexec" / "git-core",
        root / "mingw64" / "lib",
        root / "usr" / "bin",
        root / "cmd",
        root / "bin",
    ]


def _find_entry(root: Path, name: str, preferred: Tuple[str, ...] = ()) -> Optional[Path]:
    """定位入口可执行文件。按 preferred 布局优先，其次全目录搜索。

    MinGit 的 ``cmd/git.exe`` 与 ``ucrt64/bin/git.exe`` 是不同文件
    （前者是转发壳），优先取真实实现那一份。
    """
    for sub in preferred:
        p = root / sub / name
        if p.is_file():
            return p
    return _locate(root, name)


def _locate(root: Path, name: str) -> Optional[Path]:
    for d in _search_dirs(root):
        p = d / name
        if p.is_file():
            return p
    return None


def resolve_closure(root: Path, entries: List[Path]) -> Tuple[Dict[str, Path], Set[str]]:
    """递归解析 DLL 闭包。Returns: ({小写名: 路径}, {未解析的非系统 DLL})"""
    dirs = _search_dirs(root)

    def resolve(dll: str) -> Optional[Path]:
        for d in dirs:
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


def _auth_headers(accept: str = "application/vnd.github+json") -> dict:
    """构造 GitHub 请求头，带 token 时走认证。

    CI runner 出口 IP 共享，未认证 API 只有 60 次/小时，很容易撞限流
    （同一次运行里 linux/darwin 不调 API 就成功，win32 要调两次 API 就失败）。
    """
    h = {"User-Agent": "drifox-ci", "Accept": accept}
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if token:
        h["Authorization"] = f"Bearer {token}"
    return h


def _find_asset(version: str) -> Tuple[str, str, int]:
    if version:
        api = f"https://api.github.com/repos/git-for-windows/git/releases/tags/v{version}.windows.1"
    else:
        api = MINIGIT_RELEASE_API
    req = urllib.request.Request(api, headers=_auth_headers())
    with urllib.request.urlopen(req, timeout=60) as resp:
        meta = json.load(resp)
    for asset in meta.get("assets") or []:
        name = str(asset.get("name") or "")
        # 排除 busybox 变体：依赖布局不同
        if name.startswith("MinGit-") and "64-bit.zip" in name and "busybox" not in name:
            return name, str(asset["browser_download_url"]), int(asset.get("size") or 0)
    raise RuntimeError(f"未找到 64 位 MinGit（release={meta.get('tag_name')}）")


def _download(url: str, dest: Path) -> None:
    _log(f"下载 {url}")
    req = urllib.request.Request(url, headers={"User-Agent": "drifox-ci"})
    with urllib.request.urlopen(req, timeout=900) as resp, open(dest, "wb") as fh:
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


def build(dest: Path, version: str) -> int:
    name, url, size = _find_asset(version)
    _log(f"目标资产 {name} ({size / 1048576:.1f} MB)")

    work = Path(tempfile.mkdtemp(prefix="mingit-"))
    try:
        archive = work / name
        _download(url, archive)

        extracted = work / "extracted"
        _log("解压中")
        with zipfile.ZipFile(archive) as zf:
            zf.extractall(extracted)

        # 入口定位：兼容两代 MinGit 布局
        #   2.56.1 → ucrt64/bin/git.exe（cmd/git.exe 是转发壳）
        #   旧版   → mingw64/bin/git.exe
        preferred = ("ucrt64/bin", "mingw64/bin", "cmd", "bin")
        git_exe = _find_entry(extracted, "git.exe", preferred)
        if git_exe is None:
            tops = sorted({p.name for p in extracted.iterdir() if p.is_dir()})
            raise RuntimeError(
                f"MinGit 内未找到 git.exe（顶层目录: {tops}）"
            )
        _log(f"入口: {git_exe.relative_to(extracted)}")

        entries: List[Path] = [git_exe]
        helper = _find_entry(
            extracted,
            "git-remote-https.exe",
            ("ucrt64/libexec/git-core", "mingw64/libexec/git-core", "ucrt64/bin", "mingw64/bin", "cmd", "bin"),
        )
        if helper is None:
            raise RuntimeError("MinGit 内未找到 git-remote-https.exe")
        entries.append(helper)
        _log(f"remote helper: {helper.relative_to(extracted)}")

        _log("解析 DLL 依赖闭包")
        found, missing = resolve_closure(extracted, entries)

        # 补齐运行时动态加载的依赖
        extra: List[Path] = []
        for dll in REMOTE_RUNTIME_DLLS:
            if dll.lower() in found:
                continue
            p = _locate(extracted, dll)
            if p is None:
                _log(f"  警告：未找到 {dll}（对应传输能力可能不可用）")
                continue
            extra.append(p)

        backend: Tuple[str, ...] = ()
        for combo in REMOTE_TLS_BACKENDS:
            if all(_locate(extracted, n) is not None for n in combo):
                backend = combo
                break
        if not backend:
            raise RuntimeError(
                "未找到可用的 curl/TLS 后端（任一组合都不完整）："
                + " | ".join(str(b) for b in REMOTE_TLS_BACKENDS)
            )
        _log(f"  选定 TLS 后端: {backend}")
        for dll in backend:
            if dll.lower() in found:
                continue
            p = _locate(extracted, dll)
            if p is not None:
                extra.append(p)

        if extra:
            extra_found, extra_missing = resolve_closure(extracted, extra)
            found.update(extra_found)
            missing |= extra_missing
            _log(f"  补齐远程运行时依赖 {len(extra_found)} 个文件")

        if missing:
            raise RuntimeError(f"依赖闭包不完整，缺: {sorted(missing)}")

        if dest.exists():
            shutil.rmtree(dest)
        dest.mkdir(parents=True)

        total = 0
        for src in sorted(found.values(), key=lambda p: p.name):
            out = dest / src.name
            shutil.copy2(src, out)
            total += out.stat().st_size
        _log(f"写入 {len(found)} 个文件 → {dest}（{total / 1048576:.2f} MB）")

        for req in REQUIRED_ENTRIES:
            if not (dest / req).is_file():
                raise RuntimeError(f"裁剪结果缺入口: {req}")

        # 记录来源版本，便于排查「用户报的是不是版本太老」
        (dest / "GIT_VERSION.txt").write_text(f"{name}\nsource={url}\n", encoding="utf-8")
        return 0
    finally:
        shutil.rmtree(work, ignore_errors=True)


def check(dest: Path) -> int:
    if not dest.is_dir():
        _log(f"FAIL: {dest} 不存在")
        return 1
    for req in REQUIRED_ENTRIES:
        if not (dest / req).is_file():
            _log(f"FAIL: 缺 {req}")
            return 1

    files = [p for p in dest.rglob("*") if p.is_file()]
    total = sum(p.stat().st_size for p in files)
    _log(f"结构 OK: {len(files)} 个文件 / {total / 1048576:.2f} MB")

    absent = [n for n in REMOTE_RUNTIME_DLLS if not (dest / n).is_file()]
    if absent:
        _log(f"FAIL: 缺远程传输 DLL {absent}（push/pull 会失败）")
        return 1
    backend = next((b for b in REMOTE_TLS_BACKENDS if all((dest / n).is_file() for n in b)), ())
    if not backend:
        _log("FAIL: 无可用 curl/TLS 后端（https 传输不可用）")
        return 1
    _log(f"远程传输齐全（TLS 后端 {backend[0]}）")

    if sys.platform != "win32":
        _log("当前主机非 Windows，跳过可执行自检")
        return 0

    env = dict(os.environ)
    env["PATH"] = str(dest) + os.pathsep + env.get("PATH", "")
    r = subprocess.run(
        [str(dest / "git.exe"), "--version"], capture_output=True, text=True, env=env, timeout=60
    )
    if r.returncode != 0:
        _log(f"FAIL: git 无法运行: {(r.stderr or r.stdout).strip()[:300]}")
        return 1
    _log(f"自检通过: {(r.stdout or '').strip()}")

    # 远程传输自检：会真正加载 libcurl，暴露静态解析漏掉的运行时依赖
    probe = subprocess.run(
        [str(dest / "git.exe"), "ls-remote", "https://github.com/git/git", "HEAD"],
        capture_output=True,
        text=True,
        env=env,
        timeout=300,
    )
    blob = f"{probe.stdout}\n{probe.stderr}"
    if "failed to load library" in blob or "not a git command" in blob:
        _log(f"FAIL: 远程传输依赖缺失: {blob.strip()[:400]}")
        return 1
    if probe.returncode == 0:
        _log("https 传输自检通过")
    else:
        _log("https 传输自检未连通（网络受限，依赖已就位则不算失败）")
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    import argparse

    ap = argparse.ArgumentParser(description="准备 Windows 版 git（MinGit 裁剪）")
    ap.add_argument("--platform", default="win32")
    ap.add_argument("--dest", required=True, help="产物目录（<plugin>/deps/win32）")
    ap.add_argument("--version", default="", help="MinGit 版本，留空取最新")
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args(argv)

    if args.platform != "win32":
        _log(f"本脚本只产出 win32，收到 {args.platform}")
        return 2

    dest = Path(args.dest)
    if args.check:
        return check(dest)
    try:
        return build(dest, args.version)
    except Exception as e:  # noqa: BLE001 - CI 要看到明确失败原因
        _log(f"失败: {e}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
