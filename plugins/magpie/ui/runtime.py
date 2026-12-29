"""只在打开工作页时准备本机 Magpie，下载与校验在后台进行。"""

from __future__ import annotations

import hashlib
import json
import os
import platform
import shutil
import sys
import tempfile
import threading
from pathlib import Path

_VERSION = "0.1.7947"
# 官方 release v0.1.7947 的各平台原始 CLI，固定长度与 SHA-256，禁止运行未校验的下载。
_BUILDS = {
    "darwin-amd64": (133360464, "a9be877f8d3c288d6879c7f52e5e2059acf8ebe1688f3314219bbd34ed5119ac"),
    "darwin-arm64": (123029298, "533de27a1c5f0e6caffba0e81c43b12b0c5e7f2685881cb5664d84557bf524ae"),
    "linux-amd64": (131481762, "7f04dfcff16947b413d2eb9a8e4d783ccd3f9df4a9879ae7e70be92d30e61f8f"),
    "linux-arm64": (120324258, "ce8838a082a5e3432c447bcf2978d47fdd988e6a4b1db11651b3a721fc20e75e"),
    "windows-amd64": (131248128, "a11eea3ddc9ac5b4e2bffb461eae6c741b2b625b31a2fb11a695bddaaaead8ea"),
    "windows-arm64": (119077376, "47c59e6982e89003c642beb70491315daa4a0e04589fccf8109ebf19b4d99350"),
}
_install_lock = threading.Lock()


def target():
    os_name = {"win32": "windows", "linux": "linux", "darwin": "darwin"}.get(sys.platform)
    arch = platform.machine().lower()
    arch = {"aarch64": "arm64", "x86_64": "amd64"}.get(arch, arch)
    return f"{os_name}-{arch}"


def runtime_path():
    from drifox_zero.sdk import get_app_data_dir

    binary = "magpie.exe" if sys.platform == "win32" else "magpie"
    return Path(get_app_data_dir()).resolve() / "plugin_data" / "magpie" / "bin" / _VERSION / target() / binary


def available():
    if shutil.which("magpie"):
        return True
    try:
        return target() in _BUILDS and runtime_path().is_file()
    except (ImportError, RuntimeError):
        return False


def _download(path, build, size, digest, progress, cancel):
    from urllib.request import urlopen

    suffix = ".exe" if build.startswith("windows") else ""
    url = f"https://github.com/yetone/magpie/releases/download/v{_VERSION}/magpie-cli-{build}{suffix}"
    path.parent.mkdir(parents=True, exist_ok=True)
    checksum = hashlib.sha256()
    total = 0
    progress(0, size)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        pending = Path(tmp.name)
    try:
        with urlopen(url, timeout=30) as reply, pending.open("wb") as stream:
            if not reply.geturl().startswith("https://"):
                raise RuntimeError("下载链接无效")
            while chunk := reply.read(256 * 1024):
                if cancel.is_set():
                    raise InterruptedError("已取消准备")
                total += len(chunk)
                if total > size:
                    raise RuntimeError("下载大小异常")
                stream.write(chunk)
                checksum.update(chunk)
                progress(total, size)
        if total != size or checksum.hexdigest() != digest:
            raise RuntimeError("下载不完整或校验未通过，请重新下载")
        pending.chmod(0o700)
        os.replace(pending, path)
    finally:
        pending.unlink(missing_ok=True)


def prepare(progress, cancel):
    """优先使用用户安装的命令，插件自管版本每次启动前复核。"""
    found = shutil.which("magpie")
    if found:
        return found
    build = target()
    if build not in _BUILDS:
        raise RuntimeError("当前平台暂未提供自动安装，请安装 magpie 后重新加载")
    size, digest = _BUILDS[build]
    path = runtime_path()
    with _install_lock:
        if cancel.is_set():
            raise InterruptedError("已取消准备")
        if path.is_file() and path.stat().st_size == size:
            with path.open("rb") as stream:
                checksum = hashlib.sha256()
                for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                    checksum.update(chunk)
            if checksum.hexdigest() == digest:
                return str(path)
        _download(path, build, size, digest, progress, cancel)
    return str(path)


def local_models():
    """仅读取本机默认网关公开的目录，不访问其他账户配置。"""
    from http.client import HTTPConnection

    def request(path):
        connection = HTTPConnection("127.0.0.1", 3425, timeout=4)
        try:
            connection.request("GET", path, headers={"User-Agent": "DriFox", "Accept": "application/json"})
            with connection.getresponse() as response:
                if response.status in (401, 403):
                    raise PermissionError("请在 DriFox 供应商设置中填写本机网关的访问密钥")
                if response.status != 200:
                    raise RuntimeError("请检查本机 Magpie 网关")
                return json.loads(response.read(4 * 1024 * 1024))
        finally:
            connection.close()

    hello = request("/api/hello")
    if not isinstance(hello, dict) or hello.get("name") != "magpie":
        raise RuntimeError("3425 端口未识别为 Magpie")
    payload = request("/v1/models")
    rows = payload.get("data") if isinstance(payload, dict) else payload
    if not isinstance(rows, list):
        raise RuntimeError("未能读取模型列表")
    ids = (row.get("id") if isinstance(row, dict) else row for row in rows)
    return list(dict.fromkeys(mid.strip() for mid in ids if isinstance(mid, str) and mid.strip()))
