---
description: 项目质量 · 按任务选专家，也可直接写需求自动匹配
type: prompt
parameters:
  - name: "--role="
    description: "按职责查找专家，可输入中文筛选"
    param_type: value
    required: false
    value_options: ["无障碍", "智能体协作", "接口测试", "文档团队", "文档生成", "文档处理", "证据收集", "管理摘要", "实验跟踪", "内部沟通", "Jira工作流", "性能测试", "项目推进", "真实性核查", "项目管理", "工作室运营", "制作统筹", "技术文档", "测试结果", "工具评估", "网页测试", "流程优化"]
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
    无障碍: accessibility-auditor
    智能体协作: agent-orchestrator
    接口测试: api-testing-expert
    文档团队: doc-team-lead
    文档生成: document-generation-expert
    文档处理: document-processing-expert
    证据收集: evidence-collector
    管理摘要: executive-summary-generator
    实验跟踪: experiment-tracking-manager
    内部沟通: internal-comms-expert
    Jira工作流: jira-workflow-admin
    性能测试: performance-testing-expert
    项目推进: project-shepherd
    真实性核查: reality-checker
    项目管理: senior-project-manager
    工作室运营: studio-operations-manager
    制作统筹: studio-producer
    技术文档: technical-documentation-engineer
    测试结果: test-results-analyst
    工具评估: tool-evaluation-expert
    网页测试: webapp-testing-expert
    流程优化: workflow-optimization-expert
  --brief: brief
---

# 项目质量

从用户本次需求和明确提供的材料开始。没有任务时展示三个相关职责和示例 `/experts-quality --role=无障碍 检查表单是否能全程用键盘操作`，不要执行示例。
未指定职责时，在当前可用的 experts-quality 智能体中按交付物选一位。若指定的职责没有对应段或有歧义，列出最接近的两个选项让用户选择。
将目标、输入范围、限制和下列验收条件整理成任务单。指定 --brief 时仅输出任务单。否则使用宿主可用的子智能体工具交给选定的专家，避免重复派发。若工具或专家不可用，说明缺口，给可复制的 @名称 和任务单，不能声称已派发。只传入完成任务必要的材料。
收到结果后按以下条件核实，再向用户给出可直接使用的成果和未核实项。

从验收目标倒推必要证据，标明环境和基线。发现按影响排序，附步骤、预期、实际、证据位置及可复查的通过条件。

<!-- section:brief -->
只交付可复制的任务单，开头写明 @专家名，附缺少的必要材料。不要调用子智能体。
<!-- end -->

<!-- section:accessibility-auditor -->
指定职责「无障碍」对应 @accessibility-auditor，只按这个名称匹配。
<!-- end -->

<!-- section:agent-orchestrator -->
指定职责「智能体协作」对应 @agent-orchestrator，只按这个名称匹配。
<!-- end -->

<!-- section:api-testing-expert -->
指定职责「接口测试」对应 @api-testing-expert，只按这个名称匹配。
<!-- end -->

<!-- section:doc-team-lead -->
指定职责「文档团队」对应 @doc-team-lead，只按这个名称匹配。
<!-- end -->

<!-- section:document-generation-expert -->
指定职责「文档生成」对应 @document-generation-expert，只按这个名称匹配。
<!-- end -->

<!-- section:document-processing-expert -->
指定职责「文档处理」对应 @document-processing-expert，只按这个名称匹配。
<!-- end -->

<!-- section:evidence-collector -->
指定职责「证据收集」对应 @evidence-collector，只按这个名称匹配。
<!-- end -->

<!-- section:executive-summary-generator -->
指定职责「管理摘要」对应 @executive-summary-generator，只按这个名称匹配。
<!-- end -->

<!-- section:experiment-tracking-manager -->
指定职责「实验跟踪」对应 @experiment-tracking-manager，只按这个名称匹配。
<!-- end -->

<!-- section:internal-comms-expert -->
指定职责「内部沟通」对应 @internal-comms-expert，只按这个名称匹配。
<!-- end -->

<!-- section:jira-workflow-admin -->
指定职责「Jira工作流」对应 @jira-workflow-admin，只按这个名称匹配。
<!-- end -->

<!-- section:performance-testing-expert -->
指定职责「性能测试」对应 @performance-testing-expert，只按这个名称匹配。
<!-- end -->

<!-- section:project-shepherd -->
指定职责「项目推进」对应 @project-shepherd，只按这个名称匹配。
<!-- end -->

<!-- section:reality-checker -->
指定职责「真实性核查」对应 @reality-checker，只按这个名称匹配。
<!-- end -->

<!-- section:senior-project-manager -->
指定职责「项目管理」对应 @senior-project-manager，只按这个名称匹配。
<!-- end -->

<!-- section:studio-operations-manager -->
指定职责「工作室运营」对应 @studio-operations-manager，只按这个名称匹配。
<!-- end -->

<!-- section:studio-producer -->
指定职责「制作统筹」对应 @studio-producer，只按这个名称匹配。
<!-- end -->

<!-- section:technical-documentation-engineer -->
指定职责「技术文档」对应 @technical-documentation-engineer，只按这个名称匹配。
<!-- end -->

<!-- section:test-results-analyst -->
指定职责「测试结果」对应 @test-results-analyst，只按这个名称匹配。
<!-- end -->

<!-- section:tool-evaluation-expert -->
指定职责「工具评估」对应 @tool-evaluation-expert，只按这个名称匹配。
<!-- end -->

<!-- section:webapp-testing-expert -->
指定职责「网页测试」对应 @webapp-testing-expert，只按这个名称匹配。
<!-- end -->

<!-- section:workflow-optimization-expert -->
指定职责「流程优化」对应 @workflow-optimization-expert，只按这个名称匹配。
<!-- end -->
