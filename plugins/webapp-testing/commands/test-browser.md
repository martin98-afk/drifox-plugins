---
description: 在浏览器复现问题、回归关键路径或检查响应式布局
type: prompt
parameters:
  - name: "--scope="
    description: "测试范围（复现、回归、多尺寸）"
    param_type: value
    required: false
    value_options: ["复现", "回归", "多尺寸"]
  - name: "<input>"
    description: "本地 URL、用户操作和预期结果"
    param_type: positional
    required: false
---

# 在浏览器复现问题、回归关键路径或检查响应式布局

从用户参数、附件和本轮上下文提取本地 URL、用户操作和预期结果。缺少必要信息时只问阻塞执行的一项，给出示例 `/test-browser --scope=回归 http://localhost:3000，筛选后清空并恢复全量列表`，不要把示例当作输入。

`--scope=` 可选复现、回归、多尺寸，未指定时按任务意图判断。用 `skill` 加载 `webapp-testing:webapp-testing`，已加载则直接复用。找不到对应技能时说明需要启用的插件和技能，不假设已执行。

复现记录最短步骤，回归走主流程与失败恢复，多尺寸使用同一份数据比较桌面和手机。先确认可用浏览器工具与测试环境，只在可撤销的测试数据上执行写操作。

每条路径给出预期、实际和截图或日志位置。失败保留首个异常及触发动作，修复后用相同步骤重试；无法启动浏览器时只报告阻塞与未测试项。
