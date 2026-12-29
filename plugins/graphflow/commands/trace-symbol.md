---
description: 查符号、核对调用影响或运行受影响测试
type: prompt
parameters:
  - name: "--operation="
    description: "代码操作（定位、影响、测试）"
    param_type: value
    required: false
    value_options: ["定位", "影响", "测试"]
  - name: "<input>"
    description: "文件路径加符号、搜索词或改动文件"
    param_type: positional
    required: false
---

# 查符号、核对调用影响或运行受影响测试

从用户参数、附件和本轮上下文提取文件路径加符号、搜索词或改动文件。缺少必要信息时只问阻塞执行的一项，给出示例 `/trace-symbol --operation=影响 src/cart.ts#total，找出直接调用方`，不要把示例当作输入。

`--operation=` 可选定位、影响、测试，未指定时按任务意图判断。用 `skill` 加载 `graphflow:graphflow`，已加载则直接复用。找不到对应技能时说明需要启用的插件和技能，不假设已执行。

确认已连接所需 gf 工具。定位用 gf_read 查询并消歧；影响追踪类型、继承与同名调用方；测试先用 gf_exec 预览 affected-tests，要求执行时才传 run=true。

交付文件、符号和调用证据。区分候选测试与已运行结果；工具未接入时给出缺失工具名，用普通只读检索补充时写明覆盖限制。
