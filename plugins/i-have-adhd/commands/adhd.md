---
description: 切换 ADHD 输出模式，或仅将当前任务拆成可行动的步骤
type: prompt
parameters:
  - name: "--off"
    description: "关闭模式，保留当前任务进度"
    param_type: flag
    required: false
    mutex: mode
  - name: "--once"
    description: "只整理这一条，不改变后续回复习惯"
    param_type: flag
    required: false
    mutex: mode
  - name: "<task>"
    description: "想从哪里开始？可直接粘贴任务或长文"
    param_type: positional
    required: false
---

# /adhd

按参数只执行一个分支。两个开关同时出现时优先关闭。

- `--off` 立即恢复默认风格，不加载技能，不重置工作进度。有附带任务则按默认风格继续处理，否则只用一行确认关闭。
- `--once` 仅按技能组织本次回复，之后恢复先前模式。没有指定内容时优先整理上一轮未完成事项，仍无内容再询问要拆解的任务。
- 不带开关时在本会话开启，直到明确关闭。仅开启时用一行确认，已提供任务时直接处理。

仅在需要使用该风格且未加载正文时调用 `skill` 加载 `i-have-adhd:i-have-adhd`。首行给出能立刻做的动作，多步工作标出当前进度。缺少信息时只问决定下一步的那一项。执行结果与待做任务分开，不宣称更改了全局设置。
