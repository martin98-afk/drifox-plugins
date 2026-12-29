# -*- coding: utf-8 -*-
"""
服务商插件 — Command Code

数据全部由本插件声明（万物为插件）：icon / API URL / 默认参数 / 模型列表 /
family 能力 / 用量查询逻辑。
Command Code 为 OpenAI 兼容聚合网关（亦提供 Anthropic 兼容端点），协议走系统
openai-family，无需自定义 model_adapter。API key 以 Bearer token 传递。
模型库覆盖 Claude / GPT / Gemini / DeepSeek / Kimi / GLM / MiniMax 等主流与开源
模型，按量付费、无加价，deal 自动生效。

用量查询走 `cmd` CLI 自己用的 alpha 接口（只读 GET，不消耗额度）：
    /alpha/whoami                账号身份 + orgId（组织账号作用域）
    /alpha/billing/credits       三类余额 + 5小时/每周限额窗口
    /alpha/billing/subscriptions 套餐 id 与计费周期
    /alpha/usage/summary         本计费周期已花成本 / 请求数 / token
"""

import datetime
import json
import math
import time
import urllib.parse
import urllib.request
from typing import Any, Dict, Optional

from drifox_zero.sdk import ProviderDef

_BASE_URL = "https://api.commandcode.ai"

# Cloudflare 会拦缺 UA 的客户端（error 1010），固定带一个产品 UA
_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) drifox-plugins/command-code"


def _get(path: str, api_key: str) -> Any:
    """只读 GET alpha 接口；失败抛异常，由调用方按段降级。"""
    req = urllib.request.Request(
        _BASE_URL + path,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Accept": "application/json",
            "User-Agent": _UA,
        },
    )
    with urllib.request.urlopen(req, timeout=10) as resp:
        return json.loads(resp.read().decode("utf-8", errors="replace"))


def _reset_sec(reset_at: Any, now: float) -> Optional[int]:
    """resetAt 为 epoch 毫秒（也兼容秒）；<=0 表示窗口未开启，不给倒计时。"""
    try:
        ts = float(reset_at or 0)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(ts) or ts <= 0:
        return None
    if ts > 1e11:  # 毫秒
        ts /= 1000.0
    return max(0, int(ts - now))


def _iso_reset_sec(value: Any, now: float) -> Optional[int]:
    """ISO8601 时间串 → 距现在的秒数（容忍 Z 后缀与时区缺失）。"""
    s = str(value or "").strip()
    if not s:
        return None
    try:
        if s.endswith("Z"):
            s = s[:-1] + "+00:00"
        dt = datetime.datetime.fromisoformat(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=datetime.timezone.utc)
        return max(0, int(dt.timestamp() - now))
    except Exception:
        return None


def _window(limits: Dict[str, Any], key: str, now: float) -> Optional[Dict[str, Any]]:
    """把一个限额窗口转成圆环要的 {percent, reset_sec}；无 cap 视为无数据。"""
    w = limits.get(key) if isinstance(limits, dict) else None
    if not isinstance(w, dict):
        return None
    try:
        used = float(w.get("used"))
        cap = float(w.get("cap") or 0)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(used) or not math.isfinite(cap) or used < 0 or cap <= 0:
        return None
    return {
        "percent": round(min(1.0, used / cap) * 100),
        "reset_sec": _reset_sec(w.get("resetAt"), now),
    }


