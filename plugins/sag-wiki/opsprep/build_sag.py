#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""build_sag.py — 为 sag-wiki 插件准备随包的 SAG 检索运行时。

## 协议（与 git-runtime/opsprep 一致，见 tools/prepare_deps.py）
    python build_sag.py --platform win32 --dest <plugin>/deps/win32
    python build_sag.py --platform win32 --dest <plugin>/deps/win32 --check

## 产物布局（由 core 的路径规则决定，不能改）
    deps/<platform>/
    ├── sag(.exe)                 CLI 主程序
    ├── pdfium/pdfium.dll         core/src/conversion/pdf_render.rs: current_exe()/pdfium/
    └── qpdf/bin/qpdf(.exe)+dll   core/src/mineru.rs: current_exe()/qpdf/bin/
路径写死在 Rust 侧，任何一层目录名变动都会让 PDF 支持静默失效。

## 为什么不自己编译
试过从源码 `cargo build --release`：sag-core 有 60+ 依赖，即使关掉 LTO、
把 codegen-units 提到 256，rustc 仍在链接期 `LLVM ERROR: out of memory`
（本机 61GB 内存、24GB 可用提交都撑不住），GitHub runner 只有 7GB 更不可能。
改从官方 npm 包 `@zleap-ai/sag` 提取：官方已按平台编译好，含 pdfium 与 qpdf
运行时，产物 43.7MB（自编 dev 版 99.9MB），且版本可固定 + sha512 校验。

## 平台覆盖
npm 包提供 darwin-arm64 / darwin-x64 / linux-arm64 / linux-x64 / win32-x64。
**没有 win32-arm64**：Windows on ARM 用户会拿到明确报错，而不是装上一个跑不起来的包。

