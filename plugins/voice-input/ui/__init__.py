# -*- coding: utf-8 -*-
"""voice-input UI 插件：输入框按钮 → 录音 → 本机或云端识别 → 文本插入输入框光标处。

每次听写由独立会话管理录音、识别、重试和回填。浮窗取消或 Esc 放弃本轮。
仅插件自定义的自动模式允许从硅基流动转用 MiniMax。

录音后端按平台分派（manifest platforms 声明 windows / darwin）：
- Windows：winmm (mciSendStringW)，见 recorder.py
- macOS：AVFoundation (AVAudioRecorder)，见 recorder_mac.py；需宿主声明
  NSMicrophoneUsageDescription，首次点按钮会弹系统授权弹窗
"""

from __future__ import annotations

import sys
from typing import Any, Dict

from loguru import logger

PLUGIN_NAME = "voice-input"
_BUTTON_ID = "voice-input"
_TOOLTIP = "语音听写（点击开始，再点结束，文字插入输入框）"

# 云端引擎端点（协议同构：multipart 上传 + Bearer + {"text": ...}）
_SILICONFLOW_URL = "https://api.siliconflow.cn/v1/audio/transcriptions"
_MINIMAX_URL = "https://api.minimaxi.com/v1/speech_to_text"
_MINIMAX_MODEL = "asr-1.0"
_SILICONFLOW_DEFAULT_MODEL = "Qwen/Qwen3-ASR-1.7B"

_active = None  # 当前听写会话


def _icons_dir():
    from pathlib import Path

    return Path(__file__).resolve().parent / "icons"


def _notify(main_widget, kind: str, title: str, msg: str) -> None:
    """只向发起操作的对话反馈，忽略切页或销毁后迟到的结果。"""
    if main_widget is None:
        return
    try:
        from drifox_zero.sdk import InfoBar, InfoBarPosition

        if not main_widget.isVisible():
            return
        for previous in main_widget.findChildren(InfoBar):
            if previous.parentWidget() is main_widget and previous.property("voiceSource") == PLUGIN_NAME:
                previous.close()
        factory = {
            "success": InfoBar.success,
            "warning": InfoBar.warning,
            "error": InfoBar.error,
            "info": InfoBar.info,
        }.get(kind, InfoBar.info)
        bar = factory(
            title,
            msg,
            parent=main_widget,
            position=InfoBarPosition.TOP,
            duration=3500,
        )
        if bar is not None:
            bar.setProperty("voiceSource", PLUGIN_NAME)
    except Exception as e:  # noqa: BLE001 — 提示失败不影响主流程
        logger.warning(f"[voice-input] InfoBar 提示失败: {e}")


def _read_config() -> Dict[str, Any]:
    """读插件配置。主程序未注入配置系统/读取失败时返回空 dict（调用方拦截并提示）。

    额外返回 `host_chain` 与 `config_error`：选了主程序实例时只用该实例，
    解析失败不套用插件自填 Key（界面上看不见的旧配置不应生效）。

    普通项与两个 API key 都走 plugin.config.read；key 是 password 类型字段，
    存储层自动走系统密钥库（插件侧无感知）。
    """
    try:
        from drifox_zero.sdk import caps_for

        from .local_recognizer import LOCAL_KEY, LOCAL_SERVICE
        from .host_source import HOST_CONFIG_ERROR, HOST_MODEL_KEY, HOST_PROVIDER_KEY, resolve_override

        read = caps_for("plugin.config.read", plugin=PLUGIN_NAME, surface="ui")
        if read(LOCAL_KEY, False) is True:
            return {"host_chain": LOCAL_SERVICE}
        host_provider = str(read(HOST_PROVIDER_KEY, "") or "").strip()
        host_model = str(read(HOST_MODEL_KEY, "") or "").strip()
        host_query = f"{host_provider}:{host_model}" if host_provider and host_model else host_provider
        host = resolve_override(PLUGIN_NAME, host_query) if host_provider else None
        host_chain = None
        config_error = ""
        if host:
            host_chain = (
                host["api_url"],
                host["api_model"] or _SILICONFLOW_DEFAULT_MODEL,
                host["api_key"],
                host["name"],
            )
        elif host_provider:
            config_error = HOST_CONFIG_ERROR
        return {
            "provider": str(read("provider", "") or "auto"),
            "sf_key": str(read("siliconflow_api_key", "") or "").strip(),
            "sf_model": str(read("siliconflow_model", "") or "").strip()
            or _SILICONFLOW_DEFAULT_MODEL,
            "mm_key": str(read("minimax_api_key", "") or "").strip(),
            "host_chain": host_chain,
            "config_error": config_error,
        }
    except Exception as e:  # noqa: BLE001 — 配置不可用不崩，交给调用方提示
        logger.warning(f"[voice-input] 读取插件配置失败: {e}")
        return {}


