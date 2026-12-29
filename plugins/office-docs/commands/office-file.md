---
description: 读取、创建或转换 Word、PDF、PPT 和表格文件
type: prompt
parameters:
  - name: "--format="
    description: "交付格式（docx、pdf、pptx、xlsx）"
    param_type: value
    required: false
    value_options: ["docx", "pdf", "pptx", "xlsx"]
  - name: "<input>"
    description: "源文件或创作主题，以及期望操作"
    param_type: positional
    required: false
---

# 读取、创建或转换 Word、PDF、PPT 和表格文件

从用户参数、附件和本轮上下文提取源文件或创作主题，以及期望操作。缺少必要信息时只问阻塞执行的一项，给出示例 `/office-file --format=pdf 季度总结.docx，另存为 PDF`，不要把示例当作输入。

`--format=` 可选docx、pdf、pptx、xlsx，未指定时按任务意图判断。用 `skill` 加载 `office-docs:office-docs`，已加载则直接复用。找不到对应技能时说明需要启用的插件和技能，不假设已执行。

按指定格式和操作选择读取、创建或转换，先检查实际扩展名和所需本地工具。读取定位到段落、页码、幻灯片或单元格；写入另存新文件，避免覆盖原件。

重新打开产物，核对页数或工作表、中文字符、公式和图表。转换不支持时说明缺失工具或会损失的元素，不能直接改后缀。
