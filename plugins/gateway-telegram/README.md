# Gateway Telegram - DriFox 插件

1.6.8 · 向支持账号隔离的宿主提供机器人标识，切换账号后分开保存会话和投递记录。旧版宿主仍可使用。

1.6.7 · Telegram 的普通回复与流式续发遇到 HTML 解析拒绝时退回原文，保留回复目标和主题信息。网络超时不重发同一分片，过期流句柄不再修改新消息。

已对齐与其他网关、B 站日报共用的依赖版本。可在同一 DriFox 实例中同时打开各自的设置，不用为了配置一个网关先停用另一个。

Telegram 机器人平台适配器（社区插件，万物即插件 Phase E）：私聊/群组/论坛主题/媒体/命令，基于 python-telegram-bot 长轮询。

从 DriFox 主程序迁出，平台适配器独立成社区插件。

## 连接与恢复

设置中带星号的是必填项，请先填好来自 @BotFather 的令牌。填写后回车或移开焦点即可保存。

轮询启动成功后才显示已连接。若提示轮询冲突，请先停止另一实例。停用时先停止轮询，再关闭机器人应用。

配置读取会去掉字段首尾空白，凭据内部若混入空格或换行则提示对应字段。

## 功能
- **群消息留档（v1.5.0）**：群里没 @机器人 的消息也进宿主历史存档，被叫住时可带最近前文
- **流式回复（v1.4.0）**：发占位消息后用 editMessageText 原位刷新（0.9s 节流），收尾转 HTML 并分段补发
- **入站文件（v1.2.0）**：document 与 photo 一并下载，非图片走文件通道
- **入站图片（v1.1.0）**：photo 消息用 file_id 下载到本地缓存后交给模型；原来的 `file://telegram_photo:` 伪协议宿主无法识别，已移除

- 注册平台适配器到 DriFox GatewayRegistry
- 通过 `check_requirements()` 自检依赖是否可用
- 提供 `_build_config` / `_write_config` / `_build_config_values` / `validate_config` 完整配置面板接口
- `register(registry)` 自动激活平台（ui_order 在 30-60 之间由各平台决定）

## 安装

### 方式一：从插件市场安装

```bash
/plugin --install gateway-telegram
```

### 方式二：复制到插件目录

```bash
cp -r plugins/gateway-telegram ~/.drifox/plugins/
# 或 Windows
xcopy /E /I plugins\gateway-telegram %USERPROFILE%\.drifox\plugins\gateway-telegram
```

DriFox 启动时自动发现并加载。

## 配置

在 DriFox 设置面板 → Gateway 中开启并填写：

| 字段 | 类型 | 默认值 | 说明 |
|------|------|--------|------|
| `enabled` | bool | `false` | 是否启用此平台 |
| `token` | password | `` | Bot Token（向 @BotFather 申请） |
| `require_mention` | bool | `true` | 群组中是否需要 @机器人 才触发 |

## 依赖

本插件 SDK 已自带 `deps/` 目录，**无需 `pip install`**；宿主启动时由插件顶层注入路径加载。

## 架构

- 适配器实现完整自 `<DriFox>/plugins/system/gateways/telegram.py` 迁入
- SDK 延迟导入纪律：模块顶层不 eager import 平台 SDK，仅 `check_requirements()` 与 `connect()` 内按需 import
- 由 `services/__init__.py` 通过 IM 服务注册，适配器使用本插件的 `deps/`。
