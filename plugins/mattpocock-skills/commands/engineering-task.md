---
description: 按工程任务选择诊断、测试驱动、评审或建模流程
type: prompt
parameters:
  - name: "--task="
    description: "任务类型（诊断、测试驱动、评审、领域建模）"
    param_type: value
    required: false
    value_options: ["诊断", "测试驱动", "评审", "领域建模"]
  - name: "<input>"
    description: "缺陷现象、代码路径、改动或业务术语"
    param_type: positional
    required: false
---

# 按工程任务选择诊断、测试驱动、评审或建模流程

从用户参数、附件和本轮上下文提取缺陷现象、代码路径、改动或业务术语。缺少必要信息时只问阻塞执行的一项，给出示例 `/engineering-task --task=诊断 登录失败后刷新仍显示上一个用户`，不要把示例当作输入。

`--task=` 可选诊断、测试驱动、评审、领域建模，未指定时按任务意图判断。用 `skill` 按下文选择 `mattpocock-skills` 插件内的技能（格式 `mattpocock-skills:wizard`），已有正文则直接复用。找不到对应技能时说明需要启用的插件和技能，不假设已执行。

指定任务时分别加载同插件的 diagnosing-bugs、tdd、code-review 或 domain-modeling；未指定且任务不明确时才用 wizard 路由。诊断先复现，测试驱动先写失败断言，评审按影响排序，建模澄清边界与不变量。

返回可重复的验证步骤或带反例的领域规则。只有复现证据才判断根因，评审只列能定位的问题，纯评审不直接修改代码。
