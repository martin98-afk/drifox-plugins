---
description: 一键打包诊断信息（日志 / 崩溃现场 / 系统与插件清单 / 脱敏配置），参数 --open 导出后打开目录
type: function
parameters:
  - name: "--light"
    description: "这次不带崩溃转储，采集预算最多 10 MB"
    param_type: flag
    required: false
  - name: "--open"
    description: "完成后打开导出目录"
    param_type: flag
    required: false
---
