---
description: 对比预设主题、应用选定方案或定制配色
type: prompt
parameters:
  - name: "--action="
    description: "本次操作（对比、应用、定制）"
    param_type: value
    required: false
    value_options: ["对比", "应用", "定制"]
  - name: "<input>"
    description: "当前作品、指定主题或希望呈现的氛围"
    param_type: positional
    required: false
---

# 对比预设主题、应用选定方案或定制配色

从用户参数、附件和本轮上下文提取当前作品、指定主题或希望呈现的氛围。缺少必要信息时只问阻塞执行的一项，给出示例 `/theme-preview --action=对比 活动页.html，比较沉稳和温暖两种气质`，不要把示例当作输入。

`--action=` 可选对比、应用、定制，未指定时按任务意图判断。用 `skill` 加载 `theme-factory:theme-factory`，已加载则直接复用。找不到对应技能时说明需要启用的插件和技能，不假设已执行。

对比时在同一段真实内容上展示两套候选，保留原作；应用时读取指定主题原始色值与字体；定制时从使用场景推导标题、正文、背景和强调色。

检查正文对比度、中文字体回退和可交互状态。主题不存在时给最接近的实际名称，修改后另存并附颜色、字体及预览位置。
