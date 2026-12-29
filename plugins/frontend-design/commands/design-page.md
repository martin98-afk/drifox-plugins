---
description: 把页面需求落成与现有项目一致的可交互界面
type: prompt
parameters:
  - name: "--surface="
    description: "使用场景（落地页、工作台、移动页）"
    param_type: value
    required: false
    value_options: ["落地页", "工作台", "移动页"]
  - name: "<input>"
    description: "页面用途、目标用户或现有文件"
    param_type: positional
    required: false
---

# 把页面需求落成与现有项目一致的可交互界面

从用户参数、附件和本轮上下文提取页面用途、目标用户或现有文件。缺少必要信息时只问阻塞执行的一项，给出示例 `/design-page --surface=落地页 为本地书店做一个可筛选的新书列表`，不要把示例当作输入。

`--surface=` 可选落地页、工作台、移动页，未指定时按任务意图判断。用 `skill` 加载 `frontend-design:frontend-design`，已加载则直接复用。找不到对应技能时说明需要启用的插件和技能，不假设已执行。

落地页围绕首个转化动作组织内容，工作台优先常用操作和重复操作速度，移动页优先单手触达。先看当前项目的路由、字体和控件，再实现可完成的主流程。

实际操作主入口，检查窄屏、键盘焦点、无数据和失败重试。给出运行入口与已验证场景，有溢出或失效控件先修复再交付。
