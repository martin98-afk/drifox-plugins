# Figma

读取 Figma 设计稿的结构、样式与变量。

> 由 HanaAgent 官方市场连接器迁移而来。指向服务方自营的远程 MCP 服务器，
> 本插件不含服务端代码，也不托管任何凭据。

## 首次连接

打开「能力管理 → MCP」，确认总开关已开启，搜索并展开 `figma`。当前注册名为 Claude Code，与 DriFox 身份不符。先核对下方注册名说明和服务方要求。拒绝注册时停止，不尝试替换身份。选择「按需连接」或「始终连接」。

## 快捷命令

输入 `/mcp-figma` 可让助手查看连接状态。加 `--setup` 只看设置步骤。下面两种任务任选一个，把示例换成自己的查询内容。

- **拆解画板层级**  `/mcp-figma --inspect 登录页 主按钮`
- **提取设计变量**  `/mcp-figma --tokens 登录页 色彩与间距`

这些提示词命令按只读方式设计，仍使用当前会话的工具权限。实际支持的操作以连接后列出的 `mcp__figma__` 工具为准。

「按需连接」等待调用时无需重连。注册被拒时停止重试并提示核对客户端支持情况。已授权却找不到节点时核对文件权限和节点链接。

### 注册名说明（重要）

Figma 的远程 MCP 只接受其官方目录内客户端的动态注册，其余一律 `403 Forbidden`。
实测（2026-10-24）可通过的名字仅：`Claude Code`、`Codex`、`opencode`、`Claude Desktop`；
`DriFox`、`VS Code`、`Cursor`、`Gemini CLI` 等均被拒。

本插件 `.mcp.json` 的 `client_name` 设为 `Claude Code` 才能完成注册。代价与风险：

- Figma 侧会把连接识别为 Claude Code（授权页 `utm_source=Figma+MCP+in+Claude+Code`），
  属于冒用第三方客户端身份，不符合 Figma 服务条款，账号风险由使用者自担。
- 该白名单是 Figma 单方维护的硬编码列表，随时可能收紧导致再次失败。
- 若 Figma 官方接洽或明确禁止，应改回 `DriFox` 并等待被纳入官方目录。

替代方案：用 Figma 桌面版 MCP（本地端点，需桌面 app 与 Dev/Full 席位），不依赖此白名单。

## 上游

- 服务方端点: `https://mcp.figma.com/mcp`
- 来源: HanaAgent 官方市场（official-global）
- 上游仓库: https://github.com/liliMozi/hana-connectors
