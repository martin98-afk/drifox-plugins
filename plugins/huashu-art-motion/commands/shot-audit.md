---
description: 制作镜头表、检查分镜或验收艺术动画
type: prompt
parameters:
  - name: "--stage="
    description: "处理阶段（镜头表、分镜检查、成片检查）"
    param_type: value
    required: false
    value_options: ["镜头表", "分镜检查", "成片检查"]
  - name: "<input>"
    description: "口播稿、镜头表或成片路径"
    param_type: positional
    required: false
---

# 制作镜头表、检查分镜或验收艺术动画

从用户参数、附件和本轮上下文提取口播稿、镜头表或成片路径。缺少必要信息时只问阻塞执行的一项，给出示例 `/shot-audit --stage=分镜检查 解说稿.md，核对画面里的数值`，不要把示例当作输入。

`--stage=` 可选镜头表、分镜检查、成片检查，未指定时按任务意图判断。用 `skill` 加载 `huashu-art-motion:huashu-art-motion`，已加载则直接复用。找不到对应技能时说明需要启用的插件和技能，不假设已执行。

镜头表逐镜写清时间、对象、动作、机位、字卡和实现；分镜检查调用 storyboard_lint.py 核对口播与数字；成片检查用 qa.py 定位有问题的帧。

报告镜号、时间点和修正动作，修完只复跑受影响的检查。保留脚本退出状态，红灯给出阻塞原因，不能将未通过的成片交付为合格。
