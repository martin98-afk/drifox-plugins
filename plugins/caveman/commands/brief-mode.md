---
description: "精简表达或切换文言风格，保留数字、引文与代码"
type: prompt
parameters:
  - name: "--level="
    param_type: value
    description: "选择处理方式，留空时按任务判断"
    required: false
    value_options: ["lite", "full", "ultra", "wenyan-lite", "wenyan-full", "wenyan-ultra", "关闭"]
  - name: "<task>"
    description: "目标、范围或材料"
    param_type: positional
    required: false
prompt_sections:
  --level=:
    lite: choice-0
    full: choice-1
    ultra: choice-2
    wenyan-lite: choice-3
    wenyan-full: choice-4
    wenyan-ultra: choice-5
    关闭: choice-6
---

应用 caveman:caveman 的表达风格，仅在当前对话生效。选择关闭时直接退出，无需加载技能。无参数默认 full。给出原文则直接压缩，没有原文仅确认模式。不得改写代码、命令、路径、单位或用户要求的格式，不压缩关键信息。

可选项为 lite、full、ultra、wenyan-lite、wenyan-full、wenyan-ultra、关闭。未提供任务且无法从上下文确定目标时，给出一条可复制示例。选项无法识别时请用户从列表中选择。

<!-- section:choice-0 -->
选择「lite」时，保留完整句子，删除套话与重复背景。
<!-- end -->

<!-- section:choice-1 -->
选择「full」时，先给结论，再给必要证据和下一步。
<!-- end -->

<!-- section:choice-2 -->
选择「ultra」时，只给能直接使用的结果和影响判断的风险。
<!-- end -->

<!-- section:choice-3 -->
选择「wenyan-lite」时，简短白话为主，少量文言连接句。
<!-- end -->

<!-- section:choice-4 -->
选择「wenyan-full」时，用简明文言说明缘由与行动，技术名称不翻译。
<!-- end -->

<!-- section:choice-5 -->
选择「wenyan-ultra」时，只保留文言要点和不可省略的数值。
<!-- end -->

<!-- section:choice-6 -->
选择「关闭」时，本轮起恢复正常表达，不再应用精简规则。
<!-- end -->
