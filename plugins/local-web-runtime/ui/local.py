"""固定回环地址，用应用特征确认端口。下载和启动均在后台执行。"""

import hashlib
import http.client
import json
import os
import shutil
import tempfile
import threading
import time
import zipfile
from pathlib import Path
from urllib.request import urlopen

from .bridge import Bridge

_ACTIVE = {}
_LOCKS = {}


def release(app):
    live = _ACTIVE.get(app.NAME)
    if live and live.app is app:
        _ACTIVE.pop(app.NAME, None)
        live.close()


def close_all():
    for session in list(_ACTIVE.values()):
        session.close()
    _ACTIVE.clear()


def executable(name):
    paths = [os.environ.get("PATH", ""), str(Path.home() / ".local/bin"), "/opt/homebrew/bin", "/usr/local/bin"]
    path = shutil.which(name, path=os.pathsep.join(paths))
    if not path:
        raise RuntimeError(f"未找到 {name}，请先安装并重新加载，或复用已启动的本机服务。")
    return os.path.abspath(path)


def port(value):
    if not str(value).strip().isdecimal() or not 1 <= int(value) <= 65535:
        raise ValueError("端口必须是 1 至 65535 的整数。")
    return int(value)


def request(number, path, body=None, *, limit=2**20, timeout=4):
    conn = http.client.HTTPConnection("127.0.0.1", port(number), timeout=timeout)
    try:
        if body is None:
            conn.request("GET", path)
        else:
            conn.request("POST", path, json.dumps(body).encode(), {"Content-Type": "application/json"})
        with conn.getresponse() as response:
            if response.status in (401, 403):
                raise PermissionError("服务要求身份验证。")
            if response.status != 200:
                raise RuntimeError(f"本机服务返回 HTTP {response.status}。")
            data = response.read(limit + 1)
            if len(data) > limit:
                raise RuntimeError("本机响应过大，已停止读取。")
            return data
    finally:
        conn.close()


def running(pid):
    import psutil

    try:
        return psutil.Process(pid).status() != psutil.STATUS_ZOMBIE
    except psutil.NoSuchProcess:
        return False
    except psutil.AccessDenied:
        return psutil.pid_exists(pid)


