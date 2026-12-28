# -*- coding: utf-8 -*-
"""服务商插件 — 朗坤 Codex Proxy RS 中转站（cpr.朗坤.中国）。

站点实况（2026-12-28 实测，站点标题「Codex Proxy RS」，openresty 网关）：
- 域名：用户给的 punycode 是 `https://cpr.xn--tfs387a.xn--fiqs8s`（解码即
  `https://cpr.朗坤.中国`）。API URL 统一保留 punycode 形式，避免 OpenAI SDK /
  httpx 对 IDN 域名做编码时出现差异；两者指向同一站点。
- 认证：Bearer `sk_-...`（注意前缀带下划线 `sk_-`），按 key 分组。
- 模型：`GET /v1/models` 对本 key 返回 8 个模型，全部经 `/v1/chat/completions`
  与绝大多数经 `/v1/responses` 实测 200（codex-auto-review、gpt-6、gpt-6-astra、
  gpt-6-sol、gpt-6.1-sol、gpt-6.2-astra、gpt-6.2-sol、gpt-6.3-astra）。
  `codex-auto-review` 是上游内部代码审查模型，不进内置对话列表与动态拉取列表。
- 协议：
  * `/v1/responses`（流式 + reasoning.summary + function tools + 各档 effort）实测 200，
    默认经同插件 model_adapters 路由到 Responses 通道（上游是 Codex 账号池，Responses
    能完整拿到思考摘要与工具事件）。用户手选协议入口仍可覆盖。
  * `/v1/chat/completions`（流式/非流式/工具调用/图片 `image_url`）全部 200，
    `reasoning_effort`（none/low/medium/high/xhigh/max）与 `thinking={"type":"disabled"}`
    均被接受，`temperature` 也容忍；手动切回 chat/completions 同样可用。
  * `/v1/messages`（Anthropic）对当前分组回 503「no eligible account for this request」，
    故认证方式固定 `bearer`，不走 anthropic 通道。
- 额度：`GET /v1/usage` 带 Bearer sk- key 直接返回 JSON：
  `{"unit":"USD",
    "daily":{"total":"1000","used":"0.174…","remaining":"999.82…","resetsAt":"…"},
    "weekly":{"total":null,"used":"0.174…","remaining":null,"resetsAt":"…"}}`。
  站点没有充值钱包接口，也没有 5 小时窗口；这里只用 `balance_fetcher` 把
  `daily.remaining`（今日剩余配额）显示在左下角余额角标，tooltip 注明「今日剩余配额」。
  不使用 `coding_plan_fetcher`：宿主圆环固定标签是 5小时/每周/每月，而该站只有日额度，
  硬塞进去会显示错误的窗口名称。
- 上游提示注入：上游是 Codex 账号池，请求会被注入约 3.5K~4.2K token 的系统提示
  （自带前缀缓存，cached_tokens 按折扣计费），属上游固有行为。
- models_dev_id 留空：GPT-6 系私有编号在 models.dev 易错配窗口/价格。
"""

from pathlib import Path
from typing import Any, Dict, List, Optional

try:
    from drifox_zero.sdk import ProviderDef
except ImportError:  # 兼容 0.8.0 之前的 app.plugins 导入路径
    from app.plugins.registries.provider_registry import ProviderDef

_SITE_URL = "https://cpr.xn--tfs387a.xn--fiqs8s"
_API_URL = f"{_SITE_URL}/v1"

# 当前 key 下实测 200 的对话模型（不含内部审查专用 codex-auto-review）
_GPT_MODELS: List[str] = [
    "gpt-6.3-astra",
    "gpt-6.2-astra",
    "gpt-6.2-sol",
    "gpt-6.1-sol",
    "gpt-6-astra",
    "gpt-6-sol",
    "gpt-6",
]

# 非对话用途模型：不进内置列表与「获取模型列表」结果（用户仍可按需手动填写）
_NON_CHAT_IDS = {"codex-auto-review"}

_GPT_CAPABILITIES: Dict[str, Any] = {
    "context_limit": 400000,
    "max_output_tokens": 32768,
    "absolute_limit": 128000,
    "supports_vision": True,
    "supports_thinking": True,
    "thinking_param": "reasoning_effort",
    "reasoning_effort_param": "reasoning_effort",
    "reasoning_effort_values": ["low", "medium", "high", "xhigh"],
}

_PROVIDER_DIR = Path(__file__).resolve().parent


def _headers(api_key: str) -> Dict[str, str]:
    return {
        "Authorization": f"Bearer {api_key}",
        "Accept": "application/json",
    }


def _base_v1(config: Dict[str, Any]) -> str:
    api_url = str((config or {}).get("API_URL", "") or "").strip().rstrip("/")
    return api_url or _API_URL


def _open_json(url: str, api_key: str, timeout: float) -> tuple:
    """GET JSON（禁用系统代理直连）：返回 (payload|None, 成功状态码|HTTP 码, 异常)。"""
    import json
    import urllib.error
    import urllib.request

    req = urllib.request.Request(url, headers=_headers(api_key))
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(req, timeout=timeout) as resp:
            try:
                return json.loads(resp.read().decode("utf-8", errors="replace")), resp.status, None
            except Exception as e:
                return None, resp.status, e
    except urllib.error.HTTPError as e:
        return None, e.code, e
    except Exception as e:
        return None, None, e


