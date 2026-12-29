---
description: 按当前任务定位暗潮模组脚手架、日志或本地化
type: prompt
parameters:
  - name: "--task="
    description: "任务类型（诊断、脚手架、本地化、界面）"
    param_type: value
    required: false
    value_options: ["诊断", "脚手架", "本地化", "界面"]
  - name: "<input>"
    description: "模组目录、报错片段或待查文本"
    param_type: positional
    required: false
---

# 按当前任务定位暗潮模组脚手架、日志或本地化

从用户参数、附件和本轮上下文提取模组目录、报错片段或待查文本。缺少必要信息时只问阻塞执行的一项，给出示例 `/darktide-help --task=本地化 查找设置页中字幕开关的中文词条`，不要把示例当作输入。

`--task=` 可选诊断、脚手架、本地化、界面，未指定时按任务意图判断。用 `skill` 按下文选择 `darktide-skills` 插件内的技能（格式 `darktide-skills:darktide-modding`），已有正文则直接复用。找不到对应技能时说明需要启用的插件和技能，不假设已执行。

一般模组问题用 darktide-modding；专项按任务直接选择 darktide-diagnosis、darktide-create-mod、darktide-localization-search 或 darktide-ui。诊断从最早异常回溯，建模组先核对已有目录，本地化按键值双向查找。

返回匹配的路径、行号或新增文件及验证步骤。缺游戏数据时指出具体缺项；只诊断时保持只读，不启动游戏、不改安装目录。
