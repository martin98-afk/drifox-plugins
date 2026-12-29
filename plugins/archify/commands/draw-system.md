---
description: 把仓库或 Mermaid 转成交互式架构图
type: prompt
parameters:
  - name: "--view="
    description: "视图类型（architecture、workflow、sequence、dataflow、lifecycle）"
    param_type: value
    required: false
    value_options: ["architecture", "workflow", "sequence", "dataflow", "lifecycle"]
  - name: "<input>"
    description: "仓库路径、Mermaid 或系统描述"
    param_type: positional
    required: false
---

# 把仓库或 Mermaid 转成交互式架构图

从用户参数、附件和本轮上下文提取仓库路径、Mermaid 或系统描述。缺少必要信息时只问阻塞执行的一项，给出示例 `/draw-system --view=architecture 当前项目里插件从发现到加载的路径`，不要把示例当作输入。

`--view=` 可选architecture、workflow、sequence、dataflow、lifecycle，未指定时按任务意图判断。用 `skill` 加载 `archify:archify`，已加载则直接复用。找不到对应技能时说明需要启用的插件和技能，不假设已执行。

按组件边界、流程、时序、数据流或状态变化选择对应 schema 和一个范例。画现有项目时先追踪一条真实路径并记录文件证据；仅凭描述的节点标为假设。

用内置 validate 逐个修正报错的节点或连线，最后用 deliver 校验 HTML。交付源 JSON、页面和校验结果；未通过时保留诊断，不能称为成品。
