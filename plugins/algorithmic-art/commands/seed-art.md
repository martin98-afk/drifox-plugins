---
description: 做一幅可调参、可重现的 p5.js 作品
type: prompt
parameters:
  - name: "--pattern="
    description: "构图方式（流场、粒子、几何）"
    param_type: value
    required: false
    value_options: ["流场", "粒子", "几何"]
  - name: "<input>"
    description: "主题或画面描述，可带种子"
    param_type: positional
    required: false
---

# 做一幅可调参、可重现的 p5.js 作品

从用户参数、附件和本轮上下文提取主题或画面描述，可带种子。缺少必要信息时只问阻塞执行的一项，给出示例 `/seed-art --pattern=流场 海风吹过的芦苇，种子 42`，不要把示例当作输入。

`--pattern=` 可选流场、粒子、几何，未指定时按任务意图判断。用 `skill` 加载 `algorithmic-art:algorithmic-art`，已加载则直接复用。找不到对应技能时说明需要启用的插件和技能，不假设已执行。

流场沿噪声方向推进，粒子控制生灭与密度，几何映射周期和对称。采用内置查看器，把种子、配色和最能改变构图的一项参数放在首屏。

交付 HTML 和可复现参数。切换种子再切回，检查重置后首帧一致、窗口缩放不累积画布；漂移时统一随机源并重置时间。