def _build_chain(cfg: Dict[str, Any]) -> list:
    """按当前配置来源生成识别链 [(url, model, key, 名称), ...]，头部优先。

    - 选了主程序实例：只用该实例（解析失败时链为空，由调用方提示）；
    - auto：硅基流动优先，MiniMax（配了 key）作备用；
    - siliconflow / minimax：仅用对应单引擎。
    """
    p = cfg.get("provider", "auto")
    chain: list = []
    if cfg.get("host_chain"):
        return [cfg["host_chain"]]
    if cfg.get("config_error"):
        return []
    if p in ("auto", "siliconflow") and cfg.get("sf_key"):
        chain.append((_SILICONFLOW_URL, cfg["sf_model"], cfg["sf_key"], "硅基流动"))
    if p in ("auto", "minimax") and cfg.get("mm_key"):
        chain.append((_MINIMAX_URL, _MINIMAX_MODEL, cfg["mm_key"], "MiniMax"))
    return chain


def _make_recorder(wav_path: str):
    """按平台造录音器：macOS 走 AVFoundation，其余（Windows）走 winmm。

    两端接口同构：start() → stop_and_save(path) → close()。
    Windows 模块顶层绑定 ctypes.windll（win 专属），必须按平台分发绕开 import。
    """
    if sys.platform == "darwin":
        from .recorder_mac import MacVoiceRecorder

        return MacVoiceRecorder(wav_path)
    from .recorder import VoiceRecorder

    return VoiceRecorder()


def _mac_first_use_hint(main_widget) -> None:
    """macOS 首次使用：提示即将弹出系统麦克风授权弹窗（本次录音可能为静音）。"""
    if sys.platform != "darwin":
        return
    try:
        from .recorder_mac import PERM_NOT_DETERMINED, permission_status

        if permission_status() == PERM_NOT_DETERMINED:
            _notify(
                main_widget,
                "info",
                "语音听写",
                "首次使用需授权麦克风：请在系统弹窗点「允许」，建议允许后再录一次",
            )
    except Exception as e:  # noqa: BLE001 — 提示失败不影响录音主流程
        logger.warning(f"[voice-input] 权限提示失败（忽略）: {e}")


def _on_local_clicked(context):
    _on_button_clicked(context, local=True)


def _on_button_clicked(context: Dict[str, Any], *, local=False) -> None:
    """工具栏只操作发起窗口的听写。"""
    global _active
    from .dictation import Dictation

    owner = context.get("main_widget")
    if _active is not None:
        if _active.owner is not owner or not _active.at_origin():
            _notify(owner, "info", "语音听写", "请回到发起听写的对话，或在浮窗取消")
        elif local and _active.state in ("recording", "retry"):
            _active.use_local()
        else:
            _active.advance()
        return

    from .local_recognizer import LOCAL_SERVICE

    cfg = {} if local else _read_config()
    chain = [LOCAL_SERVICE] if local else _build_chain(cfg)
    if not chain:
        message = cfg.get("config_error") or "请在设置 → 语音听写配置中选择服务商或填写 Key"
        _notify(owner, "error", "语音听写", message)
        return
    if owner is None:
        return
    _active = Dictation(owner, context.get("session_id"), chain)
    _active.start()


