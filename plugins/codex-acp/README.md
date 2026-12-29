# 本地 ACP 助手

安装并启用「本地 ACP 助手」后，如果本机已有支持的 CLI 且已登录，保留默认设置即可。插件 ID 仍是 `codex-acp`。

1. 先在对话里说「请用本地 ACP 连接检查，看看会使用哪个助手」。它列出本机找到的助手，只启动选中的一个做 ACP v1 握手，不创建外部会话，也不发送对话。握手成功无法证明登录或额度可用。
2. 再说「请用本地 ACP 助手，概括当前项目 README 的用途」。任务交给本机命令行助手，执行进度和最终回复回到 DriFox。
3. 如果想固定助手，打开插件设置，在「本地助手」下拉框中选择它即可。通常无需填写路径、API 密钥或启动参数。

**谁会收到内容**　每次派发会把子任务和该子代理的文本历史发送给选定的程序。它可能调用云端模型，使用其本机账号、配额和工作目录权限。更换助手后，若不希望转交旧历史，请新建子任务。只使用信任的程序。

## 自动选择

自动模式优先沿用旧版配置的自定义命令或指定的 Codex 路径。其余情况按下表顺序查找已安装的程序，兼顾桌面应用常用的 Homebrew、npm 和用户 bin 目录。自动模式按每次新任务时的安装情况选择。指定助手缺失、握手失败或未登录时会提示处理，不会把同一个任务转发给其他助手。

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

自建子代理时可以固定助手，模型留空即可使用助手默认模型。以下配置固定使用 Gemini CLI。

```yaml
executor:
  kind: codex-acp
  harness: gemini
```

每回合开启新会话并重放子代理文本历史。可查看工具进度、取消任务。总超时默认 25 分钟，空闲超时默认 15 分钟，均可设为 0 关闭该限制。推理、输出和工具活动会更新活跃时间。

默认拒绝 ACP 外部权限请求。仅 Codex 可在「超时和权限」中更改权限策略和会话模式，其他助手不会继承 Codex 的自动批准设置。助手已有的本机权限仍由 CLI 和操作系统管理。

## 依赖和构建

市场安装会按清单依赖引入 `node-runtime >= 1.0.2`。原生 ACP 命令可直接经 stdio 启动。市场包将 Codex 和 Claude Code 的 JS 适配器放在 `deps/adapter`，无需全局安装适配器。源码安装缺少这些依赖时，首次正式任务按锁文件运行 `npm ci`，在插件数据目录缓存完整的适配器。连接检查不会触发下载。

在仓库根目录运行 `python tools/prepare_deps.py --plugins codex-acp` 准备依赖，再运行 `python plugins/codex-acp/opsprep/prepare.py --platform darwin --dest plugins/codex-acp/deps --check` 检查两个入口。按平台将 `darwin` 替换为 `win32` 或 `linux`。
