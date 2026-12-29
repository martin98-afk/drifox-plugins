# 百度地图

地点检索、路线规划、实时路况与天气查询。

> 由 HanaAgent 官方市场连接器迁移而来。指向服务方自营的远程 MCP 服务器，
> 本插件不含服务端代码，也不托管任何凭据。

## 首次连接

打开「能力管理 → MCP」，确认总开关已开启，搜索并展开 `baidu-map`。点「获取 Key」取得百度地图 AK，只填 AK，不含 ak=。填入「地图 AK」后点到输入框外自动保存。选择「按需连接」或「始终连接」。

[打开凭据申请页](https://lbsyun.baidu.com/apiconsole/key)。凭据保存在宿主的本地插件配置中，勿粘贴到对话。

## 快捷命令

输入 `/mcp-baidu-map` 可让助手查看连接状态。加 `--setup` 只看设置步骤。下面两种任务任选一个，把示例换成自己的查询内容。

- **查看路况**  `/mcp-baidu-map --traffic 北京市长安街`
- **规划出行**  `/mcp-baidu-map --route 北京南站 到 颐和园 公交`

这些提示词命令按只读方式设计，仍使用当前会话的工具权限。实际支持的操作以连接后列出的 `mcp__baidu-map__` 工具为准。

「按需连接」等待调用时无需重连。如城市与地点不匹配，先限定行政区。鉴权失败时检查地图服务 AK 的授权范围。

## 上游

- 服务方端点: `https://mcp.map.baidu.com/mcp`
- 来源: HanaAgent 官方市场（official-global）
- 上游仓库: https://github.com/liliMozi/hana-connectors
