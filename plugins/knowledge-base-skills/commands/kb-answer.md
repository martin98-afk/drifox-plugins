---
description: 从本地知识库定位原文、回答问题或比对版本
type: prompt
parameters:
  - name: "--answer="
    description: "回答形式（问答、原文、比对）"
    param_type: value
    required: false
    value_options: ["问答", "原文", "比对"]
  - name: "<input>"
    description: "问题和可选知识库目录"
    param_type: positional
    required: false
---

# 从本地知识库定位原文、回答问题或比对版本

从用户参数、附件和本轮上下文提取问题和可选知识库目录。缺少必要信息时只问阻塞执行的一项，给出示例 `/kb-answer --answer=比对 在 ./docs 中找出两个版本的退换期限`，不要把示例当作输入。

`--answer=` 可选问答、原文、比对，未指定时按任务意图判断。用 `skill` 加载 `knowledge-base-skills:kb-retriever`，已加载则直接复用。找不到对应技能时说明需要启用的插件和技能，不假设已执行。

先确认指定目录，未指定时用 knowledge/。从分层索引缩小范围，PDF 和表格按技能的对应参考处理。问答先给结论，原文给短摘录，比对逐项列变化和生效日期。

附相对路径和页码、标题或工作表行号。没有命中时列出检索范围及替代词；冲突版本分开陈述，不能把未检索的内容算成不存在。
