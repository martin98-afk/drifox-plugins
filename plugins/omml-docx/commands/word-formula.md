---
description: 在 Word 中插入可编辑公式或检查现有公式结构
type: prompt
parameters:
  - name: "--layout="
    description: "排版方式（行内、独立段落、表格、验证）"
    param_type: value
    required: false
    value_options: ["行内", "独立段落", "表格", "验证"]
  - name: "<input>"
    description: "公式、目标段落或已有 docx 文件"
    param_type: positional
    required: false
---

# 在 Word 中插入可编辑公式或检查现有公式结构

从用户参数、附件和本轮上下文提取公式、目标段落或已有 docx 文件。缺少必要信息时只问阻塞执行的一项，给出示例 `/word-formula --layout=独立段落 在报告中插入带下标的求和式`，不要把示例当作输入。

`--layout=` 可选行内、独立段落、表格、验证，未指定时按任务意图判断。用 `skill` 加载 `omml-docx:omml-docx`，已加载则直接复用。找不到对应技能时说明需要启用的插件和技能，不假设已执行。

行内与文本并排，独立公式用居中段落，表格内使用行内 oMath。调用随包 omml_utils.py 实现，保留原样式与页眉；验证模式只读已有文档。

运行 validate_omml.py，核对公式数量、结构和位置。出错定位到对应公式重建；结构通过与 Word 实际渲染分开说明，给出新文件路径。
