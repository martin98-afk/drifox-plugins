# 腾讯云 EdgeOne Pages

把网页一键部署到 EdgeOne Pages，生成可公开访问的链接。

> 由 HanaAgent 官方市场连接器迁移而来。指向服务方自营的远程 MCP 服务器，
> 本插件不含服务端代码，也不托管任何凭据。

## 首次连接

打开「能力管理 → MCP」，确认总开关已开启，搜索并展开 `edgeone-pages`。连接器没有预填密钥的步骤。选择「按需连接」或「始终连接」。

## 快捷命令

输入 `/mcp-edgeone-pages` 可让助手查看连接状态。加 `--setup` 只看设置步骤。下面两种任务任选一个，把示例换成自己的查询内容。

- **检查发布条件**  `/mcp-edgeone-pages --preflight 单页 HTML 含本地图片`
- **预览发布参数**  `/mcp-edgeone-pages --preview 静态站点 包含 index.html`

这些提示词命令按只读方式设计，仍使用当前会话的工具权限。实际支持的操作以连接后列出的 `mcp__edgeone-pages__` 工具为准。

「按需连接」等待调用时无需重连。若只有发布工具，说明当前只能预览参数。不要用真实部署来测试连接。

## 上游

- 服务方端点: `https://mcp-on-edge.edgeone.app/mcp-server`
- 来源: HanaAgent 官方市场（official-global）
- 上游仓库: https://github.com/liliMozi/hana-connectors
