---
description: 启动论衡长文、查询进度或继续已有研究
type: prompt
parameters:
  - name: "--stage="
    description: "处理阶段（立项、进度、引文、续写）"
    param_type: value
    required: false
    value_options: ["立项", "进度", "引文", "续写"]
  - name: "<input>"
    description: "题目、项目路径或已有的 -status 等子命令"
    param_type: positional
    required: false
---

# 启动论衡长文、查询进度或继续已有研究

从用户参数、附件和本轮上下文提取题目、项目路径或已有的 -status 等子命令。缺少必要信息时只问阻塞执行的一项，给出示例 `/lunheng --stage=引文 检查 run/report 的证据与引文对应情况`，不要把示例当作输入。

`--stage=` 可选立项、进度、引文、续写，未指定时按任务意图判断。用 `skill` 按下文选择 `lunheng-article-pipeline` 插件内的技能（格式 `lunheng-article-pipeline:lunheng-article-pipeline`），已有正文则直接复用。找不到对应技能时说明需要启用的插件和技能，不假设已执行。

原有单短横线子命令或进度、引文请求先交给 lunheng-article-pipeline:lunheng-commands；保留原参数与确认要求。立项按主技能启动清单核对能力，续写先读项目状态和已有成果，从缺失环节恢复。

区分实际完成的审查与待执行门禁，附证据位置和下一步。缺子代理、依赖或脚本时报告具体限制，不伪造独立审稿与脚本返回值。
