# 朗坤 Codex 中转站服务商（Codex Proxy RS）

[Codex Proxy RS](https://cpr.xn--tfs387a.xn--fiqs8s/)（域名 `cpr.朗坤.中国`）的官方接入插件。

上游是 Codex 账号池，支持 GPT-6 系模型流式对话、工具调用、图片输入与思考摘要。

需要 DriFox 0.8.0 或更高版本。服务商定义和协议标记统一使用公开的 `drifox_zero.sdk` 接口。

## 功能

- 注册服务商 **朗坤 Codex**（OpenAI Bearer 认证）
- 默认经 **`/v1/responses`** 走对话（由插件附带 `codex-proxy-router` 自动选择；手动指定协议入口时也尊重你的操作）
- **获取模型列表** 按你的 API Key 实时拉取 `/v1/models`（自动过滤内部审查模型 `codex-auto-review`）
- 左下角 **余额角标** 显示今日剩余调用配额 `GET /v1/usage`（无需 Cookie）
- 仅对本站域名生效，不影响其他服务商的同名模型

## 一分钟配置

1. 设置 → 服务商 → 选择 **朗坤 Codex**
2. API URL 默认 `https://cpr.xn--tfs387a.xn--fiqs8s/v1`，无需修改（punycoded 域名兼容 OpenAI SDK / httpx，等同于 `https://cpr.朗坤.中国/v1`）
3. 填入站点发的 API Key（形如 `sk_-...`，注意前缀是 `sk_-`，必须完整粘贴）
4. 模型默认 `gpt-6.3-astra`；点「获取模型列表」可拉到当前 Key 的真实模型池

## 可用模型（2026-12-28 实测）

当前 Key 下 7 个对话模型均实测 200：

- `gpt-6.3-astra`（默认）
- `gpt-6.2-astra`、`gpt-6.2-sol`
- `gpt-6.1-sol`
- `gpt-6-astra`、`gpt-6-sol`
- `gpt-6`

列表中的 `codex-auto-review` 是内部代码审查模型，插件刻意不放进对话模型下拉列表；如你需要它，可在模型列表里手动输入。

## 接口与实测说明

| 项目 | 状态 | 说明 |
|---|---|---|
| `GET /v1/models` | 200 | 返回 8 个模型条目（含 `codex-auto-review`） |
| `POST /v1/responses`（默认） | 200 | 支持 `stream`、`reasoning.summary="auto"`、工具调用 `function_call`、`reasoning.effort`（none~xhigh） |
| `POST /v1/chat/completions` | 200 | 兼容 `reasoning_effort`、图片 `image_url`、工具调用；手动切协议时可用 |
| `POST /v1/messages` | 503 | 当前分组不支持 Anthropic 原生协议，插件不会走该通道 |
| `GET /v1/usage` | 200 | 返回 `daily.remaining` / `weekly.used` 等额度数据 |

注意事项：

- **左下角数字是什么**：显示的是**今日剩余调用配额**（例如 `$999.8`），不是充值钱包余额。站点没有提供钱包查询接口，也没有 5 小时窗口，因此本插件不画容易引起误解的「5小时」用量圆环。
- **为什么首轮 token 显示几千**：上游是 Codex 账号池，会在请求里自动注入约 3.5K~4.2K 的系统提示词（带前缀缓存折扣，之后命中 `cached_tokens`），属于上游固有行为。

## 许可

GPL-3.0-or-later
