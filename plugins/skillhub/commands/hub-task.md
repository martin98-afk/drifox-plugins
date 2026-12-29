---
description: 在 SkillHub 搜索、检查发布包或安装已选技能
type: prompt
parameters:
  - name: "--action="
    description: "本次操作（搜索、发布预检、安装）"
    param_type: value
    required: false
    value_options: ["搜索", "发布预检", "安装"]
  - name: "<input>"
    description: "关键词、技能目录或完整坐标"
    param_type: positional
    required: false
---

# 在 SkillHub 搜索、检查发布包或安装已选技能

从用户参数、附件和本轮上下文提取关键词、技能目录或完整坐标。缺少必要信息时只问阻塞执行的一项，给出示例 `/hub-task --action=发布预检 ./skills/report，检查能否发布`，不要把示例当作输入。

`--action=` 可选搜索、发布预检、安装，未指定时按任务意图判断。用 `skill` 加载 `skillhub:skillhub`，已加载则直接复用。找不到对应技能时说明需要启用的插件和技能，不假设已执行。

确认目标 registry 和 CLI。搜索按坐标去重；发布预检只对包含 SKILL.md 的目录执行 publish --dry-run，不继续发布；安装只处理明确指定的坐标，歧义先列候选。

报告实际版本、校验错误或安装位置。凭据缺失引导在本地登录，不在消息中收集 Token；网络不可达时停止重复请求，区分已安装与当前会话已加载。
