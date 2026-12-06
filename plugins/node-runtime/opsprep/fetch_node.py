#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""fetch_node.py — 为 node-runtime 准备 Node.js 运行时（node + npm + npx）。

## 协议（见 tools/prepare_deps.py）
    python fetch_node.py --platform win32 --dest <plugin>/deps/win32 [--check]

## 数据源
Node.js 官方发行版：``https://nodejs.org/dist/index.json`` 取最新 LTS
（带 ``lts`` 字段的最新一条），资产从 ``https://nodejs.org/dist/v<ver>/`` 下载。
三个平台都有官方产物，命名规律：
    node-v<ver>-win-x64.zip
    node-v<ver>-darwin-arm64.tar.gz
    node-v<ver>-linux-x64.tar.xz

## 为什么保留官方目录结构

Windows 的 ``npm.cmd`` / ``npx.cmd`` 用 ``%~dp0`` 找同级的 ``node.exe`` 与
``node_modules/npm/bin/*-cli.js``；Unix 的 ``bin/npm`` 官方是指向
``../lib/node_modules/npm/bin/npm-cli.js`` 的符号链接。任何拍平或重排都会
让 npm/npx 找不到自己，所以整棵目录原样保留，只删无用文件。

## 裁剪

- Unix：删 ``include/``（C++ 头文件，64 MB）与 ``share/``（文档）
- Windows：删 ``CHANGELOG.md`` / ``README.md`` / ``install_tools.bat`` /
  ``nodevars.bat``（官方 Windows 包不含 include/share）
- Unix：``strip`` node 二进制（macOS 上必须 ``codesign --force -s -`` 重签，
  否则 Gatekeeper 直接 SIGKILL；strip 后试跑失败会回滚未裁剪版本）
- Windows：``node.exe`` 不 strip（PE 无对应工具，官方已是 release 构建）

## 体积（v26.13.1 实测）

| 平台 | 官方包 | 裁剪后 |
| --- | --- | --- |
| Windows x64 | 41 MB (zip) | 预估 ~30 MB |
| macOS arm64 | 58 MB (tar.gz) | 预估 ~50 MB（strip 后） |
| Linux x64 | 34 MB (tar.xz) | 预估 ~30 MB（strip 后） |

## 落地布局

    Windows: deps/win32/node.exe + npm.cmd + npx.cmd + node_modules/npm/
    Unix:    deps/<plat>/bin/node + bin/npm + bin/npx + lib/node_modules/npm/

Unix 的 ``bin/npm``、``bin/npx`` 在 tar 里是符号链接（解压时跳过），本脚本
重建成 sh 转发脚本，显式用同目录的 ``node`` 执行 cli.js，不依赖 PATH。
"""
from __future__ import annotations

import json
import os
import platform
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
import zipfile
from pathlib import Path
from typing import Tuple

NODE_INDEX_URL = "https://nodejs.org/dist/index.json"
NODE_DIST_BASE = "https://nodejs.org/dist"

#: 各平台的资产名模板与可执行文件名
_PLATFORM_MATCH = {
    "win32": {
        "asset": "node-v{ver}-win-{arch}.zip",
        "ext": ".zip",
        "node_exe": "node.exe",
        "npm_exe": "npm.cmd",
        "npx_exe": "npx.cmd",
    },
    "darwin": {
        "asset": "node-v{ver}-darwin-{arch}.tar.gz",
        "ext": ".tar.gz",
        "node_exe": "bin/node",
        "npm_exe": "bin/npm",
        "npx_exe": "bin/npx",
    },
    "linux": {
        "asset": "node-v{ver}-linux-{arch}.tar.xz",
        "ext": ".tar.xz",
        "node_exe": "bin/node",
        "npm_exe": "bin/npm",
        "npx_exe": "bin/npx",
    },
}

#: Node 官方资产用的架构名
_ARCH_NAME = {"x86_64": "x64", "aarch64": "arm64"}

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
    print(f"[node-runtime/fetch_node] {msg}", flush=True)


def _arch() -> str:
    """当前 runner 的架构名（用于匹配 Node 官方资产）。"""
    m = platform.machine().lower()
    if m in ("x86_64", "amd64"):
        return "x86_64"
    if m in ("arm64", "aarch64"):
        return "aarch64"
    raise RuntimeError(f"不支持的架构: {m}")


def _pick_lts() -> str:
    """从官方 index.json 取最新 LTS 版本号（不带 v 前缀）。"""
    req = urllib.request.Request(NODE_INDEX_URL, headers={"User-Agent": "drifox-ci"})
    with urllib.request.urlopen(req, timeout=90) as resp:
        entries = json.load(resp)
    for entry in entries:
        if entry.get("lts"):
            ver = str(entry["version"]).lstrip("v")
            _log(f"最新 LTS: v{ver} ({entry.get('lts')})")
            return ver
    raise RuntimeError("index.json 里没有找到 LTS 版本")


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


def _strip_top(name: str, tops: set[str]) -> str:
    """剥掉唯一的顶层目录前缀。"""
    if len(tops) != 1:
        return name
    top = next(iter(tops))
    if name == top:
        return ""
    if name.startswith(top + "/"):
        return name[len(top) + 1 :]
    return name


def _extract_zip(archive: Path, dest: Path) -> None:
    with zipfile.ZipFile(archive) as zf:
        names = [i.filename for i in zf.infolist() if i.filename]
        tops = {n.split("/", 1)[0] for n in names if n}
        for info in zf.infolist():
            if info.is_dir():
                continue
            rel = _strip_top(info.filename, tops)
            if not rel:
                continue
            out = dest / rel
            out.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(info) as src, open(out, "wb") as fh:
                shutil.copyfileobj(src, fh)


def _extract_tar(archive: Path, dest: Path) -> None:
    with tarfile.open(archive, mode="r:*") as tf:
        members = tf.getmembers()
        tops = {m.name.split("/", 1)[0] for m in members if m.name}
        for m in members:
            rel = _strip_top(m.name, tops)
            if not rel:
                continue
            if not (m.isfile() or m.isdir()):
                continue  # 符号链接不落地：bin/npm、bin/npx 由 _rebuild_unix_shims 重建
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
            # 保留可执行位：node 必须是 755 才能被 strip 与自检执行
            out.chmod(m.mode & 0o777 or 0o644)


def _prune(dest: Path, platform_key: str) -> None:
    """删掉与运行无关的文件。"""
    if platform_key == "win32":
        for name in ("CHANGELOG.md", "README.md", "install_tools.bat", "nodevars.bat"):
            p = dest / name
            if p.is_file():
                p.unlink()
        return
    for name in ("include", "share", "CHANGELOG.md", "README.md"):
        p = dest / name
        if p.is_dir():
            shutil.rmtree(p, ignore_errors=True)
        elif p.is_file():
            p.unlink()


def _strip_node(dest: Path, platform_key: str) -> None:
    """Unix 上 strip node 二进制；macOS 必须重签名，失败回滚。"""
    if platform_key == "win32":
        return
    cur = {"win32": "win32", "darwin": "darwin"}.get(sys.platform, "linux")
    if platform_key != cur:
        _log(f"当前主机非 {platform_key}，跳过 strip（交叉构建保留未裁剪二进制）")
        return
    node = dest / "bin" / "node"
    if not node.is_file():
        return
    before = node.stat().st_size
    backup = node.with_name("node.unstripped")
    shutil.copy2(node, backup)
    try:
        subprocess.run(["strip", str(node)], check=True, capture_output=True, timeout=300)
        if platform_key == "darwin":
            # strip 会破坏代码签名，未重签的二进制会被 Gatekeeper SIGKILL
            subprocess.run(
                ["codesign", "--force", "-s", "-", str(node)],
                check=True,
                capture_output=True,
                timeout=120,
            )
        r = subprocess.run([str(node), "--version"], capture_output=True, timeout=60)
        if r.returncode != 0:
            raise RuntimeError((r.stderr or r.stdout).decode("utf-8", "replace")[:300])
        after = node.stat().st_size
        _log(f"strip 完成: {before / 1048576:.1f} → {after / 1048576:.1f} MB")
        backup.unlink()
    except Exception as e:  # noqa: BLE001
        _log(f"strip 失败，回滚未裁剪版本: {e}")
        if backup.is_file():
            shutil.move(str(backup), str(node))


def _rebuild_unix_shims(dest: Path, platform_key: str) -> None:
    """重建 bin/npm、bin/npx 转发脚本（tar 里的符号链接被跳过）。"""
    if platform_key == "win32":
        return
    bin_dir = dest / "bin"
    for name, cli in (("npm", "npm-cli.js"), ("npx", "npx-cli.js")):
        target = bin_dir / name
        if target.is_symlink() or target.exists():
            target.unlink()
        target.write_text(
            "#!/bin/sh\n"
            'here="$(cd "$(dirname "$0")" && pwd)"\n'
            f'exec "$here/node" "$here/../lib/node_modules/npm/bin/{cli}" "$@"\n',
            encoding="utf-8",
        )
        target.chmod(0o755)
        _log(f"重建 bin/{name} 转发脚本")


def build(platform_key: str, dest: Path) -> int:
    spec = _PLATFORM_MATCH[platform_key]
    arch = _ARCH_NAME[_arch()]
    ver = _pick_lts()
    asset = spec["asset"].format(ver=ver, arch=arch)
    url = f"{NODE_DIST_BASE}/v{ver}/{asset}"

    work = Path(tempfile.mkdtemp(prefix="noderuntime-"))
    try:
        archive = work / asset
        _download(url, archive)
        if dest.exists():
            shutil.rmtree(dest)
        dest.mkdir(parents=True)

        _log("解压 Node.js")
        if spec["ext"] == ".zip":
            _extract_zip(archive, dest)
        else:
            _extract_tar(archive, dest)

        _log("裁剪文档与头文件")
        _prune(dest, platform_key)
        _strip_node(dest, platform_key)
        _rebuild_unix_shims(dest, platform_key)

        total = sum(p.stat().st_size for p in dest.rglob("*") if p.is_file())
        _log(f"写入 → {dest}（{total / 1048576:.2f} MB）")
        (dest / "NODE_VERSION.txt").write_text(
            f"node=v{ver}\nasset={asset}\nplatform={platform_key}\narch={arch}\n",
            encoding="utf-8",
        )
        return 0
    finally:
        shutil.rmtree(work, ignore_errors=True)


def _run(exe: Path, args: list[str], env: dict | None = None) -> subprocess.CompletedProcess:
    """Windows 上 .cmd 必须经 cmd /c，否则 CreateProcess 报 WinError 193。"""
    if sys.platform == "win32" and str(exe).lower().endswith((".cmd", ".bat")):
        return subprocess.run(
            ["cmd", "/c", str(exe), *args], capture_output=True, timeout=120, env=env
        )
    return subprocess.run([str(exe), *args], capture_output=True, timeout=120, env=env)


def check(dest: Path, platform_key: str) -> int:
    spec = _PLATFORM_MATCH[platform_key]
    if not dest.is_dir():
        _log(f"FAIL: {dest} 不存在")
        return 1

    required = {
        "node": dest / spec["node_exe"],
        "npm": dest / spec["npm_exe"],
        "npx": dest / spec["npx_exe"],
    }
    # Windows 的 npm 在根 node_modules/，Unix 在 lib/node_modules/
    npm_root = dest / ("node_modules" if platform_key == "win32" else "lib/node_modules")
    required["npm-cli.js"] = npm_root / "npm" / "bin" / "npm-cli.js"
    required["npx-cli.js"] = npm_root / "npm" / "bin" / "npx-cli.js"
    ok = True
    for label, p in required.items():
        if not p.is_file():
            _log(f"FAIL: 缺 {label} {p}")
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
    bin_dir = dest if platform_key == "win32" else dest / "bin"
    env["PATH"] = os.pathsep.join([str(bin_dir), env.get("PATH", "")])

    for label, exe in (
        ("node", required["node"]),
        ("npm", required["npm"]),
        ("npx", required["npx"]),
    ):
        r = _run(exe, ["--version"], env=env)
        if r.returncode != 0:
            out = (r.stderr or r.stdout).decode("utf-8", "replace").strip()[:300]
            _log(f"FAIL: {label} 无法运行: {out}")
            return 1
        _log(f"{label} 自检通过: {(r.stdout or b'').decode('utf-8', 'replace').strip()}")

    # 真跑一次 npx 的解析路径（不联网）：npx --version 已覆盖 cli 加载
    return 0


def main(argv: list[str]) -> int:
    import argparse

    ap = argparse.ArgumentParser()
    ap.add_argument("--platform", required=True, choices=sorted(_PLATFORM_MATCH))
    ap.add_argument("--dest", required=True)
    ap.add_argument("--check", action="store_true")
    ns = ap.parse_args(argv)
    dest = Path(ns.dest).resolve()
    if ns.check:
        return check(dest, ns.platform)
    return build(ns.platform, dest)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
