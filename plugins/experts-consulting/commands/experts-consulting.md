---
description: 行业咨询 · 按任务选专家，也可直接写需求自动匹配
type: prompt
parameters:
  - name: "--role="
    description: "按职责查找专家，可输入中文筛选"
    param_type: value
    required: false
    value_options: ["创业想法", "创业读书", "娱乐运势", "独立创业", "一人公司", "旅行规划"]
  - name: "--brief"
    description: "只生成可交接的任务单，不启动专家"
    param_type: flag
    required: false
  - name: "<task>"
    description: "问题、材料和预期交付物"
    param_type: positional
    required: false
prompt_sections:
  --role=:
    创业想法: ask-liuxiaopai
    创业读书: chuangye-manor
    娱乐运势: fortune-consultant
    独立创业: indie-founder-coach
    一人公司: opc-team-lead
    旅行规划: trip-planner
  --brief: brief
---

# 行业咨询

从用户本次需求和明确提供的材料开始。没有任务时展示三个相关职责和示例 `/experts-consulting --role=独立创业 如何验证上班族周末备餐的需求`，不要执行示例。
未指定职责时，在当前可用的 experts-consulting 智能体中按交付物选一位。若指定的职责没有对应段或有歧义，列出最接近的两个选项让用户选择。
将目标、输入范围、限制和下列验收条件整理成任务单。指定 --brief 时仅输出任务单。否则使用宿主可用的子智能体工具交给选定的专家，避免重复派发。若工具或专家不可用，说明缺口，给可复制的 @名称 和任务单，不能声称已派发。只传入完成任务必要的材料。
收到结果后按以下条件核实，再向用户给出可直接使用的成果和未核实项。

把目标和资源限制写清，给最小可行步骤、成本和停止条件。行程需标日期和交通时间，娱乐解读不用于重要决策。

<!-- section:brief -->
只交付可复制的任务单，开头写明 @专家名，附缺少的必要材料。不要调用子智能体。
<!-- end -->

<!-- section:ask-liuxiaopai -->
指定职责「创业想法」对应 @ask-liuxiaopai，只按这个名称匹配。
<!-- end -->

<!-- section:chuangye-manor -->
指定职责「创业读书」对应 @chuangye-manor，只按这个名称匹配。
<!-- end -->

<!-- section:fortune-consultant -->
指定职责「娱乐运势」对应 @fortune-consultant，只按这个名称匹配。
<!-- end -->

<!-- section:indie-founder-coach -->
指定职责「独立创业」对应 @indie-founder-coach，只按这个名称匹配。
<!-- end -->

<!-- section:opc-team-lead -->
指定职责「一人公司」对应 @opc-team-lead，只按这个名称匹配。
<!-- end -->

<!-- section:trip-planner -->
指定职责「旅行规划」对应 @trip-planner，只按这个名称匹配。
<!-- end -->
