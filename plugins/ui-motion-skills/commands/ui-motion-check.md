---
description: 寻找动效机会、评审现有动画或改进手感
type: prompt
parameters:
  - name: "--action="
    description: "本次操作（找机会、评审、改进、新建）"
    param_type: value
    required: false
    value_options: ["找机会", "评审", "改进", "新建"]
  - name: "<input>"
    description: "交互步骤、组件路径或录屏"
    param_type: positional
    required: false
---

# 寻找动效机会、评审现有动画或改进手感

从用户参数、附件和本轮上下文提取交互步骤、组件路径或录屏。缺少必要信息时只问阻塞执行的一项，给出示例 `/ui-motion-check --action=改进 侧栏快速开关时内容跳动`，不要把示例当作输入。

`--action=` 可选找机会、评审、改进、新建，未指定时按任务意图判断。用 `skill` 按下文选择 `ui-motion-skills` 插件内的技能（格式 `ui-motion-skills:find-animation-opportunities`），已有正文则直接复用。找不到对应技能时说明需要启用的插件和技能，不假设已执行。

分别加载同插件的 find-animation-opportunities、review-animations、improve-animations 或 animate。先复现一次完整手势，区分等待反馈、空间过渡和装饰；找机会和评审只给建议。

对改动测试连续点击、动画中断、反向操作和减少动态效果偏好。列出持续时间与触发位置，未实测的帧率不能报成测量值。
