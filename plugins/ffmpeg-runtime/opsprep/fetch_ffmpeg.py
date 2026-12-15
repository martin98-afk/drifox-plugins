#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""fetch_ffmpeg.py — 为 ffmpeg-runtime 准备静态 FFmpeg（ffmpeg + ffprobe）。

## 协议（见 tools/prepare_deps.py）
    python fetch_ffmpeg.py --platform win32 --dest <plugin>/deps/win32 [--check]

## 数据源
https://github.com/aidevs-pt/ffmpeg-builds 的 v9.1-1 release（FFmpeg 9.1），
每个平台的 zip 内含 `ffmpeg`、`ffprobe`、`BUILD.txt` 与 `licenses/`，同 release
另附 `SHA256SUMS`。下载后先按 SHA256SUMS 校验再解压；三平台 zip 均为平铺结构
（不带顶层目录）。

| 平台 | 资产 |
| --- | --- |
| win32 x64 | ffmpeg-9.1-windows-x64.zip |
| linux x64 | ffmpeg-9.1-linux-x64.zip |
| darwin x64/arm64 | ffmpeg-9.1-macos-universal.zip |

Linux/Windows 只有 x64 构建（Windows ARM 上可由 x64 模拟运行，Linux arm64
无可用构建，脚本会明确报错）。macOS 用 universal 包同时覆盖 Apple Silicon 与
Intel，避免 tarball 架构随 CI runner 架构漂移。

## 裁剪与签名

- 不做裁剪：构建本身已 strip，且不带 ffplay；只保留 zip 内文件（含许可证）
- Unix 上确保 ffmpeg/ffprobe 有可执行位（zip 解压不保留 Unix 权限）
- macOS 上做 ad-hoc 重签（universal 经 lipo 合并后原签名可能失效；未签名的
  arm64 二进制会被系统直接 SIGKILL）。重签失败不中断构建，由随后的
  `--check` 真跑自检兜底

## 落地布局

    deps/<platform>/ffmpeg(.exe)
    deps/<platform>/ffprobe(.exe)
    deps/<platform>/BUILD.txt
    deps/<platform>/licenses/
    deps/<platform>/FFMPEG_VERSION.txt

## 体积（v9.1-1 资产）

