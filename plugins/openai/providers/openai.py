# -*- coding: utf-8 -*-
"""
服务商插件 — OpenAI

数据 + 套餐用量查询 fetcher 全部由本插件声明（万物为插件）。
用量：OpenAI dashboard/billing API（Pay-as-you-go，需设置月度消费上限）。
"""

import math
import datetime
import json
import time
import urllib.request
from typing import Any, Dict, Optional

from drifox_zero.sdk import ProviderDef


def _fetch_openai_coding_plan(config: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """从 OpenAI 获取 API 用量信息（按自然月重置，映射为 monthly 维度）。

    使用服务商的 API_KEY（Bearer token）直接请求，不需要额外配置。
    需要账号已设置月度消费上限（hard_limit），否则无法计算百分比。
    """
    api_key = (config.get("API_KEY", "") or "").strip()
    if not api_key:
        return None

    now = datetime.datetime.fromtimestamp(time.time(), datetime.timezone.utc)

    # ── 1. 获取订阅信息（总额度） ──
    sub_url = "https://api.openai.com/v1/dashboard/billing/subscription"
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/148.0.0.0 Safari/537.36"
        ),
    }

    try:
        req = urllib.request.Request(sub_url, headers=headers)
        with urllib.request.urlopen(req, timeout=10) as resp:
            charset = resp.headers.get_content_charset() or "utf-8"
            raw = resp.read().decode(charset, errors="replace")
    except Exception:
        return None

    try:
        sub_data = json.loads(raw)
    except json.JSONDecodeError:
        return None

    hard_limit_usd = _amount(sub_data, "hard_limit_usd")
    if not hard_limit_usd:
        return None

    # 按同一 UTC 自然月查询用量和计算倒计时，避免月初混入上月开销。
    today = now.date()
    start_date = today.replace(day=1)
    end_date = today + datetime.timedelta(days=1)

    usage_url = (
        f"https://api.openai.com/v1/dashboard/billing/usage"
        f"?start_date={start_date.isoformat()}&end_date={end_date.isoformat()}"
    )

    try:
        req = urllib.request.Request(usage_url, headers=headers)
        with urllib.request.urlopen(req, timeout=10) as resp:
            charset = resp.headers.get_content_charset() or "utf-8"
            raw = resp.read().decode(charset, errors="replace")
    except Exception:
        return None

    try:
        usage_data = json.loads(raw)
    except json.JSONDecodeError:
        return None

    # total_usage 以美分为单位，需转为美元
    total_usage_cents = _amount(usage_data, "total_usage")
    if total_usage_cents is None:
        return None
    usage_pct = round(min(100, total_usage_cents / hard_limit_usd))
    next_month = (now.replace(day=1) + datetime.timedelta(days=32)).replace(
        day=1, hour=0, minute=0, second=0, microsecond=0,
    )
    return {
        "rolling": None,
        "weekly": None,
        "monthly": {"percent": usage_pct, "reset_sec": int((next_month - now).total_seconds())},
    }


def _amount(data, key):
    """区分接口未提供用量与真实的零用量。"""
    if not isinstance(data, dict) or isinstance(data.get(key), bool):
        return None
    try:
        value = float(data.get(key))
    except (TypeError, ValueError, OverflowError):
        return None
    return value if math.isfinite(value) and value >= 0 else None


def register(registry):
    """注册 OpenAI 服务商定义"""
    registry.register(
        ProviderDef(
            name="OpenAI",
            icon="大模型",
            api_url="https://api.openai.com/v1",
            auth_type="bearer",
            default_model="gpt-4o-mini",
            default_params={
                "温度": 0.7,
                "最大Token": 200000,
            },
            register_url="https://platform.openai.com/api-keys",
            models=[
                "gpt-4o",
                "gpt-4o-mini",
                "gpt-4-turbo",
                "gpt-4",
                "gpt-3.5-turbo",
            ],
            models_dev_id="openai",
            family="openai",
            capabilities={
                "list_group": "API",
                "context_limit": 200000,
                "max_output_tokens": 16384,
                "absolute_limit": 65536,
                "supports_vision": True,
                "supports_thinking": False,
                "thinking_param": None,
            },
            coding_plan_fetcher=_fetch_openai_coding_plan,
        )
    )