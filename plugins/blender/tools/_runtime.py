"""在 DriFox 数据目录准备经校验的官方便携版，不修改系统安装或用户偏好。"""

import hashlib
import platform
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

VERSION = "4.5.18"
BASE_URL = "https://download.blender.org/release/Blender4.5/"
# 来源 https://download.blender.org/release/Blender4.5/blender-4.5.18.sha256
RELEASES = {
    ("darwin", "arm64"): (
        "macos-arm64.dmg",
        "b3d17097e7ae8550183897d4a7455cabb96cfb4dfe9c377d7a9085d23c6cf507",
    ),
    ("darwin", "x64"): ("macos-x64.dmg", "3a63826aa6611f00cfbd1dd6d5861af3c59559a45a7c233c53777b10924dee35"),
    ("linux", "x64"): (
        "linux-x64.tar.xz",
        "1109ac2261edee8d1074283ddefc6f150a7590e1d6c73ac00144ce64cc81ffad",
    ),
    ("win32", "x64"): ("windows-x64.zip", "a30713554b8fe83e92114d7792a75cbc5204333b6edd886852c82195572a6c34"),
    ("win32", "arm64"): (
        "windows-arm64.zip",
        "a714ee15dfb68b67a7bbec837229e00952a562a2e1446bfd153b09673db273d9",
    ),
}


def release():
    cpu = platform.machine().lower()
    arch = {"aarch64": "arm64", "amd64": "x64", "x86_64": "x64"}.get(cpu, cpu)
    return RELEASES.get((sys.platform, arch))


def runtime_dir(ctx):
    root = (ctx or {}).get("env", {}).get("app_data_dir")
    if not root:
        return None
    return Path(root) / "plugin_data" / "blender" / f"blender-{VERSION}"


def executable(folder):
    if sys.platform == "darwin":
        return folder / "Blender.app" / "Contents" / "MacOS" / "Blender"
    return folder / ("blender.exe" if sys.platform == "win32" else "blender")


def check_cancel(ctx):
    cancelled = (ctx or {}).get("is_cancelled")
    if callable(cancelled) and cancelled():
        raise InterruptedError("操作已取消")


class DownloadDeclined(RuntimeError):
    """没有本次下载的明确选择，不得将普通工具授权当成下载许可。"""


_installing = threading.Lock()


def _confirm_download(ctx):
    dispatch = (ctx or {}).get("dispatch_readonly")
    if not callable(dispatch):
        raise DownloadDeclined(
            "当前会话无法显示 DriFox 提问卡，未下载。可在插件设置填写已有 Blender 的路径，"
            "或在支持提问卡的主会话重新准备。"
        )
    question = (
        f"未找到可用的 Blender。要从 download.blender.org 下载 Blender {VERSION} LTS 便携版吗？"
        "约数百 MB，需预留 3 GiB，校验后解压到 DriFox 的 plugin_data/blender 目录。"
    )
    accept = "下载并安装"
    choices = [
        {"label": "暂不下载", "description": "保留当前环境，可在插件设置填写已有程序的路径"},
        {"label": accept, "description": "仅允许这一次下载，无需管理员权限"},
    ]
    deadline = time.monotonic() + 300
    try:
        reply = dispatch(
            "question",
            {"questions": [{"question": question, "options": choices, "multiple": False}]},
            deadline,
        )
    except (OSError, RuntimeError, ValueError) as exc:
        raise DownloadDeclined("提问被取消、超时或不可用，未下载。") from exc
    # 只接受宿主提问卡本题的单一选择。自由文本、跳过和带 [AI 代答] 的回答均不放行。
    expected = f"问题「{question}」的回答：\n【{accept}】"
    if time.monotonic() >= deadline or not isinstance(reply, dict) or reply.get("text") != expected:
        raise DownloadDeclined("没有收到本次下载的明确确认，未下载。")
    check_cancel(ctx)


def _download(path, digest, ctx):
    from urllib.request import urlopen

    checksum = hashlib.sha256()
    started = time.monotonic()
    check_cancel(ctx)
    with urlopen(BASE_URL + path.name, timeout=40) as response, path.open("xb") as file:
        while chunk := response.read(1024 * 1024):
            check_cancel(ctx)
            if time.monotonic() - started > 900:
                raise TimeoutError("下载超过 15 分钟，请检查网络再试")
            if file.tell() + len(chunk) > 1024**3:
                raise ValueError("下载超过预期大小，已停止")
            checksum.update(chunk)
            file.write(chunk)
    if checksum.hexdigest() != digest:
        raise ValueError("Blender 下载不完整或 SHA-256 不匹配，未解包。请检查网络后重试")