def _to_float(value: Any) -> Optional[float]:
    if value is None or isinstance(value, bool):
        return None
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None
    if v != v or v in (float("inf"), float("-inf")):
        return None
    return v


def _reset_hours_from_iso(iso_text: Any, now_ts: Optional[float] = None) -> Optional[int]:
    """把 resetsAt ISO 时间换算成最快还有多少小时重置（不足 1 小时也算 1）。"""
    import math
    import time
    from datetime import datetime, timezone

    if not iso_text or not isinstance(iso_text, str):
        return None
    try:
        dt = datetime.fromisoformat(iso_text.strip().replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        ts = float(now_ts) if now_ts is not None else time.time()
        secs = max(0.0, dt.timestamp() - ts)
        return max(1, int(math.ceil(secs / 3600)))
    except Exception:
        return None


def _fetch_models(config: Dict[str, Any]) -> List[str]:
    """「获取模型列表」：GET /v1/models 返回当前 Key 的真实可用对话模型。"""
    api_key = str((config or {}).get("API_KEY", "") or "").strip()
    if not api_key:
        raise RuntimeError("请先填入 API Key 再获取模型列表")

    payload, code, exc = _open_json(f"{_base_v1(config)}/models", api_key, timeout=20)
    if code == 401:
        raise RuntimeError("API Key 无效")
    if code in (402, 403):
        raise RuntimeError("站点拒绝请求：额度不足或该 Key 无权限")
    if payload is None:
        raise RuntimeError(f"读取模型列表失败（{exc or f'HTTP {code}'}）")

    items = payload.get("data") if isinstance(payload, dict) else None
    models = [
        str(item.get("id") or "").strip()
        for item in (items or [])
        if isinstance(item, dict)
    ]
    models = [m for m in models if m and m not in _NON_CHAT_IDS]
    if not models:
        raise RuntimeError("站点返回的模型列表中没有对话模型")
    return models


def _fetch_lk_balance(config: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """角标余额：取 `daily.remaining`（今日剩余额度配额，非充值钱包）。

    返回约定遵循 ProviderDef.balance_fetcher：
    - {"balance": float, "currency": "…", "provider": "…"}
    - {"hide": True, "tooltip": "…"} 表示暂不显示
    - None 表示未填 API Key
    """
    api_key = str((config or {}).get("API_KEY", "") or "").strip()
    if not api_key:
        return None

    payload, code, exc = _open_json(f"{_base_v1(config)}/usage", api_key, timeout=10)
    if code == 401:
        return {"hide": True, "tooltip": "API Key 无效或已失效（401）"}
    if code == 403:
        return {"hide": True, "tooltip": "API Key 无查询用量权限（403）"}
    if payload is None:
        detail = f"HTTP {code}" if code else str(exc or "网络不可达")
        return {"hide": True, "tooltip": f"额度查询失败：{detail}"}
    if not isinstance(payload, dict):
        return {"hide": True, "tooltip": "额度查询失败：响应不是对象"}

    daily = payload.get("daily") if isinstance(payload.get("daily"), dict) else {}
    total = _to_float(daily.get("total"))
    remaining = _to_float(daily.get("remaining"))
    if remaining is None and total is not None:
        remaining = total - (_to_float(daily.get("used")) or 0.0)
    # 无限额（total 为空/0）且非负默认 daily.remaining 不可当作钱包余额展示
    if remaining is None or (total is not None and total <= 0):
        return None

    unit = str(payload.get("unit") or "USD").strip().upper()
    currency = "¥" if unit in ("CNY", "RMB") else "$"
    hours = _reset_hours_from_iso(daily.get("resetsAt"))
    provider_label = "朗坤 Codex · 今日剩余配额"
    tooltip_extra = f"（约 {hours} 小时后重置）" if hours is not None else ""
    return {
        "balance": round(max(0.0, remaining), 4),
        "currency": currency,
        "provider": f"{provider_label}{tooltip_extra}",
    }


def register(registry):
    """注册朗坤 Codex 中转站服务商定义"""
    capabilities = dict(_GPT_CAPABILITIES)
    capabilities["models_hook"] = _fetch_models
    registry.register(
        ProviderDef(
            name="朗坤 Codex",
            icon="codex-proxy",
            icon_dir=str(_PROVIDER_DIR / "icons"),
            icon_dir_light=str(_PROVIDER_DIR / "icons_light"),
            api_url=_API_URL,
            preset_urls=[_API_URL],
            auth_type="bearer",
            default_model="gpt-6.3-astra",
            default_params={
                "温度": 0.7,
                "最大Token": 400000,
                "最大输出": 32768,
                "思考模式": True,
            },
            register_url=f"{_SITE_URL}/keys",
            models=list(_GPT_MODELS),
            family="codex-proxy",
            capabilities=capabilities,
            balance_fetcher=_fetch_lk_balance,
            usage_semantics="openai",
        )
    )
