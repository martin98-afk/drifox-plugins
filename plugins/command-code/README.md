# Command Code

Command Code 服务商插件，将 Command Code 聚合网关接入 DriFox。数据（icon / API URL / 默认参数 / 模型列表 / family 能力 / 用量查询）全部由本插件声明，DriFox 运行时不再硬编码。

## 使用提示

额度字段不完整或数值无效时隐藏相应统计，其他有效的用量窗口仍可显示。缺失本周期消费时不显示月度百分比。

## 是什么

Command Code 是一个模型聚合网关：把 Claude / GPT / Gemini / DeepSeek / Kimi / GLM / MiniMax 等主流与开源模型统一在一个 OpenAI 兼容 API 下，按量付费、无加价，deal 自动生效。本插件通过 Provider API 把任意模型暴露给 DriFox。

## 端点

- 协议：OpenAI Chat Completions 兼容（`family` 走系统 openai-family）
- Base URL：`https://api.commandcode.ai/provider/v1`
- 对话：`POST /provider/v1/chat/completions`
- 鉴权：`Authorization: Bearer <API_KEY>`

## 组件

- `providers/command_code.py` — 注册 `Command Code` 服务商定义，含用量/余额查询 fetcher。
- `providers/icons/commandcode.svg` — 深色主题图标（官方 mark，白色描边）。
- `providers/icons_light/commandcode.svg` — 浅色主题图标（黑色描边）。
- `icon.svg` / `icon_dark.svg` — 插件市场卡片图标。

图标取自官网内联 SVG（`/assets/icon-sidebar-*.js` 的 24×24 mark：左侧填充条 + 右侧圆角框内返回箭头），非重绘。

## 配置

1. 在 [Studio → Provider](https://commandcode.ai/studio/provider) 生成 API key（与 CLI 共用，需 Provider 套餐或更高）。
2. DriFox 设置 → 模型服务商 → 添加 `Command Code`，填入 API key。
3. 选择模型（默认 `deepseek/deepseek-v4-flash`）。

## 模型列表

`models` 仅内置代表性精选。**完整模型 ID 以官方为准**，可用以下任一方式查询：

- 官方 CLI：`cmd --list-models`
- HTTP：`GET https://api.commandcode.ai/provider/v1/models`（Bearer 鉴权）
- 官网：[Available Models](https://commandcode.ai/docs/reference/cli/models)

模型 ID 大小写不敏感，支持完整 id（`moonshotai/Kimi-K2.5`）或 `/` 后的短名（`kimi-k2.5`）。DriFox 也支持手动输入任意合法 model id。

## 能力声明

`capabilities` 取聚合网关各旗舰模型的公共交集（vision / thinking 主流模型均支持）。个别模型的实际上下窗口与能力以官方为准。

## 用量与余额查询

走 `cmd` CLI 自己用的 alpha 接口（只读 `GET`，**不消耗额度**），同一把 `user_...` API key 鉴权：

| 端点 | 用途 |
|---|---|
| `/alpha/whoami` | 账号身份；org 账号返回 `org.id`，其余计费查询带 `?orgId=` |
| `/alpha/billing/credits` | `credits.{monthly,purchased,free}Credits` + `windowLimits.{fiveHour,weekly}` |
| `/alpha/billing/subscriptions` | `data.planId`、`currentPeriodStart/End` |
| `/alpha/usage/summary?since=<periodStart>` | 本计费周期 `totalCost` / `totalCount` / `totalTokens` |

三层圆环映射：

- **5小时** ← `windowLimits.fiveHour`，`used/cap` 百分比；`resetAt=0` 表示窗口未开启，不给倒计时
- **每周** ← `windowLimits.weekly`，同上
- **每月** ← 发放额由 `剩余(monthly+purchased+free) + 本周期 totalCost` 反推；summary 不可用时该层不显示，而不是恒 0%

余额显示为三类 credit 之和（美元）。

## 说明

- 本插件仅声明服务商接入，不缓存任何凭据。
- 用量口径为 2026-12-05 真机校准（individual-goat 账号）；alpha 接口无版本承诺，官方若改字段需同步调整 fetcher。
