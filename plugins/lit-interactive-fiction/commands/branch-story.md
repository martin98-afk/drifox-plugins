---
description: 把故事改编成可离线游玩的分支小说
type: prompt
parameters:
  - name: "--stage="
    description: "处理阶段（分支设计、可玩版、路线复测）"
    param_type: value
    required: false
    value_options: ["分支设计", "可玩版", "路线复测"]
  - name: "<input>"
    description: "原创故事、梗概或已有互动小说文件"
    param_type: positional
    required: false
---

# 把故事改编成可离线游玩的分支小说

从用户参数、附件和本轮上下文提取原创故事、梗概或已有互动小说文件。缺少必要信息时只问阻塞执行的一项，给出示例 `/branch-story --stage=分支设计 一座会迁徙的图书馆，读者只能带走一本书`，不要把示例当作输入。

`--stage=` 可选分支设计、可玩版、路线复测，未指定时按任务意图判断。用 `skill` 加载 `lit-interactive-fiction:lit-interactive-fiction`，已加载则直接复用。找不到对应技能时说明需要启用的插件和技能，不假设已执行。

分支设计给出每个选择的代价、隐藏状态和后续回响。可玩版用自有或原创设定生成独立 HTML；路线复测仅检查已有作品，记录每条路线的选择序列。

走通至少两条选择不同的路径，检查结局可达、重开清空状态、返回不会重复计分。死路给出具体节点和修正建议。
