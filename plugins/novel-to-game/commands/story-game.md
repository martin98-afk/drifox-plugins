---
description: 从原创小说制作可玩的原型或继续已有改编
type: prompt
parameters:
  - name: "--mode="
    description: "工作模式（quick、director、resume）"
    param_type: value
    required: false
    value_options: ["quick", "director", "resume"]
  - name: "<input>"
    description: "自有故事、授权素材或之前的项目路径"
    param_type: positional
    required: false
---

# 从原创小说制作可玩的原型或继续已有改编

从用户参数、附件和本轮上下文提取自有故事、授权素材或之前的项目路径。缺少必要信息时只问阻塞执行的一项，给出示例 `/story-game --mode=quick 把我的短篇《风向站》做成网页解谜原型`，不要把示例当作输入。

`--mode=` 可选quick、director、resume，未指定时按任务意图判断。用 `skill` 加载 `novel-to-game:novel-to-game`，已加载则直接复用。找不到对应技能时说明需要启用的插件和技能，不假设已执行。

quick 从核心冲突提炼一个能反复玩的动作；director 在概念、灰盒和视觉目标节点分别给对比；resume 核对 _progress.md 与已有文件，从首个未完成环节续作。

沿用技能的验收流程，实测开始、一次有反馈的选择、结束与重开。说明本轮做到的完成度，交付启动方式与可复测问题，不把策划稿当可玩版本。
