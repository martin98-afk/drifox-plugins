# Microsoft Learn

检索微软官方技术文档与代码示例。

> 由 HanaAgent 官方市场连接器迁移而来。指向服务方自营的远程 MCP 服务器，
> 本插件不含服务端代码，也不托管任何凭据。

## 首次连接

打开「能力管理 → MCP」，确认总开关已开启，搜索并展开 `microsoft-learn`。连接器没有预填密钥的步骤。选择「按需连接」或「始终连接」。

## 快捷命令

输入 `/mcp-microsoft-learn` 可让助手查看连接状态。加 `--setup` 只看设置步骤。下面两种任务任选一个，把示例换成自己的查询内容。

- **查官方代码示例**  `/mcp-microsoft-learn --code C# 异步读取文件`
- **查版本兼容性**  `/mcp-microsoft-learn --migration .NET 8 到 .NET 9`

这些提示词命令按只读方式设计，仍使用当前会话的工具权限。实际支持的操作以连接后列出的 `mcp__microsoft-learn__` 工具为准。

「按需连接」等待调用时无需重连。查无结果时补充产品全名、文档语言与版本号，区分 Azure 与本地框架文档。

## 上游

- 服务方端点: `https://learn.microsoft.com/api/mcp`
- 来源: HanaAgent 官方市场（official-global）
- 上游仓库: https://github.com/liliMozi/hana-connectors
