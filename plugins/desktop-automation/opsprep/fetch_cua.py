#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""fetch_cua.py — 为 desktop-automation 准备 cua-driver 二进制。

## 协议（见 tools/prepare_deps.py）

    python fetch_cua.py --platform win32 --dest <plugin>/deps/win32 [--version 0.73.0]
    python fetch_cua.py --platform linux --dest <plugin>/deps/linux
    python fetch_cua.py --platform darwin --dest <plugin>/deps/darwin
    python fetch_cua.py --platform win32 --dest <plugin>/deps/win32 --check

三个平台用同一个脚本，靠 --platform 选资产名。CI 的三平台矩阵各自调用一次，
产物落 plugins/desktop-automation/deps/<platform>/（被 .gitignore 忽略）。

## 为什么从 GitHub Releases 拉

cua-driver 是 Rust 静态链接产物，单文件自包含（Windows 侧约 38 MB，另带
DLL 闭包）。源码编译需要 Rust 工具链 + 各平台原生依赖（Windows 要 MSVC，
Linux 要 libxkbcommon / X11 头文件，macOS 要 Xcode），CI 里现搭成本远高于
直接取官方发布物。官方每版都附 checksums.txt，用它做完整性校验。

## 资产名（v0.73.0 实测）

    windows-x86_64.zip            cua-driver.exe + DLL
    windows-arm64.zip
    linux-x86_64.tar.gz
    linux-arm64.tar.gz
    darwin-universal.tar.gz       x86_64 + arm64 通用二进制
    darwin-x86_64.tar.gz
    darwin-arm64.tar.gz

mac 默认取 universal（一份覆盖两种架构），Windows/Linux 按 runner 架构选。

## 校验

