---
description: 起草中文论文、逐条回复审稿意见或排成 Word
type: prompt
parameters:
  - name: "--stage="
    description: "处理阶段（写作、润色、审稿回复、排版）"
    param_type: value
    required: false
    value_options: ["写作", "润色", "审稿回复", "排版"]
  - name: "<input>"
    description: "稿件、研究结果或审稿意见"
    param_type: positional
    required: false
---

# 起草中文论文、逐条回复审稿意见或排成 Word

从用户参数、附件和本轮上下文提取稿件、研究结果或审稿意见。缺少必要信息时只问阻塞执行的一项，给出示例 `/paper-cn --stage=排版 论文.md，按学校模板生成带原生公式的 Word`，不要把示例当作输入。

`--stage=` 可选写作、润色、审稿回复、排版，未指定时按任务意图判断。用 `skill` 按下文选择 `cn-academic-paper` 插件内的技能（格式 `cn-academic-paper:research-writing`），已有正文则直接复用。找不到对应技能时说明需要启用的插件和技能，不假设已执行。

使用 research-writing，写作按研究问题和证据组织，润色保留数据与限定词，审稿回复逐条映射修改位置。仅做排版时直接改用 cn-academic-paper:docx-paper，先检查 npm 依赖和学校模板，保留原稿。

逐项核对数字、引文和结论，缺来源标待补。Word 解包检查原生公式、图表编号与引用；转换受阻时交付可继续的源稿和缺失依赖。
