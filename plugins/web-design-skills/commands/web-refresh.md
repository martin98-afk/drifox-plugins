---
description: 重做网页、检查设计或统一已有品牌元素
type: prompt
parameters:
  - name: "--task="
    description: "任务类型（重做、评审、品牌统一）"
    param_type: value
    required: false
    value_options: ["重做", "评审", "品牌统一"]
  - name: "<input>"
    description: "页面、代码路径、截图或品牌资料"
    param_type: positional
    required: false
---

# 重做网页、检查设计或统一已有品牌元素

从用户参数、附件和本轮上下文提取页面、代码路径、截图或品牌资料。缺少必要信息时只问阻塞执行的一项，给出示例 `/web-refresh --task=评审 检查首页导航和移动端菜单是否易用`，不要把示例当作输入。

`--task=` 可选重做、评审、品牌统一，未指定时按任务意图判断。用 `skill` 按下文选择 `web-design-skills` 插件内的技能（格式 `web-design-skills:web-design-engineer`），已有正文则直接复用。找不到对应技能时说明需要启用的插件和技能，不假设已执行。

重做沿用 web-design-engineer，评审只读并加载同插件 web-design-guidelines，品牌统一对照 brand-guidelines 与项目已有资产。先列出必须保留的内容、路由与关键操作。

对照桌面和窄屏上的导航、焦点和按钮行为，按阻碍程度报告问题。只有截图时区分可见问题和待验证行为；交付改动时保留原品牌与交互约定。
