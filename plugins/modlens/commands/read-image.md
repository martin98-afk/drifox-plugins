---
description: 从图片提取文字、版面结构或指定区域信息
type: prompt
parameters:
  - name: "--focus="
    description: "关注重点（文字、版面、表格）"
    param_type: value
    required: false
    value_options: ["文字", "版面", "表格"]
  - name: "<input>"
    description: "本地图片或 URL，可注明关注区域"
    param_type: positional
    required: false
---

# 从图片提取文字、版面结构或指定区域信息

从用户参数、附件和本轮上下文提取本地图片或 URL，可注明关注区域。缺少必要信息时只问阻塞执行的一项，给出示例 `/read-image --focus=表格 截图.png，提取右侧表格并保留空格`，不要把示例当作输入。

`--focus=` 可选文字、版面、表格，未指定时按任务意图判断。用 `skill` 加载 `modlens:modlens`，已加载则直接复用。找不到对应技能时说明需要启用的插件和技能，不假设已执行。

通过技能提供的启动脚本核对 CLI 与可用引擎。文字按阅读顺序转写，版面标区块和相邻关系，表格保留行列和空单元格。涉及私有图片时先核对是否允许发送给外部引擎。

根据返回的 JSON 证据区分可见文字与推断，无法识别处明确标记。启动失败时转述诊断里的下一步，不用文件名推断图片内容。
