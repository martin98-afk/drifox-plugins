# Gateway Feishu - DriFox 插件

1.11.1 · 向支持账号隔离的宿主提供机器人标识，切换账号后分开保存会话和投递记录。旧版宿主仍可使用。

1.11.0 · 飞书核对卡片及纯文本回退的每一段回执。长回答超过 30000 字符时追加后续消息。新版帮助、会话、模型、角色及待补发列表支持按钮，群聊按钮沿用群聊会话。重连前的旧卡片请先重新输入命令。

1.10.12 断开时清理该连接的 SDK 缓存定时器和专用事件循环，重新启用后恢复意外断线重连。

1.10.11 记录飞书连接日志时去除 WebSocket 地址中的查询参数，保留主机、路径、连接编号和错误信息。已生成的历史日志不受影响。

1.10.10 在停用或热重载时先结束 WebSocket 接收任务，再正常关闭连接。等待飞书线程退出期间，其他平台仍能处理消息。意外掉线继续沿用原有重连策略。

已对齐与其他网关、B 站日报共用的依赖版本。可在同一 DriFox 实例中同时打开各自的设置，不用为了配置一个网关先停用另一个。

飞书 (Feishu/Lark) WebSocket 模式适配器（社区插件，万物即插件 Phase E）：实时消息收发，基于 lark-oapi SDK。

从 DriFox 主程序迁出，平台适配器独立成社区插件。

## 连接与恢复

设置卡会分别提示登录状态和网关开关状态。未配置凭据时，点开启会回到关闭状态并定位到「扫码登录」。登录后可点「重新扫码」更新凭据。开关状态只反映配置，实际连接请看网关面板。

启动时会分别核对 App ID 和 App Secret。应用扫码授权后还需要完成发布审批，才能接收事件。

二维码直接在登录按钮下方展开，过期或获取失败可原地点「刷新二维码」。成功提示留在登录行。点「关闭」、按 Esc、收起卡片或切走页面会结束本次扫码，取消后返回的扫码结果不会写入配置。凭据已保存但连接超时时，先在网关面板检查状态。

配置读取会去掉字段首尾空白，凭据内部若混入空格或换行则提示对应字段。

## 功能
- **群消息留档（v1.8.0）**：群里没 @机器人 的消息也进宿主历史存档，被叫住时可带最近前文
- **群聊 @ 校验（v1.7.0）**：群消息默认只在 @机器人 时响应，可在设置卡关闭（`require_mention`）
- **交互提问卡（v1.6.1）**：模型调 `question` 时渲染成带按钮的卡片，点按钮即作答（回传 `drifox_answer`），作答后卡片自动退役；多选题与无选项题退文本
- **出站图片/文件（v1.6.0）**：模型产出的本地图片经 `im/v1/images`、文件经 `im/v1/files` 原生上传后以 image/file 消息发送；不再依赖 Gitee 公网链接
- **入站文件（v1.5.0）**：file 消息下载后交给模型；文本类文件内嵌原文，其余给本地路径由模型用工具读取

- 注册平台适配器到 DriFox GatewayRegistry
- 通过 `check_requirements()` 自检依赖是否可用
- 提供 `_build_config` / `_write_config` / `_build_config_values` / `validate_config` 完整配置面板接口
- `register(registry)` 自动激活平台（ui_order 在 30-60 之间由各平台决定）
- Markdown 富文本卡片：消息以 interactive 卡片发送（`# 标题` 提为卡片头），失败自动回退纯文本
- **入站图片（v1.4.0）**：单图与 post 富文本里的 `img` 自动下载到本地缓存并随消息交给模型；模型不支持视觉时降级为文件路径提示
- **卡片流式回复（v1.4.0）**：AI 生成过程原地更新同一张卡片（1s 节流），只有超出单卡容量的部分才续发新消息
- **命令交互卡片（v1.2.0）**：`/help` `/model` `/session` `/agent` 的回复渲染为专属交互卡片，点按钮直达操作：
  - `/help` → 命令说明卡 + 「新会话 / 模型 / 会话 / Agent」快捷按钮
  - `/model` → 服务商分区 + 模型按钮，**点击模型立即切换**
  - `/session` → 会话列表 + 「切换」按钮，点击即加载
  - `/agent` → Agent 列表 + 「使用」按钮
  - 按钮点击经 `card.action.trigger` 回传，与手敲命令完全同路；无法识别的命令输出自动回退 Markdown 卡片

## 安装

### 方式一：从插件市场安装

```bash
/plugin --install gateway-feishu
```

### 方式二：复制到插件目录

```bash
cp -r plugins/gateway-feishu ~/.drifox/plugins/
# 或 Windows
xcopy /E /I plugins\gateway-feishu %USERPROFILE%\.drifox\plugins\gateway-feishu
```

DriFox 启动时自动发现并加载。

## 配置

在 DriFox 设置面板 → Gateway 中开启并填写：

| 字段 | 类型 | 默认值 | 说明 |
|------|------|--------|------|
| `enabled` | bool | `false` | 是否启用此平台 |
| `app_id` | text | `` | 飞书应用 App ID |
| `app_secret` | password | `` | 飞书应用 App Secret |
| `encrypt_key` | password | `` | Encrypt Key（可选） |
| `verification_token` | text | `` | Verification Token（可选） |

### 卡片按钮交互前提（v1.2.0）

在 [飞书开放平台](https://open.feishu.cn/app) 应用后台：

1. **事件与回调** → 事件配置 → 订阅方式选择「**使用长连接接收事件**」（无需公网地址）
2. 添加事件：**`card.action.trigger`（卡片回传交互）**——不订阅则点按钮无响应（其余功能不受影响）
3. **权限管理** 已默认具备 `im:message` 收发权限即可

### 图片与流式卡片权限（v1.4.0）
在 [飞书开放平台](https://open.feishu.cn/app) → 权限管理 中补充：
| 权限 | 用途 | 不授权的后果 |
|------|------|-------------|
| `im:message:readonly` | 下载用户发来的图片/文件（`messages/{id}/resources`） | 图片消息只送文本，图片被跳过并记 warning |
| `cardkit:card:write` | CardKit 流式卡片（建卡、追加内容、关闭流式） | 自动回退成整段一次性发送 |
扫码新建的应用会默认申请 `im:message:readonly`；已有应用可在设置卡重新扫码增量补全，或手动在后台勾选。

> 限制：服务商名称含空格时，其模型不生成按钮（宿主命令解析歧义），仅文本展示。

## 依赖

本插件 SDK 已自带 `deps/` 目录，**无需 `pip install`**；宿主启动时由插件顶层注入路径加载。

## 架构

- 适配器实现完整自 `<DriFox>/plugins/system/gateways/feishu.py` 迁入
- SDK 延迟导入纪律：模块顶层不 eager import 平台 SDK，仅 `check_requirements()` 与 `connect()` 内按需 import
- 由 `services/__init__.py` 通过 IM 服务注册，适配器使用本插件的 `deps/`。
- 命令卡片识别对齐宿主 `app/core/engines/gateway/engine.py` 的命令文案格式；宿主改版时解析自动回退通用 Markdown 卡片
- **vendor SDK 补丁**：`deps/lark_oapi/ws/client.py` 修复上游 bug（[oapi-sdk-python#126](https://github.com/larksuite/oapi-sdk-python/issues/126)）——CARD 帧被静默丢弃导致 `card.action.trigger` 永不触发，补丁让 CARD 帧走事件分发路径（已标注 PATCH 注释，升级 SDK 时需保留）
