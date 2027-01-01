# -*- coding: utf-8 -*-
"""云端语音识别统一 worker：硅基流动（OpenAI 兼容）+ MiniMax 专有接口。

两类服务协议同构：multipart 上传 WAV（file + model 字段）→ Bearer 认证
→ JSON {"text": ...}。差异仅在 URL / 模型名 / Key，由调用方按引擎组装。

设计约束：
- 纯标准库 urllib 手写 multipart：宿主为 PyInstaller 打包，未收集
  requests/urllib3，插件因此零第三方依赖，永不因缺依赖不可用。
- API Key / URL / 模型名由调用方（ui/__init__.py）读插件配置后传入，
  本模块不碰存储、不含引擎知识。
- 线程模型：后台线程 + Qt 信号，信号回主线程；transcribe_wav 纯函数便于单测。
- 短录音（≤60s ≈ ≤1.9MB）一次读入内存构造请求体，无流式必要。
- 超时 30s：免费通道限流时常表现为「挂起不响应」，超时后由上层走备用引擎。
"""

from __future__ import annotations

import json
import uuid
from pathlib import Path
from threading import Event, Thread
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from loguru import logger
from PyQt5.QtCore import QObject, pyqtSignal

# 上传总超时（秒）。60 秒音频云端识别通常 1~3 秒返回，超时兜防线程悬挂
_TIMEOUT_SEC = 30.0

_boundary = f"----drifoxvoice{uuid.uuid4().hex}"


def transcribe_wav(url: str, model: str, api_key: str, wav_path: str | bytes) -> str:
    """纯函数：上传一条 WAV → 文本。无 Qt 依赖，便于单元测试。

    在 worker 线程内调用。失败抛异常（消息已人话化），上层据此走备用引擎。
    """
    key = (api_key or "").strip()
    if not key:
        raise ValueError("API Key 为空，请到 设置 → 语音听写配置 填写")

    audio = wav_path if isinstance(wav_path, bytes) else Path(wav_path).read_bytes()
    payload = request_transcript(url, model, key, audio, _TIMEOUT_SEC)
    text = payload.get("text")
    text = (text or "").strip()
    if not text:
        usage = payload.get("usage") or {}
        seconds = usage.get("seconds") if isinstance(usage, dict) else None
        tail = f"（{seconds} 秒音频）" if seconds else ""
        raise RuntimeError(f"未识别到语音{tail}，请对准麦克风说话后稍停再停止")
    logger.info(f"[voice-input] 云端识别完成: {len(text)} 字")
    return text


def request_transcript(url: str, model: str, key: str, wav: bytes, timeout: float) -> dict:
    """保留分段、说话人等原始识别字段，供会议纪要解析。"""
    body = _build_multipart(
        fields={"model": model},
        file_bytes=wav,
    )
    request = Request(
        url,
        data=body,
        headers={
            "Authorization": f"Bearer {key}",
            "Content-Type": f"multipart/form-data; boundary={_boundary}",
        },
        method="POST",
    )
    try:
        with urlopen(request, timeout=timeout) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
    except HTTPError as e:
        hint = {
            401: "API Key 无效或无权限",
            402: "请检查服务商余额和额度",
            403: "API Key 无效或无权限",
            404: "端点或模型不存在",
            429: "请求被限流，请稍后重试",
        }.get(e.code, "服务请求失败")
        if e.code == 402:
            try:
                reason = e.read(2048).decode("utf-8", "ignore").lower()
            except Exception:
                reason = ""
            if "insufficient balance" in reason or "insufficient_balance" in reason:
                hint = "账户余额不足，请更换服务或充值"
        raise RuntimeError(f"{hint}（HTTP {e.code}）") from e
    except (TimeoutError, URLError) as e:
        if isinstance(e, TimeoutError) or "timed out" in str(e):
            raise RuntimeError("服务响应超时，请稍后重试") from e
        raise RuntimeError("无法连接识别服务，请检查网络及端点") from e
    except (json.JSONDecodeError, UnicodeDecodeError) as e:
        raise RuntimeError("服务返回了无法解析的内容") from e

    if not isinstance(payload, dict):
        raise RuntimeError("服务返回了无法解析的内容")
    base = payload.get("base_resp") or {}
    if not isinstance(base, dict):
        raise RuntimeError("服务响应格式异常")
    err = payload.get("error")
    code = base.get("status_code")
    if err or code not in (None, 0, "0"):
        detail = (err.get("message") or err.get("code")) if isinstance(err, dict) else err
        detail = detail or base.get("status_msg") or code or "未知错误"
    elif payload.get("code") not in (None, 0, "0", 200, "200") and payload.get("message"):
        detail = payload["message"]
    elif "text" in payload and not isinstance(payload["text"], str):
        raise RuntimeError("服务返回的文本格式异常")
    elif "text" not in payload and not isinstance(payload.get("segments"), list):
        detail = base.get("status_msg") or payload.get("message") or "服务未返回识别字段"
    else:
        return payload
    raise RuntimeError("服务返回错误：" + str(detail).replace(key, "••••")[:120])


