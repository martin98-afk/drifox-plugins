---
description: 生成适合聊天发送的循环 GIF 并检查文件大小
type: prompt
parameters:
  - name: "--use="
    description: "使用场景（表情、消息、配图）"
    param_type: value
    required: false
    value_options: ["表情", "消息", "配图"]
  - name: "<input>"
    description: "动作、主体、用途或目标体积"
    param_type: positional
    required: false
---

# 生成适合聊天发送的循环 GIF 并检查文件大小

从用户参数、附件和本轮上下文提取动作、主体、用途或目标体积。缺少必要信息时只问阻塞执行的一项，给出示例 `/make-gif --use=表情 一只纸飞机绕一圈回到原点`，不要把示例当作输入。

`--use=` 可选表情、消息、配图，未指定时按任务意图判断。用 `skill` 加载 `slack-gif-creator:slack-gif-creator`，已加载则直接复用。找不到对应技能时说明需要启用的插件和技能，不假设已执行。

表情在小尺寸突出轮廓，消息优先一眼能懂的动作，配图保留必要文字。确定帧数与持续时间，设计首尾能衔接的动作，使用随包工具编码。

重新解码，核对尺寸、实际帧数、循环方式和体积。超出目标时先减色再调整帧率，对照首尾帧检查跳变，交付 GIF 及实测属性。
