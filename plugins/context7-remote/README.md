# Context7

查询各类开源库与框架的最新文档和代码示例。

> 由 HanaAgent 官方市场连接器迁移而来。指向服务方自营的远程 MCP 服务器，
> 本插件不含服务端代码，也不托管任何凭据。

## 首次连接

打开「能力管理 → MCP」，确认总开关已开启，搜索并展开 `context7-remote`。连接器没有预填密钥的步骤。选择「按需连接」或「始终连接」。

## 快捷命令

输入 `/mcp-context7` 可让助手查看连接状态。加 `--setup` 只看设置步骤。下面两种任务任选一个，把示例换成自己的查询内容。

- **查用法示例**  `/mcp-context7 --example React 19 useActionState`
- **核对版本迁移**  `/mcp-context7 --upgrade Vue 2 到 Vue 3 v-model`

这些提示词命令按只读方式设计，仍使用当前会话的工具权限。实际支持的操作以连接后列出的 `mcp__context7-remote__` 工具为准。

「按需连接」等待调用时无需重连。匹配多个库时列出最可能的包名或库标识让用户选择。目标版本没有收录时标为未核实。

## 上游

- 服务方端点: `https://mcp.context7.com/mcp`
- 来源: HanaAgent 官方市场（official-global）
- 上游仓库: https://github.com/liliMozi/hana-connectors
