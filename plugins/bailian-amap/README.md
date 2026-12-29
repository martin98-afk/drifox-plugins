# 高德地图（百炼）

地点搜索、路线规划、天气与周边查询，经阿里云百炼接入。安装后填入百炼 API Key。

> 由 HanaAgent 官方市场连接器迁移而来。指向服务方自营的远程 MCP 服务器，
> 本插件不含服务端代码，也不托管任何凭据。

## 首次连接

打开「能力管理 → MCP」，确认总开关已开启，搜索并展开 `bailian-amap`。点「获取 Key」取得阿里云百炼 API Key，不含 Bearer 前缀。填入「百炼 API Key」后点到输入框外自动保存。选择「按需连接」或「始终连接」。

[打开凭据申请页](https://bailian.console.aliyun.com/?tab=model#/api-key)。凭据保存在宿主的本地插件配置中，勿粘贴到对话。

## 快捷命令

输入 `/mcp-bailian-amap` 可让助手查看连接状态。加 `--setup` 只看设置步骤。下面两种任务任选一个，把示例换成自己的查询内容。

- **筛选沿途地点**  `/mcp-bailian-amap --poi 苏州博物馆周边的停车场`
- **查出行天气**  `/mcp-bailian-amap --weather 杭州 明天`

这些提示词命令按只读方式设计，仍使用当前会话的工具权限。实际支持的操作以连接后列出的 `mcp__bailian-amap__` 工具为准。

「按需连接」等待调用时无需重连。此入口使用阿里云百炼 API Key。鉴权通过但工具不可用时检查百炼中对应地图服务。

## 上游

- 服务方端点: `https://dashscope.aliyuncs.com/api/v1/mcps/amap-maps/mcp`
- 来源: HanaAgent 官方市场（official-global）
- 上游仓库: https://github.com/liliMozi/hana-connectors
