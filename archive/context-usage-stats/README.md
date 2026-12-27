# context-usage-stats

对话上下文用量统计 — 浮动卡片展示最近对话的 token 用量、消息数量趋势与会话活跃度图表。

## 功能

- **最近 14 天会话活跃度**：按天统计新建会话数柱状图
- **最近 14 天消息量趋势**：按天统计消息总数折线图
- **最近 14 天 token 用量**：按天汇总 `context_usage`
- **总体统计**：总会话数、总消息数、平均消息数/会话、压缩率
- **当前会话信息**：消息数、估算 token 数
- **项目分布**：按项目维度统计会话数

## 使用

在对话中发送 `/context-usage-stats`，或从浮动卡片入口打开「用量统计」面板。
卡片以 `container="full"` 覆盖对话区，不抢占焦点。

## 实现说明

- 数据直接读取本地 SQLite（`.drifox/sessions.db`），路径查找顺序为
  开发环境项目目录 → 用户目录 `<home>/.drifox/sessions.db`
- 兼容两种消息存储（按 `messages` 列前缀区分）：
  - **append-only 日志**（主仓库 0.8+）：`messages` 列存指针 `df-log-v1:<head>`，
    正文在 `session_message_objects`（`ZSTD\x01` + zstd 压缩 JSON），变更在
    `session_message_events`（`refs` 区间替换）→ 消息数按事件日志净增量
    （refs 条数 - removed）重放（`message_count` 释放消息体后只反映内存窗口）；
    `context_usage=0` 时重放正文解压估算 token
  - **旧格式**：`messages` 是完整 JSON/zstd BLOB，`message_count` 直读，
    `context_usage=0` 时解压 `messages` 估算 token
- 所有查询在后台线程执行，不阻塞 UI
- 卡片内绘制图表，颜色取自当前主题上下文，随明暗主题切换

## 目录结构

```
context-usage-stats/
├── .drifox-plugin/plugin.json   # 插件清单
├── ui/
│   ├── __init__.py              # register_ui 入口
│   ├── cards.py                 # 浮动卡片组件
│   ├── charts.py                # 柱状图 / 折线图 / 统计卡绘制
│   └── data.py                  # SQLite 数据读取（后台线程）
├── icon.png
└── icon_dark.png
```

## 许可

MIT

## Fox 运行时

总 Token 卡通过 `service.fox-runtime:totals` 单列 Fox 本次加载以来的读取复用次数。这个计数不参与历史 Token 汇总、日均值或费用计算。服务不可用时自动省略这部分信息。
