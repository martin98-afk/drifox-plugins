"""macOS 普通话识别。只运行插件自带脚本，仅使用本机已安装的模型。"""

from __future__ import annotations

import re
import sys
import time
from pathlib import Path

LOCAL_KEY = "macos_local"
LOCAL_SERVICE = (None, "zh_CN", "", "本机普通话")


def supported():
    if sys.platform != "darwin":
        return False
    import platform

    return int(platform.mac_ver()[0].split(".")[0] or 0) >= 26


def local_enabled(read):
    """设置卡和按钮共用平台默认值，用户明确关闭后始终使用云端。"""
    return supported() and read(LOCAL_KEY, True) is True


def recognize(audio=None, cancelled=None):
    """后台调用。无音频只检查环境。有音频时通过管道传输 PCM，取消即终止。"""
    if not supported():
        raise RuntimeError("本机普通话识别需要 macOS 26 或更高版本")
    import subprocess

    from .wav_utils import parse_wav_header

    tools = subprocess.run(
        ["/usr/bin/xcode-select", "-p"], capture_output=True, timeout=5, check=False,
    )
    if tools.returncode or not Path("/usr/bin/swift").exists():
        raise RuntimeError("请先安装适用于 macOS 26 的 Xcode 命令行工具")
    args = ["/usr/bin/swift", str(Path(__file__).with_name("transcribe.swift"))]
    pcm = b""
    if audio is None:
        args.append("--check")
    else:
        rate, channels, bits, offset = parse_wav_header(audio)
        if not offset or (rate, channels, bits) != (16000, 1, 16):
            raise ValueError("本机识别需要 16 kHz 单声道 16 位录音")
        size = int.from_bytes(audio[offset - 4 : offset], "little")
        pcm = audio[offset : offset + size]
    with subprocess.Popen(
        args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
    ) as process:
        deadline = time.monotonic() + 60
        try:
            while True:
                if cancelled is not None and cancelled.is_set():
                    return ""
                if time.monotonic() >= deadline:
                    raise RuntimeError("本机识别超时，请重试")
                try:
                    output, _ = process.communicate(pcm, timeout=0.25)
                    break
                except subprocess.TimeoutExpired:
                    pcm = None
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()
    if process.returncode == 2:
        raise RuntimeError("本机缺少简体中文语音模型，请在系统设置中检查普通话听写")
    if process.returncode in (3, 4):
        raise RuntimeError("本机语音分析失败，请重新录音")
    if process.returncode:
        raise RuntimeError("无法运行本机识别，请检查 macOS 和 Xcode 命令行工具版本")
    if audio is None:
        return "简体中文模型已就绪"
    text = re.sub(r"[ \t]+([，。？！、；：])", r"\1", output.decode("utf-8").strip())
    if not text:
        raise RuntimeError("未识别到语音，请检查麦克风")
    return text
