# Gitee

管理 Gitee 仓库、文件、Issue 与 PR。安装后填入私人令牌。

> 由 HanaAgent 官方市场连接器迁移而来。指向服务方自营的远程 MCP 服务器，
> 本插件不含服务端代码，也不托管任何凭据。

## 首次连接

打开「能力管理 → MCP」，确认总开关已开启，搜索并展开 `gitee`。点「获取 Key」取得Gitee 私人令牌，不含 Bearer 前缀。填入「私人令牌」后点到输入框外自动保存。选择「按需连接」或「始终连接」。

[打开凭据申请页](https://gitee.com/profile/personal_access_tokens)。凭据保存在宿主的本地插件配置中，勿粘贴到对话。

## 快捷命令

输入 `/mcp-gitee` 可让助手查看连接状态。加 `--setup` 只看设置步骤。下面两种任务任选一个，把示例换成自己的查询内容。

- **整理未解决问题**  `/mcp-gitee --issues openeuler/kernel`
- **查看合并请求**  `/mcp-gitee --changes openeuler/kernel`

这些提示词命令按只读方式设计，仍使用当前会话的工具权限。实际支持的操作以连接后列出的 `mcp__gitee__` 工具为准。

「按需连接」等待调用时无需重连。检查仓库命名空间和私人令牌的读取范围。私有仓库不可见时不判定为不存在。

## 上游

- 服务方端点: `https://api.gitee.com/mcp`
- 来源: HanaAgent 官方市场（official-global）
- 上游仓库: https://github.com/liliMozi/hana-connectors
