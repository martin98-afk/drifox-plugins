#!/usr/bin/env python3
"""Hookify native hook evaluator — DriFox in-process Python hook.

Called by HookManager via type: "python" hooks.json registration.
Resolves hook rules from plugin's rules/ directory and evaluates them.

Function signature: function(event: str, context: dict) -> str
Return "" for no match, warning message for warn, or dict for block.
"""

import json
import os
import sys

# 插件根目录 = 本文件所在目录的父目录
_PLUGIN_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _PLUGIN_ROOT not in sys.path:
    sys.path.insert(0, _PLUGIN_ROOT)

from core.config_loader import load_rules  # noqa: E402
from core.rule_engine import RuleEngine, _normalize_tool_name  # noqa: E402

# 规则引擎实例（复用，避免每次重新创建）
_engine = RuleEngine()


def _get_event(tool_name: str) -> str:
    """从工具名推断 hook event"""
    tool_name = _normalize_tool_name(tool_name)
    if tool_name == 'bash':
        return 'bash'
    elif tool_name in ('edit', 'write', 'multi_edit'):
        return 'file'
    return 'all'


def _evaluate(event: str, context: dict) -> str:
    """加载规则并评估，返回匹配结果

    load_rules() 自动从以下位置搜索规则：
    1. 插件自身的 rules/ 目录
    2. 项目根目录的 .claude/ 目录（向后兼容）
    """
    context = dict(context)
    tool = context.get("tool_name_native") or context.get("tool_name") or ""
    event_type = {"UserPromptSubmit": "prompt", "Stop": "stop"}.get(event) or _get_event(tool)
    if event_type == "prompt":
        context.setdefault("user_prompt", context.get("message", ""))
    context["tool_name"] = {"bash": "Bash", "edit": "Edit", "write": "Write",
                            "multi_edit": "MultiEdit"}.get(_normalize_tool_name(tool), tool)
    payload = context.get("tool_input")
    if isinstance(payload, str):
        try:
            payload = json.loads(payload)
        except ValueError:
            payload = None
    context["tool_input"] = payload if isinstance(payload, dict) else {}
    root = context.get("project_root")
    rules = load_rules(event=event_type, search_dirs=[root] if root else None)
    if not rules:
        return ""
    result = _engine.evaluate_rules(rules, context)
    if not result:
        return ""
    if result.get("decision") == "block":
        return json.dumps(result, ensure_ascii=False)
    return result.get("message", "")


def eval_pretooluse(event: str, context: dict) -> str:
    """PreToolUse hook 评估函数"""
    return _evaluate(event, context)


def eval_posttooluse(event: str, context: dict) -> str:
    """PostToolUse hook 评估函数"""
    return _evaluate(event, context)


def eval_stop(event: str, context: dict) -> str:
    """Stop hook 评估函数"""
    return _evaluate(event, context)


def eval_userprompt(event: str, context: dict) -> str:
    """UserPromptSubmit hook 评估函数"""
    return _evaluate(event, context)
