---
mode: subagent
display_name: 本地 ACP 连接检查
description: 查看本机助手或检查连接时使用，只做握手，不发送对话。仅当用户明确指定助手时在子任务开头加 @助手ID 和空格，如 @gemini 总结项目。ID 可选 codex、claude、gemini、opencode、copilot、qwen、kimi、cursor、kiro、goose、pi、cline、kilo、auggie、codebuddy。
executor:
  kind: codex-acp
  named_task: true
  check_only: true
---
检查本地助手连接。
