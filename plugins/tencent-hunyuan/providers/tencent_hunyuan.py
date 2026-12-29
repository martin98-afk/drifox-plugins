# -*- coding: utf-8 -*-
"""
服务商插件 — Tencent Hunyuan (TokenHub)

数据全部由本插件声明：icon / API URL / 默认参数 / 模型列表 /
models.dev 映射 / family 能力。
腾讯混元 Hy 系列经腾讯云 TokenHub 开放，OpenAI 兼容协议
（/v1/chat/completions），Bearer 鉴权，无需自定义 model_adapter。
协议走系统 openai-family（通用兜底适配器），Hy4 preview 当前在
WorkBuddy/CodeBuddy 限免两周（约 2026-09-11 止），Hy3 免费延至 2026-09-30。
"""

from drifox_zero.sdk import ProviderDef


# TokenHub 为 OpenAI 兼容网关，能力取 Hy 系列公共交集
_TENCENT_HUNYUAN_CAPABILITIES = {
    "context_limit": 1000000,
    "max_output_tokens": 8192,
    "absolute_limit": 65536,
    "supports_vision": False,
    "supports_thinking": True,
    "thinking_param": "thinking",
}


def _fetch_models(config):
    """按 TokenHub 账号列出混元模型，把用户配置中的已知型号排在前面。"""
    from urllib.parse import urlsplit

    import requests

    key = str(config.get("API_KEY") or "").strip()
    base = str(config.get("API_URL") or "").strip().rstrip("/")
    if not base or not key:
        raise RuntimeError("请填写 TokenHub 的 API 地址和 API Key")
    if key.lower().startswith("bearer "):
        raise RuntimeError("请输入 TokenHub 密钥原文，去掉 Bearer 前缀")
    base = base.removesuffix("/chat/completions").removesuffix("/models")
    try:
        parts = urlsplit(base)
        if parts.scheme not in {"https", "http"} or not parts.hostname or parts.port == 0:
            raise ValueError
    except ValueError:
        raise RuntimeError("API 地址无效，请检查协议、主机名和端口") from None
    try:
        response = requests.get(f"{base}/models", headers={"Authorization": f"Bearer {key}"}, timeout=10)
        if response.status_code == 404 and not parts.path:
            response = requests.get(f"{base}/v1/models", headers={"Authorization": f"Bearer {key}"}, timeout=10)
        if response.status_code in (401, 403):
            raise RuntimeError("请在 TokenHub 核对 API Key 的可访问范围，确认已勾选目标模型")
        if response.status_code == 404:
            raise RuntimeError("当前网关未提供模型目录，请核对 /v1 地址或从预置列表中选择已授权模型")
        response.raise_for_status()
        payload = response.json()
    except (requests.RequestException, ValueError) as exc:
        raise RuntimeError("TokenHub 模型列表读取失败，请检查网络或手动选择已授权模型") from exc
    rows = (payload.get("data") or payload.get("models")) if isinstance(payload, dict) else payload
    models = {}
    for row in rows if isinstance(rows, list) else []:
        name = (row.get("id") or row.get("name") or row.get("model")) if isinstance(row, dict) else row
        if isinstance(name, str) and name.strip().lower().startswith(("hy", "hunyuan")):
            models[name.strip()] = None
    if not models:
        raise RuntimeError("当前账号未列出混元模型，请核对 TokenHub 授权或手动填写模型 ID")
    selected = str(config.get("模型名称") or "").strip()
    return sorted(models, key=lambda model: model != selected)


def register(registry):
    """注册 Tencent Hunyuan (TokenHub) 服务商定义"""
    registry.register(
        ProviderDef(
            name="Tencent Hunyuan",
            icon="tencenthunyuan",
            api_url="https://tokenhub.tencentmaas.com/v1",
            auth_type="bearer",
            default_model="hy4-preview",
            default_params={
                "温度": 0.7,
                "最大Token": 1000000,
            },
            register_url="https://console.cloud.tencent.com/tokenhub/apikey",
            models=[
                "hy4-preview",
                "hy3",
            ],
            models_dev_id="tencent-hunyuan",
            family="tencent-hunyuan",
            capabilities={**_TENCENT_HUNYUAN_CAPABILITIES, "models_hook": _fetch_models},
        )
    )
