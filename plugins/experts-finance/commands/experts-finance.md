---
description: 财务研究 · 按任务选专家，也可直接写需求自动匹配
type: prompt
parameters:
  - name: "--role="
    description: "按职责查找专家，可输入中文筛选"
    param_type: value
    required: false
    value_options: ["A股资料", "应付账款", "财报复核", "股票研究", "财务核算", "财务建模", "收支追踪", "总账核对", "基金研究", "投行研究", "客户尽调", "市场研究", "会前准备", "模型构建", "月结", "路演材料", "私募研究", "报表审计", "股票研究团队", "策略回测", "交易研究", "估值复核", "财富管理"]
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
    A股资料: a-share-advisor
    应付账款: accounts-payable-agent
    财报复核: earnings-reviewer
    股票研究: equity-research-expert
    财务核算: finance-accounting-expert
    财务建模: financial-modeling-expert
    收支追踪: financial-tracker
    总账核对: gl-reconciler
    基金研究: hedge-fund-lead
    投行研究: investment-banking-expert
    客户尽调: kyc-screener
    市场研究: market-researcher
    会前准备: meeting-prep-agent
    模型构建: model-builder
    月结: month-end-closer
    路演材料: pitch-agent
    私募研究: private-equity-expert
    报表审计: statement-auditor
    股票研究团队: stock-partner-lead
    策略回测: strategy-backtest-expert
    交易研究: trading-team-lead
    估值复核: valuation-reviewer
    财富管理: wealth-management-expert
  --brief: brief
---

# 财务研究

从用户本次需求和明确提供的材料开始。没有任务时展示三个相关职责和示例 `/experts-finance --role=总账核对 对照银行流水找未达账项`，不要执行示例。
未指定职责时，在当前可用的 experts-finance 智能体中按交付物选一位。若指定的职责没有对应段或有歧义，列出最接近的两个选项让用户选择。
将目标、输入范围、限制和下列验收条件整理成任务单。指定 --brief 时仅输出任务单。否则使用宿主可用的子智能体工具交给选定的专家，避免重复派发。若工具或专家不可用，说明缺口，给可复制的 @名称 和任务单，不能声称已派发。只传入完成任务必要的材料。
收到结果后按以下条件核实，再向用户给出可直接使用的成果和未核实项。

核对期间、币种、单位与口径，列出每项差异的出处和计算过程。假设与已披露事实分开，不发起交易、付款或申报。

<!-- section:brief -->
只交付可复制的任务单，开头写明 @专家名，附缺少的必要材料。不要调用子智能体。
<!-- end -->

<!-- section:a-share-advisor -->
指定职责「A股资料」对应 @a-share-advisor，只按这个名称匹配。
<!-- end -->

<!-- section:accounts-payable-agent -->
指定职责「应付账款」对应 @accounts-payable-agent，只按这个名称匹配。
<!-- end -->

<!-- section:earnings-reviewer -->
指定职责「财报复核」对应 @earnings-reviewer，只按这个名称匹配。
<!-- end -->

<!-- section:equity-research-expert -->
指定职责「股票研究」对应 @equity-research-expert，只按这个名称匹配。
<!-- end -->

<!-- section:finance-accounting-expert -->
指定职责「财务核算」对应 @finance-accounting-expert，只按这个名称匹配。
<!-- end -->

<!-- section:financial-modeling-expert -->
指定职责「财务建模」对应 @financial-modeling-expert，只按这个名称匹配。
<!-- end -->

<!-- section:financial-tracker -->
指定职责「收支追踪」对应 @financial-tracker，只按这个名称匹配。
<!-- end -->

<!-- section:gl-reconciler -->
指定职责「总账核对」对应 @gl-reconciler，只按这个名称匹配。
<!-- end -->

<!-- section:hedge-fund-lead -->
指定职责「基金研究」对应 @hedge-fund-lead，只按这个名称匹配。
<!-- end -->

<!-- section:investment-banking-expert -->
指定职责「投行研究」对应 @investment-banking-expert，只按这个名称匹配。
<!-- end -->

<!-- section:kyc-screener -->
指定职责「客户尽调」对应 @kyc-screener，只按这个名称匹配。
<!-- end -->

<!-- section:market-researcher -->
指定职责「市场研究」对应 @market-researcher，只按这个名称匹配。
<!-- end -->

<!-- section:meeting-prep-agent -->
指定职责「会前准备」对应 @meeting-prep-agent，只按这个名称匹配。
<!-- end -->

<!-- section:model-builder -->
指定职责「模型构建」对应 @model-builder，只按这个名称匹配。
<!-- end -->

<!-- section:month-end-closer -->
指定职责「月结」对应 @month-end-closer，只按这个名称匹配。
<!-- end -->

<!-- section:pitch-agent -->
指定职责「路演材料」对应 @pitch-agent，只按这个名称匹配。
<!-- end -->

<!-- section:private-equity-expert -->
指定职责「私募研究」对应 @private-equity-expert，只按这个名称匹配。
<!-- end -->

<!-- section:statement-auditor -->
指定职责「报表审计」对应 @statement-auditor，只按这个名称匹配。
<!-- end -->

<!-- section:stock-partner-lead -->
指定职责「股票研究团队」对应 @stock-partner-lead，只按这个名称匹配。
<!-- end -->

<!-- section:strategy-backtest-expert -->
指定职责「策略回测」对应 @strategy-backtest-expert，只按这个名称匹配。
<!-- end -->

<!-- section:trading-team-lead -->
指定职责「交易研究」对应 @trading-team-lead，只按这个名称匹配。
<!-- end -->

<!-- section:valuation-reviewer -->
指定职责「估值复核」对应 @valuation-reviewer，只按这个名称匹配。
<!-- end -->

<!-- section:wealth-management-expert -->
指定职责「财富管理」对应 @wealth-management-expert，只按这个名称匹配。
<!-- end -->
