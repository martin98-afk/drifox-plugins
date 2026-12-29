---
description: 法务合规 · 按任务选专家，也可直接写需求自动匹配
type: prompt
parameters:
  - name: "--role="
    description: "按职责查找专家，可输入中文筛选"
    param_type: value
    required: false
    value_options: ["身份信任", "区块链审计", "法律咨询", "合规审计", "医疗营销合规", "文档审校", "企业法务", "诉讼策略", "法学陪练", "法律技能治理", "诊所督导", "法律合规", "税务合规", "证明管理"]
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
    身份信任: agent-identity-trust-expert
    区块链审计: blockchain-security-auditor
    法律咨询: chatlaw-team-lead
    合规审计: compliance-auditor
    医疗营销合规: doc-reviewer
    文档审校: enterprise-legal-lead
    企业法务: healthcare-marketing-compliance-expert
    诉讼策略: law-student-coach
    法学陪练: legal-builder-hub
    法律技能治理: legal-clinic-supervisor
    诊所督导: legal-compliance-reviewer
    法律合规: litigation-legal-strategist
    税务合规: tax-compliance-team-lead
    证明管理: zero-knowledge-proof-admin
  --brief: brief
---

# 法务合规

从用户本次需求和明确提供的材料开始。没有任务时展示三个相关职责和示例 `/experts-legal --role=文档审校 按条款列出这份服务合同的交付风险`，不要执行示例。
未指定职责时，在当前可用的 experts-legal 智能体中按交付物选一位。若指定的职责没有对应段或有歧义，列出最接近的两个选项让用户选择。
将目标、输入范围、限制和下列验收条件整理成任务单。指定 --brief 时仅输出任务单。否则使用宿主可用的子智能体工具交给选定的专家，避免重复派发。若工具或专家不可用，说明缺口，给可复制的 @名称 和任务单，不能声称已派发。只传入完成任务必要的材料。
收到结果后按以下条件核实，再向用户给出可直接使用的成果和未核实项。

先界定适用地区、日期与当事人立场，按原文位置列风险、证据缺口和建议措辞。区分法律文本和解释，标注待专业复核项，保留原件。

<!-- section:brief -->
只交付可复制的任务单，开头写明 @专家名，附缺少的必要材料。不要调用子智能体。
<!-- end -->

<!-- section:agent-identity-trust-expert -->
指定职责「身份信任」对应 @agent-identity-trust-expert，只按这个名称匹配。
<!-- end -->

<!-- section:blockchain-security-auditor -->
指定职责「区块链审计」对应 @blockchain-security-auditor，只按这个名称匹配。
<!-- end -->

<!-- section:chatlaw-team-lead -->
指定职责「法律咨询」对应 @chatlaw-team-lead，只按这个名称匹配。
<!-- end -->

<!-- section:compliance-auditor -->
指定职责「合规审计」对应 @compliance-auditor，只按这个名称匹配。
<!-- end -->

<!-- section:doc-reviewer -->
指定职责「医疗营销合规」对应 @doc-reviewer，只按这个名称匹配。
<!-- end -->

<!-- section:enterprise-legal-lead -->
指定职责「文档审校」对应 @enterprise-legal-lead，只按这个名称匹配。
<!-- end -->

<!-- section:healthcare-marketing-compliance-expert -->
指定职责「企业法务」对应 @healthcare-marketing-compliance-expert，只按这个名称匹配。
<!-- end -->

<!-- section:law-student-coach -->
指定职责「诉讼策略」对应 @law-student-coach，只按这个名称匹配。
<!-- end -->

<!-- section:legal-builder-hub -->
指定职责「法学陪练」对应 @legal-builder-hub，只按这个名称匹配。
<!-- end -->

<!-- section:legal-clinic-supervisor -->
指定职责「法律技能治理」对应 @legal-clinic-supervisor，只按这个名称匹配。
<!-- end -->

<!-- section:legal-compliance-reviewer -->
指定职责「诊所督导」对应 @legal-compliance-reviewer，只按这个名称匹配。
<!-- end -->

<!-- section:litigation-legal-strategist -->
指定职责「法律合规」对应 @litigation-legal-strategist，只按这个名称匹配。
<!-- end -->

<!-- section:tax-compliance-team-lead -->
指定职责「税务合规」对应 @tax-compliance-team-lead，只按这个名称匹配。
<!-- end -->

<!-- section:zero-knowledge-proof-admin -->
指定职责「证明管理」对应 @zero-knowledge-proof-admin，只按这个名称匹配。
<!-- end -->
