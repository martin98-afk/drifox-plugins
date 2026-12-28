# Codex ACP 外部子代理

通过 Agent Client Protocol v1（stdio）把文本任务派发给外部助手。插件依赖 DriFox 的系统子代理插件和公开的外部执行器接口。市场版提供 Windows x64、Linux x64、macOS Apple Silicon 安装包，各包包含 Node.js 24.23.0、Codex ACP 2.13.0 和对应平台的 Codex CLI。

## 使用

1. 安装并启用「Codex ACP 外部子代理」。在对话中输入「使用 Codex ACP 离线自检，回显连接成功」。该预设使用本地回显进程，无需账号。
2. 用「Codex ACP 外部助手」派发实际任务。程序路径留空，启动参数填 `[]`。内置适配器使用 Codex 的登录状态；已有 Codex CLI 的用户可用 `codex login` 登录。也可以用安装目录下的 Node 执行同目录下的 `node_modules/@openai/codex/bin/codex.js login`。
3. 如果需要接入 Claude 或 DSH，请安装它们各自的专用 ACP 插件。这个插件只负责 Codex ACP，避免多个供应商共用配置和登录状态。

预设 ID 分别为 `codex-check` 和 `codex-external`。用户自建的子代理也可选用 `codex-acp` 执行器。每次追问新建一个外部会话并重放 DriFox 保存的文本历史，回合结束后返回汇总正文。支持取消。

## 进度、超时与权限（0.2.3）

外部助手的 `tool_call` / `tool_call_update` 会透传到子代理面板的工具计数与执行日志，模型思考、网络重连阶段也会刷新活力状态；汇总返回的仍是外部助手最终文本结论。

- **单任务总超时**（`timeout_minutes`，默认 25 分钟）与**空闲无响应超时**（`idle_timeout_minutes`，默认 15 分钟）：只要外部仍在推理、输出或执行工具就会持续续期，只有「进程一直没动静到空闲阈值」或「累计跑满总预算」才会中止。两者均可填 `0` 关闭。超时报错会附带当前已发起的工具次数与中断前的部分正文。
- **外部权限请求策略**（`permission_policy`）：
  - `reject`（默认）：Codex 请求越界写入或联网时，回 `reject_once` 拒绝本次权限并**不取消会话**，Codex 会改用本地/工作区内方案继续；存在歧义时宿主也会自动附带「优先当前目录内离线方案」提示。
  - `allow`：自动批准外部权限请求（请仅在可信任务下开启）。
  - `cancel`：回协议 `outcome.cancelled`，直接取消当前整个外部回合（旧版行为）。
- **Codex 会话权限模式**（`permission_mode`）：留空沿用 Codex 默认 `agent`（沙箱内自动审查，沙箱外询问），也可显式指定 `read-only`、`workspace-write`、`agent` 或 `agent-full-access`。

## 构建

三平台 CI 按 manifest 的 `deps.prepare` 下载并校验 Node.js 官方发行包，通过 `npm ci` 和锁文件安装适配器，测试 Codex CLI 和 ACP 握手后生成平台发布包。本地从源码运行时，在插件仓库根目录执行 `python tools/prepare_deps.py --plugins codex-acp`。运行文件位于插件的 `deps/<平台>/` 下。

上游项目：[Codex ACP](https://github.com/agentclientprotocol/codex-acp)、[Codex CLI](https://github.com/openai/codex)、[Node.js](https://nodejs.org/)。
