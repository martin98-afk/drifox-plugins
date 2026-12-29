---
description: 从原创设定开局、接续回合或恢复存档
type: prompt
parameters:
  - name: "--action="
    description: "本次操作（新开局、继续、读档、存档）"
    param_type: value
    required: false
    value_options: ["新开局", "继续", "读档", "存档"]
  - name: "<input>"
    description: "题材、你的选择或存档路径"
    param_type: positional
    required: false
---

# 从原创设定开局、接续回合或恢复存档

从用户参数、附件和本轮上下文提取题材、你的选择或存档路径。缺少必要信息时只问阻塞执行的一项，给出示例 `/story-turn --action=新开局 夜班电台收到来自明天的求助`，不要把示例当作输入。

`--action=` 可选新开局、继续、读档、存档，未指定时按任务意图判断。用 `skill` 加载 `interactive-fiction:interactive-fiction`，已加载则直接复用。找不到对应技能时说明需要启用的插件和技能，不假设已执行。

新开局用给定设定推进到第一次选择；继续先兑现上次行动的结果；读档核对人物、视角和未完成事件；存档仅记录当前状态，不推进剧情。

回合结尾给出有不同代价的选项，并接受自由输入。存档用独立槽位并核验可读；文件损坏时保留原档，指出最近可恢复的节点。