def _extract(archive):
    base = archive.parent
    if archive.suffix == ".dmg":
        mount = base / "image"
        folder = base / "portable"
        folder.mkdir()
        run = subprocess.run
        run(
            ["/usr/bin/hdiutil", "attach", "-readonly", "-nobrowse", "-mountpoint", str(mount), str(archive)],
            check=True,
            capture_output=True,
            timeout=120,
        )
        try:
            run(
                ["/usr/bin/ditto", str(mount / "Blender.app"), str(folder / "Blender.app")],
                check=True,
                capture_output=True,
                timeout=180,
            )
        finally:
            run(["/usr/bin/hdiutil", "detach", str(mount)], check=True, capture_output=True, timeout=120)
        return folder
    if archive.suffix == ".zip":
        from zipfile import ZipFile

        with ZipFile(archive) as file:
            file.extractall(base)
        return archive.with_suffix("")
    import tarfile

    with tarfile.open(archive, "r:xz") as file:
        file.extractall(base, filter="data")
    return base / archive.name.removesuffix(".tar.xz")


class UnsupportedVersion(RuntimeError):
    """可启动但版本过低，自动探测可以继续查找。"""


def verify(binary):
    proc = subprocess.run(
        [
            str(binary),
            "--background",
            "--factory-startup",
            "--disable-autoexec",
            "--python-exit-code",
            "17",
            "--python-expr",
            "import bpy; print('DF_BPY ' + bpy.app.version_string)",
        ],
        capture_output=True,
        timeout=90,
        text=True,
        errors="replace",
    )
    version = next((line[7:] for line in proc.stdout.splitlines() if line.startswith("DF_BPY ")), "")
    if proc.returncode or not version:
        raise RuntimeError(
            f"无法启动 Blender 的 bpy，请核对程序与系统兼容性。{(proc.stdout + proc.stderr)[-600:]}"
        )
    if tuple(int(x) for x in version.split(".")[:2]) < (4, 2):
        raise UnsupportedVersion(f"当前 Blender {version} 过旧，请指定 Blender 4.2 或更新版本")
    return version


def install(ctx):
    if not _installing.acquire(blocking=False):
        raise DownloadDeclined("另一项准备工作正在等待确认或安装，本次未下载。")
    try:
        return _install(ctx)
    finally:
        _installing.release()


def _install(ctx):
    dest = runtime_dir(ctx)
    package = release()
    if not package or not dest:
        raise RuntimeError(
            "当前平台或数据目录不支持自动安装，请从 https://www.blender.org/download/ 安装并指定 blender_path"
        )
    check_cancel(ctx)
    if executable(dest).is_file():
        return executable(dest), verify(executable(dest))
    if dest.exists():
        raise RuntimeError(f"便携版目录已存在但没有找到程序，未覆盖 {dest}。请检查目录或指定 blender_path")
    volume = next(path for path in dest.parents if path.exists())
    if shutil.disk_usage(volume).free < 3 * 1024**3:
        raise OSError("可用空间不足，请至少预留 3 GiB 用于下载与解包")
    _confirm_download(ctx)
    if executable(dest).is_file():
        return executable(dest), verify(executable(dest))
    dest.parent.mkdir(parents=True, exist_ok=True)
    filename, digest = package
    # 临时目录和最终目录在同一个卷，只有完整、能启动的程序才可被后续任务发现。
    with tempfile.TemporaryDirectory(prefix=".install-", dir=dest.parent) as tmp:
        archive = Path(tmp) / f"blender-{VERSION}-{filename}"
        _download(archive, digest, ctx)
        check_cancel(ctx)
        folder = _extract(archive)
        check_cancel(ctx)
        version = verify(executable(folder))
        check_cancel(ctx)
        try:
            folder.rename(dest)
        except OSError:
            if not executable(dest).is_file():
                raise
            version = verify(executable(dest))
    return executable(dest), version
