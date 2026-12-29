# 钉钉通讯录

查询组织成员与部门。

> 由 HanaAgent 官方市场连接器迁移而来。指向服务方自营的远程 MCP 服务器，
> 本插件不含服务端代码，也不托管任何凭据。

## 首次连接

打开「能力管理 → MCP」，确认总开关已开启，搜索并展开 `dingtalk-contacts`。点「获取 Key」取得钉钉通讯录的完整专属 MCP 链接，粘贴到「MCP 链接」后点到输入框外自动保存。不要填普通分享链接。选择「按需连接」或「始终连接」。

[打开凭据申请页](https://mcp.dingtalk.com)。凭据保存在宿主的本地插件配置中，勿粘贴到对话。

## 快捷命令

输入 `/mcp-dingtalk-contacts` 可让助手查看连接状态。加 `--setup` 只看设置步骤。下面两种任务任选一个，把示例换成自己的查询内容。

- **按姓名查同事**  `/mcp-dingtalk-contacts --person 张三 研发部`
- **定位部门**  `/mcp-dingtalk-contacts --team 产品设计部`

这些提示词命令按只读方式设计，仍使用当前会话的工具权限。实际支持的操作以连接后列出的 `mcp__dingtalk-contacts__` 工具为准。

「按需连接」等待调用时无需重连。联系人缺失时核对当前组织与可见范围，使用部门限定同名成员。

## 上游

- 服务方域名（实际连接用专属链接）: `https://mcp-gw.dingtalk.com`
- 来源: HanaAgent 官方市场（official-global）
- 上游仓库: https://github.com/liliMozi/hana-connectors
