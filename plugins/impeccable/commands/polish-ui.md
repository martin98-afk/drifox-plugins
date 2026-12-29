---
description: 评审界面或直接改善操作、状态和信息层级
type: prompt
parameters:
  - name: "--action="
    description: "本次操作（critique、audit、polish、distill、harden、clarify）"
    param_type: value
    required: false
    value_options: ["critique", "audit", "polish", "distill", "harden", "clarify"]
  - name: "<input>"
    description: "页面路径、截图或操作痛点"
    param_type: positional
    required: false
---

# 评审界面或直接改善操作、状态和信息层级

从用户参数、附件和本轮上下文提取页面路径、截图或操作痛点。缺少必要信息时只问阻塞执行的一项，给出示例 `/polish-ui --action=harden src/settings，提交失败后保留用户输入`，不要把示例当作输入。

`--action=` 可选critique、audit、polish、distill、harden、clarify，未指定时按任务意图判断。用 `skill` 加载 `impeccable:impeccable`，已加载则直接复用。找不到对应技能时说明需要启用的插件和技能，不假设已执行。

先确定界面用于操作、阅读、说服还是体验，读取适用的参考文件。critique、audit 仅评审；polish 打磨细节，distill 减少层级，harden 补边界状态，clarify 改文字。

按用户受阻程度排序，给出实际操作路径和受影响位置。动手修复后复测原流程和窄屏；只有截图时明确静态判断，避免调用未随包提供的引擎。
