---
description: 为新页面建立可识别的视觉方向并检查模板化问题
type: prompt
parameters:
  - name: "--page="
    description: "页面用途（首页、定价页、作品集）"
    param_type: value
    required: false
    value_options: ["首页", "定价页", "作品集"]
  - name: "<input>"
    description: "页面目标、内容与品牌线索"
    param_type: positional
    required: false
---

# 为新页面建立可识别的视觉方向并检查模板化问题

从用户参数、附件和本轮上下文提取页面目标、内容与品牌线索。缺少必要信息时只问阻塞执行的一项，给出示例 `/page-character --page=首页 独立陶艺工作室，主推周末体验课`，不要把示例当作输入。

`--page=` 可选首页、定价页、作品集，未指定时按任务意图判断。用 `skill` 加载 `hallmark:hallmark`，已加载则直接复用。找不到对应技能时说明需要启用的插件和技能，不假设已执行。

为首页确定一个有辨识度的开场，定价页突出真实方案差异，作品集让作品主导布局。根据内容选页面形态和主题，再完成页面主操作。

使用附带的 sloplint 检查可执行规则，复查首屏、按钮和字体层次。列出实际修掉的问题；缺运行环境时标出人工检查范围。
