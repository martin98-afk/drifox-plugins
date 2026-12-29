---
description: 创建可交互网页作品、打包现有工程或检查离线运行
type: prompt
parameters:
  - name: "--stage="
    description: "处理阶段（创建、打包、离线检查）"
    param_type: value
    required: false
    value_options: ["创建", "打包", "离线检查"]
  - name: "<input>"
    description: "需求或前端项目路径"
    param_type: positional
    required: false
---

# 创建可交互网页作品、打包现有工程或检查离线运行

从用户参数、附件和本轮上下文提取需求或前端项目路径。缺少必要信息时只问阻塞执行的一项，给出示例 `/build-artifact --stage=创建 做一个支持增删和筛选的本地读书清单`，不要把示例当作输入。

`--stage=` 可选创建、打包、离线检查，未指定时按任务意图判断。用 `skill` 加载 `web-artifacts-builder:web-artifacts-builder`，已加载则直接复用。找不到对应技能时说明需要启用的插件和技能，不假设已执行。

创建先落实主操作和可恢复状态；打包检查现有构建脚本和入口，再产出单文件；离线检查只读已有产物，查找外链和运行时请求。

断网重新打开 HTML，实测一次状态变化和返回操作。缺资源时定位到具体请求，修复后重新打包；交付源目录、文件与实际验证范围。
