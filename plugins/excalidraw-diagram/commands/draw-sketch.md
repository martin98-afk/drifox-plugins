---
description: 生成能在 Excalidraw 继续编辑的图表
type: prompt
parameters:
  - name: "--diagram="
    description: "图表类型（流程图、时序图、实体关系图、思维导图）"
    param_type: value
    required: false
    value_options: ["流程图", "时序图", "实体关系图", "思维导图"]
  - name: "<input>"
    description: "流程、对象关系或接口交互描述"
    param_type: positional
    required: false
---

# 生成能在 Excalidraw 继续编辑的图表

从用户参数、附件和本轮上下文提取流程、对象关系或接口交互描述。缺少必要信息时只问阻塞执行的一项，给出示例 `/draw-sketch --diagram=流程图 订单提交、支付失败与重试`，不要把示例当作输入。

`--diagram=` 可选流程图、时序图、实体关系图、思维导图，未指定时按任务意图判断。用 `skill` 加载 `excalidraw-diagram:excalidraw-diagram-generator`，已加载则直接复用。找不到对应技能时说明需要启用的插件和技能，不假设已执行。

流程图标条件和汇合点，时序图按参与者排列请求与回复，实体关系图标键和基数，思维导图围绕一个根主题分组。按所选类型生成可编辑元素与连线。

交付 .excalidraw 源文件，解析 JSON、检查 ID 唯一性及箭头绑定，渲染时检查遮挡。优先调整出错分组，不能仅提供位图。
