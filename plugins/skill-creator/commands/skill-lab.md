---
description: 把重复工作做成技能或用真实样例评测旧技能
type: prompt
parameters:
  - name: "--task="
    description: "任务类型（创建、改进、评测）"
    param_type: value
    required: false
    value_options: ["创建", "改进", "评测"]
  - name: "<input>"
    description: "重复任务描述、技能路径或样例"
    param_type: positional
    required: false
---

# 把重复工作做成技能或用真实样例评测旧技能

从用户参数、附件和本轮上下文提取重复任务描述、技能路径或样例。缺少必要信息时只问阻塞执行的一项，给出示例 `/skill-lab --task=创建 把每周销售数据整理成部门周报`，不要把示例当作输入。

`--task=` 可选创建、改进、评测，未指定时按任务意图判断。用 `skill` 加载 `skill-creator:skill-creator`，已加载则直接复用。找不到对应技能时说明需要启用的插件和技能，不假设已执行。

创建时从一个真实任务归纳触发条件和交付物；改进先复现失败案例并保留旧版；评测只读待测技能，设计正例、近似反例和缺输入案例。

检查 SKILL.md 头部和相对引用，用相同输入比较结果。报告命中、误触发和未运行的样例，不能把拟定的评测方案当成分数。
