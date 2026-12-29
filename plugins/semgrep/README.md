# Semgrep

扫描代码中的安全漏洞与问题。

> 由 HanaAgent 官方市场连接器迁移而来。指向服务方自营的远程 MCP 服务器，
> 本插件不含服务端代码，也不托管任何凭据。

## 首次连接

打开「能力管理 → MCP」，确认总开关已开启，搜索并展开 `semgrep`。点「授权」，在浏览器中核对账号并完成 OAuth 授权。已有有效授权时跳过此步。选择「按需连接」或「始终连接」。

## 快捷命令

输入 `/mcp-semgrep` 可让助手查看连接状态。加 `--setup` 只看设置步骤。下面两种任务任选一个，把示例换成自己的查询内容。

- **汇总已有检查结果**  `/mcp-semgrep --summary demo 仓库 最近一次报告`
- **对照两次报告**  `/mcp-semgrep --compare demo 仓库 最近两次报告`

这些提示词命令按只读方式设计，仍使用当前会话的工具权限。实际支持的操作以连接后列出的 `mcp__semgrep__` 工具为准。

「按需连接」等待调用时无需重连。如果仅有上传或扫描工具，说明无法只读查看历史报告，不上传项目内容作为替代。

## 上游

- 服务方端点: `https://mcp.semgrep.ai/mcp`
- 来源: HanaAgent 官方市场（official-global）
- 上游仓库: https://github.com/liliMozi/hana-connectors
