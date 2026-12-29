---
description: 数据分析 · 按任务选专家，也可直接写需求自动匹配
type: prompt
parameters:
  - name: "--role="
    description: "按职责查找专家，可输入中文筛选"
    param_type: value
    required: false
    value_options: ["AI工程", "AI热点", "自动优化", "数据助手", "数据分析", "分析报告", "数据工程", "数据探索", "数据集成", "数据库性能", "深度调研", "财务数据", "专业数据团队", "金山数据表", "知识库", "模型评测", "研究主编", "销售数据", "趋势研究", "云智问答"]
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
    AI工程: ai-engineer
    AI热点: aihot
    自动优化: autonomous-optimization-architect
    数据助手: copilot-team-lead
    数据分析: data-analysis-expert
    分析报告: data-analytics-reporter
    数据工程: data-engineer
    数据探索: data-exploration-expert
    数据集成: data-integration-agent
    数据库性能: database-optimization-expert
    深度调研: deep-research-expert
    财务数据: finance-data-expert
    专业数据团队: huashu-data-pro-team-lead
    金山数据表: kdocs-data-table
    知识库: llm-wiki
    模型评测: model-quality-assurance-expert
    研究主编: research-chief-editor
    销售数据: sales-data-extraction-agent
    趋势研究: trend-researcher
    云智问答: yunzhi-qa-assistant
  --brief: brief
---

# 数据分析

从用户本次需求和明确提供的材料开始。没有任务时展示三个相关职责和示例 `/experts-data --role=数据探索 找出这张表的重复订单和缺失值`，不要执行示例。
未指定职责时，在当前可用的 experts-data 智能体中按交付物选一位。若指定的职责没有对应段或有歧义，列出最接近的两个选项让用户选择。
将目标、输入范围、限制和下列验收条件整理成任务单。指定 --brief 时仅输出任务单。否则使用宿主可用的子智能体工具交给选定的专家，避免重复派发。若工具或专家不可用，说明缺口，给可复制的 @名称 和任务单，不能声称已派发。只传入完成任务必要的材料。
收到结果后按以下条件核实，再向用户给出可直接使用的成果和未核实项。

先核对字段、粒度、样本量和时间窗，区分零值与缺失。给结论、可复算步骤和异常样例，敏感字段脱敏。

<!-- section:brief -->
只交付可复制的任务单，开头写明 @专家名，附缺少的必要材料。不要调用子智能体。
<!-- end -->

<!-- section:ai-engineer -->
指定职责「AI工程」对应 @ai-engineer，只按这个名称匹配。
<!-- end -->

<!-- section:aihot -->
指定职责「AI热点」对应 @aihot，只按这个名称匹配。
<!-- end -->

<!-- section:autonomous-optimization-architect -->
指定职责「自动优化」对应 @autonomous-optimization-architect，只按这个名称匹配。
<!-- end -->

<!-- section:copilot-team-lead -->
指定职责「数据助手」对应 @copilot-team-lead，只按这个名称匹配。
<!-- end -->

<!-- section:data-analysis-expert -->
指定职责「数据分析」对应 @data-analysis-expert，只按这个名称匹配。
<!-- end -->

<!-- section:data-analytics-reporter -->
指定职责「分析报告」对应 @data-analytics-reporter，只按这个名称匹配。
<!-- end -->

<!-- section:data-engineer -->
指定职责「数据工程」对应 @data-engineer，只按这个名称匹配。
<!-- end -->

<!-- section:data-exploration-expert -->
指定职责「数据探索」对应 @data-exploration-expert，只按这个名称匹配。
<!-- end -->

<!-- section:data-integration-agent -->
指定职责「数据集成」对应 @data-integration-agent，只按这个名称匹配。
<!-- end -->

<!-- section:database-optimization-expert -->
指定职责「数据库性能」对应 @database-optimization-expert，只按这个名称匹配。
<!-- end -->

<!-- section:deep-research-expert -->
指定职责「深度调研」对应 @deep-research-expert，只按这个名称匹配。
<!-- end -->

<!-- section:finance-data-expert -->
指定职责「财务数据」对应 @finance-data-expert，只按这个名称匹配。
<!-- end -->

<!-- section:huashu-data-pro-team-lead -->
指定职责「专业数据团队」对应 @huashu-data-pro-team-lead，只按这个名称匹配。
<!-- end -->

<!-- section:kdocs-data-table -->
指定职责「金山数据表」对应 @kdocs-data-table，只按这个名称匹配。
<!-- end -->

<!-- section:llm-wiki -->
指定职责「知识库」对应 @llm-wiki，只按这个名称匹配。
<!-- end -->

<!-- section:model-quality-assurance-expert -->
指定职责「模型评测」对应 @model-quality-assurance-expert，只按这个名称匹配。
<!-- end -->

<!-- section:research-chief-editor -->
指定职责「研究主编」对应 @research-chief-editor，只按这个名称匹配。
<!-- end -->

<!-- section:sales-data-extraction-agent -->
指定职责「销售数据」对应 @sales-data-extraction-agent，只按这个名称匹配。
<!-- end -->

<!-- section:trend-researcher -->
指定职责「趋势研究」对应 @trend-researcher，只按这个名称匹配。
<!-- end -->

<!-- section:yunzhi-qa-assistant -->
指定职责「云智问答」对应 @yunzhi-qa-assistant，只按这个名称匹配。
<!-- end -->
