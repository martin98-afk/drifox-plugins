# Gateway WeCom - DriFox 插件

1.4.7 · 向支持账号隔离的宿主提供机器人标识，切换账号后分开保存会话和投递记录。旧版宿主仍可使用。

1.4.6 · 企业微信逐段核对主动消息和流式续发结果，后续分片被拒绝时报告投递失败。重连时清理旧回调凭据和流状态。

企业微信 (WeCom) AI Bot 适配器（社区插件，万物即插件 Phase E）：通过 WebSocket 长连接与 AI Bot Gateway 通信；不依赖第三方 SDK，复用宿主 aiohttp/httpx。

从 DriFox 主程序迁出，平台适配器独立成社区插件。

## 连接与恢复

设置中带星号的是必填项，请先填好同一机器人的 Bot ID 和 Secret。填写后回车或移开焦点即可保存。

启动前会核对 Bot ID、Secret 和 WebSocket 地址。掉线会释放旧连接并退避重试，未完成请求会收到断线提示。恢复后沿用同一组监听与心跳任务。

配置读取会去掉字段首尾空白，凭据内部若混入空格或换行则提示对应字段。

## 功能
- **流式回复（v1.3.0）**：回调帧内用 `aibot_respond_msg` stream 全量替换（2.5s 节流，规避 30 条/分钟限流），收尾超长转主动消息补发
- **入站文件（v1.2.0）**：file 消息按文件类型下载，类型标注修正
- **入站图片（v1.1.0）**：image.url 收到即下载到本地缓存后交给模型

- 注册平台适配器到 DriFox GatewayRegistry
- 通过 `check_requirements()` 自检依赖是否可用
- 提供 `_build_config` / `_write_config` / `_build_config_values` / `validate_config` 完整配置面板接口
- `register(registry)` 自动激活平台（ui_order 在 30-60 之间由各平台决定）

## 安装

### 方式一：从插件市场安装

```bash
/plugin --install gateway-wecom
```

### 方式二：复制到插件目录

```bash
cp -r plugins/gateway-wecom ~/.drifox/plugins/
# 或 Windows
xcopy /E /I plugins\gateway-wecom %USERPROFILE%\.drifox\plugins\gateway-wecom
```

DriFox 启动时自动发现并加载。

## 配置

在 DriFox 设置面板 → Gateway 中开启并填写：

| 字段 | 类型 | 默认值 | 说明 |
|------|------|--------|------|
| `enabled` | bool | `false` | 是否启用此平台 |
| `bot_id` | text | `` | 机器人 ID |
| `secret` | password | `` | 机器人密钥 |
| `websocket_url` | text | `wss://openws.work.weixin.qq.com` | WebSocket 地址（可选） |

## 依赖

本插件**不依赖第三方 SDK**，复用宿主已有的 `aiohttp` + `httpx`。

## 架构

- 适配器实现完整自 `<DriFox>/plugins/system/gateways/wecom.py` 迁入
- SDK 延迟导入纪律：模块顶层不 eager import 平台 SDK，仅 `check_requirements()` 与 `connect()` 内按需 import
- 由 `services/__init__.py` 通过 IM 服务注册，适配器使用本插件的 `deps/`。
