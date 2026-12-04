# Codex ACP 外部子代理

通过 Agent Client Protocol v1（stdio）把文本任务派发给外部助手。插件依赖 DriFox 的系统子代理插件和公开的外部执行器接口。市场版提供 Windows x64、Linux x64、macOS Apple Silicon 安装包，各包包含 Node.js 24.23.0、Codex ACP 2.13.0 和对应平台的 Codex CLI。

## 使用

1. 安装并启用「Codex ACP 外部子代理」。在对话中输入「使用 Codex ACP 离线自检，回显连接成功」。该预设使用本地回显进程，无需账号。
2. 用「Codex ACP 外部助手」派发实际任务。程序路径留空，启动参数填 `[]`。内置适配器使用 Codex 的登录状态；已有 Codex CLI 的用户可用 `codex login` 登录。也可以用安装目录下的 Node 执行同目录下的 `node_modules/@openai/codex/bin/codex.js login`。
3. 如果需要接入 Claude 或 DSH，请安装它们各自的专用 ACP 插件。这个插件只负责 Codex ACP，避免多个供应商共用配置和登录状态。

预设 ID 分别为 `codex-check` 和 `codex-external`。用户自建的子代理也可选用 `codex-acp` 执行器。每次追问新建一个外部会话并重放 DriFox 保存的文本历史，回合结束后返回汇总正文。每轮超时 300 秒，支持取消。客户端取消 ACP 权限询问，外部程序自身权限由其沙箱设置决定。

## 构建

三平台 CI 按 manifest 的 `deps.prepare` 下载并校验 Node.js 官方发行包，通过 `npm ci` 和锁文件安装适配器，测试 Codex CLI 和 ACP 握手后生成平台发布包。本地从源码运行时，在插件仓库根目录执行 `python tools/prepare_deps.py --plugins codex-acp`。运行文件位于插件的 `deps/<平台>/` 下。

上游项目：[Codex ACP](https://github.com/agentclientprotocol/codex-acp)、[Codex CLI](https://github.com/openai/codex)、[Node.js](https://nodejs.org/)。
