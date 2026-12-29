# 星财富AI

从你关心的问题出发，获得更清晰的金融洞察。

## 首次连接

打开「能力管理 → MCP」，确认总开关已开启，搜索并展开 `fosunwealth`。连接器没有预填密钥的步骤。选择「按需连接」或「始终连接」。

## 快捷命令

输入 `/mcp-fosunwealth` 可让助手查看连接状态。加 `--setup` 只看设置步骤。下面两种任务任选一个，把示例换成自己的查询内容。

- **整理公司动态**  `/mcp-fosunwealth --timeline 腾讯控股 最近一周`
- **对比披露指标**  `/mcp-fosunwealth --compare 苹果与微软 最近完整财年`

这些提示词命令按只读方式设计，仍使用当前会话的工具权限。实际支持的操作以连接后列出的 `mcp__fosunwealth__` 工具为准。

「按需连接」等待调用时无需重连。同名公司先核对交易所与证券代码，缺少可靠披露时标记资料不足。

## 上游

- 服务方端点: `https://aiapi.fosunhanig.com/ai-fin-agent/mcp`
- 传输: streamable HTTP
- 来源: WorkBuddy 连接器市场（connector-plugins 整包）

## 示例

- 帮我看看腾讯现在怎么样
- 对比苹果和微软的基本面要点
- 最近有什么值得关注的市场新闻

## 技能

随插件内置 AI 技能（AI 按任务自动匹配，无需手动调用）：

- `fosunwealth`

注：技能正文沿用服务方原文（含其官方脚本），个别操作指引以 WorkBuddy/CodeBuddy 环境为例，DriFox 下以实际可用工具为准。
