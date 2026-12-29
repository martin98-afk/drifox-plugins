---
description: 从本地动画风格库匹配配方并填好提示词
type: prompt
parameters:
  - name: "--focus="
    description: "关注重点（动效、画风、版式）"
    param_type: value
    required: false
    value_options: ["动效", "画风", "版式"]
  - name: "<input>"
    description: "要讲的内容与期望气质"
    param_type: positional
    required: false
---

# 从本地动画风格库匹配配方并填好提示词

从用户参数、附件和本轮上下文提取要讲的内容与期望气质。缺少必要信息时只问阻塞执行的一项，给出示例 `/motion-style --focus=动效 用水墨感解释四季变化`，不要把示例当作输入。

`--focus=` 可选动效、画风、版式，未指定时按任务意图判断。用 `skill` 加载 `code-animation-styles:code-animation`，已加载则直接复用。找不到对应技能时说明需要启用的插件和技能，不假设已执行。

先从 styles/INDEX.md 按运动节奏、材质或图文关系筛选，再读最相关的两三份风格文件。用同一个镜头对比候选，选定后把用户内容填入配方。

给出风格编号、文件位置、选择理由和可直接运行的提示词。核对静帧确实存在再附预览；查找未填的双花括号，缺关键内容时请用户补齐。