checksums.txt 与资产同 release 发布。下载后逐个比对 sha256，不符即失败——
不做「跳过校验继续装」，那等于把供应链风险直接放行。
"""

from __future__ import annotations

import hashlib
import json
import os
import platform
import shutil
import sys
import tarfile
import tempfile
import urllib.request
import zipfile
from pathlib import Path
from typing import List, Optional, Tuple

RELEASE_BASE = "https://github.com/trycua/cua/releases/download/cua-driver-rs-v{version}"
LATEST_API = "https://api.github.com/repos/trycua/cua/releases"

#: 默认锁定版本。留空则查最新 release。
#: 锁定而非跟随最新：驱动的工具 schema 会随版本演进，插件适配层按某个版本
#: 写死的行为，换个大版本可能就不成立。升级时先本地跑一遍 --check 再改这里。
DEFAULT_VERSION = "0.73.0"

#: 各平台候选资产，按优先级排列（第一个能下到的即用）
ASSETS = {
    "win32": ["windows-x86_64.zip", "windows-arm64.zip"],
    "linux": ["linux-x86_64.tar.gz", "linux-arm64.tar.gz"],
    "darwin": ["darwin-universal.tar.gz", "darwin-arm64.tar.gz", "darwin-x86_64.tar.gz"],
}

#: 解包后必须存在的可执行文件（相对 deps/<platform>）
REQUIRED_BIN = {
    "win32": "cua-driver.exe",
    "linux": "cua-driver",
    "darwin": "cua-driver",
}

USER_AGENT = "drifox-desktop-automation-opsprep/1.0"

#: 先把 stdout 切到 UTF-8：Windows runner（cp1252 / gbk）与重定向管道下
#: 都可能不是 UTF-8，日志里的中文会直接崩。reconfigure 在 3.7+ 可用；
#: 失败不致命，_log 里还有逐条兼容。
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
    sys.stderr.reconfigure(encoding="utf-8", errors="backslashreplace")
except Exception:  # noqa: BLE001
    pass


def _log(msg: str) -> None:
    """输出日志。CI 的 Windows runner 默认 stdout 编码是 cp1252，直接 print
    中文会抛 UnicodeEncodeError——而它恰好发生在异常处理里，会把真实错误
    掩盖成「退出码 1」。这里先尝试把当前流切到 UTF-8，切不动就转义输出，
    保证日志永远写得出去。"""
    text = f"[fetch_cua] {msg}"
    try:
        print(text, flush=True)
    except UnicodeEncodeError:
        enc = (getattr(sys.stdout, "encoding", None) or "ascii")
        try:
            print(text.encode(enc, "backslashreplace").decode(enc, "replace"), flush=True)
        except Exception:  # noqa: BLE001
            pass
    except Exception:  # noqa: BLE001 - 日志永远不能阻断主流程
        pass


def _headers() -> dict:
    """请求头。CI 里带 GITHUB_TOKEN：未认证 API 限 60 次/小时，共享 runner
    IP 极易被限流（实测 win32 构建因此拿不到 checksums.txt 而失败）。"""
    h = {"User-Agent": USER_AGENT}
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    if token:
        h["Authorization"] = f"Bearer {token}"
    return h


def _http_get(url: str, timeout: int = 120) -> bytes:
    req = urllib.request.Request(url, headers=_headers())
    with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 - 固定可信域名
        return resp.read()


def _download(url: str, dest: Path, timeout: int = 900) -> None:
    _log(f"下载 {url}")
    req = urllib.request.Request(url, headers=_headers())
    with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310
        total = int(resp.headers.get("Content-Length") or 0)
        done = 0
        with dest.open("wb") as fh:
            while True:
                chunk = resp.read(256 * 1024)
                if not chunk:
                    break
                fh.write(chunk)
                done += len(chunk)
                if total:
                    pct = done * 100 // total
                    if pct % 20 == 0:
                        _log(f"  {pct}% ({done // 1048576}/{total // 1048576} MB)")
    _log(f"下载完成 {dest.name} {dest.stat().st_size} bytes")


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _load_checksums(version: str) -> dict:
    """取 release 的 checksums.txt，解析成 {文件名: sha256}。

    拿不到就抛异常，不返回空 dict：空 dict 会让上游误以为「这个版本没有
    校验和」，而真实原因是网络/限流。两种情况的处置方式完全不同。
    """
    url = f"{RELEASE_BASE.format(version=version)}/checksums.txt"
    try:
        text = _http_get(url).decode("utf-8", errors="replace")
    except Exception as e:  # noqa: BLE001
        raise RuntimeError(
            f"获取 checksums.txt 失败（{type(e).__name__}: {e}）。"
            "常见原因：CI 未传 GITHUB_TOKEN 被限流，或本机无法直连 GitHub。"
        ) from e
    out = {}
    for line in text.splitlines():
        parts = line.split()
        if len(parts) >= 2 and len(parts[0]) == 64:
            out[parts[-1].lstrip("*")] = parts[0].lower()
    if not out:
        raise RuntimeError("checksums.txt 解析结果为空，文件格式可能已变更。")
    _log(f"checksums.txt 解析到 {len(out)} 条")
    return out


def _resolve_version(want: str) -> str:
    if want:
        return want.lstrip("v")
    try:
        data = json.loads(_http_get(LATEST_API, timeout=60).decode("utf-8"))
        for rel in data if isinstance(data, list) else []:
            tag = str(rel.get("tag_name") or "")
            if tag.startswith("cua-driver-rs-v"):
                v = tag[len("cua-driver-rs-v") :]
                _log(f"最新驱动版本 {v}")
                return v
    except Exception as e:  # noqa: BLE001
        _log(f"查询最新版本失败（{e}），回落 {DEFAULT_VERSION}")
    return DEFAULT_VERSION


def _extract(archive: Path, dest: Path) -> None:
    dest.mkdir(parents=True, exist_ok=True)
    if archive.suffix == ".zip":
        with zipfile.ZipFile(archive) as zf:
            for info in zf.infolist():
                if info.is_dir():
                    continue
                # 目录穿越防护：只取文件名部分，不做相对路径还原
                name = os.path.basename(info.filename.replace("\\", "/"))
                if not name:
                    continue
                with zf.open(info) as src, (dest / name).open("wb") as out:
                    shutil.copyfileobj(src, out)
    else:
        with tarfile.open(archive, "r:gz") as tf:
            for member in tf.getmembers():
                if not member.isfile():
                    continue
                name = os.path.basename(member.name)
                if not name:
                    continue
                src = tf.extractfile(member)
                if src is None:
                    continue
                with src, (dest / name).open("wb") as out:
                    shutil.copyfileobj(src, out)


def _pick_asset(platform_key: str, version: str, checksums: dict) -> Optional[str]:
    """选一个能下到的资产名。有 checksums 时优先挑其中存在的。"""
    candidates = ASSETS[platform_key]
    if platform_key in ("win32", "linux") and platform.machine().lower() in ("arm64", "aarch64"):
        candidates = list(reversed(candidates))
    for name in candidates:
        full = f"cua-driver-rs-{version}-{name}"
        if checksums and full not in checksums:
            continue
        return full
    return f"cua-driver-rs-{version}-{candidates[0]}" if candidates else None


def prepare_one(platform_key: str, dest: Path, version: str, allow_unverified: bool = False) -> int:
    """下载并解包指定平台的驱动到 dest。"""
    version = _resolve_version(version)
    checksums = _load_checksums(version)
    asset = _pick_asset(platform_key, version, checksums)
    if not asset:
        _log(f"{platform_key}: 没有匹配的发布资产")
        return 1

    url = f"{RELEASE_BASE.format(version=version)}/{asset}"
    expect = checksums.get(asset, "")
    if not expect and not allow_unverified:
        _log(
            "拿不到该资产的 sha256，拒绝安装（供应链风险）。"
            "确实要装未校验的二进制，显式传 --allow-unverified。"
        )
        return 1

    with tempfile.TemporaryDirectory(prefix="cua-driver-") as td:
        archive = Path(td) / asset
        try:
            _download(url, archive)
        except Exception as e:  # noqa: BLE001
            _log(f"下载失败: {e}")
            return 1

        if expect:
            actual = _sha256(archive)
            if actual != expect:
                _log(f"sha256 不符\n  期望 {expect}\n  实际 {actual}")
                return 1
            _log(f"sha256 校验通过 {actual[:16]}…")
        else:
            _log("警告：--allow-unverified 生效，跳过完整性校验")

        if dest.exists():
            shutil.rmtree(dest, ignore_errors=True)
        _extract(archive, dest)

    binary = dest / REQUIRED_BIN[platform_key]
    if not binary.is_file():
        _log(f"解包后缺少可执行文件 {binary}，目录内容：{sorted(p.name for p in dest.iterdir())[:20]}")
        return 1
    if platform_key != "win32":
        binary.chmod(0o755)

    _log(f"完成 {platform_key} → {dest} ({binary.name} {binary.stat().st_size} bytes)")
    return 0


def check(dest: Path, platform_key: str) -> int:
    """自检：可执行文件在、能打印版本、平台架构对得上。"""
    binary = dest / REQUIRED_BIN[platform_key]
    if not binary.is_file():
        _log(f"自检失败：缺少 {binary}")
        return 1

    import subprocess

    try:
        r = subprocess.run(
            [str(binary), "--version"],
            capture_output=True,
            timeout=60,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except Exception as e:  # noqa: BLE001
        _log(f"自检失败：无法执行 {binary}（{e}）")
        return 1

    out = (r.stdout or b"").decode("utf-8", errors="replace").strip()
    err = (r.stderr or b"").decode("utf-8", errors="replace").strip()
    if r.returncode != 0:
        _log(f"自检失败：--version 退出码 {r.returncode}；{err[:400]}")
        return 1
    if "cua-driver" not in (out + err).lower():
        _log(f"自检失败：输出不含 cua-driver；{out[:200]} {err[:200]}")
        return 1

    # 同平台才真跑工具列表；跨平台构建（Linux runner 打 Windows 包）无法执行
    if sys.platform == platform_key:
        try:
            r2 = subprocess.run(
                [str(binary), "list-tools"],
                capture_output=True,
                timeout=120,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            tools_out = (r2.stdout or b"").decode("utf-8", errors="replace")
            if r2.returncode != 0 or "get_window_state" not in tools_out:
                _log(f"自检失败：list-tools 异常（exit={r2.returncode}）{tools_out[:300]}")
                return 1
            _log("自检通过：工具列表可读，含 get_window_state")
        except Exception as e:  # noqa: BLE001
            _log(f"自检失败：list-tools 无法执行（{e}）")
            return 1
    else:
        _log(f"自检通过（跨平台构建，仅校验 --version 输出）：{out[:80]}")

    return 0


def main(argv: Optional[List[str]] = None) -> int:
    import argparse

    ap = argparse.ArgumentParser(description="准备 cua-driver 二进制（desktop-automation 插件）")
    ap.add_argument("--platform", required=True, choices=sorted(ASSETS))
    ap.add_argument("--dest", required=True, help="产物目录（<plugin>/deps/<platform>）")
    ap.add_argument("--version", default="", help=f"驱动版本，留空取 {DEFAULT_VERSION}")
    ap.add_argument("--check", action="store_true", help="只做自检，不下载")
    ap.add_argument(
        "--allow-unverified",
        action="store_true",
        help="拿不到 sha256 时仍安装（默认拒绝）",
    )
    args = ap.parse_args(argv)

    dest = Path(args.dest)
    if args.check:
        return check(dest, args.platform)
    try:
        return prepare_one(args.platform, dest, args.version, args.allow_unverified)
    except Exception as e:  # noqa: BLE001 - CI 要看到明确失败原因
        _log(f"失败: {e}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
