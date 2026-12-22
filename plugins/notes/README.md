# 笔记（notes）

DriFox 用户插件：CodeFox 原版 `sidebar-note`（作者 G1oow，MIT）的 DriFox 适配。

功能：按项目隔离的笔记面板 / 收件箱 / 全部、搜索、置顶、Markdown 编辑与预览、任务清单、自动保存与快照、按项目记住上次打开的笔记。

## 依赖

- 系统 `node` 可执行文件在 PATH 中（插件通过 Node 子进程运行原版 `main.js`）。
- DriFox 宿主提供 `app.plugins.sdk.WebView`（Servo）与 `storage.data_dir` 能力。

## 结构

- `.drifox-plugin/plugin.json` — DriFox 插件清单
- `main.js`、`views/` — 原版代码（未改动）
- `compat/node_host.js` — Node 侧 `pi` 垫片与行协议宿主管家
- `web/bridge_shim.js` — 页面侧 `window.pluginBridge` 适配层
- `ui/card.py`、`ui/bridge.py` — DriFox Servo WebView + QWebChannel 壳
- `upstream-manifest.json` — 原 CodeFox 插件 manifest（参考）
- `LICENSE` — MIT（Copyright (c) 2026 G1oow）
