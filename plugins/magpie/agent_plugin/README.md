# magpie-agent-drifox

随 DriFox 的 magpie 插件分发。插件将此目录的绝对路径登记到 Magpie 配置目录下的 `plugins.json`，保留已有条目。Magpie 原地加载 `drifox.agent.js`，无需单独安装 Bun。移动插件后请重新启动或登记。

| 字段 | 用途 |
| --- | --- |
| `id`、`name`、`icon`、`ua` | 在 Agent 页识别 DriFox，并匹配聊天请求的 User-Agent。 |
| `config` | 仅使用 `~/.drifox/plugin_data/magpie/agent-link.json`，不改 DriFox 的 app.config。 |
| `connect` | 由 Magpie 写入 `drifoxGateway.url` 和 `drifoxGateway.key`。 |
| `model` | Magpie 把候选模型写入 `drifoxGateway.model`。 |

首次通过插件启动本机服务并新建托管连接时，DriFox 可调用同一个 CLI 为此 Agent 登记模型。存在旧标记时保留用户在 Magpie 的选择。可用 `magpie drifox` 查看状态。

从 Agent 页更换模型后，点 DriFox 工作页顶部「同步模型」并核对名称，再点「用于当前对话」。只接受本机默认网关目录中存在的候选项。插件不把该文件里的密钥或地址写入宿主设置。在 Magpie 中断开不会删除 DriFox 已有配置。

会话标识来自 DriFox 服务商发送的 `X-Magpie-Session`。Agent 扩展不读取会话数据库。历史预览、搜索和导出由 [DriFox 插件本身](../README.md) 在原生面板中提供。

卸载 DriFox 插件前可在 Magpie 已安装插件中移除此条目，或执行 `magpie plugin rm <此目录绝对路径>`。

## 许可

GPL-3.0-or-later
