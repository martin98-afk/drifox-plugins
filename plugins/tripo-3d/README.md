# Tripo 3D

从文字或图片生成 3D 模型，查询任务进度并导出 GLB、FBX 等格式。需要 OAuth 授权，生成可能计费。

## 首次连接

打开「能力管理 → MCP」，确认总开关已开启，搜索并展开 `tripo-3d`。点「授权」，在浏览器中核对账号并完成 OAuth 授权。已有有效授权时跳过此步。模型生成可能计费。选择「按需连接」或「始终连接」。

## 快捷命令

输入 `/mcp-tripo-3d` 可让助手查看连接状态。加 `--setup` 只看设置步骤。下面两种任务任选一个，把示例换成自己的查询内容。

- **查看模型生成进度**  `/mcp-tripo-3d --progress 已有任务的编号`
- **比较导出方案**  `/mcp-tripo-3d --formats 游戏道具 GLB 与 FBX`

这些提示词命令按只读方式设计，仍使用当前会话的工具权限。实际支持的操作以连接后列出的 `mcp__tripo-3d__` 工具为准。

「按需连接」等待调用时无需重连。任务找不到时核对登录账号和任务编号。转换或生成可能计费，不做试运行。

## 上游

- 服务方端点: `https://openapi-mcp.tripo3d.ai/mcp`
- 传输: streamable HTTP
- 来源: WorkBuddy 连接器市场（connector-plugins 整包）

## 示例

- Generate a low-poly treasure chest and export it as FBX for Unity
- Turn this concept image into a textured 3D model and export it as GLB
- Generate a 3D-printable knight figurine and export it as STL
- Generate a T-pose robot character, rig it and add a walk animation

## 技能

随插件内置 AI 技能（AI 按任务自动匹配，无需手动调用）：

- `tripo-3d`
- `tripo-game-asset`

注：技能正文沿用服务方原文（含其官方脚本），个别操作指引以 WorkBuddy/CodeBuddy 环境为例，DriFox 下以实际可用工具为准。
