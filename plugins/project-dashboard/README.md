# 项目信息看板

打开 Git 项目，在欢迎卡片选择「项目看板」。首次打开会先显示采集状态，统计完成后原位更新。顶部显示仓库、分支、更新时间，以及近 30 天的提交数、活跃天数、扫描文件数和已识别语言的行数。分离头状态显示短提交号。

## 阅读图表

| 图表 | 口径与操作 |
|------|------------|
| 提交趋势 | 按本机日期补齐最近 30 个自然日。悬停或用 Tab 聚焦某天可在图内查看日期和次数。 |
| 贡献者 | 全部历史中非合并提交最多的 8 位作者，显示姓名和提交次数。 |
| 语言分布 | 按文件数显示占比，前 10 类以外的文件合计为「其他」。 |
| 文件类型 | 按扩展名显示前 10 类文件数量。 |

贡献者、语言和文件类型的排行默认展示前四项，点「其余」可展开剩余数据。图表跟随宿主明暗主题，窄屏自动切换为单列。没有 Git 项目、尚未提交或缺少统计数据时会显示对应提示。

## 依赖

- Git 命令行工具。
- DriFox 0.8.0 或更高版本。运行时提供 PyQt5 和 loguru。
- 欢迎页用 HTML 和 CSS 直接呈现图表，无需外部资源或额外安装图表库。

## 安装

插件位于 `plugins/project-dashboard/`，DriFox 启动时自动发现。

```bash
# Windows
xcopy plugins\project-dashboard %USERPROFILE%\.drifox\plugins\project-dashboard /E /I /Y

# Linux / macOS
cp -r plugins/project-dashboard ~/.drifox/plugins/
```

启动 DriFox，在欢迎卡片点击「📊 项目看板」tab 查看图表。

## 目录结构

- `ui/__init__.py` 注册欢迎页并解析当前项目。
- `ui/collector.py` 负责 QThread 后台采集、缓存和增量刷新。
- `ui/dashboard.py` 负责 Git 与文件统计，保留旧版图表配置的兼容接口。
- `ui/render.py` 生成自包含的 HTML 图表、加载状态和错误提示。

## UI 注册接口

UI 插件通过 `ui/__init__.py` 暴露 `register_ui(registry)` 函数，DriFox 启动时由 `UIPluginRegistry.load_plugin` 调用。

```python
def register_ui(registry: UIPluginRegistry) -> None:
    registry.register_welcome_tab(
        plugin_name="project-dashboard",
        mode_key="project-dashboard",   # 避开内置 sessions/projects/changelog
        label="📊 项目看板",
        render_func=_render_welcome_tab,
        priority=0,
    )
```

## 渲染链路

欢迎页首次加载经过宿主 Markdown 转换，后台刷新直接替换 `#welcome-plugin-root` 的 HTML。两条路径使用同一份自包含片段，生成时转义项目名、分支、作者、文件类型和错误详情。图表尺寸和配色仅由数值及内置调色板决定，插入后即可显示。

## 数据源

| 数据 | Git 命令 / 来源 |
|------|----------------|
| 仓库名 / 分支 | `git rev-parse --show-toplevel` / `git symbolic-ref --short -q HEAD` |
| Commit 趋势 | `git log --pretty=format:%cd --date=format-local:%Y-%m-%d`，从 29 天前的本地零点开始按提交日期聚合 |
| 贡献者 Top | `git shortlog -sne --no-merges HEAD`（取前 8，去 email） |
| 语言分布 | 扫描带扩展名的文件，按扩展名映射语言，跳过 `.git`、`node_modules` 等目录。仅统计不超过 512 KiB 的已识别文本文件的换行数 |
| 文件类型 | 扩展名计数 Top 10 |

## 设计约束

- 不导入 `app.core` 或 `app.widgets` 内部模块（仅通过 `UIPluginRegistry` 实例回调）
- `render_func` 主线程同步调用 → 数据采集全部异步（QThread worker 单例，幂等启动）
- **子模块一律相对导入**：宿主把每个插件的 `ui` 目录逐个 `sys.path.insert(0, ...)`（后加载者排前面），任何顶层裸名导入（`from collector import` / `from dashboard import`）都可能解析到**别的插件**的同名文件。实测与 token-usage 撞车导致 `render_func` 抛 `TypeError`、被宿主 `_render_welcome_body` 的 except 吞掉后回退渲染会话列表（v0.2.4 修复，见 `tests/test_project_dashboard.py`）
- **QThread 生命周期**：线程退出由 `worker.run()` 内 `QThread.currentThread().quit()` 负责（先 quit 再 emit），缓存写入在 worker 线程的 `_finalize_collect()` 就地完成，不依赖 `finished -> thread.quit` 的 queued 连接 —— 后者会让 QThread 在仍运行时被析构（`qFatal: QThread: Destroyed while thread is still running`）
- git 命令通过 `subprocess.run()` 完成，单次超时 8 秒，失败静默降级；Windows 下加 `CREATE_NO_WINDOW` 隐藏子进程控制台窗口
- 性能：语言/文件类型扫描仅对已知文本扩展名读取行数（二进制/未知扩展名只计数），行数统计用线程池并行；`build_cache_key` 的 HEAD 查询带 5s TTL 缓存，避免主线程频繁启动 git 子进程
- 优先使用当前窗口传入的 `project_root`。明确为空或非 Git 目录时不会借用其他窗口项目。旧宿主未传该字段时，才通过 `project.roots` 逐个验证候选目录，始终避免回退到软件启动目录。
- 按 Git 根目录、HEAD 和日期区分缓存，保留最近的项目结果。切换窗口后采集中的项目仅显示加载状态，采集失败的结果在 60 秒后可重试。
- 热重载：`register_ui` 清理 `ui_plugin_project_dashboard.` sys.modules 前缀

## 本地验证

执行 `python -m pytest -q tests/test_project_dashboard.py` 验证加载、刷新、空状态、项目切换、文本转义、线程清理和跨插件同名模块隔离。
