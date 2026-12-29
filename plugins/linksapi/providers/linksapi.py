"""LinksAPI 服务商 — 国内直连的 OpenAI 兼容中转网关。

模型列表为「GPT低价特供」分组 /v1/models 实测结果（2026-11-18）；
不同分组可见模型不同，用户可在设置中手动增删模型名。
"""
from drifox_zero.sdk import ProviderDef


def _fetch_models(config):
    """按分组显示模型池，保留网关顺序，区分权限、限流和空分组。"""
    from urllib.parse import urlsplit

    import requests

    base = str(config.get("API_URL") or "").strip().rstrip("/")
    key = str(config.get("API_KEY") or "").strip()
    if not key or not base:
        raise RuntimeError("请先填写 LinksAPI 的 API 地址和分组密钥")
    if key.lower().startswith("bearer "):
        raise RuntimeError("API Key 只填密钥原文，请去掉 Bearer 前缀")
    base = base.removesuffix("/chat/completions").removesuffix("/models")
    try:
        parts = urlsplit(base)
        if parts.scheme not in {"https", "http"} or not parts.hostname or parts.port == 0:
            raise ValueError
    except ValueError:
        raise RuntimeError("API 地址无效，请检查协议、主机名和端口") from None
    headers = {"Authorization": f"Bearer {key}"}
    try:
        response = requests.get(f"{base}/models", headers=headers, timeout=10)
        if response.status_code == 404 and not parts.path:
            response = requests.get(f"{base}/v1/models", headers=headers, timeout=10)
        if response.status_code in (401, 403):
            raise RuntimeError("LinksAPI 拒绝访问，请核对密钥是否有效以及分组访问权限")
        if response.status_code == 429:
            raise RuntimeError("LinksAPI 请求过于频繁，请稍后刷新")
        response.raise_for_status()
        payload = response.json()
    except (requests.RequestException, ValueError) as exc:
        raise RuntimeError("无法读取 LinksAPI 模型目录，请检查网络和 /v1 地址") from exc
    rows = (payload.get("data") or payload.get("models")) if isinstance(payload, dict) else payload
    models = {}
    for row in rows if isinstance(rows, list) else []:
        name = (row.get("id") or row.get("name") or row.get("model")) if isinstance(row, dict) else row
        if not isinstance(name, str) or not name.strip():
            continue
        if not any(word in name.lower() for word in ("image", "embed", "tts", "audio", "whisper", "dall-e", "rerank")):
            models[name.strip()] = None
    if not models:
        raise RuntimeError("当前密钥没有可见的对话模型，请检查控制台分组后刷新")
    return list(models)


def register(registry):
    registry.register(
        ProviderDef(
            name="LinksAPI",
            icon="linksapi",
            api_url="https://linksapi.cn/v1",
            auth_type="bearer",
            default_model="gpt-6.1-sol",
            default_params={"温度": 0.7, "最大Token": 16384},
            register_url="https://linksapi.cn/keys",
            models=[
                "gpt-5.4",
                "gpt-5.5",
                "gpt-5.6-luna",
                "gpt-5.6-sol",
                "gpt-5.6-terra",
                "gpt-6-astra",
                "gpt-6-sol",
                "gpt-6.1-sol",
                "gpt-6.1-terra",
            ],
            family="linksapi",
            capabilities={
                "models_hook": _fetch_models,
                # 低价中转分组无官方能力表，取保守值：
                # context 256K（官方 272K 断崖前留余量）、暂不支持视觉与思考参数
                "token_ratio": 1.00,
                "context_limit": 262144,
                "max_output_tokens": 16384,
                "supports_vision": False,
                "supports_thinking": False,
            },
        )
    )