| 平台 | zip |
| --- | --- |
| Windows x64 | 29.7 MB |
| Linux x64 | 26.1 MB |
| macOS universal | 50.8 MB |
"""
from __future__ import annotations

import hashlib
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path

RELEASE_TAG = "v9.1-1"
FFMPEG_VERSION = "9.1"
RELEASE_BASE = (
    f"https://github.com/aidevs-pt/ffmpeg-builds/releases/download/{RELEASE_TAG}"
)
SHA256SUMS_URL = f"{RELEASE_BASE}/SHA256SUMS"

#: (平台, 架构) → release 资产名
_ASSET = {
    ("win32", "x86_64"): f"ffmpeg-{FFMPEG_VERSION}-windows-x64.zip",
    ("linux", "x86_64"): f"ffmpeg-{FFMPEG_VERSION}-linux-x64.zip",
    ("darwin", "x86_64"): f"ffmpeg-{FFMPEG_VERSION}-macos-universal.zip",
    ("darwin", "aarch64"): f"ffmpeg-{FFMPEG_VERSION}-macos-universal.zip",
}

# ── 强制 UTF-8 输出（必须在任何 print 之前）─────────────────────────
# GitHub Actions 的 windows-latest runner 上 sys.stdout.encoding 是 cp1252，
# 打印中文直接抛 UnicodeEncodeError 让 job 失败。
for _stream in ("stdout", "stderr"):
    _s = getattr(sys, _stream, None)
    if _s is not None and hasattr(_s, "reconfigure"):
        try:
            _s.reconfigure(encoding="utf-8", errors="replace")
        except (ValueError, OSError):
            pass


def _log(msg: str) -> None:
    print(f"[ffmpeg-runtime/fetch_ffmpeg] {msg}", flush=True)


def _arch() -> str:
    """当前 runner 的架构名（与 _ASSET 的键一致）。"""
    m = platform.machine().lower()
    if m in ("x86_64", "amd64"):
        return "x86_64"
    if m in ("arm64", "aarch64"):
        return "aarch64"
    raise RuntimeError(f"不支持的架构: {m}")


def _tool_names(platform_key: str) -> tuple[str, str]:
    """当前平台下 ffmpeg / ffprobe 的文件名。"""
    exe = ".exe" if platform_key == "win32" else ""
    return f"ffmpeg{exe}", f"ffprobe{exe}"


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


def _fetch_sha256sums(work: Path) -> dict[str, str]:
    """取 release 的 SHA256SUMS，解析成 {文件名: sha256}。"""
    path = work / "SHA256SUMS"
    _download(SHA256SUMS_URL, path)
    sums: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        parts = line.strip().split()
        if len(parts) >= 2 and len(parts[0]) == 64:
            sums[parts[1].lstrip("*")] = parts[0].lower()
    if not sums:
        raise RuntimeError("SHA256SUMS 解析不到任何条目")
    return sums


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 512), b""):
            h.update(chunk)
    return h.hexdigest()


def _strip_top(name: str, tops: set[str]) -> str:
    """剥掉唯一的顶层目录前缀（当前 zip 是平铺的，此函数为防结构变化）。"""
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


def _fix_unix_exec_bits(dest: Path, platform_key: str) -> None:
    """zip 不保留 Unix 权限，给 ffmpeg/ffprobe 补上可执行位。"""
    if platform_key == "win32":
        return
    for name in _tool_names(platform_key):
        p = dest / name
        if p.is_file():
            p.chmod(0o755)


def _resign_macos(dest: Path, platform_key: str) -> None:
    """macOS 上 ad-hoc 重签二进制；失败留给 --check 的可执行自检判定。"""
    if platform_key != "darwin" or sys.platform != "darwin":
        return
    for name in _tool_names(platform_key):
        p = dest / name
        if not p.is_file():
            continue
        try:
            r = subprocess.run(
                ["codesign", "--force", "--sign", "-", str(p)],
                capture_output=True,
                text=True,
                timeout=120,
            )
            if r.returncode != 0:
                _log(f"codesign 失败（{name}）: {(r.stderr or r.stdout).strip()[:300]}")
        except Exception as e:  # noqa: BLE001
            _log(f"codesign 异常（{name}）: {e}")
    _log("macOS 二进制 ad-hoc 重签完成")


def build(platform_key: str, dest: Path) -> int:
    arch = _arch()
    asset = _ASSET.get((platform_key, arch))
    if asset is None:
        raise RuntimeError(
            f"{platform_key}/{arch} 没有可用的静态 FFmpeg 构建"
            f"（可用组合: {sorted(_ASSET)}）"
        )
    url = f"{RELEASE_BASE}/{asset}"
    _log(f"目标平台 {platform_key} / {arch}，资产 {asset}")

    work = Path(tempfile.mkdtemp(prefix="ffmpegruntime-"))
    try:
        sums = _fetch_sha256sums(work)
        expected = sums.get(asset)
        if not expected:
            raise RuntimeError(f"SHA256SUMS 里没有 {asset} 的条目")

        archive = work / asset
        _download(url, archive)
        actual = _sha256(archive)
        if actual != expected:
            raise RuntimeError(
                f"SHA256 校验失败: {asset} 期望 {expected} 实际 {actual}"
            )
        _log("SHA256 校验通过")

        if dest.exists():
            shutil.rmtree(dest)
        dest.mkdir(parents=True)

        _log("解压")
        _extract_zip(archive, dest)
        _fix_unix_exec_bits(dest, platform_key)
        _resign_macos(dest, platform_key)

        (dest / "FFMPEG_VERSION.txt").write_text(
            f"ffmpeg=v{FFMPEG_VERSION}\n"
            f"release={RELEASE_TAG}\n"
            f"asset={asset}\n"
            f"platform={platform_key}\n"
            f"arch={arch}\n",
            encoding="utf-8",
        )
        files = [p for p in dest.rglob("*") if p.is_file()]
        total = sum(p.stat().st_size for p in files)
        _log(f"写入 → {dest}（{len(files)} 个文件 / {total / 1048576:.2f} MB）")
        return 0
    finally:
        shutil.rmtree(work, ignore_errors=True)


def check(dest: Path, platform_key: str) -> int:
    if not dest.is_dir():
        _log(f"FAIL: {dest} 不存在")
        return 1
    ffmpeg_name, ffprobe_name = _tool_names(platform_key)
    required = {
        "ffmpeg": dest / ffmpeg_name,
        "ffprobe": dest / ffprobe_name,
        "BUILD.txt": dest / "BUILD.txt",
    }
    ok = True
    for label, p in required.items():
        if not p.is_file():
            _log(f"FAIL: 缺 {label} {p}")
            ok = False
    licenses_dir = dest / "licenses"
    if not (licenses_dir.is_dir() and any(licenses_dir.iterdir())):
        _log(f"FAIL: 缺许可证目录 {licenses_dir}")
        ok = False
    if not ok:
        return 1

    if platform_key != "win32":
        for label in ("ffmpeg", "ffprobe"):
            p = required[label]
            if not os.access(p, os.X_OK):
                _log(f"FAIL: {label} 缺可执行位: {p}")
                return 1

    files = [p for p in dest.rglob("*") if p.is_file()]
    total = sum(p.stat().st_size for p in files)
    _log(f"结构 OK: {len(files)} 个文件 / {total / 1048576:.2f} MB")

    cur = {"win32": "win32", "darwin": "darwin"}.get(sys.platform, "linux")
    if platform_key != cur:
        _log(f"当前主机非 {platform_key}，跳过可执行自检")
        return 0

    for label, exe, marker in (
        ("ffmpeg", required["ffmpeg"], "ffmpeg version"),
        ("ffprobe", required["ffprobe"], "ffprobe version"),
    ):
        try:
            r = subprocess.run([str(exe), "-version"], capture_output=True, timeout=120)
        except (OSError, subprocess.SubprocessError) as e:
            _log(f"FAIL: {label} 无法执行: {e}")
            return 1
        out = (r.stdout or b"").decode("utf-8", "replace")
        first = out.splitlines()[0].strip() if out else ""
        if r.returncode != 0 or marker not in first:
            err = (r.stderr or r.stdout or b"").decode("utf-8", "replace").strip()[:300]
            _log(f"FAIL: {label} 自检失败（exit={r.returncode}）: {err}")
            return 1
        _log(f"{label} 自检通过: {first}")

    return 0


def main(argv: list[str]) -> int:
    import argparse

    ap = argparse.ArgumentParser()
    ap.add_argument("--platform", required=True, choices=["win32", "linux", "darwin"])
    ap.add_argument("--dest", required=True)
    ap.add_argument("--check", action="store_true")
    ns = ap.parse_args(argv)
    dest = Path(ns.dest).resolve()
    if ns.check:
        return check(dest, ns.platform)
    try:
        return build(ns.platform, dest)
    except Exception as e:  # noqa: BLE001 - CI 要看到明确失败原因
        _log(f"FAIL: {e}")
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
