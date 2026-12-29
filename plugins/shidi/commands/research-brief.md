---
description: 按时间选择快速调研或深度研究
type: prompt
parameters:
  - name: "--mode="
    description: "工作模式（flash、pro）"
    param_type: value
    required: false
    value_options: ["flash", "pro"]
  - name: "<input>"
    description: "研究问题、范围和可用论文或数据"
    param_type: positional
    required: false
---

# 按时间选择快速调研或深度研究

从用户参数、附件和本轮上下文提取研究问题、范围和可用论文或数据。缺少必要信息时只问阻塞执行的一项，给出示例 `/research-brief --mode=flash 梳理离线文档检索常用的质量指标`，不要把示例当作输入。

`--mode=` 可选flash、pro，未指定时按任务意图判断。用 `skill` 加载 `shidi:shidi`，已加载则直接复用。找不到对应技能时说明需要启用的插件和技能，不假设已执行。

flash 用小范围检索先回答核心问题；pro 依据完整检索框架确定纳入标准，按证据质量整理交付。按技能入口只加载匹配的模式，已有检索结果优先去重。

核查文献题录和原文对应关系，区分摘要、全文和推测。标出未能核对的文献及原因，交付可追溯的结果文件和检索范围。
