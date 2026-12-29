#!/usr/bin/env python3
"""Superpowers SessionStart hook — DriFox native。

在会话启动时注入技能选择摘要，让 AI
一开始就知道自己拥有 superpowers 技能库，知道如何检索和使用它们。
"""
import json
import os

_PLUGIN_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def hook_session_start(event: str, context: dict) -> str:
    """SessionStart 钩子：注入 superpowers 使用指引。

    返回注入到上下文的文本；缺少技能时返回空串，不阻塞会话。
    """
    if not os.path.isfile(os.path.join(_PLUGIN_ROOT, "skills", "using-superpowers", "SKILL.md")):
        return ""
    return (
        "已启用 Superpowers。开始任务前检查相关技能，按需用 skill 读取 superpowers:using-superpowers。"
        "需求不清时用 brainstorming，涉及多个阶段时用 writing-plans，已有计划用 executing-plans。"
        "复现缺陷用 systematic-debugging，编写回归用 test-driven-development，"
        "完成前用 verification-before-completion 核对实际结果。"
        "以当前工具列表和用户要求为准，缺少工具时说明可执行的部分。"
    )


if __name__ == "__main__":
    import argparse
    import sys

    parser = argparse.ArgumentParser()
    parser.add_argument("--event", required=True)
    args = parser.parse_args()
    ctx = json.loads(sys.stdin.read()) if not sys.stdin.isatty() else {}
    handler = {"SessionStart": hook_session_start}.get(args.event)
    if handler:
        print(handler(args.event, ctx))