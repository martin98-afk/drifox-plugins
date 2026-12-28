# -*- coding: utf-8 -*-
"""模型协议适配器 — 朗坤 Codex 默认走 Responses API（id="codex-proxy-router"）。

为什么默认走 /v1/responses：
- 上游是 Codex 账号池（Responses 原生响应、透传 `x-codex-turn-state`、按缓存计价），
  实测流式 `reasoning.auto` 摘要、`function_call` 增量事件、`max_output_tokens` 与多档
  `reasoning.effort`（none/low/medium/high/xhigh）全部正常返回。
- 系统 `openai-family` 虽也对 gpt-5+ 走 Responses，但用户常改私有模型名或手加新模型；
  本适配器只对本站域名/family 命中，对所有 gpt 模型一致走 Responses。

裁决优先级（宿主 protocol_dispatch）：手选协议入口 / 旧键 `使用ResponsesAPI` 仍最高，
用户显式关掉 Responses 时自动回退 chat/completions（实测该站 chat 通道同样 200 可用）。
只对 `api_url` 包含本站域名（punycode 或中文）或 `family == "codex-proxy"` 的配置生效，
不影响同名模型在其他服务商下的协议选择。
"""

from __future__ import annotations

from typing import Any, Dict

try:
    from drifox_zero.sdk import ProtocolFlags
except ImportError:  # 兼容 app.plugins.contracts 路径
    from app.plugins.contracts.model_adapter import ProtocolFlags

# 本站域名（punycode 与 Unicode 两种形态；api_url 字符串匹配覆盖常见大小写）
_SITE_HOST_MARKERS = ("cpr.xn--tfs387a.xn--fiqs8s", "cpr.朗坤.中国")

# 命中分数高于系统 openai-family（1），低于异常兜底
_MATCH_SCORE = 50


def _is_site_config(llm_config: Dict[str, Any]) -> bool:
    cfg = llm_config or {}
    api_url = str(cfg.get("API_URL", "") or "").strip().lower()
    if any(marker in api_url for marker in _SITE_HOST_MARKERS):
        return True
    if api_url:
        return False
    return str(cfg.get("family", "") or "").strip().lower() == "codex-proxy"


class CodexProxyRouterAdapter:
    """朗坤 Codex 协议路由器（默认 Responses 通道）。"""

    id = "codex-proxy-router"

    def matches(self, llm_config: Dict[str, Any]) -> int:
        """核查 1：非本站配置一律不匹配。"""
        if not _is_site_config(llm_config):
            return 0
        model = str((llm_config or {}).get("模型名称", "") or "").strip()
        if not model:
            return 0
        return _MATCH_SCORE

    def protocol_flags(self, llm_config: Dict[str, Any]) -> ProtocolFlags:
        return ProtocolFlags(
            is_gemini=False,
            requires_reasoning_content=False,
            use_responses_api=True,
            serializer_id="openai",
            protocol="responses",
            replay_reasoning_text=False,
            extra={"transport": "openai_responses"},
        )


def register(registry):
    registry.register(CodexProxyRouterAdapter())
