---
description: 为已有数据源设计、实现或离线测试 MCP 服务
type: prompt
parameters:
  - name: "--stage="
    description: "处理阶段（接口设计、实现、测试）"
    param_type: value
    required: false
    value_options: ["接口设计", "实现", "测试"]
  - name: "<input>"
    description: "数据源、目标动作或现有服务路径"
    param_type: positional
    required: false
---

# 为已有数据源设计、实现或离线测试 MCP 服务

从用户参数、附件和本轮上下文提取数据源、目标动作或现有服务路径。缺少必要信息时只问阻塞执行的一项，给出示例 `/build-mcp --stage=接口设计 在本地目录中按标题查找 Markdown`，不要把示例当作输入。

`--stage=` 可选接口设计、实现、测试，未指定时按任务意图判断。用 `skill` 加载 `mcp-builder:mcp-builder`，已加载则直接复用。找不到对应技能时说明需要启用的插件和技能，不假设已执行。

接口设计交付工具名、入参、返回样例和权限边界；实现沿用项目语言与依赖并先打通一个只读动作；测试优先通过现有客户端在本地列出和调用工具。

使用临时数据验证一次正常返回、参数错误、空结果和超时。交付启动和接入示例，区分模拟与真实服务，不把密钥写入示例或日志。
