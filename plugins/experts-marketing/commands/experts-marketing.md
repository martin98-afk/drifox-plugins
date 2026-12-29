---
description: 营销增长 · 按任务选专家，也可直接写需求自动匹配
type: prompt
parameters:
  - name: "--role="
    description: "按职责查找专家，可输入中文筛选"
    param_type: value
    required: false
    value_options: ["广告创意", "广告归因", "应用商店", "百度搜索", "品牌管理", "轮播内容", "国内电商", "内容变现", "跨境电商", "文化策略", "开发者推广", "增长实验", "身份图谱", "领英", "直播电商", "营销活动", "营销统筹", "媒体审计", "点击出价", "私域营销", "私域运营", "程序化广告", "Reddit", "搜索词分析", "搜索内容团队", "搜索优化", "社交广告", "社交互动", "社媒策略"]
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
    广告创意: ad-creative-strategist
    广告归因: ad-tracking-expert
    应用商店: app-store-optimization-expert
    百度搜索: baidu-seo-expert
    品牌管理: brand-guardian
    轮播内容: carousel-content-growth-expert
    国内电商: china-ecommerce-operations-expert
    内容变现: content-monetization-team-lead
    跨境电商: cross-border-ecommerce-expert
    文化策略: cultural-intelligence-strategist
    开发者推广: developer-evangelist
    增长实验: growth-hacker
    身份图谱: identity-graph-operator
    领英: linked-in-content-creator
    直播电商: livestream-ecommerce-coach
    营销活动: marketing-campaign-expert
    营销统筹: marketing-director
    媒体审计: paid-media-auditor
    点击出价: ppc-bidding-strategist
    私域营销: private-domain-marketing-expert
    私域运营: private-domain-operations-expert
    程序化广告: programmatic-ad-buyer
    Reddit: reddit-community-builder
    搜索词分析: search-term-analyst
    搜索内容团队: seo-content-team-lead
    搜索优化: seo-expert
    社交广告: social-ad-strategist
    社交互动: social-engagement-team-lead
    社媒策略: social-media-strategist
  --brief: brief
---

# 营销增长

从用户本次需求和明确提供的材料开始。没有任务时展示三个相关职责和示例 `/experts-marketing --role=增长实验 预算固定时如何验证新落地页能提高注册率`，不要执行示例。
未指定职责时，在当前可用的 experts-marketing 智能体中按交付物选一位。若指定的职责没有对应段或有歧义，列出最接近的两个选项让用户选择。
将目标、输入范围、限制和下列验收条件整理成任务单。指定 --brief 时仅输出任务单。否则使用宿主可用的子智能体工具交给选定的专家，避免重复派发。若工具或专家不可用，说明缺口，给可复制的 @名称 和任务单，不能声称已派发。只传入完成任务必要的材料。
收到结果后按以下条件核实，再向用户给出可直接使用的成果和未核实项。

以目标人群和转换事件为起点，交付可试投的方案、对照组、衡量周期与停止条件。标注推算依据，不代投放、不支出。

<!-- section:brief -->
只交付可复制的任务单，开头写明 @专家名，附缺少的必要材料。不要调用子智能体。
<!-- end -->

<!-- section:ad-creative-strategist -->
指定职责「广告创意」对应 @ad-creative-strategist，只按这个名称匹配。
<!-- end -->

<!-- section:ad-tracking-expert -->
指定职责「广告归因」对应 @ad-tracking-expert，只按这个名称匹配。
<!-- end -->

<!-- section:app-store-optimization-expert -->
指定职责「应用商店」对应 @app-store-optimization-expert，只按这个名称匹配。
<!-- end -->

<!-- section:baidu-seo-expert -->
指定职责「百度搜索」对应 @baidu-seo-expert，只按这个名称匹配。
<!-- end -->

<!-- section:brand-guardian -->
指定职责「品牌管理」对应 @brand-guardian，只按这个名称匹配。
<!-- end -->

<!-- section:carousel-content-growth-expert -->
指定职责「轮播内容」对应 @carousel-content-growth-expert，只按这个名称匹配。
<!-- end -->

<!-- section:china-ecommerce-operations-expert -->
指定职责「国内电商」对应 @china-ecommerce-operations-expert，只按这个名称匹配。
<!-- end -->

<!-- section:content-monetization-team-lead -->
指定职责「内容变现」对应 @content-monetization-team-lead，只按这个名称匹配。
<!-- end -->

<!-- section:cross-border-ecommerce-expert -->
指定职责「跨境电商」对应 @cross-border-ecommerce-expert，只按这个名称匹配。
<!-- end -->

<!-- section:cultural-intelligence-strategist -->
指定职责「文化策略」对应 @cultural-intelligence-strategist，只按这个名称匹配。
<!-- end -->

<!-- section:developer-evangelist -->
指定职责「开发者推广」对应 @developer-evangelist，只按这个名称匹配。
<!-- end -->

<!-- section:growth-hacker -->
指定职责「增长实验」对应 @growth-hacker，只按这个名称匹配。
<!-- end -->

<!-- section:identity-graph-operator -->
指定职责「身份图谱」对应 @identity-graph-operator，只按这个名称匹配。
<!-- end -->

<!-- section:linked-in-content-creator -->
指定职责「领英」对应 @linked-in-content-creator，只按这个名称匹配。
<!-- end -->

<!-- section:livestream-ecommerce-coach -->
指定职责「直播电商」对应 @livestream-ecommerce-coach，只按这个名称匹配。
<!-- end -->

<!-- section:marketing-campaign-expert -->
指定职责「营销活动」对应 @marketing-campaign-expert，只按这个名称匹配。
<!-- end -->

<!-- section:marketing-director -->
指定职责「营销统筹」对应 @marketing-director，只按这个名称匹配。
<!-- end -->

<!-- section:paid-media-auditor -->
指定职责「媒体审计」对应 @paid-media-auditor，只按这个名称匹配。
<!-- end -->

<!-- section:ppc-bidding-strategist -->
指定职责「点击出价」对应 @ppc-bidding-strategist，只按这个名称匹配。
<!-- end -->

<!-- section:private-domain-marketing-expert -->
指定职责「私域营销」对应 @private-domain-marketing-expert，只按这个名称匹配。
<!-- end -->

<!-- section:private-domain-operations-expert -->
指定职责「私域运营」对应 @private-domain-operations-expert，只按这个名称匹配。
<!-- end -->

<!-- section:programmatic-ad-buyer -->
指定职责「程序化广告」对应 @programmatic-ad-buyer，只按这个名称匹配。
<!-- end -->

<!-- section:reddit-community-builder -->
指定职责「Reddit」对应 @reddit-community-builder，只按这个名称匹配。
<!-- end -->

<!-- section:search-term-analyst -->
指定职责「搜索词分析」对应 @search-term-analyst，只按这个名称匹配。
<!-- end -->

<!-- section:seo-content-team-lead -->
指定职责「搜索内容团队」对应 @seo-content-team-lead，只按这个名称匹配。
<!-- end -->

<!-- section:seo-expert -->
指定职责「搜索优化」对应 @seo-expert，只按这个名称匹配。
<!-- end -->

<!-- section:social-ad-strategist -->
指定职责「社交广告」对应 @social-ad-strategist，只按这个名称匹配。
<!-- end -->

<!-- section:social-engagement-team-lead -->
指定职责「社交互动」对应 @social-engagement-team-lead，只按这个名称匹配。
<!-- end -->

<!-- section:social-media-strategist -->
指定职责「社媒策略」对应 @social-media-strategist，只按这个名称匹配。
<!-- end -->
