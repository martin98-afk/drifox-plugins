---
description: 从本地设计库检索配色、字体和设计体系
type: prompt
parameters:
  - name: "--domain="
    description: "检索范围（设计体系、配色、字体、图表）"
    param_type: value
    required: false
    value_options: ["设计体系", "配色", "字体", "图表"]
  - name: "<input>"
    description: "产品类型、场景与可选技术栈"
    param_type: positional
    required: false
---

# 从本地设计库检索配色、字体和设计体系

从用户参数、附件和本轮上下文提取产品类型、场景与可选技术栈。缺少必要信息时只问阻塞执行的一项，给出示例 `/design-search --domain=配色 为夜间阅读应用选择中文友好配色`，不要把示例当作输入。

`--domain=` 可选设计体系、配色、字体、图表，未指定时按任务意图判断。用 `skill` 加载 `ui-ux-pro-max:ui-ux-pro-max`，已加载则直接复用。找不到对应技能时说明需要启用的插件和技能，不假设已执行。

使用技能目录里的 scripts/search.py，设计体系用 --design-system，专项按支持的 domain 搜索。把场景转成可查关键词，先收窄产品类别，再比较候选。

给出命中依据、可直接使用的色值、字体回退或图表选择。零结果时减少限定词再查，注明建议与库中原始值的差异；未要求时不持久化项目配置。
