# 腾讯文档

创建、搜索、阅读和编辑腾讯文档，支持文档、表格、幻灯片与思维导图。

> 由 HanaAgent 官方市场连接器迁移而来。指向服务方自营的远程 MCP 服务器，
> 本插件不含服务端代码，也不托管任何凭据。

## 首次连接

打开「能力管理 → MCP」，确认总开关已开启，搜索并展开 `tencent-docs`。点「获取 Key」取得腾讯文档目标空间的 MCP Token，只填原文，不加 Bearer。填入「空间令牌」后点到输入框外自动保存。选择「按需连接」或「始终连接」。

[打开凭据申请页](https://docs.qq.com/scenario/open-claw.html?authType=2)。凭据保存在宿主的本地插件配置中，勿粘贴到对话。电脑端可在目标空间的「使用MCP」里获取对应令牌。宿主将令牌原文放入 `Authorization` 请求头。

## 快捷命令

输入 `/mcp-tencent-docs` 可让助手查看连接状态。加 `--setup` 只看设置步骤。下面两种任务任选一个，把示例换成自己的查询内容。

- **在当前空间找文档**  `/mcp-tencent-docs --find 季度总结`
- **按列汇总表格**  `/mcp-tencent-docs --table 项目进度表 按负责人统计`

这些提示词命令按只读方式设计，仍使用当前会话的工具权限。实际支持的操作以连接后列出的 `mcp__tencent-docs__` 工具为准。

「按需连接」等待调用时无需重连。Token 与空间绑定，查不到目标文档时核对空间和共享范围。输入框只填令牌原文。

## 上游

- 服务方端点: `https://docs.qq.com/openapi/mcp`
- 来源: HanaAgent 官方市场（official-global）
- 上游仓库: https://github.com/liliMozi/hana-connectors
