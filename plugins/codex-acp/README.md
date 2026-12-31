# 本地 ACP 助手

0.3.4 优先使用当前平台随包提供的 Codex 和 Claude Code 适配器，兼容旧版公共目录。

0.3.3 适配 DriFox 0.8.3 的独立后端。执行器通过 `runtime.executor.register` 登记，使用已声明的配置与数据目录权限。升级后可运行「Codex ACP 离线自检」验证本地回显。如仍安装早期的 `acp-stdio`，请安装本插件后将自建代理的 `executor.kind` 改为 `codex-acp`，自定义程序路径和参数需在本插件设置中核对。

离线自检可以使用 node-runtime 或本机 Node.js。启动参数填写 JSON 数组时，格式错误会提示行列。协议帧无效时，错误消息会标明失败阶段。

**装好就说「用本地助手帮我检查代码」。** 如果本机已有支持的 CLI 且已登录，保持「自动选择」即可。

- 想指定一个助手，可说「用本地 Gemini 帮我总结这个项目」。
- 想看看会用谁，可说「检查本地助手连接」。检查只做握手，不发送对话，也不验证账号和额度。
- 想始终用同一个助手，在设置里改一次「默认助手」即可。路径、参数、权限等集中在折叠的「高级设置」中。

**谁会收到内容**　每次派发会把子任务和该子代理的文本历史发送给选定的程序。它可能调用云端模型，使用其本机账号、配额和工作目录权限。更换助手后，若不希望转交旧历史，请新建子任务。只使用信任的程序。

## 自动选择

自动模式优先沿用旧版配置的自定义命令或指定的 Codex 路径。其余情况按下表顺序查找已安装的程序，也会查找 Homebrew、npm 和用户 bin 目录。macOS 上从 Finder 启动时，还会查找 Codex 或 ChatGPT 应用包内的 Codex CLI。自动模式按每次新任务时的安装情况选择。指定助手缺失、握手失败或未登录时会提示处理，不会把同一个任务转发给其他助手。

| 助手 | 预设值 | 本机入口 |
| --- | --- | --- |
| Codex | `codex` | `codex` + `codex-acp` |
| Claude Code | `claude` | `claude` + `claude-agent-acp` |
| Gemini CLI | `gemini` | `gemini --acp` |
| OpenCode | `opencode` | `opencode acp` |
| GitHub Copilot CLI | `copilot` | `copilot --acp` |
| Qwen Code | `qwen` | `qwen --acp` |
| Kimi CLI | `kimi` | `kimi acp` |
| Cursor CLI | `cursor` | `cursor-agent acp` |
| Kiro CLI | `kiro` | `kiro-cli acp` |
| Goose | `goose` | `goose acp` |
| Pi ACP | `pi` | `pi-acp` |
| Cline | `cline` | `cline --acp` |
| Kilo CLI | `kilo` | `kilo acp` |
| Augment Code | `auggie` | `auggie --acp` |
| CodeBuddy Code | `codebuddy` | `codebuddy --acp` |

Codex 与 Claude Code 通过随包附带的 JS 适配器使用本机 CLI，也能发现已安装的独立适配器。Pi 请安装 `pi-acp`。其他程序请确认版本支持表中的 ACP 入口。命令约定可参考 [ACP Registry](https://cdn.agentclientprotocol.com/registry/v1/latest/registry.json)。

- 没有检测到助手时，可在终端先安装并登录常用 CLI，再运行连接检查。自动模式不会批量安装助手。明确选择 Codex 且机器上未安装时，首次正式任务可自动缓存 Codex CLI，仍需自行完成账号认证。
- 接入其他 ACP v1 标准输入输出程序时，选择「自定义 ACP 程序」，填写可执行文件路径，参数每行一个。路径含空格无需加引号，旧版 JSON 字符串数组也能继续使用。请让程序将日志写到 stderr。
- 「Codex ACP 离线自检」仅用本地回显程序检查派发流程，无需账号。「Codex ACP 外部助手」保留原有 Codex 或旧自定义命令行为。新预设 ID 为 `local-acp`、`local-acp-check`，旧 ID 为 `codex-external`、`codex-check`。

## 进阶用法

主助手派发到 `local-acp` 或 `local-acp-check` 时，可在子任务开头用 `@gemini ` 这样的预设值指定目标，固定选择与任务冲突时会停止派发。旧预设保留原行为。自建子代理时可以固定助手，模型留空即可使用助手默认模型。以下配置固定使用 Gemini CLI。

```yaml
executor:
  kind: codex-acp
  harness: gemini
```

每回合开启新会话并重放子代理文本历史。可查看工具进度、取消任务。总超时默认 25 分钟，空闲超时默认 15 分钟，均可设为 0 关闭该限制。推理、输出和工具活动会更新活跃时间。

默认拒绝 ACP 外部权限请求。仅 Codex 可在「高级设置」中更改权限策略和会话模式，其他助手不会继承 Codex 的自动批准设置。助手已有的本机权限仍由 CLI 和操作系统管理。

## 依赖和构建

市场安装会按清单依赖引入 `node-runtime >= 1.0.2`。原生 ACP 命令可直接经 stdio 启动。市场包将 Codex 和 Claude Code 的 JS 适配器放在 `deps/<平台>/adapter`，无需全局安装适配器。源码安装缺少这些依赖时，首次正式任务按锁文件运行 `npm ci`，在插件数据目录缓存完整的适配器。连接检查不会触发下载。

在仓库根目录运行 `python tools/prepare_deps.py --plugins codex-acp` 准备依赖，再运行 `python plugins/codex-acp/opsprep/prepare.py --platform darwin --dest plugins/codex-acp/deps/darwin --check` 检查两个入口。按平台将 `darwin` 替换为 `win32` 或 `linux`。
