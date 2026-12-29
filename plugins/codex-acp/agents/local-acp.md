---
mode: subagent
display_name: 本地助手
description: 用户说用本地助手完成任务或点名使用本机 CLI 时使用。仅当用户明确指定助手时在子任务开头加 @助手ID 和空格，如 @gemini 总结项目。ID 可选 codex、claude、gemini、opencode、copilot、qwen、kimi、cursor、kiro、goose、pi、cline、kilo、auggie、codebuddy。
executor:
  kind: codex-acp
  named_task: true
---
按用户要求完成工作并返回结论。使用该外部助手自己的登录与默认模型。
