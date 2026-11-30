#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""fetch_python.py — 为 python-runtime 准备 standalone CPython + uv。

## 协议（见 tools/prepare_deps.py）

    python fetch_python.py --platform win32 --dest <plugin>/deps/win32 [--check]

## 数据源

**CPython**：``astral-sh/python-build-standalone``（uv 官方使用的同一套构建）。
三平台都有产物，命名规律：

    cpython-<版本>+<日期>-<架构>-<平台>-install_only_stripped.tar.gz

- ``install_only_stripped``：去掉调试符号，功能一致，体积约为完整版一半
  （3.14 Windows：49.1 MB → 22.6 MB）
- 不用 ``freethreaded`` 变体（无 GIL 版本，第三方兼容性差）
- 目标架构按当前 runner 自动推断（x86_64 / aarch64）

**uv**：``astral-sh/uv``（Rust 写的包管理器，单文件，三平台齐全）。

## 版本选择

- CPython 版本固定为 ``3.14``（与宿主运行时对齐，`PIP_PY_VERSION=3.14`），
  避免插件里的 ``python -m`` 调用与宿主语义有偏差
- uv 取 latest（它是独立工具，不需要与宿主对齐）

## 落地布局

全部拍平到 ``deps/<platform>/``：

    deps/win32/python.exe         ← 解释器（Windows）
    deps/win32/python3            ← 解释器（Unix）
    deps/win32/uv.exe / uv        ← 包管理器
    deps/win32/uvx.exe / uvx      ← 工具运行器（独立二进制，MCP 白名单要它）
    deps/win32/python3XX.dll      ← 运行时依赖（Windows）
    deps/win32/DLLs/、Lib/、Scripts/  ← 标准库与脚本（Windows）
    deps/win32/lib/、include/     ← Unix 下 python-build-standalone 的布局

拍平而不是保留 ``python/`` 子目录：注入 PATH 后 ``python`` 与 ``uv`` 必须
都能被直接找到。解释器自身会按 exe 所在目录找标准库（``sys.prefix`` 相对
exe 推导），拍平不影响。

## 为什么不用 uv 自举 Python

