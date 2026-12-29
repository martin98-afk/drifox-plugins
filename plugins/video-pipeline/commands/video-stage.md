---
description: 从现有素材进入配音、视频合成、封面或成片检查
type: prompt
parameters:
  - name: "--stage="
    description: "处理阶段（配音、合成、封面、核验）"
    param_type: value
    required: false
    value_options: ["配音", "合成", "封面", "核验"]
  - name: "<input>"
    description: "素材目录、脚本或待检查的成片路径"
    param_type: positional
    required: false
---

# 从现有素材进入配音、视频合成、封面或成片检查

从用户参数、附件和本轮上下文提取素材目录、脚本或待检查的成片路径。缺少必要信息时只问阻塞执行的一项，给出示例 `/video-stage --stage=核验 ./final.mp4，检查字幕、音画同步和白屏`，不要把示例当作输入。

`--stage=` 可选配音、合成、封面、核验，未指定时按任务意图判断。用 `skill` 加载 `video-pipeline:video-pipeline`，已加载则直接复用。找不到对应技能时说明需要启用的插件和技能，不假设已执行。

从总入口选 chinese-tts、video-compose、video-cover 或 media-verify。先核对素材清单与时间轴，复用已通过的产物。缺付费授权时只给成本与待确认项，本命令不发布。

输出所选环节的产物与检查记录。标出静音、错位或空白的时间点，指出最早需返工的步骤；未实际生成或检查的部分明确列出。
