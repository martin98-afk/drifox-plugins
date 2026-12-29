---
description: 把知识点做成有章节、旁白和字幕的科普视频
type: prompt
parameters:
  - name: "--stage="
    description: "处理阶段（分镜、样片、成片）"
    param_type: value
    required: false
    value_options: ["分镜", "样片", "成片"]
  - name: "<input>"
    description: "主题、受众，可带期望时长"
    param_type: positional
    required: false
---

# 把知识点做成有章节、旁白和字幕的科普视频

从用户参数、附件和本轮上下文提取主题、受众，可带期望时长。缺少必要信息时只问阻塞执行的一项，给出示例 `/explain-video --stage=分镜 用 90 秒给新人解释缓存`，不要把示例当作输入。

`--stage=` 可选分镜、样片、成片，未指定时按任务意图判断。用 `skill` 加载 `anything2explainer:anything2explainer`，已加载则直接复用。找不到对应技能时说明需要启用的插件和技能，不假设已执行。

将主题拆成一个问题、一个演示和一个反例。分镜只交付按秒排列的旁白、画面和字幕；样片只渲染最难讲清的一段；成片按模板制作全部章节。

对齐口播时长、字幕断句和章节进度。用首、中、尾帧检查遮挡；缺 TTS 或渲染条件时保留脚本、时间轴和可继续的步骤，说明未出片。
