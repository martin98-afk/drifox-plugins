---
description: 整理复杂问题的证据、备选方案和判断条件
type: prompt
parameters:
  - name: "--focus="
    description: "关注重点（比较、找反例、复核）"
    param_type: value
    required: false
    value_options: ["比较", "找反例", "复核"]
  - name: "<input>"
    description: "待决定的问题、约束或已有方案"
    param_type: positional
    required: false
---

# 整理复杂问题的证据、备选方案和判断条件

从用户参数、附件和本轮上下文提取待决定的问题、约束或已有方案。缺少必要信息时只问阻塞执行的一项，给出示例 `/decision-check --focus=比较 两种缓存方案如何取舍，需要支持离线使用`，不要把示例当作输入。

`--focus=` 可选比较、找反例、复核，未指定时按任务意图判断。用 `skill` 加载 `j-space:j-space`，已加载则直接复用。找不到对应技能时说明需要启用的插件和技能，不假设已执行。

整理可公开核对的事实和约束。比较时用同一组指标评价各方案；找反例时给一个可能推翻结论的情境；复核检查原建议是否仍满足新约束。

只输出结论、关键依据、未确定项和能改变选择的最小验证。发现证据相互矛盾时注明冲突与来源，不展示内部推理过程。
