# 笔记（notes）

搜索支持跨标题、正文和项目名组合多个关键词。例如 is:pinned 周会 "上线 计划" 只看同时满足条件的置顶笔记。列表显示正文命中处附近的内容，按回车打开最新查询的第一条，中文输入法选字时不会跳转。


DriFox 用户插件：CodeFox 原版 `sidebar-note`（作者 G1oow，MIT）的 DriFox 适配。

功能：按项目隔离的笔记面板 / 收件箱 / 全部、搜索、置顶、Markdown 编辑与预览、任务清单、自动保存与快照、按项目记住上次打开的笔记。

## 依赖

- 系统 `node` 可执行文件在 PATH 中（插件通过 Node 子进程运行原版 `main.js`）。
- DriFox 宿主提供 `drifox_zero.sdk.WebView`（Servo）与 `storage.data_dir` 能力。

## 结构

- `.drifox-plugin/plugin.json` — DriFox 插件清单
- `main.js`、`views/` — 基于原版增强的搜索与列表交互
- `compat/node_host.js` — Node 侧 `pi` 垫片与行协议宿主管家
- `web/bridge_shim.js` — 页面侧 `window.pluginBridge` 适配层
- `ui/card.py`、`ui/bridge.py` — DriFox Servo WebView + QWebChannel 壳
- `upstream-manifest.json` — 原 CodeFox 插件 manifest（参考）
- `LICENSE` — MIT（Copyright (c) 2026 G1oow）
