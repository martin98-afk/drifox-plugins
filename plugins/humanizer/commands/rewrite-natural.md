---
description: 找出文稿中生硬的表达并保留原意改写
type: prompt
parameters:
  - name: "--output="
    description: "输出方式（净稿、对照、仅诊断）"
    param_type: value
    required: false
    value_options: ["净稿", "对照", "仅诊断"]
  - name: "<input>"
    description: "原文、附件或选区，可说明读者"
    param_type: positional
    required: false
---

# 找出文稿中生硬的表达并保留原意改写

从用户参数、附件和本轮上下文提取原文、附件或选区，可说明读者。缺少必要信息时只问阻塞执行的一项，给出示例 `/rewrite-natural --output=对照 本次更新旨在全面赋能团队协作，新增多人批注。`，不要把示例当作输入。

`--output=` 可选净稿、对照、仅诊断，未指定时按任务意图判断。用 `skill` 加载 `humanizer:humanizer`，已加载则直接复用。找不到对应技能时说明需要启用的插件和技能，不假设已执行。

净稿只给改后正文；对照用原句、改句和简短理由展示有实质变化的地方；仅诊断定位原句并说明影响，不重写全文。沿用原作者语气与人称。

逐一比对专名、数字、引语、因果与不确定程度。改动改变原意时恢复原句，信息空泛处不擅自补例子；无明显问题时保留原文。
