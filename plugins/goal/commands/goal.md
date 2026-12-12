---
description: 设定长期目标并自动续跑到完成（/goal <目标> | /goal pause | resume | clear）
type: prompt
parameters:
  - name: "<objective>"
    description: 目标与验收标准；留空查看当前目标；也可填 pause / resume / clear
    param_type: positional
---

# /goal 命令

用户参数：`$ARGUMENTS`

按下面的规则处理，**只做一件对应的事**，不要额外展开：

1. **参数为空** → 调用 `get_goal`，把状态、轮次、用量报给用户。若没有目标，说明用法：`/goal <目标>`。
2. **参数是 `pause`** → 调用 `update_goal(status="paused")`，报告结果后停下。
3. **参数是 `resume`** → 先 `get_goal`；存在 paused / blocked 目标时调用 `update_goal(status="active")` 恢复推进，报告剩余工作后继续做。没有目标就说明无法恢复。
4. **参数是 `clear`** → 调用 `update_goal(status="cleared")`，报告已清除。
5. **其它内容** → 视为目标原文，调用 `create_goal(objective=<参数原文>)`，成功后**立刻开始推进**，不要停在「已创建」上等确认。

创建前的检查（只在第 5 条做）：

- 目标里要有能验证的终点。用户没写验收标准时，先从目标本身推导出可验证证据（测试名、命令、构建产物、渲染结果），把推导出的验收标准写进 objective。
- 保留用户原话里的范围、约束和禁止项，不要把它改写成更容易完成的小目标。
- 有未完成目标时 `create_goal` 会失败，此时用 `get_goal` 报给用户，让用户决定 pause / clear 还是继续。

创建之后：按目标推进，直到完成审计通过再调用 `update_goal(status="complete")`。中途不要向用户确认「要不要继续」，系统会自动续跑。
