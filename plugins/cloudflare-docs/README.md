# Cloudflare Docs

检索 Cloudflare 开发者文档。

> 由 HanaAgent 官方市场连接器迁移而来。指向服务方自营的远程 MCP 服务器，
> 本插件不含服务端代码，也不托管任何凭据。

## 首次连接

打开「能力管理 → MCP」，确认总开关已开启，搜索并展开 `cloudflare-docs`。连接器没有预填密钥的步骤。选择「按需连接」或「始终连接」。

## 快捷命令

输入 `/mcp-cloudflare-docs` 可让助手查看连接状态。加 `--setup` 只看设置步骤。下面两种任务任选一个，把示例换成自己的查询内容。

- **找接入步骤**  `/mcp-cloudflare-docs --guide Workers 绑定 R2`
- **比较产品限制**  `/mcp-cloudflare-docs --limits KV 和 D1 的读写限制`

这些提示词命令按只读方式设计，仍使用当前会话的工具权限。实际支持的操作以连接后列出的 `mcp__cloudflare-docs__` 工具为准。

「按需连接」等待调用时无需重连。结果混杂时指定产品名与当前版本，避免把其他套餐或旧版限制当作当前值。

## 上游

- 服务方端点: `https://docs.mcp.cloudflare.com/mcp`
- 来源: HanaAgent 官方市场（official-global）
- 上游仓库: https://github.com/liliMozi/hana-connectors
