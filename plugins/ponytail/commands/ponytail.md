---
description: 查看或切换精简开发模式，可恢复配置中的默认值
type: prompt
parameters:
  - name: "--level="
    param_type: value
    description: "轻量、完整、极简、关闭或恢复配置"
    required: false
    value_options: [lite, full, ultra, "off", reset]
---

按用户选择切换工作方式，兼容位置参数。lite 精简说明，full 优先复用，ultra 先检查是否能通过删除冗余达成目标，off 退出模式，reset 恢复配置默认值。无参数时只说明当前可见的模式和用法。以实际钩子反馈为准，不自行覆盖用户配置。任何强度都应保留错误处理、验证和现有功能。
