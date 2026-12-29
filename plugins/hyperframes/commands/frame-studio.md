---
description: 从 HTML 合成、检查视频或迁移 Remotion 工程
type: prompt
parameters:
  - name: "--task="
    description: "任务类型（合成、检查、迁移、演示）"
    param_type: value
    required: false
    value_options: ["合成", "检查", "迁移", "演示"]
  - name: "<input>"
    description: "工程目录、网页素材或视频简报"
    param_type: positional
    required: false
---

# 从 HTML 合成、检查视频或迁移 Remotion 工程

从用户参数、附件和本轮上下文提取工程目录、网页素材或视频简报。缺少必要信息时只问阻塞执行的一项，给出示例 `/frame-studio --task=合成 ./demo，先查找不兼容的动画`，不要把示例当作输入。

`--task=` 可选合成、检查、迁移、演示，未指定时按任务意图判断。用 `skill` 加载 `hyperframes:hyperframes`，已加载则直接复用。找不到对应技能时说明需要启用的插件和技能，不假设已执行。

合成按 hyperframes 入口选择时间线；检查只读项目并用 hyperframes-cli 复核；迁移交给 remotion-to-hyperframes，在独立目录保留原工程；演示使用 slideshow 处理导航和分页。

检查随机跳帧与连续播放是否一致，记录出错时间和元素。浏览器预览与最终导出分开验收，缺 CLI 时只报告可验证的源文件问题。
