# Vercel

查看 Vercel 项目、部署与日志，并检索 Vercel 文档。

> 由 HanaAgent 官方市场连接器迁移而来。指向服务方自营的远程 MCP 服务器，
> 本插件不含服务端代码，也不托管任何凭据。

## 首次连接

打开「能力管理 → MCP」，确认总开关已开启，搜索并展开 `vercel`。点「授权」，在浏览器中核对账号并完成 OAuth 授权。已有有效授权时跳过此步。选择「按需连接」或「始终连接」。

## 快捷命令

输入 `/mcp-vercel` 可让助手查看连接状态。加 `--setup` 只看设置步骤。下面两种任务任选一个，把示例换成自己的查询内容。

- **对照预览与生产部署**  `/mcp-vercel --deploys demo 项目`
- **定位部署错误**  `/mcp-vercel --errors demo 项目 最近一次失败`

这些提示词命令按只读方式设计，仍使用当前会话的工具权限。实际支持的操作以连接后列出的 `mcp__vercel__` 工具为准。

「按需连接」等待调用时无需重连。先区分团队、项目与预览环境，日志不可读时给可见的部署状态和时间。

## 上游

- 服务方端点: `https://mcp.vercel.com`
- 来源: HanaAgent 官方市场（official-global）
- 上游仓库: https://github.com/liliMozi/hana-connectors
