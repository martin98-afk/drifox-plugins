---
description: 根据现有素材生成图像、局部编辑或只整理提示词
type: prompt
parameters:
  - name: "--action="
    description: "本次操作（生成、编辑、只写提示词）"
    param_type: value
    required: false
    value_options: ["生成", "编辑", "只写提示词"]
  - name: "<input>"
    description: "主体与用途，编辑时附原图和修改区域"
    param_type: positional
    required: false
---

# 根据现有素材生成图像、局部编辑或只整理提示词

从用户参数、附件和本轮上下文提取主体与用途，编辑时附原图和修改区域。缺少必要信息时只问阻塞执行的一项，给出示例 `/image-brief --action=生成 为草莓果酱设计一张方形主图`，不要把示例当作输入。

`--action=` 可选生成、编辑、只写提示词，未指定时按任务意图判断。用 `skill` 加载 `gpt-image-2:gpt-image-2`，已加载则直接复用。找不到对应技能时说明需要启用的插件和技能，不假设已执行。

生成明确主体、镜头和画幅；编辑列出修改区域及必须保留的部分，原图缺失先索取；只写提示词时直接交付完整提示词，不发起图像请求。

先确认当前可用的生成途径，缺能力时保留可复制提示词并说明未生成。逐项检查画幅、指定文字和保留区，失败时只修正相关指令。