def make_probe_wav() -> str:
    """生成 1 秒 440Hz 正弦 WAV（16kHz / 单声道 / 16bit），供连通性测试使用。

    用音调而不是静音：部分平台对纯静音直接判「无效音频」返回 4xx，
    会把「配置正确」误报成失败。调用方负责删除返回的临时文件。
    """
    import math
    import os
    import struct
    import tempfile

    rate = 16000
    frames = bytearray()
    for i in range(rate):
        frames += struct.pack("<h", int(8000 * math.sin(2 * math.pi * 440 * i / rate)))
    fd, path = tempfile.mkstemp(suffix=".wav", prefix="drifox_asr_probe_")
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(struct.pack(
                "<4sI4s4sIHHIIHH4sI", b"RIFF", 36 + len(frames), b"WAVE", b"fmt ",
                16, 1, 1, rate, rate * 2, 2, 16, b"data", len(frames),
            ))
            stream.write(frames)
    except Exception:
        Path(path).unlink(missing_ok=True)
        raise
    return path


def probe_asr(url: str, model: str, api_key: str, wav_path: str) -> str:
    """连通性探测：只校验服务可达与凭据有效，不要求识别出文字。

    与 transcribe_wav 的差异：识别文本为空**不算失败**（测试音频是音调，
    服务端识别为空属正常）。返回一句人话结论；不可用时抛 RuntimeError。
    """
    key = (api_key or "").strip()
    if not key:
        raise ValueError("API Key 为空")

    request_transcript(url, model, key, Path(wav_path).read_bytes(), _TIMEOUT_SEC)
    return "可用（HTTP 200）"


def _build_multipart(fields: dict[str, str], file_bytes: bytes) -> bytes:
    """构造 multipart/form-data 请求体（音频固定文件名 audio.wav）。"""
    lines: list[bytes] = []
    for name, value in fields.items():
        lines.append(
            f'--{_boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode(
                "utf-8"
            )
        )
    lines.append(
        (
            f'--{_boundary}\r\nContent-Disposition: form-data; name="file"; '
            f'filename="audio.wav"\r\nContent-Type: audio/wav\r\n\r\n'
        ).encode("utf-8")
    )
    lines.append(file_bytes)
    lines.append(b"\r\n")
    lines.append(f"--{_boundary}--\r\n".encode("utf-8"))
    return b"".join(lines)


class RecognizeWorker(QObject):
    """后台只持有请求数据，不持有窗口。取消时无需等待网络超时。"""

    done = pyqtSignal(str, str)

    def __init__(self, audio: bytes, url: str | None, model: str, api_key: str):
        super().__init__()
        self._args = (url, model, api_key, audio)
        self._cancelled = Event()

    def cancel(self):
        self._cancelled.set()

    def start(self):
        Thread(target=self._run, daemon=True, name="voice-input").start()

    def _run(self):
        if self._cancelled.is_set():
            return
        text = error = ""
        try:
            if self._args[0] is None:
                from .local_recognizer import recognize

                text = recognize(self._args[3], self._cancelled)
            else:
                text = transcribe_wav(*self._args)
        except (ValueError, RuntimeError) as exc:
            key = self._args[2]
            error = (str(exc).replace(key, "••••") if key else str(exc))[:160]
        except Exception as exc:
            logger.warning(f"[voice-input] 识别请求异常：{type(exc).__name__}")
            error = "识别请求异常，请检查网络和模型配置"
        finally:
            self._args = ()
        if not self._cancelled.is_set():
            self.done.emit(text, error)
