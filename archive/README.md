# 已归档插件与迁移说明

此处保留停维护插件的源码。组件开关已关闭，市场索引和发布包只扫描 `plugins/`。仓库调整不会改动已安装副本、账号、项目或会话。旧版说明仅供查阅。

## 模型服务商

这些服务商由当前 DriFox 的 `system-providers` 提供。在模型设置中核对服务商、区域、模型和自定义地址。如果使用旧插件，先保留原配置，切换到下表的内置入口，按需重新授权。验证对话和工具调用后再停用旧副本。仓库不复制密钥或登录令牌。

| 归档插件 | 内置服务商 | 迁移要点 |
| --- | --- | --- |
| [anthropic](anthropic/) | Anthropic | 使用 API Key 的配置 |
| [anthropic-oauth](anthropic-oauth/) | Anthropic (OAuth) | 使用订阅授权的配置 |
| [codex-oauth](codex-oauth/) | OpenAI Codex (OAuth) | 内置 Responses 传输已支持 Codex 后端，旧扩展仍引用已迁移的流式接口 |
| [groq](groq/) | Groq | 核对原来的模型 ID |
| [moonshot](moonshot/) | Moonshot AI (China) 或 Moonshot AI (International) | 按密钥所属区域选择入口 |
| [openrouter-provider](openrouter-provider/) | OpenRouter | 核对模型和路由设置 |

## 会话、统计与插件发现

| 归档插件 | 现在从哪里进入 | 保留的能力与差异 |
| --- | --- | --- |
| [session-tree](session-tree/) | 宿主历史会话侧栏 `history-manager` | 可按项目查找、切换、重命名和归档会话，旧左侧停靠面板的分组与布局不再单独维护 |
| [twin-chat](twin-chat/) | 宿主多会话与后台会话 | 旧插件依赖已经移走的主窗口类。可并行处理会话，原右侧并排双聊视图没有等价入口 |
| [context-usage-stats](context-usage-stats/) | 欢迎页的[会话统计](../plugins/context-stats/) | 合并近 14 天的会话、项目、消息、压缩及 Token 估算。旧浮动面板和全历史汇总不再提供。跨会话分析见[上下文洞察](../plugins/context-insight/)，API 用量和 Fox 复用数据见[Token 用量](../plugins/token-usage/) |
| [marketplace-recommend](marketplace-recommend/) | 宿主插件市场 `plugin-marketplace` | 搜索、浏览和安装走宿主市场。旧欢迎页随机推荐会直接加载市场内部模块，该页签已停维护 |

## Zero 适配期间退役的插件

| 归档插件 | 可用入口 | 原因与差异 |
| --- | --- | --- |
| [hashline-edit](hashline-edit/) | 宿主 `system-core` 的 `read`、`edit`、`multi_edit` | 停止维护覆盖内置工具的行锚点方案。旧锚点不能直接交给内置编辑工具，先重新读取文件。专属历史测试与基准保存在本目录下 |
| [ai-video-gen](ai-video-gen/) | [即梦](../plugins/jimeng/) 或 [可灵](../plugins/kling-ai-plugin/) | 旧命令为提示词与单个请求示例，缺少所宣称的多模型执行、轮询和结果保存。替代插件需要相应的 CLI 或 MCP 鉴权 |
| [ai-image-gen](ai-image-gen/) | [即梦](../plugins/jimeng/)、[可灵](../plugins/kling-ai-plugin/) 或 [GPT Image 2](../plugins/gpt-image-2/) | 旧命令只提供示例，曾引导直接访问宿主配置，缺少统一执行器。原有模型列表与命令参数没有逐项替代 |

## 开发模板与恢复

开发模板已移至 [examples/example-plugin](../examples/example-plugin/)。复制到 `plugins/<新名称>/` 后修改清单和组件标识。

如需恢复归档插件，先确认与当前宿主及其他插件的兼容性，按需重新启用组件并运行测试。保留相同插件名时应先移出归档目录，再更新迁移说明和插件索引。
