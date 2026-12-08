# 手机远程对话 — DriFox 插件

在手机浏览器（PWA）上查看并继续电脑端正在跑的对话：局域网直连、配对码鉴权，支持发消息、停流、代答工具授权与提问卡、切换与新建会话。

## 功能

- **会话镜像**：手机端列出存活对话窗口，跟随电脑当前选中的窗口，只拉最后 60 条消息（保留 `total/offset` 供前端对齐）避免长会话拖死手机
- **流式跟随**：订阅宿主 `conversation.activity`，对话输出期间按配置间隔拉增量；`finished` / `failed` 时强制推一次最终消息
- **远程操作**：发消息、停止生成、新建会话、切换历史会话、代用户答工具授权（allow/deny）与提问卡
- **配对鉴权**：6 位配对码 5 分钟有效、一次性、连续错 5 次作废；设备 token 优先存系统密钥库，密钥库不可用时只保留 sha256 摘要，明文不落盘
- **设备管理**：设置卡里看已配对设备、吊销全部凭证；关闭服务后手机立即断开且需重新配对
- **离线外壳**：Service Worker 缓存页面与图标，`/api/*` 不缓存

## 安装

```bash
cp -r plugins/mobile-remote ~/.drifox/plugins/
```

重启 DriFox，在「设置 → 插件 → 手机远程对话」里打开「启用服务」。

默认只监听 `127.0.0.1:8766`；手机访问需打开「允许局域网访问」（绑 `0.0.0.0`），并保证手机与电脑在同一网络。端口默认避开宿主本地 API 服务占用的 8765。

## 使用

1. 电脑端设置卡出现配对码后，手机浏览器打开设置卡里显示的访问地址（`http://<局域网IP>:8766/`）
2. 输入配对码与设备名完成配对，token 存在手机端 localStorage
3. 顶部下拉切换对话窗口，「会话」面板可切换/新建会话、退出配对

### 外网访问

插件本身不做内网穿透，两种常见做法：

- **Tailscale**：电脑与手机登录同一账号，手机用 Tailscale 分配的地址访问上述端口
- **Cloudflare Tunnel**：把该端口映射成 https 域名

两种方式都只在需要时开启；开启即等于把「能操作对话」的入口暴露到更大网络，务必保留配对鉴权。

## 配置项

| 键 | 说明 | 默认 |
|---|---|---|
| `enabled` | 启用服务，关闭后手机立即无法访问 | `false` |
| `port` | 监听端口（1024-65535） | `8766` |
| `lan_access` | 允许局域网访问，关闭时仅 `127.0.0.1` | `false` |
| `poll_ms` | 流式刷新间隔（100-3000ms），越小越跟手、越费 CPU | `400` |

## 架构

```
plugins/mobile-remote/
├── .drifox-plugin/plugin.json   # manifest（ui 组件 + config_schema）
├── icon.svg / icon_dark.svg     # 插件图标
├── mobile_remote_core/          # 服务端（可在后台线程使用）
│   ├── service.py               # 生命周期、事件桥接、流式增量轮询
│   ├── bridge.py                # 宿主能力桥接（只经 caps_for，不 import app.*）
│   ├── httpd.py                 # 标准库 ThreadingHTTPServer + SSE
│   └── auth.py                  # 配对码与设备凭证
├── ui/
│   ├── __init__.py              # register_ui：注册设置卡 + 按配置启停
│   └── config_card.py           # 自绘设置卡（开关/端口/配对码/设备/外网指引）
└── web/                         # 手机端 PWA
    ├── index.html               # 单页：配对、消息流、会话抽屉
    ├── manifest.webmanifest
    ├── sw.js
    └── icon.svg
```

### HTTP 接口

| 路径 | 说明 |
|---|---|
| `GET /`、`/manifest.webmanifest`、`/sw.js`、`/icon.svg` | 静态资源（免鉴权） |
| `POST /api/pair` | 配对码换 token |
| `GET /api/state` | 窗口列表 + 当前窗口快照 + 待决授权/提问 |
| `GET /api/history` | 持久化会话列表 |
| `GET /api/events` | SSE 事件流（`Authorization: Bearer` 或 `?token=`） |
| `POST /api/send`、`/api/interrupt` | 发消息、停止生成 |
| `POST /api/session/new`、`/api/session/select` | 新建、切换会话 |
| `POST /api/permission`、`/api/question` | 代答授权、代答提问卡 |

## 实现约束（实测，宿主 0.7.11 / 2026-12-08）

- 后台线程调 `caps_for(cap_id, surface="ui")` 全部可取，无需 ctx
- `conversation.activity` 回调在 MainThread，回调内只做标记与入队，禁止阻塞
- `stream.subscribe` 能绑定 backend 信号但打包版收不到回调，事件源以 activity 为准
- `session.read(window_id)` 只能定向到 Tab 管理器内的窗口；独立弹出窗口解析不到时回退读 `session.history` 的持久化记录
- `session.manage` 绑定的是宿主当前选中窗口，目标窗口不是当前窗口时切换会话会失败，前端提示先切窗口
- 服务实例与线程挂在进程级 `builtins` 私有属性上：宿主热重载会 purge 插件自有模块，模块级单例会随模块丢失，旧线程和端口就没人收

## 许可证

GPL-3.0-or-later
