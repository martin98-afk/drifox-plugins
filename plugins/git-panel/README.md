# git-panel 插件 — DriFox 官方插件

没有可用模型时，生成提交描述的提示在 Git 面板内部显示，窄侧栏下也能完整读到操作建议。

操作反馈留在 Git 面板内，优先使用文件列表或提交图区域。普通提示自动收起，同屏最多两条，关闭面板时一起清理。


变更列表和文件树支持空格组合路径词，同时搜索改名前后的路径。输入 `状态:未暂存 src .py` 只看对应的工作区文件，也可单独用 `状态:冲突` 和 `状态:已暂存`。清空筛选即可恢复全表。


一个基于 DriFox UI 组件机制的「Git 控制面板」浮动卡片，覆盖日常 Git 操作全流程：查看变更、暂存/取消暂存、提交（含 amend）、Stash、分支管理、与远程同步（Push/Pull/Fetch）、Diff 预览。

## 源代码管理侧栏

当前文件夹还没有 Git 仓库时，点击「初始化仓库」，核对目录后再确认。此操作仅在本地创建仓库，不会上传文件。取消后目录保持原样。按钮文字和背景会随明暗主题切换。

侧栏从上到下为顶部标题行与「更改」「图」两个折叠区。标题行左侧是仓库图标与仓库名，右侧依次为分支（点击管理分支）、领先/落后数量、更多菜单与关闭；无仓库时仓库名位置显示「源代码管理」。拖动「图」标题上方的水平分隔条，可调整更改列表与提交图的高度比例。折叠再展开或重新打开卡片时会恢复拖过的比例。

| 操作 | 使用方式 |
|------|----------|
| 查看变更 | 文件按合并更改、已暂存的更改、更改分组。分组右侧显示数量。列表显示文件名与目录，文件树按路径展开；只有一条子目录链的路径会合并为 `plugins\\capabilities\\providers`，分叉目录仍逐级显示。文件夹行支持暂存和撤销工作区更改。标题栏图标可切换显示方式或打开筛选框。 |
| 对比文件 | 单击文件或按 Enter 在主程序工作台打开差异。同一会话、仓库复用一个预览页，快速切换只展示最后一次请求。并排模式按行号对齐旧版与新版，行内模式显示统一补丁。已暂存文件对比 HEAD 和索引，工作区文件对比索引和当前内容。未跟踪文件显示新增内容。 |
| 暂存与取消暂存 | 悬停文件、目录或分组，点击行末的加号或减号。筛选时目录和分组只操作匹配项。Ctrl / Shift 多选后可按空格或使用右键菜单批量处理同一分组中的文件。 |
| 按块暂存 | 已跟踪文本文件修改了多个位置时，在更改列表下方选择改动块，再点击「暂存此块」或「取消暂存此块」。文件已变化时会提示重新选择。 |
| 放弃修改 | 悬停未暂存文件，行末依次显示打开文件、撤销更改（回转箭头）、暂存（加号）。撤销仅作用于点中的文件，确认后恢复暂存区版本；未跟踪文件会提示删除。已删除文件仍可撤销。也可以用 Delete / Backspace 或右键。「更多 → 放弃全部未暂存修改」作用于整个仓库，包括未跟踪文件。 |
| 提交 | 输入消息后点击提交，或按 Ctrl / ⌘ + Enter。箭头菜单可选择提交、暂存全部并提交、提交并推送。面板记住上次使用的模式。暂存区为空时可切换到「暂存全部并提交」。 |
| 生成提交描述 | 消息框内的 AI 按钮根据暂存区差异生成描述，可编辑后提交，也可在生成期间停止。切换项目时分别保留本次面板会话的草稿。提示词与模型在系统设置「Git 提交描述生成」配置。 |
| 查看提交图 | 「图」默认展开，按提交标题、作者和分支标签排列，悬停可查看哈希与时间。单击提交可展开文件，双击提交打开完整差异，右键可执行检出、还原或重置。当前分支相对上游待推送的提交以强调色和 ↑ 标记，未设置上游时不猜测。首次读取最近 30 条提交，可加载更早记录。 |
| 分支与远程 | 点击分支名管理本地分支。标题行显示领先和落后数量（如 `2↓ 1↑`），无差异时隐藏。图标题栏提供获取、拉取、推送与刷新。工作区干净且有待同步提交时，主按钮显示「同步更改」及数量。跟踪上游的分支也可通过「更多 → 同步更改」先拉取再推送。更多菜单也可管理搁置、修改上次提交。 |
| 冲突处理 | 在「合并更改」里打开文件的解决菜单，选择当前或传入版本，核对后标记已解决。 |
| 初始化 | 项目目录尚无仓库时，点击「初始化仓库」并确认目标路径。 |

系统主题切换后，卡片、文件树、提交图、差异预览和滚动条会立即重绘并同步明暗配色。差异页的布局、配色、文件导航由宿主统一提供。

## 依赖

- 提交提示词与模型偏好仅经 `plugin.config.read` / `plugin.config.write` 读写本插件的配置。

- 查看文件、提交和搁置差异需要宿主 UI 能力 `ui.diff.review`。旧版宿主会提示升级，不另开弹窗。

- `git` 命令行工具（系统已安装即可）
- 文件图标使用 Seti UI 字形与文件关联，随插件提供明暗配色及授权声明（见 `ui/icons/seti-notice.txt`）。打开文件优先使用宿主的 `file.open` 预览能力。
- 宿主需支持 `engine.session` / `model.config` 能力（plugin.json `capabilities` 已声明；缺失会导致「主程序没有提供 engine.session 能力」报错）
- 无需 Python 第三方包（运行时依赖 PyQt5 / DriFox UI SDK，由 DriFox 提供）

