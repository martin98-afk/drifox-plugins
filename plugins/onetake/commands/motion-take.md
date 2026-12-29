---
description: 把片段连成一个镜头或找出动效的断点
type: prompt
parameters:
  - name: "--task="
    description: "任务类型（诊断、草稿、终版）"
    param_type: value
    required: false
    value_options: ["诊断", "草稿", "终版"]
  - name: "<input>"
    description: "宣传片简报、合成工程或参考片"
    param_type: positional
    required: false
---

# 把片段连成一个镜头或找出动效的断点

从用户参数、附件和本轮上下文提取宣传片简报、合成工程或参考片。缺少必要信息时只问阻塞执行的一项，给出示例 `/motion-take --task=诊断 ./promo，找出转场看起来像换页的原因`，不要把示例当作输入。

`--task=` 可选诊断、草稿、终版，未指定时按任务意图判断。用 `skill` 加载 `onetake:onetake`，已加载则直接复用。找不到对应技能时说明需要启用的插件和技能，不假设已执行。

诊断使用参考片分析或工程检查，找动作断点；草稿围绕每个边界仍留在画面中的元素建立连续运动；终版沿用确认的节奏和 look 提高渲染质量。

用 verify_promo.py 核对可用的节奏、承接和构图指标。记录失败时间点，优先修承接物和相机轨迹再复核；仅分析参考片时给出时间点依据。
