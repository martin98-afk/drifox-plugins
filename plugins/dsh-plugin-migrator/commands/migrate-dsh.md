---
description: 清点 DSH 插件能力、迁移或复核 DriFox 产物
type: prompt
parameters:
  - name: "--stage="
    description: "处理阶段（盘点、迁移、复核）"
    param_type: value
    required: false
    value_options: ["盘点", "迁移", "复核"]
  - name: "<input>"
    description: "DSH 包目录与目标目录"
    param_type: positional
    required: false
---

# 清点 DSH 插件能力、迁移或复核 DriFox 产物

从用户参数、附件和本轮上下文提取DSH 包目录与目标目录。缺少必要信息时只问阻塞执行的一项，给出示例 `/migrate-dsh --stage=盘点 ./my-plugin，列出无法映射的服务`，不要把示例当作输入。

`--stage=` 可选盘点、迁移、复核，未指定时按任务意图判断。用 `skill` 加载 `dsh-plugin-migrator:dsh-plugin-migrator`，已加载则直接复用。找不到对应技能时说明需要启用的插件和技能，不假设已执行。

盘点只读 package.json、Cordis 声明和真实入口。迁移按能力逐项写入独立目标目录，沿用公开 SDK；复核对照原包清单逐项验证已有产物。

核查清单开关、实际文件和依赖是否一致，给出源能力到目标入口对照。无法映射的行为保留 MIG 标记和原因，禁止用空实现冒充迁移成功。
