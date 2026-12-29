# -*- coding: utf-8 -*-
"""
服务商插件 — OpenAI 图像生成 / 语音合成

端点与模型取插件库实证：
- 图像：`gpt-image-2` 技能走 OPENAI_BASE_URL 默认 api.openai.com/v1，
  模型 gpt-image-2 / gpt-image-1 / dall-e-3（后者为兼容旧网关）
- 语音：`voice-reply` 走 /v1/audio/speech

与 chat 定义（api.openai.com/v1）路径不同，config_id (URL, KEY) 不撞车。
"""

from drifox_zero.sdk import ProviderDef

_REGISTER_URL = "https://platform.openai.com/api-keys"


def _directory_for(suffix, prefixes):
    """图像和语音共用模型目录，取当前配置的对应能力，避免请求 /audio/speech/models。"""
    def fetch(config):
        import requests

        base = str(config.get("API_URL") or "").strip().rstrip("/").removesuffix(suffix).removesuffix("/models")
        key = str(config.get("API_KEY") or "").strip()
        if not base or not key:
            raise RuntimeError("请先填写 API 地址和 API Key")
        try:
            response = requests.get(f"{base}/models", headers={"Authorization": f"Bearer {key}"}, timeout=10)
            if response.status_code in (401, 403):
                raise RuntimeError("请核对密钥及当前项目的模型读取权限")
            response.raise_for_status()
            payload = response.json()
        except (requests.RequestException, ValueError) as exc:
            raise RuntimeError("模型目录获取失败，请核对 API 地址，或手动选择预置模型") from exc
        rows = payload.get("data") if isinstance(payload, dict) else payload
        if not isinstance(rows, list):
            raise RuntimeError("模型目录格式异常，请检查返回内容是否为模型列表")
        ids = (row.get("id") if isinstance(row, dict) else row for row in rows)
        models = dict.fromkeys(
            mid.strip() for mid in ids if isinstance(mid, str) and mid.strip().startswith(prefixes)
        )
        if not models:
            raise RuntimeError("目录中未发现当前能力对应的模型，请核对授权或手动填写模型 ID")
        return list(models)

    return fetch


def register(registry):
    """注册 OpenAI 多模态能力服务商定义"""
    registry.register(
        ProviderDef(
            name="OpenAI 图像生成",
            icon="大模型",
            api_url="https://api.openai.com/v1/images/generations",
            auth_type="bearer",
            default_model="gpt-image-2",
            models=["gpt-image-2", "gpt-image-1", "dall-e-3"],
            capability_type="image_generation",
            capabilities={"models_hook": _directory_for("/images/generations", ("gpt-image-", "dall-e-"))},
            register_url=_REGISTER_URL,
        )
    )

    registry.register(
        ProviderDef(
            name="OpenAI 语音合成",
            icon="大模型",
            api_url="https://api.openai.com/v1/audio/speech",
            auth_type="bearer",
            default_model="gpt-4o-mini-tts",
            models=["gpt-4o-mini-tts", "tts-1", "tts-1-hd"],
            capability_type="speech_generation",
            capabilities={"models_hook": _directory_for("/audio/speech", ("gpt-4o-mini-tts", "tts-"))},
            register_url=_REGISTER_URL,
        )
    )
