# -*- coding: utf-8 -*-
"""
服务商插件 — Ollama（本地推理）

数据全部由本插件声明（万物为插件）：icon / API URL / 默认参数 / 模型列表 /
models.dev 映射 / family 能力。
"""

from drifox_zero.sdk import ProviderDef


def _fetch_models(config):
    """仅请求当前配置的模型列表，保留能对话的视觉模型和完整标签。"""
    from urllib.parse import urlsplit

    import requests

    base = str(config.get("API_URL") or "").strip().rstrip("/")
    if not base:
        raise RuntimeError("请填写 Ollama 地址，默认 http://localhost:11434/v1")
    base = base.removesuffix("/chat/completions").removesuffix("/models")
    try:
        parts = urlsplit(base)
        if parts.scheme not in {"http", "https"} or not parts.hostname or parts.port == 0:
            raise ValueError
    except ValueError:
        raise RuntimeError("Ollama 地址无效，请确认格式为 http://localhost:11434/v1") from None
    if not parts.path:
        base += "/v1"
    host = parts.hostname
    options = {"proxies": {"no_proxy": host}} if host in {"localhost", "127.0.0.1", "::1"} else {}
    try:
        response = requests.get(f"{base}/models", timeout=10, **options)
        response.raise_for_status()
        payload = response.json()
    except (requests.RequestException, ValueError) as exc:
        raise RuntimeError("无法获取 Ollama 模型，请确认本地服务已启动、端口正确且 API 地址以 /v1 结尾") from exc
    rows = (payload.get("data") or payload.get("models")) if isinstance(payload, dict) else payload
    models = {}
    for row in rows if isinstance(rows, list) else []:
        name = (row.get("id") or row.get("name") or row.get("model")) if isinstance(row, dict) else row
        if not isinstance(name, str) or not name.strip():
            continue
        if not any(term in name.lower() for term in ("embed", "rerank", "bge-")):
            models[name.strip()] = None
    if not models:
        raise RuntimeError("没有找到本地对话模型，请先在 Ollama 下载模型，再点「获取模型列表」")
    return list(models)


def register(registry):
    """注册 Ollama 服务商定义"""
    registry.register(
        ProviderDef(
            name="Ollama",
            icon="Ollama",
            api_url="http://localhost:11434/v1",
            auth_type="none",
            preset_urls=["http://localhost:11434/v1", "http://127.0.0.1:11434/v1"],
            default_model="llama3",
            default_params={
                "API_KEY": "not-needed",
                "温度": 0.7,
                "最大Token": 200000,
            },
            register_url="https://ollama.com",
            models=[
                "llama3",
                "llama3.1",
                "qwen2.5",
                "qwen2.5-coder",
                "mistral",
                "phi3",
            ],
            models_dev_id="ollama-cloud",
            family="ollama",
            capabilities={
                "models_hook": _fetch_models,
                "context_limit": 200000,
                "max_output_tokens": 8192,
                "absolute_limit": 65536,
                "supports_vision": True,
                "supports_thinking": False,
                "thinking_param": None,
            },
        )
    )