---
description: 按时间点、观点或争议梳理 B 站视频
type: prompt
parameters:
  - name: "--focus="
    description: "关注重点（时间线、要点、争议）"
    param_type: value
    required: false
    value_options: ["时间线", "要点", "争议"]
  - name: "<input>"
    description: "BV 号、av 号或视频链接，可指定分 P"
    param_type: positional
    required: false
---

# 按时间点、观点或争议梳理 B 站视频

从用户参数、附件和本轮上下文提取BV 号、av 号或视频链接，可指定分 P。缺少必要信息时只问阻塞执行的一项，给出示例 `/bili-brief --focus=要点 <视频链接> 重点看第二段演示`，不要把示例当作输入。

`--focus=` 可选时间线、要点、争议，未指定时按任务意图判断。用 `skill` 加载 `bili-summary:bili-summary`，已加载则直接复用。找不到对应技能时说明需要启用的插件和技能，不假设已执行。

先核对标题和分 P。时间线关联原片时间点，要点列出关键示例，争议分开标注视频原意与观众反驳。不要把高赞评论归给作者。

标明拿到的字幕、画面、弹幕或评论。仅有二手信息就降低结论确定性；取不到内容时请求字幕或文字稿，不能补造时间码。
