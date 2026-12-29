---
description: 切换当前会话预设，或回到上次使用的预设
type: prompt
parameters:
  - name: "--preset="
    description: "通用、编码、Cordis 开发或返回上一预设"
    param_type: value
    value_options: [standard, code, cordis, back]
    required: false
  - name: "<preset>"
    description: "兼容直接输入预设名称"
    param_type: positional
    required: false
---

读取本轮 /dsh-mode 的参数和钩子反馈。standard 用于通用任务，code 用于专注编码，cordis 用于 Cordis 组件，back 恢复本会话上一次选择。接受位置参数和 --preset= 两种形式，不能混用。
未指定时用一句话介绍四个选项并给出示例 /dsh-mode --preset=code。只有收到成功反馈才能确认已保存，若看不到反馈则提示用 /dsh-status 核对。不代写状态文件、不重复发送切换命令。切换只影响工作方式，不会授予额外的工具。
