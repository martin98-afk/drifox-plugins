---
description: 从网页或前端工程制作产品宣传片
type: prompt
parameters:
  - name: "--mode="
    description: "工作模式（模板、自主、共创）"
    param_type: value
    required: false
    value_options: ["模板", "自主", "共创"]
  - name: "<input>"
    description: "网址、项目目录或可用产品素材"
    param_type: positional
    required: false
---

# 从网页或前端工程制作产品宣传片

从用户参数、附件和本轮上下文提取网址、项目目录或可用产品素材。缺少必要信息时只问阻塞执行的一项，给出示例 `/shot-reel --mode=共创 ./app，展示一次从搜索到收藏的流程`，不要把示例当作输入。

`--mode=` 可选模板、自主、共创，未指定时按任务意图判断。用 `skill` 加载 `video-shotcraft:video-shotcraft`，已加载则直接复用。找不到对应技能时说明需要启用的插件和技能，不假设已执行。

先只读检查产品与可采集状态。模板复用 Ink Press 并替换真实素材；自主按目标选镜头卡；共创沿用五个决策节点。未选模式时根据检查结果推荐并等候选择。

对照分镜检查真实截图、字卡、节拍与转场，指出缺少的视图或授权素材。先修有问题的镜头再导出，给工程和实际渲染结果。
