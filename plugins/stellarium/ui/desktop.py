"""独立桌面实例使用专属配置、随机密码和自己的星图快照目录。"""

from __future__ import annotations

import os
import secrets
import shutil
import threading
import time
from pathlib import Path

from .sky import Offline

LOCK = threading.Lock()
CAPTURE_LOCK = threading.Lock()
APP = "Stellarium.app/Contents/MacOS/stellarium"
DOWNLOAD = "https://stellarium.org/zh_CN/"

TEMPLATE = """[main]
version = 26.4
screenshot_format = png
screenshot_exif = false
[video]
fullscreen = false
screen_w = 1100
screen_h = 690
minimum_fps = 12
maximum_fps = 45
[gui]
selected_object_info = none
screen_font_size = 11
[localization]
app_locale = zh_CN
sky_locale = zh_CN
sky_culture = modern
[init_location]
location = Nanjing, China
landscape_name = guereins
[navigation]
auto_move_duration = 0.35
init_fov = 85
init_view_pos = 0.838444,0,0.544988
[viewing]
flag_constellation_drawing = true
flag_constellation_name = true
[color]
const_lines_color = 0.28,0.46,0.79
const_names_color = 0.66,0.83,1.0
default_color = 0.68,0.74,0.94
cardinal_color = 0.85,0.45,0.34
[plugins_load_at_startup]
RemoteControl = true
[RemoteControl]
autostart = true
port = {port}
use_password = true
password = {password}
enable_cors = false
"""


def executable(sky):
    if sky.executable:
        path = Path(sky.executable).expanduser()
        if path.suffix.lower() == ".app":
            path = path / "Contents/MacOS/stellarium"
        options = [path]
    else:
        options = [sky.root / "26.4" / APP, Path("/Applications") / APP, Path.home() / "Applications" / APP]
        for base in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
            if os.environ.get(base):
                options.append(Path(os.environ[base]) / "Stellarium/stellarium.exe")
        found = shutil.which("stellarium")
        if found:
            options.append(Path(found))
    for path in options:
        if path.is_absolute() and path.is_file() and os.access(path, os.X_OK):
            return path
    raise FileNotFoundError("未找到 Stellarium，请安装桌面版或在连接设置指定程序路径。")


def launch(sky, start, cancel):
    if not start:
        raise RuntimeError("缺少进程启动权限，可手动启动 Stellarium 后连接。")
    if not LOCK.acquire(blocking=False):
        raise RuntimeError("正在另一窗口启动，请稍后刷新。")
    try:
        try:
            sky.connect()
            return
        except Offline:
            pass
        path = executable(sky)
        shots = sky.profile / "frames"
        sky.profile.mkdir(parents=True, mode=0o700, exist_ok=True)
        shots.mkdir(mode=0o700, exist_ok=True)
        if cancel.is_set():
            raise InterruptedError
        temp = sky.profile / (secrets.token_hex(8) + ".tmp")
        try:
            with temp.open("x", encoding="utf-8") as f:
                temp.chmod(0o600)
                f.write(TEMPLATE.format(password=secrets.token_urlsafe(32), port=sky.port))
            temp.replace(sky.profile / "config.ini")
        finally:
            temp.unlink(missing_ok=True)
        cmd = [str(path), "--user-dir", str(sky.profile), "--full-screen", "no", "--screenshot-dir", str(shots)]
        start(cmd, cwd=str(path.parent), name="Stellarium")
        deadline = time.monotonic() + 50
        while not cancel.wait(0.5):
            try:
                sky.connect()
                return
            except Offline:
                if time.monotonic() >= deadline:
                    raise RuntimeError("启动超时，请检查桌面窗口和 Remote Control 插件后重新连接。") from None
        raise InterruptedError
    finally:
        LOCK.release()


def capture(sky, cancel):
    """仅读取本次动作新产生的完整 PNG，不碰外部实例的相册。"""
    if not sky.managed:
        return None
    with CAPTURE_LOCK:
        if cancel.is_set():
            return None
        return _read_frame(sky, cancel)


def _read_frame(sky, cancel):
    directory = sky.profile / "frames"
    before = set(directory.glob("stellarium-*.png"))
    sky._post("stelaction/do", id="actionSave_Screenshot_Global")
    deadline = time.monotonic() + 6
    while not cancel.wait(0.1) and time.monotonic() < deadline:
        for path in set(directory.glob("stellarium-*.png")) - before:
            if path.is_symlink() or path.stat().st_size > 32_000_000:
                continue
            data = path.read_bytes()
            if data.startswith(b"\x89PNG") and data.endswith(b"IEND\xaeB\x60\x82"):
                path.unlink(missing_ok=True)
                return data
    return None
