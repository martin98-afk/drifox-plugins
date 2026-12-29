# 百度 AI 搜索

用百度搜索全网实时信息。

> 由 HanaAgent 官方市场连接器迁移而来。指向服务方自营的远程 MCP 服务器，
> 本插件不含服务端代码，也不托管任何凭据。

## 首次连接

打开「能力管理 → MCP」，确认总开关已开启，搜索并展开 `baidu-ai-search`。点「获取 Key」取得百度智能云 API Key，只填 Key，不含 api_key=。填入「百度 API Key」后点到输入框外自动保存。选择「按需连接」或「始终连接」。

[打开凭据申请页](https://console.bce.baidu.com/qianfan/ais/cloud/api-key)。凭据保存在宿主的本地插件配置中，勿粘贴到对话。

## 快捷命令

输入 `/mcp-baidu-ai-search` 可让助手查看连接状态。加 `--setup` 只看设置步骤。下面两种任务任选一个，把示例换成自己的查询内容。

- **追踪近期进展**  `/mcp-baidu-ai-search --news 最近一周的上海博物馆新展`
- **核对来源说法**  `/mcp-baidu-ai-search --verify 杭州西湖音乐喷泉开放时间`

这些提示词命令按只读方式设计，仍使用当前会话的工具权限。实际支持的操作以连接后列出的 `mcp__baidu-ai-search__` 工具为准。

「按需连接」等待调用时无需重连。连接超时时检查网络是否允许 SSE 长连接。没有近期结果时标明检索时间窗。

## 上游

- 服务方端点: `https://appbuilder.baidu.com/v2/ai_search/mcp/sse`
- 来源: HanaAgent 官方市场（official-global）
- 上游仓库: https://github.com/liliMozi/hana-connectors
