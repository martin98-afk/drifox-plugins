# 智谱 开源仓库阅读

阅读 GitHub 开源仓库的文档、结构与代码。安装后填入智谱 API Key。

> 由 HanaAgent 官方市场连接器迁移而来。指向服务方自营的远程 MCP 服务器，
> 本插件不含服务端代码，也不托管任何凭据。

## 首次连接

打开「能力管理 → MCP」，确认总开关已开启，搜索并展开 `zhipu-zread`。点「获取 Key」取得智谱开放平台 API Key，不含 Bearer 前缀。填入「智谱 API Key」后点到输入框外自动保存。选择「按需连接」或「始终连接」。

[打开凭据申请页](https://bigmodel.cn/usercenter/proj-mgmt/apikeys)。凭据保存在宿主的本地插件配置中，勿粘贴到对话。

## 快捷命令

输入 `/mcp-zhipu-zread` 可让助手查看连接状态。加 `--setup` 只看设置步骤。下面两种任务任选一个，把示例换成自己的查询内容。

- **梳理仓库结构**  `/mcp-zhipu-zread --map pallets/flask`
- **追踪功能实现**  `/mcp-zhipu-zread --trace pallets/flask 路由注册`

这些提示词命令按只读方式设计，仍使用当前会话的工具权限。实际支持的操作以连接后列出的 `mcp__zhipu-zread__` 工具为准。

「按需连接」等待调用时无需重连。先核对所有者和仓库名，确认目标是公开仓库。无法确定分支时标明版本未知。

## 上游

- 服务方端点: `https://open.bigmodel.cn/api/mcp/zread/mcp`
- 来源: HanaAgent 官方市场（official-global）
- 上游仓库: https://github.com/liliMozi/hana-connectors
