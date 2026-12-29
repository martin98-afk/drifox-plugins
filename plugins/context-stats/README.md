# context-stats 插件 — DriFox 官方插件

再次打开统计页时会检测 SQLite 写入日志里的新记录，不必等主数据库合并后才看到更新。

会话趋势显示最近七天与前七天的变化，并标出消息峰值日期。前七天没有记录时，不计算百分比。将鼠标移到任一日期上或按 Tab 聚焦，可在图下方查看当天的估算 Token、消息数和会话数。展开「逐日明细」可查看未缩写的每天数据及合计。

在欢迎卡片的「📊 会话统计」页中，蓝色折线对应左轴，青绿色柱形对应右轴。图表总量统计最近 14 天，变化幅度比较两个连续的七天。

## 功能

| 功能 | 说明 |
|------|------|
| 📊 **欢迎卡片 tab** | 在欢迎卡片新增「📊 会话统计」tab，与会话/更新 tab 并列 |
| 🔤 **上下文用量趋势** | 近 14 天估算 Token 的折线与面积图 |
| 📈 **消息量趋势** | 近 14 天每日消息量柱状图，峰值柱单独标色 |
| **会话概览** | 近 14 天新建的会话数、项目数、平均消息条数、已压缩会话数和占比 |
| 🌓 **明暗适配** | 图表配色跟随 Qt 主题（读 `ctx["is_dark"]`） |
| ⚡ **模块级缓存** | 缓存键包含主库和 WAL 的修改时间与本地日期，短时间内切页复用缓存 |

## 依赖

DriFox 0.8.0 及以上。图表直接输出 HTML、CSS 与 SVG，不需要加载脚本、ECharts 或外部资源。

## 安装

在插件市场安装 `context-stats`，或将插件复制到当前实例的插件目录。

```bash
# Windows
xcopy plugins\context-stats %USERPROFILE%\.drifox\plugins\context-stats /E /I /Y

# Linux / macOS
cp -r plugins/context-stats ~/.drifox/plugins/
```

启动 DriFox，在欢迎卡片点击「📊 会话统计」tab 查看图表。

## 目录结构

```
plugins/context-stats/
├── .drifox-plugin/
│   └── plugin.json          # manifest（components.ui=true）
├── __init__.py              # Python 包标记
├── ui/
│   ├── __init__.py          # register_ui(registry) → register_welcome_tab
│   ├── data.py              # SQLite 读取（近 14 天聚合 + token 估算 + 模块级缓存）
│   ├── render.py            # HTML 概览、双轴图和逐日明细
│   └── style.py             # 限定在统计页内的响应式明暗样式
├── icon.png / icon_dark.png # 插件图标
└── README.md                # 本文件
```

## UI 注册接口

UI 插件通过 `ui/__init__.py` 暴露 `register_ui(registry)` 函数，DriFox 启动时由 `UIPluginRegistry.load_plugin` 调用。

```python
def register_ui(registry: UIPluginRegistry) -> None:
    from .render import render_welcome_tab
    registry.register_welcome_tab(
        plugin_name="context-stats",
        mode_key="context-stats",   # 避开内置 sessions/projects/changelog
        label="📊 会话统计",
        render_func=render_welcome_tab,
    )
```

## 渲染链路

`render_welcome_tab(ctx)` 在 Python 侧生成完整的内联 HTML 片段，适配宿主通过 `innerHTML` 插入内容的方式。折线与面积由 SVG 绘制，柱子、坐标、读数和明细表由 HTML 呈现。窄窗口会自动换行，悬停或聚焦时读数在卡片内更新。数字缩写中的 k、M、B 分别表示千、百万和十亿。

## 数据源

| 数据 | 来源 |
|------|------|
| token 用量 | `.drifox/sessions.db` `sessions.context_usage` 按日求和；缺失/为 0 的会话回退估算：新格式重放 `session_message_events` 取当前消息、解压 `session_message_objects` 正文估算，旧格式解压 `messages` zstd BLOB 估算 |
| 消息量 | 新格式（`messages` 列是 `df-log-v1:<head>` 指针）按 `session_message_events` 区间替换净增量（refs 条数 - removed）重放当前消息数；旧格式用 `sessions.message_count` |
| 窗口 | 按本地日期统计今天和之前 13 天创建的会话，排除以 `__archived__` 开头的项目 |
| 压缩 | 读取 `compaction_state.active`，兼容 JSON、ZSTD 和缺少该字段的旧库。项目数仅计有名称的项目 |

> 主仓库 0.8+ 把会话消息改为 append-only 日志：`sessions.messages` 只存指针
> `df-log-v1:<head>`，正文在 `session_message_objects`（`ZSTD\x01` + zstd 压缩 JSON），
> 变更事件在 `session_message_events`（每个事件是 `refs` 区间替换）。此时
> `sessions.message_count` 只反映内存保活窗口内的消息数，不能用于统计。

## 设计约束

- 不导入 `app.core` 或 `app.widgets` 内部模块
- SQLite 通过 `sqlite3` stdlib 直读（只读连接）
- `render_func` 主线程同步调用 → 查询轻量聚合 + 模块级缓存（主库与 WAL 修改时间加日期作键，键变化后最多复用 60 秒内的缓存）
- 性能：会话元数据只取轻量列（`messages` 仅 `substr` 前 16 字节判断格式）；新格式消息数按事件日志一次批量聚合；回退估算各取最近 100 条、解压文本截断 5 万字符；token 估算用 `str.translate` 删除表（C 层）替代逐字符循环
- 热重载：`register_ui` 清理 `ui_plugin_context_stats.` sys.modules 前缀

## 相关插件

- [Token 用量](../token-usage/) 展示 API 返回的用量和 Fox 复用统计。
- [上下文洞察](../context-insight/) 提供跨会话检索和单个会话的详细分析。
