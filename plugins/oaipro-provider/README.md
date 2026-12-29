# oaipro-provider

OAIPro（api.oaipro.com）中转站服务商插件。0.2.1 通过 DriFox 0.8 的公开 SDK 注册服务商和模型适配器。

## 使用提示

查询响应缺少额度或返回无效数值时，余额会隐藏并提示检查登录状态。服务端返回的原始错误内容不会直接展示。

## 为什么需要这个插件

OAIPro 按**模型**硬性分流协议，同一 Base URL 下三条端点并存（2026-11-16 实测）：

| 模型族 | 唯一可用端点 | 直接用 OpenAI 兼容客户端会怎样 |
|---|---|---|
| `gpt-4o` / `gpt-4.1` / `gpt-5.x`（非 pro）/ `gpt-6.x` / `o3` / `chat-latest` | `/v1/chat/completions` | 正常 |
| `gpt-5-pro` / `gpt-5.x-pro` / `gpt-5.3-codex` / `o3-pro` | `/v1/responses` | 404「Use v1/responses instead」 |
| `claude-*` | `/v1/messages`（Anthropic 原生） | 403「模型 xxx 不支持 /v1/chat/completions 接口」 |

DriFox 的 `system-transports` 提供 `openai_chat`、`openai_responses` 和 `anthropic_messages` 三条通道。本插件保留 OAIPro 模型列表、网关路由和余额查询。

## 组件

| 组件 | 文件 | 作用 |
|---|---|---|
| providers | `providers/oaipro.py` | 一个 OAIPro 服务商同时列出 GPT 和 Claude 模型 |
| model_adapters | `model_adapters/oaipro_router.py` | 为 Claude 和指定的 Responses 模型选择通道，其余交给宿主处理 |

路由只匹配 `oaipro.com` 及其子域名。其他服务商使用同名模型时保留自己的协议选择。

## 使用

在服务商设置里选择 `OAIPro`，填入 API Key，保存后选择需要的 GPT 或 Claude 模型。

## 查余额

本站**没有 API key 级余额接口**（`/v1/dashboard/billing/*`、`/api/user/self`、
`/api/usage/token` 全部 404），唯一能读余额的 `/backend-api/users/me` 需要网页登录态，
而登录接口强制 Turnstile 人机验证，脚本无法自动登录。因此余额靠手动粘贴 Cookie：

1. 浏览器打开 https://api.oaipro.com 并登录
2. F12 → Network → 点任一 `backend-api` 请求 → 复制请求头里的 `Cookie` 整行
3. 服务商编辑卡 → 展开「套餐用量查询（可选）」→ 粘贴到 `Cookie:` 字段 → 保存

余额栏显示 `$xx.xx`。Cookie 过期后余额自动隐藏并提示重新复制，不影响聊天。

额度换算：`user.quota ÷ quota_per_unit`，其中 `quota_per_unit` 从公开接口
`/backend-api/status` 实时读取（本站当前 500000），站点调单位时自动跟随。

## 已知限制

- Claude 通道暂不透传 thinking block 的 `signature`。实测本站第二轮请求丢掉 thinking
  仍返回 200（不强制校验），但若上游将来收紧，多轮思考模式可能报 400。
- 只收录实测可路由的模型；站点新增模型需手动加到模型列表。
- 余额查询依赖网页 Cookie，属站点私有接口，改版可能失效。

## 验证记录（2026-11-16，真实 API 请求）

| 用例 | 结果 |
|---|---|
| 纯文本（claude-haiku-4-5） | 200，29 个 StreamEvent，finish=stop |
| 工具调用 | 200，`tool_call_begin` + `input_json_delta` 正确拼接为 `{"city": "北京"}`，finish=tool_calls |
| 工具结果回传（tool role → tool_result） | 200，正文正确 |
| 开启思考 | 200，`reasoning_delta` 正常产出 |
| 错误路径（gpt 走 anthropic 通道） | 403 明确报错，不静默失败 |
| 余额：无 Cookie | 返回 None（不请求） |
| 余额：坏 Cookie | `{"hide": true, "tooltip": "Cookie 已失效..."}` |
| 取消路径 socket 探测 | SSLSocket 可定位，worker 可半关闭唤醒 |
