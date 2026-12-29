"""只在用户选择安装时准备独立副本，既有酒馆不执行 npm。"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import sys
import tempfile
import time
import zipfile
from pathlib import Path
from urllib.request import urlopen

VERSION = "1.20.2"
_URL = f"https://codeload.github.com/SillyTavern/SillyTavern/zip/refs/tags/{VERSION}"
_SIZE = 38_802_237
_SHA256 = "a3f9144ce261a27e2ae69c7fdfc211661d124608203f3898f7fb8c7a87232858"


def check_server(root: Path, *, dependencies=True):
    try:
        package = json.loads((root / "package.json").read_text(encoding="utf-8"))
        if (
            not isinstance(package, dict)
            or package.get("name") != "sillytavern"
            or not (root / "server.js").is_file()
        ):
            raise ValueError
    except (ValueError, OSError):
        raise RuntimeError("请选择包含 SillyTavern 的 package.json 和 server.js 的安装目录。") from None
    if dependencies and not (root / "node_modules/express/package.json").is_file():
        raise RuntimeError("该目录缺少依赖。请先运行酒馆自带的启动脚本完成安装。")


def node_path(plugins=None) -> str:
    # tools 组件可能尚未消费，不能假定已注入 PATH。只使用宿主报告的已启用运行时。
    if not plugins:
        raise RuntimeError("需要插件读取权限以检查前置插件 node-runtime。")
    info = plugins["get"]("node-runtime")
    if not info or not plugins["is_enabled"]("node-runtime") or getattr(info, "load_blocked", False):
        raise RuntimeError("请安装并启用前置插件 node-runtime。")
    # 源码版宿主可返回 .drifox/plugins/...。子进程会先切换到酒馆或 npm 工作目录。
    root = Path(info.path).absolute() / "deps" / sys.platform
    bundled = root / ("node.exe" if os.name == "nt" else "bin/node")
    if bundled.is_file() and os.access(bundled, os.X_OK):
        return str(bundled)
    node = shutil.which("node")
    if not node and os.name == "posix":
        # 从 Finder 启动的应用可能没有继承终端的 PATH。
        node = shutil.which("node", path="/opt/homebrew/bin:/usr/local/bin")
    if not node:
        raise RuntimeError("需要 Node.js 20 或更高版本。可以先安装并启用 DriFox 的 node-runtime 插件。")
    return os.path.abspath(node)


def _npm_command(node):
    directory = Path(node).parent
    bundled = directory.parent / "lib/node_modules/npm/bin/npm-cli.js"
    if os.name != "nt" and bundled.is_file():
        return [node, str(bundled)]
    if os.name == "nt":
        cli = directory / "node_modules/npm/bin/npm-cli.js"
        if not cli.is_file() and (npm := shutil.which("npm.cmd")):
            cli = Path(npm).absolute().parent / "node_modules/npm/bin/npm-cli.js"
        if cli.is_file():
            return [node, str(cli)]
    elif npm := shutil.which("npm", path=str(directory)) or shutil.which("npm"):
        return [os.path.abspath(npm)]
    raise RuntimeError("没有找到 npm，请安装完整版 Node.js 或启用 node-runtime。")


def _download(archive, progress, cancel):
    digest = hashlib.sha256()
    total = 0
    progress(f"正在下载 SillyTavern {VERSION}…")
    with urlopen(_URL, timeout=30) as reply, archive.open("wb") as stream:
        if not reply.geturl().startswith("https://"):
            raise RuntimeError("下载链接无效。")
        while chunk := reply.read(256 * 1024):
            if cancel.is_set():
                raise InterruptedError
            total += len(chunk)
            if total > _SIZE:
                raise RuntimeError("安装包大小异常，已停止下载。")
            digest.update(chunk)
            stream.write(chunk)
            progress(f"正在下载酒馆  {total * 100 // _SIZE}%")
    if total != _SIZE or digest.hexdigest() != _SHA256:
        raise RuntimeError("官方安装包校验失败，未执行安装。请重新下载或选择已有目录。")


def _install_packages(root, node, npm, start):
    import psutil

    # process.start 只返回 PID。用进程结束和 npm 新写的依赖清单双重判定。
    path = os.pathsep.join((str(Path(node).parent), os.environ.get("PATH", "")))
    result = start(
        [
            *npm,
            "ci",
            "--omit=dev",
            "--no-audit",
            "--no-fund",
            "--ignore-scripts",
            "--fetch-retries=2",
            "--fetch-timeout=90000",
        ],
        name="sillytavern-npm",
        cwd=str(root),
        env={"PATH": path},
    )
    try:
        process = psutil.Process(result["pid"])
        while process.is_running() and process.status() != psutil.STATUS_ZOMBIE:
            time.sleep(0.35)
    except psutil.NoSuchProcess:
        pass
    if not (root / "node_modules/.package-lock.json").is_file():
        raise RuntimeError("npm 安装失败。请检查 npm 网络、磁盘空间与 Node.js 版本后重试。")
    check_server(root)


def install(target, node, start, progress, cancel):
    npm = _npm_command(node)
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent, prefix="install-") as work:
        archive = Path(work) / "release.zip"
        _download(archive, progress, cancel)
        progress("正在解压已校验的安装包…")
        with zipfile.ZipFile(archive) as source:
            source.extractall(work)
        root = Path(work) / f"SillyTavern-{VERSION}"
        check_server(root, dependencies=False)
        if cancel.is_set():
            raise InterruptedError
        progress("正在安装 npm 依赖，首次安装可能需要几分钟…")
        _install_packages(root, node, npm, start)
        if cancel.is_set():
            raise InterruptedError
        if target.exists():
            raise RuntimeError("目标目录已存在，未覆盖原有数据。请重新加载。")
        root.rename(target)
