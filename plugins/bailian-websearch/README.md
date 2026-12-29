# 阿里云百炼 联网搜索

通过阿里云百炼进行实时联网搜索。安装后填入百炼 API Key。

> 由 HanaAgent 官方市场连接器迁移而来。指向服务方自营的远程 MCP 服务器，
> 本插件不含服务端代码，也不托管任何凭据。

## 首次连接

打开「能力管理 → MCP」，确认总开关已开启，搜索并展开 `bailian-websearch`。点「获取 Key」取得阿里云百炼 API Key，不含 Bearer 前缀。填入「百炼 API Key」后点到输入框外自动保存。选择「按需连接」或「始终连接」。

[打开凭据申请页](https://bailian.console.aliyun.com/?tab=model#/api-key)。凭据保存在宿主的本地插件配置中，勿粘贴到对话。

## 快捷命令

输入 `/mcp-bailian-websearch` 可让助手查看连接状态。加 `--setup` 只看设置步骤。下面两种任务任选一个，把示例换成自己的查询内容。

- **整理主题简报**  `/mcp-bailian-websearch --brief 近一个月国内开源数据库发布`
- **对照资料**  `/mcp-bailian-websearch --compare 上海与杭州图书馆开放时间`

这些提示词命令按只读方式设计，仍使用当前会话的工具权限。实际支持的操作以连接后列出的 `mcp__bailian-websearch__` 工具为准。

「按需连接」等待调用时无需重连。配额或限流时给出服务返回的重试时间，检查百炼联网搜索服务是否可用。

## 上游

- 服务方端点: `https://dashscope.aliyuncs.com/api/v1/mcps/WebSearch/mcp`
- 来源: HanaAgent 官方市场（official-global）
- 上游仓库: https://github.com/liliMozi/hana-connectors
