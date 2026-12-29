---
description: 把一组主题编排成逐帧渲染的卡点展示片
type: prompt
parameters:
  - name: "--stage="
    description: "处理阶段（节拍表、样段、成片）"
    param_type: value
    required: false
    value_options: ["节拍表", "样段", "成片"]
  - name: "<input>"
    description: "展示内容、时长和视觉偏好"
    param_type: positional
    required: false
---

# 把一组主题编排成逐帧渲染的卡点展示片

从用户参数、附件和本轮上下文提取展示内容、时长和视觉偏好。缺少必要信息时只问阻塞执行的一项，给出示例 `/beat-reel --stage=节拍表 用 30 秒展示四种天气`，不要把示例当作输入。

`--stage=` 可选节拍表、样段、成片，未指定时按任务意图判断。用 `skill` 加载 `code-video-showcase:code-video-showcase`，已加载则直接复用。找不到对应技能时说明需要启用的插件和技能，不假设已执行。

把每个视觉变化落到帧号，按节奏分配开场、转折和收束。节拍表给帧号和镜头动作；样段只跑一个跨镜转场；成片沿用选定配色和节拍表逐帧合成。

交付对应阶段文件，校对总帧数和镜头边界；成片检查音画时长、黑帧和文字裁切，单镜失败只重渲受影响片段再合成。
