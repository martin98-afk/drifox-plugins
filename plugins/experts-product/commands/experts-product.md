---
description: 产品设计 · 按任务选专家，也可直接写需求自动匹配
type: prompt
parameters:
  - name: "--role="
    description: "按职责查找专家，可输入中文筛选"
    param_type: value
    required: false
    value_options: ["视觉设计", "图片提示词", "行为引导", "体验细节", "设计团队", "设计规范", "设计还原", "多元视觉", "反馈归纳", "流程图", "产品统筹", "产品管理", "迭代优先级", "界面设计", "交互架构", "用户研究", "视觉叙事"]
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
    视觉设计: adort-design-expert
    图片提示词: ai-image-prompt-engineer
    行为引导: behavioral-nudge-engine
    体验细节: delightful-experience-designer
    设计团队: design-engine-team-lead
    设计规范: design-md-architect
    设计还原: design-to-code-expert
    多元视觉: diversity-visual-expert
    反馈归纳: feedback-synthesis-analyst
    流程图: mermaid-diagram-expert
    产品统筹: product-director
    产品管理: product-management-expert
    迭代优先级: sprint-priority-manager
    界面设计: ui-designer
    交互架构: user-experience-architect
    用户研究: user-experience-researcher
    视觉叙事: visual-storytelling-expert
  --brief: brief
---

# 产品设计

从用户本次需求和明确提供的材料开始。没有任务时展示三个相关职责和示例 `/experts-product --role=反馈归纳 把这批差评归为可验证的问题并排优先级`，不要执行示例。
未指定职责时，在当前可用的 experts-product 智能体中按交付物选一位。若指定的职责没有对应段或有歧义，列出最接近的两个选项让用户选择。
将目标、输入范围、限制和下列验收条件整理成任务单。指定 --brief 时仅输出任务单。否则使用宿主可用的子智能体工具交给选定的专家，避免重复派发。若工具或专家不可用，说明缺口，给可复制的 @名称 和任务单，不能声称已派发。只传入完成任务必要的材料。
收到结果后按以下条件核实，再向用户给出可直接使用的成果和未核实项。

还原用户任务与阻塞点，把证据、影响面和修复成本对应到建议。交付主路径、空状态、失败恢复和可执行验收条件。

<!-- section:brief -->
只交付可复制的任务单，开头写明 @专家名，附缺少的必要材料。不要调用子智能体。
<!-- end -->

<!-- section:adort-design-expert -->
指定职责「视觉设计」对应 @adort-design-expert，只按这个名称匹配。
<!-- end -->

<!-- section:ai-image-prompt-engineer -->
指定职责「图片提示词」对应 @ai-image-prompt-engineer，只按这个名称匹配。
<!-- end -->

<!-- section:behavioral-nudge-engine -->
指定职责「行为引导」对应 @behavioral-nudge-engine，只按这个名称匹配。
<!-- end -->

<!-- section:delightful-experience-designer -->
指定职责「体验细节」对应 @delightful-experience-designer，只按这个名称匹配。
<!-- end -->

<!-- section:design-engine-team-lead -->
指定职责「设计团队」对应 @design-engine-team-lead，只按这个名称匹配。
<!-- end -->

<!-- section:design-md-architect -->
指定职责「设计规范」对应 @design-md-architect，只按这个名称匹配。
<!-- end -->

<!-- section:design-to-code-expert -->
指定职责「设计还原」对应 @design-to-code-expert，只按这个名称匹配。
<!-- end -->

<!-- section:diversity-visual-expert -->
指定职责「多元视觉」对应 @diversity-visual-expert，只按这个名称匹配。
<!-- end -->

<!-- section:feedback-synthesis-analyst -->
指定职责「反馈归纳」对应 @feedback-synthesis-analyst，只按这个名称匹配。
<!-- end -->

<!-- section:mermaid-diagram-expert -->
指定职责「流程图」对应 @mermaid-diagram-expert，只按这个名称匹配。
<!-- end -->

<!-- section:product-director -->
指定职责「产品统筹」对应 @product-director，只按这个名称匹配。
<!-- end -->

<!-- section:product-management-expert -->
指定职责「产品管理」对应 @product-management-expert，只按这个名称匹配。
<!-- end -->

<!-- section:sprint-priority-manager -->
指定职责「迭代优先级」对应 @sprint-priority-manager，只按这个名称匹配。
<!-- end -->

<!-- section:ui-designer -->
指定职责「界面设计」对应 @ui-designer，只按这个名称匹配。
<!-- end -->

<!-- section:user-experience-architect -->
指定职责「交互架构」对应 @user-experience-architect，只按这个名称匹配。
<!-- end -->

<!-- section:user-experience-researcher -->
指定职责「用户研究」对应 @user-experience-researcher，只按这个名称匹配。
<!-- end -->

<!-- section:visual-storytelling-expert -->
指定职责「视觉叙事」对应 @visual-storytelling-expert，只按这个名称匹配。
<!-- end -->