class Local:
    def __init__(self, app):
        self.app = app
        read = app.capability("plugin.config.read")
        data = app.capability("storage.data_dir")
        if not read or not data:
            raise RuntimeError("请开启配置读取和数据目录权限。")
        self.base = Path(data() if callable(data) else data).absolute() / "plugin_data" / app.NAME
        self.port = port(read("web_port", app.PORT))
        self.origin = f"http://127.0.0.1:{self.port}"
        self.path = app.PATH
        self.auto = str(read("auto_start", True)).lower() in ("true", "1")
        directory = str(read("install_dir") or "").strip()
        self.managed = not directory
        self.root = Path(directory).expanduser() if directory else self.base / "server"
        if not self.root.is_absolute():
            raise ValueError("安装目录需要完整路径。")
        self.options = app.options(read, self.port)
        budget = self.options.get("budget", 30)
        if not 0 <= budget <= 1000:
            raise ValueError("每次连接的请求次数应为 0 至 1000。")
        self.key = (app.NAME, self.root, self.port, tuple(self.options.items()))
        self.server_key = (app, self.root, self.port, self.options.get("backend"))
        self.bridge = None
        self.pid = None
        self.cancel = threading.Event()
        self.progress = lambda text: None

    @property
    def url(self):
        return self.origin + self.path

    def close(self):
        self.cancel.set()
        if self.bridge:
            self.bridge.close()

    def check(self):
        if self.cancel.is_set():
            raise InterruptedError

    def get(self, path, **kwargs):
        return request(self.port, path, **kwargs)

    def json(self, path, body=None, *, number=None, **kwargs):
        return json.loads(request(number or self.port, path, body, **kwargs))

    def probe(self):
        try:
            if self.app.identify(self):
                return "online"
        except ConnectionRefusedError:
            return "offline"
        except PermissionError:
            return "protected"
        except (ValueError, OSError, RuntimeError, http.client.HTTPException):
            pass
        return "occupied"

    def start(self, args, *, cwd=None, env=None, wait=False):
        self.check()
        start = self.app.capability("process.start")
        if not start:
            raise RuntimeError("未授权启动进程。可先自行启动服务，再点重新加载。")
        pid = start([str(a) for a in args], cwd=str(cwd or self.root),
                    env={"PATH": os.pathsep.join([str(self.python().parent), os.environ.get("PATH", ""),
                                                str(Path.home() / ".local/bin"), "/opt/homebrew/bin",
                                                "/usr/local/bin"]), **(env or {})}, name=self.app.NAME)["pid"]
        if wait:
            # 等宿主管理的命令结束再清理临时目录，避免删除仍在写入的文件。
            while running(pid):
                time.sleep(0.3)
            self.check()
        return pid

    def unpack(self, url, sha, work, name):
        archive = work / (name + ".zip")
        digest = hashlib.sha256()
        with urlopen(url, timeout=45) as source, archive.open("wb") as target:
            if not source.geturl().startswith("https://"):
                raise RuntimeError("下载链接无效。")
            while chunk := source.read(256 * 1024):
                self.check()
                target.write(chunk)
                digest.update(chunk)
                if target.tell() > 128 * 1024 * 1024:
                    raise RuntimeError("下载体积异常。")
                self.progress(f"正在下载 {name} · {target.tell() // 1048576} MiB")
        if digest.hexdigest() != sha:
            raise RuntimeError("官方源码包校验失败，未执行。请检查网络或选择已有目录。")
        with zipfile.ZipFile(archive) as source:
            dest = work / name
            source.extractall(dest)
        root, = dest.iterdir()
        return root

    def program(self, name):
        return executable(name)

    def install(self):
        if not self.managed or self.root.exists():
            raise RuntimeError("目录已存在，未覆盖原有文件。")
        self.base.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=self.base, prefix="install-") as temp:
            folder = self.app.install(self, Path(temp))
            self.check()
            self.app.validate(folder)
            (folder / ".drifox-managed").write_text(self.app.NAME, encoding="utf-8")
            if self.root.exists():
                raise RuntimeError("目录已存在，未覆盖原有文件。")
            folder.rename(self.root)

    def connect(self, action):
        lock = _LOCKS.setdefault(self.app.NAME, threading.Lock())
        if not lock.acquire(False):
            raise RuntimeError("另一个窗口正在准备服务，请稍后重新加载。")
        try:
            state = self.probe()
            previous = _ACTIVE.get(self.app.NAME)
            if previous and not running(previous.pid):
                previous.close()
                _ACTIVE.pop(self.app.NAME, None)
                previous = None
            if previous and previous.server_key == self.server_key and state in ("offline", "online"):
                self.bridge, self.pid = previous.bridge, previous.pid
                return self.wait_ready() if state == "offline" else state
            if state != "offline" or action == "probe":
                return state
            if action == "auto" and (not self.auto or not self.root.is_dir()):
                return state
            if previous and previous.root == self.root:
                raise RuntimeError("原端口的服务仍在运行。请恢复原端口或重启 DriFox 再试。")
            if action == "install":
                self.install()
            self.app.validate(self.root)
            marker = self.root / ".drifox-managed"
            if self.managed and (not marker.is_file() or marker.read_text(encoding="utf-8") != self.app.NAME):
                raise RuntimeError("未识别独立安装目录，请用「选择已有目录」手动指定。")
            if self.managed:
                self.app.prepare(self)
            self.check()
            state = self.probe()
            if state != "offline":
                return state
            if self.managed and self.app.MODEL:
                self.bridge = Bridge(self.app.create_session, getattr(self.app, "embedding", None))
            try:
                self.pid = self.app.launch(self)
            except Exception:
                if self.bridge:
                    self.bridge.close()
                raise
            if previous:
                previous.close()
            self.progress = lambda text: None
            _ACTIVE[self.app.NAME] = self
            if self.bridge:
                threading.Thread(target=self._watch_process, daemon=True).start()
            return self.wait_ready()
        finally:
            lock.release()

    def _watch_process(self):
        while not self.bridge.closed:
            if not running(self.pid):
                self.bridge.close()
                break
            time.sleep(1)

    def wait_ready(self):
        deadline = time.monotonic() + 900
        while not self.cancel.wait(0.65):
            if not running(self.pid):
                if self.bridge:
                    self.bridge.close()
                raise RuntimeError("进程已退出。" + self.app.TROUBLE)
            state = self.probe()
            if state != "offline":
                return state
            if time.monotonic() > deadline:
                raise RuntimeError("服务尚未就绪，请稍后重新加载。" + self.app.TROUBLE)
        raise InterruptedError

    def python(self):
        return self.root / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")

    def python_setup(self, modules, *, locked=False, ffmpeg=False):
        ready = self.root / ".drifox-ready"
        python = self.python()
        if python.is_file() and ready.is_file():
            return
        self.progress("正在用 uv 准备独立 Python 3.12 环境和依赖，首次下载可能需要几分钟…")
        uv = self.program("uv")
        if locked:
            self.start([uv, "sync", "--frozen", "--python", "3.12", "--no-dev"], wait=True)
        else:
            if not python.is_file():
                self.start([uv, "venv", "--python", "3.12", ".venv"], wait=True)
            self.start([uv, "pip", "install", "--python", python, "-r", "requirements.txt"], wait=True)
        if not python.is_file():
            raise RuntimeError("未能创建 Python 环境，请检查 uv 和网络后重试。")
        if ffmpeg and not shutil.which("ffmpeg"):
            self.start([uv, "pip", "install", "--python", python, "imageio-ffmpeg==0.6.0"], wait=True)
            self.start([python, "-c", (
                "import imageio_ffmpeg,shutil,sys,os;from pathlib import Path;"
                "shutil.copy2(imageio_ffmpeg.get_ffmpeg_exe(),Path(sys.executable).with_name("
                "'ffmpeg.exe' if os.name=='nt' else 'ffmpeg'))"
            )], wait=True)
        self.start([python, "-c", "import " + modules + ";from pathlib import Path;"
                    "Path('.drifox-ready').touch()"], wait=True)
        if not ready.is_file():
            raise RuntimeError("依赖未准备好，请检查网络、可用磁盘空间和 Python 环境后重试。")
