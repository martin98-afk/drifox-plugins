---
description: 生成带实时预览、可复制结果的单文件实验台
type: prompt
parameters:
  - name: "--template="
    description: "交互模板（视觉设计、数据探索、概念图、文稿评审）"
    param_type: value
    required: false
    value_options: ["视觉设计", "数据探索", "概念图", "文稿评审"]
  - name: "<input>"
    description: "想探索的问题、数据或可调参数"
    param_type: positional
    required: false
---

# 生成带实时预览、可复制结果的单文件实验台

从用户参数、附件和本轮上下文提取想探索的问题、数据或可调参数。缺少必要信息时只问阻塞执行的一项，给出示例 `/build-playground --template=视觉设计 比较卡片间距、宽度与标题字号`，不要把示例当作输入。

`--template=` 可选视觉设计、数据探索、概念图、文稿评审，未指定时按任务意图判断。用 `skill` 加载 `playground:playground`，已加载则直接复用。找不到对应技能时说明需要启用的插件和技能，不假设已执行。

视觉设计让控件直接改变样式，数据探索支持筛选与清空，概念图支持选节点，评审支持逐项采纳或忽略。选匹配模板，提供一组可恢复的初始状态。

离线打开 HTML，依次改一个值、重置、复制，核对预览和复制结果同步变化。剪贴板不可用时提供可手动选取的文本。
