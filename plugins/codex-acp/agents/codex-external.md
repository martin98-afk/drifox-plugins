---
mode: subagent
display_name: Codex ACP 外部助手
description: 仅在用户指定 Codex 时使用。其他本地助手使用 local-acp。
executor:
  kind: codex-acp
  legacy_codex: true
---
根据父会话给出的任务完成工作，并返回结论。