``uv python install`` 会在用户机器上下载解释器（需要联网一次），而本插件
的目标就是「安装即可用」。所以解释器预先打进包，uv 只作包管理器与工具
运行器。
"""

from __future__ import annotations

import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
import zipfile
from pathlib import Path
from typing import List, Optional, Tuple

PBS_RELEASE_API = "https://api.github.com/repos/astral-sh/python-build-standalone/releases/latest"
UV_RELEASE_API = "https://api.github.com/repos/astral-sh/uv/releases/latest"

#: 目标 CPython 主版本（与宿主 PIP_PY_VERSION 对齐）
PYTHON_SERIES = "3.14"

#: 各平台的 PBS 目标三元组片段与 uv 资产名
_PLATFORM_MATCH = {
    "win32": {
        "pbs_triple": "pc-windows-msvc",
        "uv_asset": "uv-{arch}-pc-windows-msvc.zip",
        "python_exe": "python.exe",
        "uv_exe": "uv.exe",
        "uvx_exe": "uvx.exe",
    },
    "linux": {
        "pbs_triple": "unknown-linux-gnu",
        "uv_asset": "uv-{arch}-unknown-linux-gnu.tar.gz",
        "python_exe": "python3",
        "uv_exe": "uv",
        "uvx_exe": "uvx",
    },
    "darwin": {
        "pbs_triple": "apple-darwin",
        "uv_asset": "uv-{arch}-apple-darwin.tar.gz",
        "python_exe": "python3",
        "uv_exe": "uv",
        "uvx_exe": "uvx",
    },
}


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
    print(f"[python-runtime/fetch_python] {msg}", flush=True)


def _auth_headers(accept: str = "application/vnd.github+json") -> dict:
    """构造 GitHub 请求头，带 token 时走认证。

    CI runner 出口 IP 共享，未认证 API 只有 60 次/小时，很容易撞限流。
    实测：同一次运行的 win32 job 在「准备运行环境二进制」步骤失败（该步骤
    要调两次 API），而 linux/darwin 成功（它们不调 API）。
    """
    h = {"User-Agent": "drifox-ci", "Accept": accept}
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if token:
        h["Authorization"] = f"Bearer {token}"
    return h


def _arch() -> str:
    """当前 runner 的架构名（用于匹配 PBS 与 uv 资产）。"""
    m = platform.machine().lower()
    if m in ("x86_64", "amd64"):
        return "x86_64"
    if m in ("arm64", "aarch64"):
        return "aarch64"
    raise RuntimeError(f"不支持的架构: {m}")


def _github_json(api: str) -> dict:
    req = urllib.request.Request(api, headers=_auth_headers())
    with urllib.request.urlopen(req, timeout=90) as resp:
        return json.load(resp)


def _download(url: str, dest: Path) -> None:
    _log(f"下载 {url}")
    req = urllib.request.Request(url, headers={"User-Agent": "drifox-ci"})
    with urllib.request.urlopen(req, timeout=1800) as resp, open(dest, "wb") as fh:
        total = int(resp.headers.get("Content-Length") or 0)
        done = 0
        while True:
            chunk = resp.read(1024 * 512)
            if not chunk:
                break
            fh.write(chunk)
            done += len(chunk)
            if total and done % (1024 * 1024 * 8) < 1024 * 512:
                _log(f"  {done / 1048576:.1f} / {total / 1048576:.1f} MB")
    _log(f"下载完成 {dest.stat().st_size / 1048576:.1f} MB")


def _pick_pbs_asset(platform_key: str, series: str, arch: str) -> Tuple[str, str]:
    """从 PBS release 里挑出目标平台的 install_only_stripped 资产。"""
    spec = _PLATFORM_MATCH[platform_key]
    meta = _github_json(PBS_RELEASE_API)
    _log(f"PBS release: {meta.get('tag_name')}")

    # 命名：cpython-3.14.10+20261124-<arch>-<triple>-install_only_stripped.tar.gz
    pattern = re.compile(
        rf"^cpython-{re.escape(series)}\.\d+\+\d+-{re.escape(arch)}-{re.escape(spec['pbs_triple'])}-install_only_stripped\.tar\.gz$"
    )
    candidates = [
        (str(a["name"]), str(a["browser_download_url"]), int(a.get("size") or 0))
        for a in (meta.get("assets") or [])
        if pattern.match(str(a.get("name") or ""))
    ]
    if not candidates:
        raise RuntimeError(
            f"未找到 CPython {series} / {arch} / {spec['pbs_triple']} 的 stripped 产物"
        )
    # 同一 series 只应有一个（最新 patch 版）；多个时取版本号最大的
    candidates.sort(key=lambda c: c[0], reverse=True)
    name, url, size = candidates[0]
    _log(f"选定 CPython: {name} ({size / 1048576:.1f} MB)")
    return name, url


def _pick_uv_asset(platform_key: str, arch: str) -> Tuple[str, str]:
    spec = _PLATFORM_MATCH[platform_key]
    want = spec["uv_asset"].format(arch=arch)
    meta = _github_json(UV_RELEASE_API)
    _log(f"uv release: {meta.get('tag_name')}")
    for a in meta.get("assets") or []:
        if str(a.get("name")) == want:
            size = int(a.get("size") or 0)
            _log(f"选定 uv: {want} ({size / 1048576:.1f} MB)")
            return want, str(a["browser_download_url"])
    raise RuntimeError(f"uv release 内未找到资产 {want}")


def _extract_tar_strip_top(archive: Path, dest: Path) -> None:
    """解压 tar.gz 并剥掉顶层目录（PBS 产物含 python/ 顶层）。"""
    with tarfile.open(archive, mode="r:gz") as tf:
        members = tf.getmembers()
        tops = {m.name.split("/", 1)[0] for m in members if m.name}
        strip = len(tops) == 1
        for m in members:
            rel = m.name.split("/", 1)[1] if (strip and "/" in m.name) else m.name
            if not rel:
                continue
            if not (m.isfile() or m.isdir()):
                continue  # 符号链接不落地（PBS 里有 python3 -> python3.14 的链接，
                # 但目标机重建更安全；本体文件已单独存在）
            out = dest / rel
            if m.isdir():
                out.mkdir(parents=True, exist_ok=True)
                continue
            out.parent.mkdir(parents=True, exist_ok=True)
            src = tf.extractfile(m)
            if src is None:
                continue
            with src, open(out, "wb") as fh:
                shutil.copyfileobj(src, fh)
            # 保留可执行位：bin/python3.14 与 bin/*-config 等入口必须是 755
            out.chmod(m.mode & 0o777 or 0o644)


def _extract_uv_archive(archive: Path, dest: Path, platform_key: str) -> None:
    """解压 uv 产物，把 uv 与 uvx 可执行文件拍平到 dest 根。

    uv 发布包里 ``uv`` 与 ``uvx`` 是**两个独立二进制**（uvx 约 330KB，不是
    符号链接、也不是 uv 的子命令别名）。宿主 MCP launcher 白名单里有
    ``uvx``，只装 uv 会让 ``uvx some-server`` 在干净机器上仍然找不到命令。
    """
    spec = _PLATFORM_MATCH[platform_key]
    wanted = {spec["uv_exe"], spec["uvx_exe"]}
    found: set[str] = set()

    if archive.suffix == ".zip":
        with zipfile.ZipFile(archive) as zf:
            for info in zf.infolist():
                if info.is_dir():
                    continue
                name = Path(info.filename).name
                if name not in wanted:
                    continue
                target = dest / name
                with zf.open(info) as src, open(target, "wb") as fh:
                    shutil.copyfileobj(src, fh)
                target.chmod(0o755)
                found.add(name)
    else:
        with tarfile.open(archive, mode="r:gz") as tf:
            for m in tf.getmembers():
                name = Path(m.name).name
                if not m.isfile() or name not in wanted:
                    continue
                src = tf.extractfile(m)
                if src is None:
                    continue
                target = dest / name
                with src, open(target, "wb") as fh:
                    shutil.copyfileobj(src, fh)
                target.chmod(0o755)
                found.add(name)

    missing = wanted - found
    if missing:
        raise RuntimeError(f"uv 包内未找到 {', '.join(sorted(missing))}")


def build(platform_key: str, dest: Path) -> int:
    spec = _PLATFORM_MATCH[platform_key]
    arch = _arch()
    _log(f"目标平台 {platform_key} / {arch}")

    pbs_name, pbs_url = _pick_pbs_asset(platform_key, PYTHON_SERIES, arch)
    uv_name, uv_url = _pick_uv_asset(platform_key, arch)

    work = Path(tempfile.mkdtemp(prefix="pyruntime-"))
    try:
        pbs_archive = work / pbs_name
        _download(pbs_url, pbs_archive)

        uv_archive = work / uv_name
        _download(uv_url, uv_archive)

        if dest.exists():
            shutil.rmtree(dest)
        dest.mkdir(parents=True)

        _log("解压 CPython")
        _extract_tar_strip_top(pbs_archive, dest)

        _log("解压 uv")
        _extract_uv_archive(uv_archive, dest, platform_key)

        # 布局说明：PBS 产物解压后是 python/ 顶层，剥掉后：
        #   Windows → python.exe / python3XX.dll / Lib/ / DLLs/ 全在 dest 根
        #   Unix    → bin/python3.14 + lib/python3.14/ 保留两级结构
        # Unix 不拍平：解释器按 exe 相对路径推导 sys.prefix，把 python3 从
        # bin/ 挪到根会找不到 lib/python3.14。插件注入 PATH 时同时加 bin/
        # 与插件根，两条路径各取所需（见 tools/python_runtime.py:_inject_dirs）。
        total = sum(p.stat().st_size for p in dest.rglob("*") if p.is_file())
        _log(f"写入 → {dest}（{total / 1048576:.2f} MB）")

        (dest / "PYTHON_VERSION.txt").write_text(
            f"cpython={pbs_name}\nuv={uv_name}\nplatform={platform_key}\narch={arch}\n",
            encoding="utf-8",
        )

        # 符号链接重建（tar 解压时跳过了链接，这里补 python3 -> python3.14）
        _ensure_python_symlink(dest, platform_key)
        return 0
    finally:
        shutil.rmtree(work, ignore_errors=True)


def _ensure_python_symlink(dest: Path, platform_key: str) -> None:
    """确保 ``python3`` 能找到真实解释器（Unix）。"""
    if platform_key == "win32":
        return
    bin_dir = dest / "bin"
    real = None
    for cand in sorted(bin_dir.glob("python3.*")):
        # 只认 python3.<数字>；python3.14-config / python3.14-dbg 等工具
        # 脚本不是解释器本体，按名字排序会排在后面把本体顶掉
        if cand.is_file() and re.fullmatch(r"python3\.\d+", cand.name):
            real = cand
    if real is None:
        return
    alias = dest / "python3"
    try:
        if alias.exists() or alias.is_symlink():
            alias.unlink()
        alias.write_text(f'#!/bin/sh\nexec "$(dirname "$0")/bin/{real.name}" "$@"\n', encoding="utf-8")
        alias.chmod(0o755)
        _log(f"生成 python3 转发脚本 → bin/{real.name}")
    except OSError as e:
        _log(f"生成 python3 转发失败: {e}")


def check(dest: Path, platform_key: str) -> int:
    spec = _PLATFORM_MATCH[platform_key]
    if not dest.is_dir():
        _log(f"FAIL: {dest} 不存在")
        return 1

    py = dest / spec["python_exe"]
    uv = dest / spec["uv_exe"]
    uvx = dest / spec["uvx_exe"]
    ok = True
    if not py.is_file():
        _log(f"FAIL: 缺解释器 {py}")
        ok = False
    if not uv.is_file():
        _log(f"FAIL: 缺 uv {uv}")
        ok = False
    if not uvx.is_file():
        _log(f"FAIL: 缺 uvx {uvx}（MCP 白名单里的 uvx 启动器需要）")
        ok = False
    if not ok:
        return 1

    files = [p for p in dest.rglob("*") if p.is_file()]
    total = sum(p.stat().st_size for p in files)
    _log(f"结构 OK: {len(files)} 个文件 / {total / 1048576:.2f} MB")

    cur = {"win32": "win32", "darwin": "darwin"}.get(sys.platform, "linux")
    if platform_key != cur:
        _log(f"当前主机非 {platform_key}，跳过可执行自检")
        return 0

    env = dict(os.environ)
    paths = [str(dest / "bin"), str(dest)]
    for var in ("LD_LIBRARY_PATH", "DYLD_LIBRARY_PATH"):
        if "LIBRARY_PATH" in var:
            env[var] = os.pathsep.join(paths + [env.get(var, "")]).strip(os.pathsep)
    env["PATH"] = os.pathsep.join(paths + [env.get("PATH", "")])

    r = subprocess.run([str(py), "--version"], capture_output=True, text=True, env=env, timeout=60)
    if r.returncode != 0:
        _log(f"FAIL: Python 无法运行: {(r.stderr or r.stdout).strip()[:300]}")
        return 1
    _log(f"Python 自检通过: {(r.stdout or '').strip()}")

    r = subprocess.run(
        [str(uv), "--version"], capture_output=True, text=True, env=env, timeout=60
    )
    if r.returncode != 0:
        _log(f"FAIL: uv 无法运行: {(r.stderr or r.stdout).strip()[:300]}")
        return 1
    _log(f"uv 自检通过: {(r.stdout or '').strip()}")

    r = subprocess.run(
        [str(uvx), "--version"], capture_output=True, text=True, env=env, timeout=60
    )
    if r.returncode != 0:
        _log(f"FAIL: uvx 无法运行: {(r.stderr or r.stdout).strip()[:300]}")
        return 1
    _log(f"uvx 自检通过: {(r.stdout or '').strip()}")

    # 标准库完整性：跑一个真实 import，防「解释器能启动但 stdlib 缺」
    r = subprocess.run(
        [str(py), "-c", "import json,ssl,sqlite3,urllib.request; print('stdlib ok')"],
        capture_output=True,
        text=True,
        env=env,
        timeout=120,
    )
    if r.returncode != 0:
        _log(f"FAIL: 标准库不完整: {(r.stderr or r.stdout).strip()[:400]}")
        return 1
    _log("标准库自检通过（json/ssl/sqlite3/urllib）")
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    import argparse

    ap = argparse.ArgumentParser(description="准备 standalone CPython + uv")
    ap.add_argument("--platform", required=True, choices=list(_PLATFORM_MATCH))
    ap.add_argument("--dest", required=True, help="产物目录（<plugin>/deps/<platform>）")
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args(argv)

    dest = Path(args.dest)
    if args.check:
        return check(dest, args.platform)
    try:
        return build(args.platform, dest)
    except Exception as e:  # noqa: BLE001 - CI 要看到明确失败原因
        _log(f"失败: {e}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
