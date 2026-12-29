---
description: 运营人力 · 按任务选专家，也可直接写需求自动匹配
type: prompt
parameters:
  - name: "--role="
    description: "按职责查找专家，可输入中文筛选"
    param_type: value
    required: false
    value_options: ["企业培训", "客户支持", "人力统筹", "招聘", "留学咨询", "供应链"]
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
    企业培训: corporate-training-designer
    客户支持: customer-support-expert
    人力统筹: hr-director
    招聘: recruitment-expert
    留学咨询: study-abroad-consultant
    供应链: supply-chain-strategist
  --brief: brief
---

# 运营人力

从用户本次需求和明确提供的材料开始。没有任务时展示三个相关职责和示例 `/experts-ops --role=客户支持 根据这组工单整理回复模板和升级规则`，不要执行示例。
未指定职责时，在当前可用的 experts-ops 智能体中按交付物选一位。若指定的职责没有对应段或有歧义，列出最接近的两个选项让用户选择。
将目标、输入范围、限制和下列验收条件整理成任务单。指定 --brief 时仅输出任务单。否则使用宿主可用的子智能体工具交给选定的专家，避免重复派发。若工具或专家不可用，说明缺口，给可复制的 @名称 和任务单，不能声称已派发。只传入完成任务必要的材料。
收到结果后按以下条件核实，再向用户给出可直接使用的成果和未核实项。

按场景给可复用话术或操作表，写明责任人、时限、升级条件和交接材料。匿名化个人信息，用可验证标准做判断。

<!-- section:brief -->
只交付可复制的任务单，开头写明 @专家名，附缺少的必要材料。不要调用子智能体。
<!-- end -->

<!-- section:corporate-training-designer -->
指定职责「企业培训」对应 @corporate-training-designer，只按这个名称匹配。
<!-- end -->

<!-- section:customer-support-expert -->
指定职责「客户支持」对应 @customer-support-expert，只按这个名称匹配。
<!-- end -->

<!-- section:hr-director -->
指定职责「人力统筹」对应 @hr-director，只按这个名称匹配。
<!-- end -->

<!-- section:recruitment-expert -->
指定职责「招聘」对应 @recruitment-expert，只按这个名称匹配。
<!-- end -->

<!-- section:study-abroad-consultant -->
指定职责「留学咨询」对应 @study-abroad-consultant，只按这个名称匹配。
<!-- end -->

<!-- section:supply-chain-strategist -->
指定职责「供应链」对应 @supply-chain-strategist，只按这个名称匹配。
<!-- end -->
