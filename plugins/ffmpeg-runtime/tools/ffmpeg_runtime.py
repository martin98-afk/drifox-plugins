# -*- coding: utf-8 -*-
"""ffmpeg-runtime —— 把随包的 FFmpeg（ffmpeg + ffprobe）注入宿主进程 PATH。

## 为什么需要

宿主与插件生态里依赖 FFmpeg 的功能面很宽：

- 视频处理：剪辑、转码、抽帧、拼接、压缩、字幕烧录
- 音频处理：提取音轨、转 MP3、响度/时长分析
- 大量视频类插件（video-shotcraft、cel-anime-film、music-studio 等）直接
  调用 ``ffmpeg`` / ``ffprobe`` 命令行

用户机器没装 FFmpeg 时这些功能整体不可用。本插件按平台随包分发静态
FFmpeg，加载时注入 PATH。

## 注入策略

1. 系统已有 ffmpeg 与 ffprobe → 不动 PATH（不覆盖用户自装环境）
2. 系统只有一个 → 把包内目录**追加**到 PATH 末尾补齐缺失的那个（不改变
   已有命令的解析优先级）
3. 系统都没有、随包完整 → 前置注入
4. 都没有 → 返回 False

## 注入幂等

``register`` 会被 watcher 在插件热重载时重复调用；注入用「已在本进程
PATH 的对应位置就跳过」判据，重复调用是安全的。
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

#: 插件根目录（本文件在 <plugin>/tools/ 下）
PLUGIN_ROOT = Path(__file__).resolve().parent.parent

#: 当前平台的 deps 子目录名（与 build_plugin_tarballs.PLATFORMS 一致）
_PLATFORM = {"win32": "win32", "darwin": "darwin"}.get(sys.platform, "linux")

#: 随包运行时所在目录（ffmpeg/ffprobe 平铺在这里）
BIN_DIR = PLUGIN_ROOT / "deps" / _PLATFORM

#: 各平台可执行文件名
_FFMPEG_EXE = "ffmpeg.exe" if _PLATFORM == "win32" else "ffmpeg"
_FFPROBE_EXE = "ffprobe.exe" if _PLATFORM == "win32" else "ffprobe"


def _log(msg: str) -> None:
    """不依赖宿主 logger 的兜底日志。"""
    try:
        from loguru import logger

        logger.info(f"[ffmpeg-runtime] {msg}")
    except Exception:
        print(f"[ffmpeg-runtime] {msg}", file=sys.stderr)


def bundled_ffmpeg_available() -> bool:
    """随包 ffmpeg 是否完整可用（文件存在性检查）。"""
    return (BIN_DIR / _FFMPEG_EXE).is_file()


def bundled_ffprobe_available() -> bool:
    return (BIN_DIR / _FFPROBE_EXE).is_file()


def _system_has(name: str) -> bool:
    """PATH 里是否已有该可执行文件（**不含**本插件目录）。"""
    bin_norm = os.path.normcase(str(BIN_DIR))
    for entry in os.environ.get("PATH", "").split(os.pathsep):
        if not entry or os.path.normcase(entry) == bin_norm:
            continue
        cand = os.path.join(entry, name)
        if os.path.isfile(cand) and os.access(cand, os.X_OK):
            return True
    return False


def system_ffmpeg_available() -> bool:
    return _system_has(_FFMPEG_EXE)


def system_ffprobe_available() -> bool:
    return _system_has(_FFPROBE_EXE)


def inject_path(prepend: bool = True) -> bool:
    """把自带运行时目录加入 PATH（幂等）。

    Args:
        prepend: True=前置，让包内命令优先（系统完全没有 ffmpeg）；
                 False=追加到末尾，只补缺失命令（系统已有其一），否则
                 包内目录会顶掉用户自装版本——与「系统已有就不覆盖」冲突。

    Returns:
        True = 已就位；False = 包不完整，未改动 PATH
    """
    if not (bundled_ffmpeg_available() or bundled_ffprobe_available()):
        return False

    want = [str(BIN_DIR)]
    entries = [p for p in os.environ.get("PATH", "").split(os.pathsep) if p]
    want_norm = {os.path.normcase(p) for p in want}

    probe = entries[: len(want)] if prepend else entries[len(entries) - len(want) :]
    if [os.path.normcase(p) for p in probe] == [os.path.normcase(p) for p in want]:
        return True

    # 移除历史条目再插入：插件更新换目录后不留重复项
    rest = [p for p in entries if os.path.normcase(p) not in want_norm]
    os.environ["PATH"] = os.pathsep.join([*want, *rest] if prepend else [*rest, *want])
    return True


def invalidate_host_caches() -> None:
    """清宿主里与命令可用性相关的缓存（目前宿主没有专门缓存，留给将来）。"""
    try:
        from app.plugins.sdk import get_gateway

        gw = get_gateway()
        if gw is not None and hasattr(gw, "refresh_launcher_paths"):
            gw.refresh_launcher_paths()
    except Exception:
        pass


def _verify(exe: Path, args: list[str], label: str) -> bool:
    """实际跑一次确认可执行。"""
    try:
        r = subprocess.run(
            [str(exe), *args],
            capture_output=True,
            text=True,
            timeout=60,
            env={
                **os.environ,
                "PATH": str(BIN_DIR) + os.pathsep + os.environ.get("PATH", ""),
            },
        )
    except (OSError, subprocess.SubprocessError) as e:
        _log(f"{label} 无法执行: {e}")
        return False
    if r.returncode != 0:
        _log(f"{label} 自检失败: {(r.stderr or r.stdout).strip()[:200]}")
        return False
    first = (r.stdout or "").strip().splitlines()[0] if r.stdout else ""
    _log(f"{label} 可用: {first}")
    return True


def ensure_ffmpeg() -> bool:
    """按优先级确保有可用 ffmpeg，返回「最终有没有 ffmpeg」。"""
    has_sys_ffmpeg = system_ffmpeg_available()
    has_sys_ffprobe = system_ffprobe_available()

    if has_sys_ffmpeg and has_sys_ffprobe:
        _log("系统已有 ffmpeg 与 ffprobe，跳过注入（不覆盖用户自装环境）")
        return True

    has_bundle = bundled_ffmpeg_available() and bundled_ffprobe_available()
    if not has_bundle:
        _log(f"随包 ffmpeg 不完整: {BIN_DIR}")
        return has_sys_ffmpeg

    if has_sys_ffmpeg or has_sys_ffprobe:
        missing = [
            name
            for name, ok in (("ffmpeg", has_sys_ffmpeg), ("ffprobe", has_sys_ffprobe))
            if not ok
        ]
        if inject_path(prepend=False):
            _log(
                f"系统缺 {'/'.join(missing)}，已把随包版本追加到 PATH 末尾"
                "（不改变已有命令的解析优先级）"
            )
        return True

    if not _verify(BIN_DIR / _FFMPEG_EXE, ["-version"], "随包 ffmpeg"):
        return False
    if not inject_path():
        return False
    invalidate_host_caches()
    _log(f"已注入随包 ffmpeg 到 PATH: {BIN_DIR}")
    _verify(BIN_DIR / _FFPROBE_EXE, ["-version"], "随包 ffprobe")
    return True


def register(_registry=None) -> None:
    """tools 组件入口：ToolRegistry 首次消费时被调用。

    本插件不注册任何工具，只完成 PATH 注入这一副作用。
    """
    try:
        ensure_ffmpeg()
    except Exception as e:  # noqa: BLE001 - 插件加载失败不应拖垮宿主启动
        _log(f"注入失败（不影响宿主其余功能）: {e}")
