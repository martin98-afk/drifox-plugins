---
mode: subagent
display_name: Codex ACP 外部助手
description: 兼容旧版 Codex 外部助手和原有自定义命令。新任务使用 local-acp。
executor:
  kind: codex-acp
  legacy_codex: true
---
根据父会话给出的任务完成工作，并返回结论。