def _finished(session) -> None:
    global _active
    if _active is session:
        _active = None


def unload_ui(registry) -> None:
    """热重载和卸载都要释放设备，并让迟到的结果失效。"""
    if _active is not None:
        _active.cancel()


class _Transcription:
    """共享固定地址的硅基流动转写，调用方只提交音频，不提供请求地址或文件路径。"""

    def __init__(self, read):
        self._read = read

    def available(self):
        return bool(str(self._read("siliconflow_api_key", "") or "").strip())

    def transcribe(self, wav: bytes, model: str, timeout: float = 90):
        from .cloud_recognizer import request_transcript

        key = str(self._read("siliconflow_api_key", "") or "").strip()
        if not key:
            raise RuntimeError("语音听写未配置硅基流动 API Key")
        if not isinstance(wav, bytes) or wav[:4] != b"RIFF" or wav[8:12] != b"WAVE":
            raise ValueError("需要 WAV 音频")
        if not isinstance(model, str) or not model.strip() or "\r" in model or "\n" in model:
            raise ValueError("语音模型名无效")
        return request_transcript(_SILICONFLOW_URL, model, key, wav, min(600, max(1, float(timeout))))


def register_ui(registry) -> None:
    """注册输入框按钮。热重载时主程序重新调用本函数。"""
    # 热重载兼容：清理旧子模块缓存（避免 Python 用旧 sys.modules 引用）
    prefix = "ui_plugin_voice_input."
    stale = [k for k in sys.modules if k.startswith(prefix)]
    for k in stale:
        del sys.modules[k]

    from .local_recognizer import supported

    icons = _icons_dir()
    options = {}
    if supported():
        options["on_right_click"] = _on_local_clicked
    registry["ui.slots"](
        "register",
        slot="toolbar:input",
        entry_id=_BUTTON_ID,
        icon_path=str(icons / "mic.svg"),
        icon_light_path=str(icons / "mic_light.svg"),
        tooltip="语音听写（左键按设置录音，右键仅在本机识别普通话）" if options else _TOOLTIP,
        **options,
        on_click=_on_button_clicked,
        position="after:quick-screenshot",
    )
    _register_config_card(registry)
    from drifox_zero.sdk import pool_for

    pool = pool_for(plugin=PLUGIN_NAME, surface="ui")
    service = "service.voice-input:transcribe"
    if pool is not None and service in (pool.declared() or ()) and "plugin.config.read" in pool:
        registry.publish_service(
            service, pool, _Transcription(pool["plugin.config.read"]), methods=("available", "transcribe")
        )
    logger.info("[voice-input] 输入框按钮已注册（麦克风听写）")


def _register_config_card(registry) -> None:
    """注册自绘设置卡，覆盖 E1 自动卡（priority 1 > 0）。

    E1 自动卡放不进「测试连接」按钮：听写配置全是外部服务凭据，
    不验证只能等真说话时才发现 Key 无效。自绘卡同时把 config_schema 里
    两条 link 字段（获取 Key）以行尾外链形式补回。
    注册失败（旧版宿主无该扩展点）时静默降级回 E1 自动卡，不影响听写。
    """
    try:
        from .config_card import _VoiceInputConfigCard

        registry["ui.slots"](
            "register",
            slot="settings:plugins",
            entry_id=f"{PLUGIN_NAME}-config",
            title="语音听写配置",
            widget_class=_VoiceInputConfigCard,
            priority=1,
        )
    except Exception as e:  # noqa: BLE001 — 降级到 E1 自动卡，不阻断按钮注册
        logger.warning(f"[voice-input] 自绘配置卡注册失败，降级 E1 自动卡: {e}")
