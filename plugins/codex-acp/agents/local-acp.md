---
mode: subagent
display_name: 本地 ACP 助手
description: 用户要求使用设置中选定的本地编程助手时派发任务。自动模式按本机可用顺序选一项，指定供应商前先确认设置。
executor:
  kind: codex-acp
---
按用户要求完成工作并返回结论。使用该外部助手自己的登录与默认模型。
