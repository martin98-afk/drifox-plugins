# Gateway DingTalk - DriFox 插件

1.6.10 · 向支持账号隔离的宿主提供机器人标识，切换账号后分开保存会话和投递记录。旧版宿主仍可使用。

1.6.9 · 钉钉核对会话回复地址有效期、平台业务码和卡片更新回执，超长正文分段续发。缺少消息 ID 时不再用正文作为去重键。当前 Webhook 不支持原生附件上传时明确报告失败。

已对齐与其他网关、B 站日报共用的依赖版本。可在同一 DriFox 实例中同时打开各自的设置，不用为了配置一个网关先停用另一个。

钉钉 (DingTalk) Stream 模式适配器（社区插件，万物即插件 Phase E）：实时消息收发，支持群/单聊/媒体；基于 dingtalk-stream SDK。

从 DriFox 主程序迁出，平台适配器独立成社区插件。

## 连接与恢复

设置卡会分别提示登录状态和网关开关状态。未配置凭据时，点开启会回到关闭状态并定位到「扫码登录」。登录后可点「重新扫码」更新凭据。开关状态只反映配置，实际连接请看网关面板。

登录前会核对 Client ID 和 Client Secret。会话回复地址过期后，先在原会话给机器人发一条消息即可更新地址，避免反复重试旧消息。

二维码直接在登录按钮下方展开，过期或获取失败可原地点「刷新二维码」。成功提示留在登录行。点「关闭」、按 Esc、收起卡片或切走页面会结束本次扫码，取消后返回的扫码结果不会写入配置。凭据已保存但连接超时时，先在网关面板检查状态。

配置读取会去掉字段首尾空白，凭据内部若混入空格或换行则提示对应字段。

## 功能
- **流式回复（v1.4.0）**：AI Card（`card/instances/createAndDeliver` + `card/streaming`）原位刷新，无卡片权限时自动回退普通消息
- **入站文件（v1.3.0）**：downloadCode 按媒体类型分流下载
- **入站图片（v1.2.0）**：downloadCode 经 `/v1.0/robot/messageFiles/download` 换下载地址后落盘（新增 accessToken 缓存）

- 注册平台适配器到 DriFox GatewayRegistry
- 通过 `check_requirements()` 自检依赖是否可用
- 提供 `_build_config` / `_write_config` / `_build_config_values` / `validate_config` 完整配置面板接口
- `register(registry)` 自动激活平台（ui_order 在 30-60 之间由各平台决定）

## 安装

### 方式一：从插件市场安装

```bash
/plugin --install gateway-dingtalk
```

### 方式二：复制到插件目录

```bash
cp -r plugins/gateway-dingtalk ~/.drifox/plugins/
# 或 Windows
xcopy /E /I plugins\gateway-dingtalk %USERPROFILE%\.drifox\plugins\gateway-dingtalk
```

DriFox 启动时自动发现并加载。

## 配置

在 DriFox 设置面板 → Gateway 中开启并填写：

| 字段 | 类型 | 默认值 | 说明 |
|------|------|--------|------|
| `enabled` | bool | `false` | 是否启用此平台 |
| `client_id` | text | `` | AppKey (Client ID) |
| `client_secret` | password | `` | AppSecret (Client Secret) |

## 依赖

本插件 SDK 已自带 `deps/` 目录，**无需 `pip install`**；宿主启动时由插件顶层注入路径加载。

## 架构

- 适配器实现完整自 `<DriFox>/plugins/system/gateways/dingtalk.py` 迁入
- SDK 延迟导入纪律：模块顶层不 eager import 平台 SDK，仅 `check_requirements()` 与 `connect()` 内按需 import
- 由 `services/__init__.py` 通过 IM 服务注册，适配器使用本插件的 `deps/`。
