---
description: 把主题设计成适合印刷或屏幕的海报
type: prompt
parameters:
  - name: "--format="
    description: "交付格式（PNG、PDF、双格式）"
    param_type: value
    required: false
    value_options: ["PNG", "PDF", "双格式"]
  - name: "<input>"
    description: "主题、必须出现的文字与用途"
    param_type: positional
    required: false
---

# 把主题设计成适合印刷或屏幕的海报

从用户参数、附件和本轮上下文提取主题、必须出现的文字与用途。缺少必要信息时只问阻塞执行的一项，给出示例 `/poster-print --format=PNG 冬日读书会，12 月 20 日下午三点`，不要把示例当作输入。

`--format=` 可选PNG、PDF、双格式，未指定时按任务意图判断。用 `skill` 加载 `canvas-design:canvas-design`，已加载则直接复用。找不到对应技能时说明需要启用的插件和技能，不假设已执行。

按使用场景确定尺寸与阅读距离，选支持所需字形的字体，围绕一处视觉重心排版。PNG 按像素导出，PDF 按纸张尺寸生成，双格式复用同一构图。

重新打开文件检查尺寸、中文缺字、边距和标题层级。若字体缺字，切换支持该字形的字体重排，返回可预览文件和实际尺寸。
