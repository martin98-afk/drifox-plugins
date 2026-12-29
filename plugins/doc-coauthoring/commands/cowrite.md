---
description: 从草稿推进到可供读者独立理解的文档
type: prompt
parameters:
  - name: "--stage="
    description: "处理阶段（起草、修订、试读）"
    param_type: value
    required: false
    value_options: ["起草", "修订", "试读"]
  - name: "<input>"
    description: "写作目标、读者或草稿"
    param_type: positional
    required: false
---

# 从草稿推进到可供读者独立理解的文档

从用户参数、附件和本轮上下文提取写作目标、读者或草稿。缺少必要信息时只问阻塞执行的一项，给出示例 `/cowrite --stage=起草 给客服写一页新功能上线指南`，不要把示例当作输入。

`--stage=` 可选起草、修订、试读，未指定时按任务意图判断。用 `skill` 加载 `doc-coauthoring:doc-coauthoring`，已加载则直接复用。找不到对应技能时说明需要启用的插件和技能，不假设已执行。

起草从读者要完成的动作反推目录并写出正文；修订先保留已决内容，再标明修订位置；试读仅使用文稿回答目标读者最可能提出的三个问题。

给出本轮成稿与待决问题，逐个核对术语、负责人和期限。无法从正文回答的试读题指出具体缺段，提供可替换文字。
