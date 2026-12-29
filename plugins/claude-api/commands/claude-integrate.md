---
description: 在现有代码中接入或诊断 Claude API
type: prompt
parameters:
  - name: "--topic="
    description: "接口场景（流式输出、工具调用、缓存、批处理）"
    param_type: value
    required: false
    value_options: ["流式输出", "工具调用", "缓存", "批处理"]
  - name: "<input>"
    description: "代码路径、语言或脱敏错误信息"
    param_type: positional
    required: false
---

# 在现有代码中接入或诊断 Claude API

从用户参数、附件和本轮上下文提取代码路径、语言或脱敏错误信息。缺少必要信息时只问阻塞执行的一项，给出示例 `/claude-integrate --topic=流式输出 Python 客户端，断流后界面一直等待`，不要把示例当作输入。

`--topic=` 可选流式输出、工具调用、缓存、批处理，未指定时按任务意图判断。用 `skill` 加载 `claude-api:claude-api`，已加载则直接复用。找不到对应技能时说明需要启用的插件和技能，不假设已执行。

先识别项目 SDK 和版本。流式输出查中断收尾，工具调用查调用与结果配对，缓存核对稳定前缀，批处理查逐项状态。给最小可运行改动，沿用凭据读取方式。

用模拟响应覆盖成功、超时和错误，不打印密钥。区分离线测试和实际 API 验证；只有对应版本支持时才建议参数，失败附可定位的状态和修法。
