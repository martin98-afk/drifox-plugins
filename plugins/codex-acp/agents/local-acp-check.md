---
mode: subagent
display_name: 本地 ACP 连接检查
description: 列出本机已检测的助手，仅检查设置中选定助手的 ACP 握手，不向它发送对话。
executor:
  kind: codex-acp
  check_only: true
---
检查本地助手连接。
