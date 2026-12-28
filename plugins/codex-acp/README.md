# Codex ACP 外部子代理

通过 Agent Client Protocol v1（stdio）把任务派发给外部 Codex。0.2.3 起插件市场包本身只有约 2.4 MB（不含 Node、不含 500MB 级 Codex 二进制，跨三平台通用 `-all.tar.gz`），运行资源按以下方式复用：

- **Node.js**：通过 `dependencies.plugins["node-runtime"]`（`>=1.0.2`）声明前置依赖，市场安装时自动装好 `node-runtime`，它注入或复用系统的 `node` / `npm`，本插件直接用系统 PATH 上的 Node。源码 `git-subdir` 安装（无打包 deps）时首次会自动用 `npm ci --omit=optional` 把纯 JS 适配器装到宿主 `plugin_data/codex-acp/adapter` 并复用。
- **Codex CLI**：优先按 `codex_path` 设置路径 → 其次复用系统 PATH 中已有的 `codex` → 都没有才首次在宿主 `plugin_data/codex-acp/codex-cli` 拉取一次 `@openai/codex@0.172.0`（可在 `codex_version` 改版本），之后所有任务与插件更新共用该缓存。通过环境变量 `CODEX_PATH` 传给纯 JS 的 `@agentclientprotocol/codex-acp` 适配器（内置版本 `2.13.0`）。

## 使用

1. 安装并启用「Codex ACP 外部子代理」（前置插件 `node-runtime` 会自动安装）。在对话中输入「使用 Codex ACP 离线自检，回显连接成功」做本地回显自检，无需账号。
2. 用「Codex ACP 外部助手」派发实际任务。默认（`command` / `codex_path` 留空、`args` 为 `[]`）即复用系统依赖。若复用的 Codex CLI 未登录，用机器上的 `codex login` 登录即可（适配器与 Codex CLI 共用登录态）。
3. 如果需要接入 Claude 或 DSH，请安装它们各自的专用 ACP 插件，避免多个供应商共用配置和登录状态。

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

CI 按 manifest 的 `deps.prepare` 在任一本机 npm 上执行 `opsprep/prepare.py --platform ... --dest plugins/codex-acp/deps`：`npm ci --omit=dev --omit=optional` 安装纯 JS 适配器至 `deps/adapter`（非平台目录），打出一个跨三平台通用的 `codex-acp-<version>-all.tar.gz`。本地源码运行同样可执行 `python tools/prepare_deps.py --plugins codex-acp` 生成该目录（不指定 `--check` 即可复用已生成产物）。

上游项目：[Codex ACP](https://github.com/agentclientprotocol/codex-acp)、[Codex CLI](https://github.com/openai/codex)、[Node.js](https://nodejs.org/)。
