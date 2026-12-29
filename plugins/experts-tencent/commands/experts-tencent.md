---
description: 腾讯服务 · 按任务选专家，也可直接写需求自动匹配
type: prompt
parameters:
  - name: "--role="
    description: "按职责查找专家，可输入中文筛选"
    param_type: value
    required: false
    value_options: ["安灯响应", "应用性能", "容量规划", "故障演练", "公益财务", "云运维", "成本优化", "行业可靠性", "巡检", "迁移评估", "多云架构", "多云管理", "可靠性", "公益服务", "实时音视频", "云安全", "架构评估"]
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
    安灯响应: andon-q-expert
    应用性能: apm-performance-expert
    容量规划: capacity-expert
    故障演练: chaos-expert
    公益财务: charity-doc-finance-expert
    云运维: cloud-ops-team-lead
    成本优化: finops-expert
    行业可靠性: industry-sre-team-lead
    巡检: inspection-expert
    迁移评估: migraq-team-lead
    多云架构: multi-cloud-expert
    多云管理: multi-cloud-management-expert
    可靠性: sre-expert
    公益服务: tencent-charity-expert
    实时音视频: tencent-rtc-expert
    云安全: tencent-security-expert
    架构评估: well-arch-expert
  --brief: brief
---

# 腾讯服务

从用户本次需求和明确提供的材料开始。没有任务时展示三个相关职责和示例 `/experts-tencent --role=成本优化 按资源拆解这份账单的环比增量`，不要执行示例。
未指定职责时，在当前可用的 experts-tencent 智能体中按交付物选一位。若指定的职责没有对应段或有歧义，列出最接近的两个选项让用户选择。
将目标、输入范围、限制和下列验收条件整理成任务单。指定 --brief 时仅输出任务单。否则使用宿主可用的子智能体工具交给选定的专家，避免重复派发。若工具或专家不可用，说明缺口，给可复制的 @名称 和任务单，不能声称已派发。只传入完成任务必要的材料。
收到结果后按以下条件核实，再向用户给出可直接使用的成果和未核实项。

先核对地域、资源范围与统计窗口。以脱敏指标支持判断，列出控制台可核验项、变更风险和回退条件。默认只读。

<!-- section:brief -->
只交付可复制的任务单，开头写明 @专家名，附缺少的必要材料。不要调用子智能体。
<!-- end -->

<!-- section:andon-q-expert -->
指定职责「安灯响应」对应 @andon-q-expert，只按这个名称匹配。
<!-- end -->

<!-- section:apm-performance-expert -->
指定职责「应用性能」对应 @apm-performance-expert，只按这个名称匹配。
<!-- end -->

<!-- section:capacity-expert -->
指定职责「容量规划」对应 @capacity-expert，只按这个名称匹配。
<!-- end -->

<!-- section:chaos-expert -->
指定职责「故障演练」对应 @chaos-expert，只按这个名称匹配。
<!-- end -->

<!-- section:charity-doc-finance-expert -->
指定职责「公益财务」对应 @charity-doc-finance-expert，只按这个名称匹配。
<!-- end -->

<!-- section:cloud-ops-team-lead -->
指定职责「云运维」对应 @cloud-ops-team-lead，只按这个名称匹配。
<!-- end -->

<!-- section:finops-expert -->
指定职责「成本优化」对应 @finops-expert，只按这个名称匹配。
<!-- end -->

<!-- section:industry-sre-team-lead -->
指定职责「行业可靠性」对应 @industry-sre-team-lead，只按这个名称匹配。
<!-- end -->

<!-- section:inspection-expert -->
指定职责「巡检」对应 @inspection-expert，只按这个名称匹配。
<!-- end -->

<!-- section:migraq-team-lead -->
指定职责「迁移评估」对应 @migraq-team-lead，只按这个名称匹配。
<!-- end -->

<!-- section:multi-cloud-expert -->
指定职责「多云架构」对应 @multi-cloud-expert，只按这个名称匹配。
<!-- end -->

<!-- section:multi-cloud-management-expert -->
指定职责「多云管理」对应 @multi-cloud-management-expert，只按这个名称匹配。
<!-- end -->

<!-- section:sre-expert -->
指定职责「可靠性」对应 @sre-expert，只按这个名称匹配。
<!-- end -->

<!-- section:tencent-charity-expert -->
指定职责「公益服务」对应 @tencent-charity-expert，只按这个名称匹配。
<!-- end -->

<!-- section:tencent-rtc-expert -->
指定职责「实时音视频」对应 @tencent-rtc-expert，只按这个名称匹配。
<!-- end -->

<!-- section:tencent-security-expert -->
指定职责「云安全」对应 @tencent-security-expert，只按这个名称匹配。
<!-- end -->

<!-- section:well-arch-expert -->
指定职责「架构评估」对应 @well-arch-expert，只按这个名称匹配。
<!-- end -->
