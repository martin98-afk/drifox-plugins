---
description: 销售商务 · 按任务选专家，也可直接写需求自动匹配
type: prompt
parameters:
  - name: "--role="
    description: "按职责查找专家，可输入中文筛选"
    param_type: value
    required: false
    value_options: ["交易策略", "需求访谈", "大客户", "政务售前", "客户拓展", "技术售前", "方案提案", "销售辅导", "销售管理", "销售漏斗"]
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
    交易策略: deal-strategist
    需求访谈: discovery-coach
    大客户: enterprise-account-strategist
    政务售前: government-digital-presales-consultant
    客户拓展: outbound-strategist
    技术售前: presales-technical-consultant
    方案提案: proposal-strategist
    销售辅导: sales-coach
    销售管理: sales-director
    销售漏斗: sales-pipeline-analyst
  --brief: brief
---

# 销售商务

从用户本次需求和明确提供的材料开始。没有任务时展示三个相关职责和示例 `/experts-sales --role=需求访谈 为首次客户会议准备五个有区分度的问题`，不要执行示例。
未指定职责时，在当前可用的 experts-sales 智能体中按交付物选一位。若指定的职责没有对应段或有歧义，列出最接近的两个选项让用户选择。
将目标、输入范围、限制和下列验收条件整理成任务单。指定 --brief 时仅输出任务单。否则使用宿主可用的子智能体工具交给选定的专家，避免重复派发。若工具或专家不可用，说明缺口，给可复制的 @名称 和任务单，不能声称已派发。只传入完成任务必要的材料。
收到结果后按以下条件核实，再向用户给出可直接使用的成果和未核实项。

区分已知客户诉求和推测，列出决策链缺口、可用话术、异议和下一步。未经授权不联系客户，不承诺价格或交期。

<!-- section:brief -->
只交付可复制的任务单，开头写明 @专家名，附缺少的必要材料。不要调用子智能体。
<!-- end -->

<!-- section:deal-strategist -->
指定职责「交易策略」对应 @deal-strategist，只按这个名称匹配。
<!-- end -->

<!-- section:discovery-coach -->
指定职责「需求访谈」对应 @discovery-coach，只按这个名称匹配。
<!-- end -->

<!-- section:enterprise-account-strategist -->
指定职责「大客户」对应 @enterprise-account-strategist，只按这个名称匹配。
<!-- end -->

<!-- section:government-digital-presales-consultant -->
指定职责「政务售前」对应 @government-digital-presales-consultant，只按这个名称匹配。
<!-- end -->

<!-- section:outbound-strategist -->
指定职责「客户拓展」对应 @outbound-strategist，只按这个名称匹配。
<!-- end -->

<!-- section:presales-technical-consultant -->
指定职责「技术售前」对应 @presales-technical-consultant，只按这个名称匹配。
<!-- end -->

<!-- section:proposal-strategist -->
指定职责「方案提案」对应 @proposal-strategist，只按这个名称匹配。
<!-- end -->

<!-- section:sales-coach -->
指定职责「销售辅导」对应 @sales-coach，只按这个名称匹配。
<!-- end -->

<!-- section:sales-director -->
指定职责「销售管理」对应 @sales-director，只按这个名称匹配。
<!-- end -->

<!-- section:sales-pipeline-analyst -->
指定职责「销售漏斗」对应 @sales-pipeline-analyst，只按这个名称匹配。
<!-- end -->