def _fetch_commandcode_usage(config: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """套餐用量 fetcher：映射到 5小时(rolling) / 每周(weekly) / 每月(monthly) 三层。

    2026-12-05 真机校准（individual-goat 账号）：
    - rolling/weekly：credits 的 windowLimits 窗口，used/cap 直接算百分比；
      resetAt=0 表示窗口尚未开始，此时不给倒计时。
    - monthly：credits 只报「剩余」不报「发放」，故发放额由
      剩余(monthly+purchased+free) + 本周期已花(summary.totalCost) 反推；
      summary 不可用时该层返回 None，而不是恒 0%。
    """
    api_key = (config.get("API_KEY", "") or "").strip()
    if not api_key:
        return None
    now = time.time()

    try:
        whoami = _get("/alpha/whoami", api_key)
    except Exception:
        return None
    org = whoami.get("org") if isinstance(whoami, dict) else None
    org_id = str(org.get("id") or "").strip() if isinstance(org, dict) else ""
    suffix = "?orgId=" + urllib.parse.quote(org_id) if org_id else ""

    try:
        credits = _get("/alpha/billing/credits" + suffix, api_key)
    except Exception:
        credits = None
    try:
        subscription = _get("/alpha/billing/subscriptions" + suffix, api_key)
    except Exception:
        subscription = None

    result: Dict[str, Any] = {"rolling": None, "weekly": None, "monthly": None}
    if not isinstance(credits, dict):
        return None

    limits = credits.get("windowLimits") or {}
    result["rolling"] = _window(limits, "fiveHour", now)
    result["weekly"] = _window(limits, "weekly", now)

    remaining = _credit_total(credits)
    period_start = ""
    period_end_sec = None
    data = (subscription or {}).get("data") if isinstance(subscription, dict) else None
    if isinstance(data, dict):
        period_start = str(data.get("currentPeriodStart") or "").strip()
        period_end_sec = _iso_reset_sec(data.get("currentPeriodEnd"), now)

    # summary 不限定周期会拿到历史累计，成本口径就失真了，所以有起点才查
    summary = None
    if period_start and remaining is not None:
        try:
            summary = _get(
                "/alpha/usage/summary?since=" + urllib.parse.quote(period_start), api_key
            )
        except Exception:
            summary = None

    if isinstance(summary, dict) and remaining is not None:
        try:
            spent = float(summary.get("totalCost"))
        except (TypeError, ValueError, OverflowError):
            spent = -1
        granted = remaining + spent
        if spent >= 0 and math.isfinite(granted) and granted > 0:
            result["monthly"] = {
                "percent": round(min(1.0, spent / granted) * 100),
                "reset_sec": period_end_sec,
            }

    if not any(v is not None for v in result.values()):
        return None
    return result


def _fetch_commandcode_balance(config: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """剩余额度（美元）：monthly + purchased + free 三类余额之和。"""
    api_key = (config.get("API_KEY", "") or "").strip()
    if not api_key:
        return None
    try:
        payload = _get("/alpha/billing/credits", api_key)
    except Exception:
        return {"hide": True, "tooltip": "余额查询失败，请检查连接和账号授权"}
    remaining = _credit_total(payload)
    if remaining is None:
        return {"hide": True, "tooltip": "额度数据不完整，请稍后刷新"}
    return {"balance": round(remaining, 2), "currency": "$"}


def _credit_total(payload):
    """余额与月度用量共用相同口径。某项异常时不展示不完整的合计。"""
    credits = payload.get("credits") if isinstance(payload, dict) else None
    if not isinstance(credits, dict):
        return None
    try:
        values = [float(credits[k]) for k in ("monthlyCredits", "purchasedCredits", "freeCredits") if k in credits]
    except (TypeError, ValueError, OverflowError):
        return None
    total = sum(values)
    return total if values and math.isfinite(total) else None


def register(registry):
    """注册 Command Code 服务商定义"""
    registry.register(
        ProviderDef(
            name="Command Code",
            icon="commandcode",
            api_url="https://api.commandcode.ai/provider/v1",
            auth_type="bearer",
            default_model="deepseek/deepseek-v4-flash",
            default_params={
                "温度": 0.7,
                "最大Token": 200000,
            },
            register_url="https://commandcode.ai/studio/provider",
            models=[
                "deepseek/deepseek-v4-flash",
                "deepseek/deepseek-v4-pro",
                "claude-sonnet-5",
                "gpt-5.5",
                "gpt-5.4",
                "gpt-5.3-codex",
                "moonshotai/Kimi-K2.5",
                "google/gemini-3.7-flash",
                "minimax-m3",
                "mimo-v2.5",
                "mimo-v2.5-pro",
            ],
            models_dev_id="commandcode",
            family="commandcode",
            capabilities={
                "context_limit": 200000,
                "max_output_tokens": 16384,
                "absolute_limit": 65536,
                "supports_vision": True,
                "supports_thinking": True,
                "thinking_param": None,
            },
            coding_plan_fetcher=_fetch_commandcode_usage,
            balance_fetcher=_fetch_commandcode_balance,
        )
    )
