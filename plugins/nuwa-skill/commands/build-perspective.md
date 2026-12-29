---
description: 从公开材料提炼可复用的思考框架
type: prompt
parameters:
  - name: "--task="
    description: "任务类型（推荐、提炼、更新）"
    param_type: value
    required: false
    value_options: ["推荐", "提炼", "更新"]
  - name: "<input>"
    description: "想解决的问题、人物或资料路径"
    param_type: positional
    required: false
---

# 从公开材料提炼可复用的思考框架

从用户参数、附件和本轮上下文提取想解决的问题、人物或资料路径。缺少必要信息时只问阻塞执行的一项，给出示例 `/build-perspective --task=推荐 比较两种产品决策框架如何处理需求冲突`，不要把示例当作输入。

`--task=` 可选推荐、提炼、更新，未指定时按任务意图判断。用 `skill` 加载 `nuwa-skill:huashu-nuwa`，已加载则直接复用。找不到对应技能时说明需要启用的插件和技能，不假设已执行。

推荐时按问题匹配现有视角；提炼时从有出处的具体决策找规律；更新时先读取原技能，独立列出新增资料带来的变化。分清公开原话和归纳，避免冒充本人。

用一个未参与提炼的案例测试框架，给适用条件与反例。缺材料时指出证据空白；有文件交付时保留旧版并检查技能名称和触发描述。
