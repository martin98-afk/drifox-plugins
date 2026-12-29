---
description: 把演讲稿做成横向翻页的单文件网页 PPT
type: prompt
parameters:
  - name: "--style="
    description: "设计风格（电子杂志、瑞士国际主义）"
    param_type: value
    required: false
    value_options: ["电子杂志", "瑞士国际主义"]
  - name: "<input>"
    description: "演讲主题或稿件、听众与时长"
    param_type: positional
    required: false
---

# 把演讲稿做成横向翻页的单文件网页 PPT

从用户参数、附件和本轮上下文提取演讲主题或稿件、听众与时长。缺少必要信息时只问阻塞执行的一项，给出示例 `/web-deck --style=电子杂志 给产品团队做五分钟季度回顾`，不要把示例当作输入。

`--style=` 可选电子杂志、瑞士国际主义，未指定时按任务意图判断。用 `skill` 加载 `guizang-ppt-skill:guizang-ppt-skill`，已加载则直接复用。找不到对应技能时说明需要启用的插件和技能，不假设已执行。

先把每页压到一个观点和一项证据。电子杂志侧重衬线标题与章节节奏，瑞士风格用网格和大字号数据。只在明确要求配音时处理 TTS。

交付单文件 HTML。验证键盘翻页、首尾边界、投屏比例与无 WebGL 时的可读性；标题溢出时重排或拆页，数据不明时保留缺口。
