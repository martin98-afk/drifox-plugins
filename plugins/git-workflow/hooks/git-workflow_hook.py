#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
git-workflow Hook Handler

在 PreToolUse 事件中拦截 `git commit` 命令，检查提交消息是否符合
Conventional Commits 规范。如果不符合，输出警告提示。

使用方式（由 hooks.json 自动调用）：
    python git-workflow_hook.py --event=PreToolUse

上下文数据通过 stdin (JSON) 传入，包含：
    - event_name: 事件名
    - tool_name: 工具名（PreToolUse 时为 "bash" 等）
    - tool_input.command: Bash 命令（旧 CLI 使用 message）
    - project_root: 项目根目录
"""

from __future__ import annotations

import argparse
import json
import re
import shlex
import sys
from pathlib import Path
from typing import Any


# ============================================================
# 常量
# ============================================================

PLUGIN_NAME = "git-workflow"

# 团队支持的提交类型；摘要允许中文、产品名和标点。
CC_PATTERN = re.compile(
    r"^(feat|fix|docs|style|refactor|perf|test|build|chore|ci|revert)"
    r"(?:\([^()\s]+\))?!?: (\S.*)$"
)


def extract_commit_message(command: str) -> str | None:
    """读取直接执行的 git commit 命令的第一个消息参数。"""
    try:
        lexer = shlex.shlex(command, posix=True, punctuation_chars=";&|")
        lexer.whitespace_split = True
        lexer.commenters = ""
        args = list(lexer)
    except ValueError:
        return None
    for i in range(len(args) - 1):
        if i and args[i - 1] not in ("&&", "||", ";", "|"):
            continue
        if args[i:i + 2] != ["git", "commit"]:
            continue
        for j in range(i + 2, len(args)):
            arg = args[j]
            if arg in ("--", "&&", "||", ";", "|"):
                break
            if arg in ("-m", "-am", "--message"):
                return args[j + 1] if j + 1 < len(args) else None
            if arg.startswith("--message="):
                return arg.partition("=")[2]
            if arg.startswith("-m") and len(arg) > 2:
                return arg[2:]
    return None


def validate_commit_message(msg: str) -> tuple[bool, str]:
    """只校验提交标题，正文和页脚可自由换行。"""
    title = msg.split("\n", 1)[0].rstrip()
    if not CC_PATTERN.fullmatch(title):
        return False, "标题格式应为 type(scope): 摘要，例如 fix(ui): 修复登录按钮"
    if len(title) > 72:
        return False, f"第一行过长（{len(title)} 字符），应不超过 72 字符"
    return True, ""


def format_warning(commit_msg: str, error: str) -> str:
    """格式化警告消息。"""
    return (
        f"⚠️  [{PLUGIN_NAME}] 提交消息格式警告\n"
        f"\n"
        f"消息: {commit_msg[:50]}{'...' if len(commit_msg) > 50 else ''}\n"
        f"问题: {error}\n"
        f"\n"
        f"正确格式示例:\n"
        f"  feat(auth): add OAuth2 login\n"
        f"  fix(ui): correct button alignment\n"
        f"  docs: update README"
    )


# ============================================================
# 处理器
# ============================================================

def handle_pre_tool_use(ctx: dict[str, Any]) -> dict[str, Any]:
    """PreToolUse 事件处理器。

    在 git commit 执行前检查提交消息格式。

    Args:
        ctx: DriFox 传入的上下文，包含 event_name, tool_name, message 等

    Returns:
        处理结果字典，包含警告信息
    """
    tool_name = ctx.get("tool_name_native") or ctx.get("tool_name", "")
    tool_input = ctx.get("tool_input") or {}
    message = tool_input.get("command", ctx.get("command", ctx.get("message", "")))

    # 只处理 bash 工具
    if tool_name.lower() != "bash" or not isinstance(message, str):
        return {"continue": True}

    # 检查是否是 git commit 命令
    if not re.search(r"git\s+commit", message, re.IGNORECASE):
        return {"continue": True}

    # 提取提交消息
    commit_msg = extract_commit_message(message)
    if commit_msg is None:
        # 可能是交互式提交，忽略
        return {"continue": True}

    # 验证提交消息
    is_valid, error = validate_commit_message(commit_msg)

    if is_valid:
        return {"continue": True}

    # 输出警告（不阻止执行，只是提示）
    warning = format_warning(commit_msg, error)
    print(warning, file=sys.stderr)

    return {"continue": True, "warning": warning}


# ============================================================
# Hook 适配器
# ============================================================

def hook_pre_tool_use(event: str = "", context: dict | None = None) -> str:
    """PreToolUse 事件的 Hook 入口。

    DriFox 调用约定：func(event, context) → 返回处理结果字符串。
    兼容旧 CLI 用法：无 context 参数时从 argparse + stdin 读取。
    """
    if context is not None:
        # DriFox 直调模式
        result = handle_pre_tool_use(context)
        return result.get("warning", "")
    # 旧 CLI 模式：解析命令行参数 + stdin
    parser = argparse.ArgumentParser(description=f"{PLUGIN_NAME} - PreToolUse hook")
    parser.add_argument("--event", required=True, help="事件名")
    args = parser.parse_args()
    _ = args  # 当前未用到 event 字段，但保留解析以触发 required 校验

    # 从 stdin 读取上下文
    try:
        ctx = json.load(sys.stdin)
    except json.JSONDecodeError:
        print(f"[{PLUGIN_NAME}] 错误: 无法解析 stdin JSON", file=sys.stderr)
        sys.exit(1)

    result = handle_pre_tool_use(ctx)
    sys.exit(0 if result.get("continue", True) else 1)


# ============================================================
# CLI 入口
# ============================================================

def main() -> None:
    """CLI 主入口，支持直接调用测试。"""
    if any(arg == "--event" or arg.startswith("--event=") for arg in sys.argv[1:]):
        hook_pre_tool_use()
        return
    parser = argparse.ArgumentParser(description=f"{PLUGIN_NAME} hook CLI")
    subparsers = parser.add_subparsers(dest="command", help="子命令")

    # pre-tool-use 子命令
    pre_parser = subparsers.add_parser("pre-tool-use", help="PreToolUse 事件处理")
    pre_parser.add_argument("--message", required=True, help="工具调用 message")

    args = parser.parse_args()

    if args.command == "pre-tool-use":
        ctx = {
            "event_name": "PreToolUse",
            "tool_name": "bash",
            "message": args.message,
            "project_root": str(Path.cwd()),
        }
        result = handle_pre_tool_use(ctx)
        if result.get("warning"):
            print(result["warning"])
        else:
            print("✅ 提交消息格式检查通过")
    else:
        # 默认调用 hook_pre_tool_use
        hook_pre_tool_use()


if __name__ == "__main__":
    main()