# 腾讯位置服务

地点搜索、路线规划、周边与天气查询。

> 由 HanaAgent 官方市场连接器迁移而来。指向服务方自营的远程 MCP 服务器，
> 本插件不含服务端代码，也不托管任何凭据。

## 首次连接

打开「能力管理 → MCP」，确认总开关已开启，搜索并展开 `tencent-map`。点「获取 Key」取得腾讯位置服务 Key，只填 Key，不含 key=。填入「位置服务 Key」后点到输入框外自动保存。选择「按需连接」或「始终连接」。

[打开凭据申请页](https://lbs.qq.com/dev/console/application/mine)。凭据保存在宿主的本地插件配置中，勿粘贴到对话。

## 快捷命令

输入 `/mcp-tencent-map` 可让助手查看连接状态。加 `--setup` 只看设置步骤。下面两种任务任选一个，把示例换成自己的查询内容。

- **查周边服务**  `/mcp-tencent-map --nearby 深圳北站附近的便利店 500米`
- **比较出行路线**  `/mcp-tencent-map --route 深圳北站 到 市民中心`

这些提示词命令按只读方式设计，仍使用当前会话的工具权限。实际支持的操作以连接后列出的 `mcp__tencent-map__` 工具为准。

「按需连接」等待调用时无需重连。结果为空时核对城市与周边搜索半径。鉴权失败时检查腾讯位置服务应用 Key。

## 上游

- 服务方端点: `https://mcp.map.qq.com/mcp?format=0`
- 来源: HanaAgent 官方市场（official-global）
- 上游仓库: https://github.com/liliMozi/hana-connectors
