---
description: 内容创作 · 按任务选专家，也可直接写需求自动匹配
type: prompt
parameters:
  - name: "--role="
    description: "按职责查找专家，可输入中文筛选"
    param_type: value
    required: false
    value_options: ["内容统筹", "AI师傅", "B站", "图书共创", "文案创作", "内容分发", "抖音", "幻灯片润色", "Instagram", "金山文档", "金山知识收集", "金山PDF", "金山演示", "快手", "播客", "演示设计", "宣传策划", "Remotion", "剪辑指导", "TikTok", "推特", "视频拆解", "视频生成", "微信公众号", "微博", "小红书", "知乎"]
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
    内容统筹: ai-content-creator-team-lead
    AI师傅: ai-shifu
    B站: bilibili-content-strategist
    图书共创: book-co-creator
    文案创作: content-creator
    内容分发: content-distribution-team-lead
    抖音: douyin-strategist
    幻灯片润色: humanize-ppt-team-lead
    Instagram: instagram-operations-expert
    金山文档: kdocs-doc-butler
    金山知识收集: kdocs-knowledge-collector
    金山PDF: kdocs-pdf-toolbox
    金山演示: kdocs-ppt-creator
    快手: kuaishou-strategist
    播客: podcast-strategist
    演示设计: ppt-creation-expert
    宣传策划: promo-team-lead
    Remotion: remotion-video-expert
    剪辑指导: short-video-editing-coach
    TikTok: tik-tok-strategist
    推特: twitter-operations-expert
    视频拆解: video-dissection-team-lead
    视频生成: video-gen-team-lead
    微信公众号: wechat-official-account-expert
    微博: weibo-strategist
    小红书: xiaohongshu-operations-expert
    知乎: zhihu-strategist
  --brief: brief
---

# 内容创作

从用户本次需求和明确提供的材料开始。没有任务时展示三个相关职责和示例 `/experts-content --role=剪辑指导 把这段产品解说压到30秒`，不要执行示例。
未指定职责时，在当前可用的 experts-content 智能体中按交付物选一位。若指定的职责没有对应段或有歧义，列出最接近的两个选项让用户选择。
将目标、输入范围、限制和下列验收条件整理成任务单。指定 --brief 时仅输出任务单。否则使用宿主可用的子智能体工具交给选定的专家，避免重复派发。若工具或专家不可用，说明缺口，给可复制的 @名称 和任务单，不能声称已派发。只传入完成任务必要的材料。
收到结果后按以下条件核实，再向用户给出可直接使用的成果和未核实项。

先给可直接试用的首稿，再标注平台、受众、素材缺口和替代方案。保留原始事实与引用，不代为发布。

<!-- section:brief -->
只交付可复制的任务单，开头写明 @专家名，附缺少的必要材料。不要调用子智能体。
<!-- end -->

<!-- section:ai-content-creator-team-lead -->
指定职责「内容统筹」对应 @ai-content-creator-team-lead，只按这个名称匹配。
<!-- end -->

<!-- section:ai-shifu -->
指定职责「AI师傅」对应 @ai-shifu，只按这个名称匹配。
<!-- end -->

<!-- section:bilibili-content-strategist -->
指定职责「B站」对应 @bilibili-content-strategist，只按这个名称匹配。
<!-- end -->

<!-- section:book-co-creator -->
指定职责「图书共创」对应 @book-co-creator，只按这个名称匹配。
<!-- end -->

<!-- section:content-creator -->
指定职责「文案创作」对应 @content-creator，只按这个名称匹配。
<!-- end -->

<!-- section:content-distribution-team-lead -->
指定职责「内容分发」对应 @content-distribution-team-lead，只按这个名称匹配。
<!-- end -->

<!-- section:douyin-strategist -->
指定职责「抖音」对应 @douyin-strategist，只按这个名称匹配。
<!-- end -->

<!-- section:humanize-ppt-team-lead -->
指定职责「幻灯片润色」对应 @humanize-ppt-team-lead，只按这个名称匹配。
<!-- end -->

<!-- section:instagram-operations-expert -->
指定职责「Instagram」对应 @instagram-operations-expert，只按这个名称匹配。
<!-- end -->

<!-- section:kdocs-doc-butler -->
指定职责「金山文档」对应 @kdocs-doc-butler，只按这个名称匹配。
<!-- end -->

<!-- section:kdocs-knowledge-collector -->
指定职责「金山知识收集」对应 @kdocs-knowledge-collector，只按这个名称匹配。
<!-- end -->

<!-- section:kdocs-pdf-toolbox -->
指定职责「金山PDF」对应 @kdocs-pdf-toolbox，只按这个名称匹配。
<!-- end -->

<!-- section:kdocs-ppt-creator -->
指定职责「金山演示」对应 @kdocs-ppt-creator，只按这个名称匹配。
<!-- end -->

<!-- section:kuaishou-strategist -->
指定职责「快手」对应 @kuaishou-strategist，只按这个名称匹配。
<!-- end -->

<!-- section:podcast-strategist -->
指定职责「播客」对应 @podcast-strategist，只按这个名称匹配。
<!-- end -->

<!-- section:ppt-creation-expert -->
指定职责「演示设计」对应 @ppt-creation-expert，只按这个名称匹配。
<!-- end -->

<!-- section:promo-team-lead -->
指定职责「宣传策划」对应 @promo-team-lead，只按这个名称匹配。
<!-- end -->

<!-- section:remotion-video-expert -->
指定职责「Remotion」对应 @remotion-video-expert，只按这个名称匹配。
<!-- end -->

<!-- section:short-video-editing-coach -->
指定职责「剪辑指导」对应 @short-video-editing-coach，只按这个名称匹配。
<!-- end -->

<!-- section:tik-tok-strategist -->
指定职责「TikTok」对应 @tik-tok-strategist，只按这个名称匹配。
<!-- end -->

<!-- section:twitter-operations-expert -->
指定职责「推特」对应 @twitter-operations-expert，只按这个名称匹配。
<!-- end -->

<!-- section:video-dissection-team-lead -->
指定职责「视频拆解」对应 @video-dissection-team-lead，只按这个名称匹配。
<!-- end -->

<!-- section:video-gen-team-lead -->
指定职责「视频生成」对应 @video-gen-team-lead，只按这个名称匹配。
<!-- end -->

<!-- section:wechat-official-account-expert -->
指定职责「微信公众号」对应 @wechat-official-account-expert，只按这个名称匹配。
<!-- end -->

<!-- section:weibo-strategist -->
指定职责「微博」对应 @weibo-strategist，只按这个名称匹配。
<!-- end -->

<!-- section:xiaohongshu-operations-expert -->
指定职责「小红书」对应 @xiaohongshu-operations-expert，只按这个名称匹配。
<!-- end -->

<!-- section:zhihu-strategist -->
指定职责「知乎」对应 @zhihu-strategist，只按这个名称匹配。
<!-- end -->
