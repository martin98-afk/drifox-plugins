# AWS Knowledge

检索 AWS 官方文档、最佳实践与区域可用性信息。

> 由 HanaAgent 官方市场连接器迁移而来。指向服务方自营的远程 MCP 服务器，
> 本插件不含服务端代码，也不托管任何凭据。

## 首次连接

打开「能力管理 → MCP」，确认总开关已开启，搜索并展开 `aws-knowledge`。连接器没有预填密钥的步骤。选择「按需连接」或「始终连接」。

## 快捷命令

输入 `/mcp-aws-knowledge` 可让助手查看连接状态。加 `--setup` 只看设置步骤。下面两种任务任选一个，把示例换成自己的查询内容。

- **查官方操作指南**  `/mcp-aws-knowledge --docs S3 对象版本控制`
- **核对区域可用性**  `/mcp-aws-knowledge --region Lambda 亚太东京与大阪`

这些提示词命令按只读方式设计，仍使用当前会话的工具权限。实际支持的操作以连接后列出的 `mcp__aws-knowledge__` 工具为准。

「按需连接」等待调用时无需重连。搜不到时区分服务名、功能名与区域代码，避免把区域文档缺失判为服务不可用。

## 上游

- 服务方端点: `https://knowledge-mcp.global.api.aws`
- 来源: HanaAgent 官方市场（official-global）
- 上游仓库: https://github.com/liliMozi/hana-connectors
