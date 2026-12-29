---
description: 继续上次课程、建立新目标或针对错题复习
type: prompt
parameters:
  - name: "--lesson="
    description: "学习阶段（新课、续课、复习）"
    param_type: value
    required: false
    value_options: ["新课", "续课", "复习"]
  - name: "<input>"
    description: "学习目标、卡住的问题或已有课程目录"
    param_type: positional
    required: false
---

# 继续上次课程、建立新目标或针对错题复习

从用户参数、附件和本轮上下文提取学习目标、卡住的问题或已有课程目录。缺少必要信息时只问阻塞执行的一项，给出示例 `/learn-step --lesson=新课 我会循环，想学列表推导式`，不要把示例当作输入。

`--lesson=` 可选新课、续课、复习，未指定时按任务意图判断。用 `skill` 加载 `teach:teach`，已加载则直接复用。找不到对应技能时说明需要启用的插件和技能，不假设已执行。

新课先用一道小题定位起点；续课读 MISSION.md 和最近一份学习记录；复习围绕上次错因给变式题。每轮只教一个能当场练习的新概念。

按技能生成课程材料并保留原学习记录。练习等待作答后才判定掌握程度；答错给一级提示和更小的练习，明确下一次从哪继续。