## 一个坑：cp1252 stdout
windows runner 上打印中文直接 UnicodeEncodeError 让 job 失败。本文件在 import
后立刻把 stdout/stderr 重设为 UTF-8。
"""
from __future__ import annotations

import base64
import hashlib
import os
import platform as _platform
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
from pathlib import Path
from typing import Optional

# ── 强制 UTF-8 输出（必须在任何 print 之前）─────────────────────────
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

#: 上游 npm 包。改版本等于换算法，需同步 plugin.json 的 version。
NPM_PACKAGE = "@zleap-ai/sag"
NPM_VERSION = "0.4.8"
#: 官方 registry 的 dist.integrity（sha512-base64）
NPM_INTEGRITY = "sha512-LnCct+2UUfoFYvndUTzg4xu8wo+4ynp5HSJQgX9N72pNyh0Q/YWgSJnORmiwkocC6pJwGuU1fUXitcucIVVnzQ=="
#: npm 包内平台目录名
NPM_PLATFORMS = {
    "win32": "win32-x64",
    "linux": "linux-x64",
    "darwin": "darwin-x64",
}
#: 镜像前缀（本地开发用；CI 留空直连）
MIRROR = os.environ.get("SAG_NPM_MIRROR", "").rstrip("/")
#: 构建缓存
CACHE = Path(os.environ.get("SAG_BUILD_CACHE", Path(tempfile.gettempdir()) / "sag-build-cache"))


def log(msg: str) -> None:
    print(f"[build_sag] {msg}", flush=True)


def sys_platform() -> str:
    return {"win32": "win32", "darwin": "darwin"}.get(sys.platform, "linux")


def npm_platform_dir(platform_name: str) -> str:
    """npm 包内的平台目录名；arm64 只在上游提供时可用。"""
    arm = _platform.machine().lower() in ("arm64", "aarch64")
    if platform_name == "win32":
        if arm:
            raise SystemExit(
                "上游 @zleap-ai/sag 不提供 win32-arm64 产物，Windows on ARM 暂不支持"
            )
        return "win32-x64"
    if platform_name == "darwin":
        return "darwin-arm64" if arm else "darwin-x64"
    return "linux-arm64" if arm else "linux-x64"


def tarball_url() -> str:
    base = f"https://registry.npmjs.org/{NPM_PACKAGE}/-/sag-{NPM_VERSION}.tgz"
    return f"{MIRROR}/{base}" if MIRROR else base


def _sha512_integrity(path: Path) -> str:
    digest = hashlib.sha512()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return "sha512-" + base64.b64encode(digest.digest()).decode()


def fetch_package() -> Path:
    """下载 npm 包到缓存并校验完整性。"""
    CACHE.mkdir(parents=True, exist_ok=True)
    archive = CACHE / f"sag-{NPM_VERSION}.tgz"
    if archive.is_file() and _sha512_integrity(archive) == NPM_INTEGRITY:
        log(f"cache hit: {archive.name}")
        return archive
    if archive.exists():
        archive.unlink()
    url = tarball_url()
    log(f"download: {url}")
    tmp = archive.with_suffix(".part")
    with urllib.request.urlopen(url, timeout=600) as resp, open(tmp, "wb") as fh:
        shutil.copyfileobj(resp, fh)
    actual = _sha512_integrity(tmp)
    if actual != NPM_INTEGRITY:
        tmp.unlink()
        raise SystemExit(f"integrity mismatch: {actual} != {NPM_INTEGRITY}")
    tmp.replace(archive)
    log(f"downloaded: {archive.stat().st_size / 1048576:.1f} MiB")
    return archive


def extract(archive: Path, platform_dir: str, dest: Path) -> None:
    """只解出目标平台目录，摊平到 dest。"""
    prefix = f"package/native/{platform_dir}/"
    if dest.exists():
        shutil.rmtree(dest)
    dest.mkdir(parents=True)
    staged = 0
    with tarfile.open(archive) as tar:
        for member in tar.getmembers():
            if not member.isfile() or not member.name.startswith(prefix):
                continue
            rel = member.name[len(prefix):]
            if not rel or rel.startswith("/") or ".." in Path(rel).parts:
                continue
            target = dest / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            source = tar.extractfile(member)
            if source is None:
                continue
            target.write_bytes(source.read())
            # tarfile 手动写文件会丢 mode：Linux/mac 上 sag 与 qpdf 没有可执行位就跑不起来
            if member.mode & 0o111:
                target.chmod(member.mode & 0o777)
            staged += 1
    if staged == 0:
        raise SystemExit(f"npm package has no files under {prefix}")
    log(f"extracted {staged} files -> {dest}")
    # qpdf 的 HTML 手册与 share 目录对 CLI 无用，去掉省几 MB
    for junk in (dest / "qpdf" / "share",):
        if junk.exists():
            shutil.rmtree(junk)
            log(f"pruned: {junk.relative_to(dest)}")


def verify(dest: Path) -> None:
    """产物自检：文件齐全 + 真跑一次 --version。"""
    exe_name = "sag.exe" if sys_platform() == "win32" else "sag"
    exe = dest / exe_name
    lib_name = {
        "win32": "pdfium.dll",
        "darwin": "libpdfium.dylib",
    }.get(sys_platform(), "libpdfium.so")
    required = [
        exe,
        dest / "pdfium" / lib_name,
        dest / "qpdf" / "bin" / ("qpdf.exe" if sys_platform() == "win32" else "qpdf"),
    ]
    missing = [str(p) for p in required if not p.is_file()]
    if missing:
        raise SystemExit("missing artifacts:\n  " + "\n  ".join(missing))
    try:
        result = subprocess.run(
            [str(exe), "--version"],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=120,
        )
    except OSError as exc:
        raise SystemExit(f"cannot run {exe}: {exc}")
    if result.returncode != 0:
        err = (result.stderr or b"").decode("utf-8", "replace").strip()
        raise SystemExit(f"sag --version failed: {err}")
    line = (result.stdout or b"").decode("utf-8", "replace").strip().splitlines()
    log(f"verified: {line[0] if line else '(no output)'}")
    total = sum(p.stat().st_size for p in dest.rglob("*") if p.is_file())
    log(f"payload size: {total / 1048576:.1f} MiB")


def main() -> int:
    argv = sys.argv[1:]
    platform_name = "win32"
    dest: Optional[Path] = None
    check_only = "--check" in argv
    for i, arg in enumerate(argv):
        if arg == "--platform" and i + 1 < len(argv):
            platform_name = argv[i + 1]
        elif arg == "--dest" and i + 1 < len(argv):
            dest = Path(argv[i + 1]).resolve()
    if dest is None:
        dest = Path(__file__).resolve().parent.parent / "deps" / platform_name

    if platform_name != sys_platform():
        raise SystemExit(
            f"platform mismatch: --platform {platform_name} but running on {sys_platform()}"
        )

    if check_only:
        verify(dest)
        return 0

    archive = fetch_package()
    extract(archive, npm_platform_dir(platform_name), dest)
    verify(dest)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
