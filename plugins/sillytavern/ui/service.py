"""只探测本机的酒馆服务，串行处理首次安装和启动。"""

from __future__ import annotations

import http.client
import json
import threading
import time
from dataclasses import dataclass
from enum import Enum, auto
from pathlib import Path

from . import install

_lock = threading.Lock()


class State(Enum):
    OFFLINE = auto()
    ONLINE = auto()
    STARTED = auto()
    PROTECTED = auto()
    OCCUPIED = auto()


@dataclass(frozen=True)
class Settings:
    data: Path
    port: int = 8000
    directory: str = ""
    auto_start: bool = True

    @property
    def origin(self):
        return f"http://127.0.0.1:{self.port}"

    @property
    def root(self):
        if self.directory:
            path = Path(self.directory).expanduser()
            if not path.is_absolute():
                raise ValueError("请在设置中填写酒馆安装目录的完整路径。")
            return path
        return self.data / "server"


def settings(read, data):
    if not read or not data:
        raise RuntimeError("请为酒馆开启读取插件配置和数据目录的权限。")
    value = str(read("web_port", 8000)).strip()
    if not value.isdecimal() or not 1 <= int(value) <= 65535:
        raise ValueError("请将酒馆端口设为 1 到 65535 之间的整数。")
    auto = str(read("auto_start", True)).strip().lower() in {"true", "1"}
    directory = str(read("install_dir") or "").strip()
    return Settings(Path(data).absolute() / "plugin_data/sillytavern", int(value), directory, auto)


def probe(port):
    """以公开站点清单识别服务，不发凭据、不经代理、不跟随重定向。"""
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=2)
    try:
        connection.request("GET", "/manifest.json")
        with connection.getresponse() as response:
            if response.status in (401, 403):
                return State.PROTECTED
            if response.status == 200:
                manifest = json.loads(response.read(16384))
                if isinstance(manifest, dict) and manifest.get("name") == "SillyTavern":
                    return State.ONLINE
    except ConnectionRefusedError:
        return State.OFFLINE
    except (ValueError, OSError, http.client.HTTPException):
        pass
    finally:
        connection.close()
    return State.OCCUPIED


def command(node, port):
    return [
        node,
        "server.js",
        "--port",
        str(port),
        "--listen",
        "false",
        "--enableIPv4",
        "true",
        "--enableIPv6",
        "false",
        "--browserLaunchEnabled",
        "false",
    ]


def connect(cfg, action, start, progress, cancel, plugins=None):
    state = probe(cfg.port)
    if state != State.OFFLINE or action == "probe":
        return state
    if action == "auto" and (not cfg.auto_start or not cfg.root.exists()):
        return state
    if not start:
        raise RuntimeError("启动酒馆需要进程启动权限，也可先自行启动，再点重新加载。")
    if not _lock.acquire(blocking=False):
        raise RuntimeError("另一个窗口正在准备酒馆，请稍后重新加载。")
    try:
        if cancel.is_set():
            raise InterruptedError
        node = install.node_path(plugins)
        if action == "install" and not cfg.directory and not cfg.root.exists():
            install.install(cfg.root, node, start, progress, cancel)
        install.check_server(cfg.root)
        state = probe(cfg.port)
        if state != State.OFFLINE:
            return state
        if cancel.is_set():
            raise InterruptedError
        progress("正在启动酒馆，首次运行需要编译网页…")
        import psutil

        result = start(command(node, cfg.port), cwd=str(cfg.root), name="sillytavern")
        deadline = time.monotonic() + 60
        while not cancel.wait(0.4):
            state = probe(cfg.port)
            try:
                running = psutil.Process(result["pid"]).status() != psutil.STATUS_ZOMBIE
            except psutil.NoSuchProcess:
                running = False
            if not running:
                raise RuntimeError("酒馆进程已退出，请检查依赖、Node.js 版本和酒馆配置。")
            if state != State.OFFLINE:
                return State.STARTED if state == State.ONLINE else state
            if time.monotonic() >= deadline:
                raise RuntimeError("启动超时。请检查 Node.js 版本和酒馆配置，或稍后重新加载。")
        raise InterruptedError
    finally:
        _lock.release()
