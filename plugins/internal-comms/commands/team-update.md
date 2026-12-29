---
description: 把零散进展整理成可直接使用的内部沟通稿
type: prompt
parameters:
  - name: "--format="
    description: "交付格式（周报、复盘、决策通知、产品更新）"
    param_type: value
    required: false
    value_options: ["周报", "复盘", "决策通知", "产品更新"]
  - name: "<input>"
    description: "事实、接收人和希望对方采取的动作"
    param_type: positional
    required: false
---

# 把零散进展整理成可直接使用的内部沟通稿

从用户参数、附件和本轮上下文提取事实、接收人和希望对方采取的动作。缺少必要信息时只问阻塞执行的一项，给出示例 `/team-update --format=产品更新 周五升级完成，周一由客服汇总反馈`，不要把示例当作输入。

`--format=` 可选周报、复盘、决策通知、产品更新，未指定时按任务意图判断。用 `skill` 加载 `internal-comms:internal-comms`，已加载则直接复用。找不到对应技能时说明需要启用的插件和技能，不假设已执行。

周报按进展、计划、阻碍组织；复盘按时间线区分事实和假设；决策通知写清范围和生效时间；产品更新从用户能做什么写起。只生成草稿。

给出可复制的标题和正文，逐一核对时间、负责人和指标。未知项单独列给起草人，不虚构承诺、不自行发送。