## 安装

插件位于 `plugins/git-panel/`，DriFox 启动时自动发现。

```bash
# Windows
xcopy plugins\git-panel %USERPROFILE%\.drifox\plugins\git-panel /E /I /Y

# Linux / macOS
cp -r plugins/git-panel ~/.drifox/plugins/
```

启动 DriFox，输入 `/git-panel` 打开控制面板（默认停靠在**左侧边栏**，VSCode 同款体验，宽度可拖拽调节）。

## 目录结构

```
plugins/git-panel/
├── .drifox-plugin/
│   └── plugin.json          # manifest（components.ui=true，含 icon）
├── __init__.py              # Python 包标记
├── ui/
│   ├── __init__.py          # register_ui(registry) 入口
│   ├── git_core.py          # GitRepo / GitResult 封装层（所有 git 命令入口）
│   ├── changes_view.py      # 变更列表/文件树（QStandardItemModel + 委托绘制）
│   ├── task_runner.py       # 串行后台任务队列（合并刷新、丢弃过期回调）
│   ├── diff_renderer.py     # diff → 词级高亮 HTML 纯函数渲染器
│   └── cards.py             # GitPanelCard 浮动卡片、菜单与工作台审阅请求
├── tests/
│   ├── test_smoke.py        # GitRepo 端到端 + 渲染器/解析器单元测试（stdlib unittest）
│   ├── test_ui_p1.py        # P1 UI 功能验证（offscreen 平台）
│   ├── test_workflow.py     # 列表/树切换、选择保留、任务串行回归
│   └── bench_refresh.py     # 固定输入的渲染基准（100 / 1000 文件）
└── README.md                # 本文件
```

## UI 注册接口

UI 插件通过 `ui/__init__.py` 暴露 `register_ui(registry)` 函数，DriFox 启动时由 `UIPluginRegistry.load_plugin` 调用。

```python
def register_ui(registry: UIPluginRegistry) -> None:
    from .cards import GitPanelCard
    registry.register_floating_card(
        plugin_name="git-panel",
        card_id="git-panel",
        widget_class=GitPanelCard,
        container="left",   # 默认停靠左侧边栏（VSCode 同款体验，可 move_floating_card 换位）
        title="Git 面板",
        default_visible=False,
    )
```

## 上下文集成

本插件利用 **context_provider 机制**（DriFox 0.5+）自动获取当前项目的路径：

1. DriFox 的 `MainWidget` 通过 `UIPluginRegistry.set_context_provider()` 注册全局上下文提供者
2. 用户输入 `/git-panel` 触发卡片显示
3. `_apply_latest_theme()` 从 context 读取 `project_root` 作为仓库路径

### context dict 字段

| 字段 | 类型 | 含义 | 来源 |
|------|------|------|------|
| `project_root` | str | 当前工作目录（git 仓库根） | `tool_executor.get_workdir()` |
| `colors` | dict | 主题色板 | `main_widget._build_ui_context` |

## 架构说明

```
GitPanelCard (UI 层)
    │  调用
    ▼
GitRepo (git_core.py 封装层)  ←── 统一返回 GitResult(ok, stdout, stderr, code)
    │
    ▼
_run_git (git_core.py)  ←── 唯一 subprocess 执行点（QThread 外执行）

依赖方向：cards.py → git_core.py（单向，git_core 仅 stdlib）
```

- 所有 git 写操作经 `task_runner.TaskRunner` 串行执行，刷新同类请求合并；回调在主线程分发
- 更改视图读取 `status_v2`（分支 / ahead / behind / 文件状态一次子进程），日志、分支、搁置按需读取。静默轮询先比对提交和引用，历史未变时复用文件统计
- 后台任务捕获仓库路径和请求版本，切仓库后旧结果直接丢弃；任务对象保活到真正结束，销毁不阻塞等待网络
- 文件列表使用 `QStandardItemModel`，同一快照不重建模型，选择、滚动、目录展开跨刷新保留
- 变更列表支持键盘操作，Space 切换暂存状态，Enter 打开 Diff，Delete/Backspace 放弃未暂存修改
- `GitRepo.status()` 保留 porcelain 前导空格（`strip=False`），保证暂存/工作区判定正确
- Push / Pull 失败时自动重试降级路径，完整 stderr 写入 loguru 日志并显示状态栏摘要

## 设计约束

- 不导入 `app.core` 或 `app.widgets` 内部模块
- 所有 git 命令通过 `subprocess.run()` 完成，单次超时 15 秒
- 同步操作期间按钮置灰，避免并发触发

## 参考

- DriFox UI 插件注册表：`DriFox/app/core/ui_plugin_registry.py`
- context_provider 机制：`DriFox/app/main_widget.py`
- 同类插件：[git-dashboard](../git-dashboard/)（可视化仪表盘，与本面板互补）

## LLM 调用通道（重要）
本插件的 AI 生成提交描述走宿主能力池 `engine.session`（EP3 契约），
经 ModelAdapter / Serializer / Transport 三层分派发出请求。

**不要**自建 openai client 直发 `chat.completions.create`：那会绕过三层分派，
导致服务商伪装头缺失（CodeBuddy `X-Product` + 动态 `Authorization`、OpenCode
`x-opencode-session`）→ 401 / 400 MissingSessionID，且 GPT-5 系应走
`/v1/responses`、思考参数映射与智能重试全部失效。

取配置由 `model.config` / `model.config_for` 提供，分别用于当前模型与指定模型。不要从磁盘读取凭据。

生成失败（网络抖动、服务商 429/5xx、模型空输出）自动重试最多 3 次，用户主动取消不重试。
服务商和模型下拉分别使用 `provider.list` 和 `model.enumerate`，只展示非敏感配置。
