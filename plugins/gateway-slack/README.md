# Gateway Slack - DriFox 插件

1.4.1 · 向支持账号隔离的宿主提供机器人标识，切换账号后分开保存会话和投递记录。旧版宿主仍可使用。无法获取稳定用户标识时按凭据区分，更换凭据可能新建会话。

1.4.0 · Slack 接入 Socket Mode。为应用启用 Socket Mode 并配置具有 connections:write 权限的 App Token，订阅 message.im 和 app_mention，向机器人授权 im:history、app_mentions:read、chat:write 后重新安装到工作区。私聊和群内提及可在原线程回复。流式只追加新增文字，超长部分继续分片。仅有 Bot Token 时可主动发送，无法接收事件。

Slack 平台适配器（社区插件，万物即插件 Phase E）：使用 Slack Web API 收发消息，支持 Block Kit 格式、长消息分片；基于 slack-sdk。

从 DriFox 主程序迁出，平台适配器独立成社区插件。

## 连接与恢复

设置中带星号的是必填项，请先填好机器人令牌（xoxb-）和应用级令牌（xapp-）。填写后回车或移开焦点即可保存。

Bot Token 输入框会识别误填的 App Token。同步 Web API 调用在后台执行，超长单段会按长度拆开，所有分片跟随原回复线程。输入状态不会发送占位消息。

配置读取会去掉字段首尾空白，凭据内部若混入空格或换行则提示对应字段。

## 功能
- **流式回复（v1.2.0）**：官方 `chat.startStream` / `chat.appendStream` / `chat.stopStream`，scope 不足时自动回退普通消息

- 注册平台适配器到 DriFox GatewayRegistry
- 通过 `check_requirements()` 自检依赖是否可用
- 提供 `_build_config` / `_write_config` / `_build_config_values` / `validate_config` 完整配置面板接口
- `register(registry)` 自动激活平台（ui_order 在 30-60 之间由各平台决定）

## 安装

### 方式一：从插件市场安装

```bash
/plugin --install gateway-slack
```

### 方式二：复制到插件目录

```bash
cp -r plugins/gateway-slack ~/.drifox/plugins/
# 或 Windows
xcopy /E /I plugins\gateway-slack %USERPROFILE%\.drifox\plugins\gateway-slack
```

DriFox 启动时自动发现并加载。

## 配置

在 DriFox 设置面板 → Gateway 中开启并填写：

| 字段 | 类型 | 默认值 | 说明 |
|------|------|--------|------|
| `enabled` | bool | `false` | 是否启用此平台 |
| `bot_token` | password | `` | Bot User OAuth Token (xoxb-...) |
| `app_token` | password | `` | App-Level Token (xapp-..., 用于 Socket Mode) |

## 依赖

本插件 SDK 已自带 `deps/` 目录，**无需 `pip install`**；宿主启动时由插件顶层注入路径加载。

## 架构

- 适配器实现完整自 `<DriFox>/plugins/system/gateways/slack.py` 迁入
- SDK 延迟导入纪律：模块顶层不 eager import 平台 SDK，仅 `check_requirements()` 与 `connect()` 内按需 import
- 由 `services/__init__.py` 通过 IM 服务注册，适配器使用本插件的 `deps/`。
