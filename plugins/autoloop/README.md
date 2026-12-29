# AutoLoop 插件 — DriFox 官方插件

启动失败直接显示在配置卡。执行中的错误、结束结果和停止状态留在当前运行卡，点「返回对话」收起。切换窗口时后台结果不会弹到其他页面。

启动前会检查任务是否为空、目录能否找到。路径支持 `~`，目录无效时保留输入并选中路径便于修改。确认次数超过总轮数会提示调整。任务输入框支持 Ctrl + 回车（macOS 为 ⌘ + 回车）开始。

> AutoLoop 自动循环模式：规划 → 执行 → 归档 三阶段长任务自动执行。
> 对话引擎插件化首例：从 DriFox 主程序 `app/core/engines/auto_loop/` 整体迁移而来。

## 简介

AutoLoop 是 DriFox 的「长任务自动循环」执行模式。它把单个用户任务拆解为：

1. **规划阶段**：智能体只允许只读 + 笔记写入工具，强制输出可拆解的执行计划并写入 `SHARED_TASK_NOTES.md`
2. **执行阶段**：按计划逐轮迭代，每轮必须运行验证命令、记录结果、接力文档只追加不覆盖
3. **归档阶段**：清理临时文件、归档日志、生成任务元信息索引

三阶段通过 `PLANNING_COMPLETE` / `MISSION_COMPLETE` / `ARCHIVE_COMPLETE` 信号驱动，**`MISSION_COMPLETE` 必须连续 3 次输出** 才真正结束循环（防止误判提前完成）。

## 功能特性

- ♾️ 输入区工具栏新增「AutoLoop」按钮，一键弹出配置卡
- ⚙️ 配置卡：填任务描述 + 调整循环上限（迭代次数 / token 上限 / 时长上限 / 完成阈值）
- ▶️ 运行卡：覆盖对话区，实时显示当前轮次 / token 消耗 / 累计时长 / 当前阶段
- 🛑 运行中可手动停止 / 归档结束
- 🔁 Worker 自建 `ConversationCore` 执行栈，不依赖主程序 UIEngine 实例
- 🔌 全部对话能力经 UI context services 注入（`main_widget._build_ui_services`），与主程序结构松耦合

## 迁移来源

本插件从 DriFox 主程序内置对话引擎 **整体迁移**而来。源路径：

```
DriFox/app/core/engines/auto_loop/
```

迁移到独立插件目录 `plugins/autoloop/`，目的是让对话引擎本身也可以作为用户插件分发、独立迭代。代码结构与运行行为保持一致：

| 模块 | 职责 |
|------|------|
| `autoloop_core/config.py` | `AutoLoopConfig` 数据类（迭代/token/时长上限 + 完成信号/任务笔记路径等） |
| `autoloop_core/engine.py` | `AutoLoopEngine` 状态机（纯逻辑，无 Qt） |
| `autoloop_core/prompt_composer.py` | 三阶段提示词模板（规划/执行/归档） |
| `autoloop_core/adapter.py` | 线程同步对话适配器（`threading.Event` 等待 Worker 完成） |
| `autoloop_core/worker.py` | `AutoLoopWorker`（QThread 主循环） |
| `ui/cards.py` | 配置卡 + 运行卡（full 覆盖层） |
| `ui/controller.py` | Worker 生命周期 / 信号接线 / 多窗口会话管理 |
| `ui/__init__.py` | `register_ui`：注册两张浮动卡 + 输入区按钮 |
| `agents/auto_loop.md` | `@auto_loop` 智能体定义（三阶段规则 + 接力文档格式 + 验证策略） |

## 架构

```
plugins/autoloop/
├── .drifox-plugin/plugin.json     # manifest（ui + agents）
├── __init__.py                    # 标记为 Python 包
├── agents/auto_loop.md            # @auto_loop 智能体定义
├── icons/                         # 工具栏按钮图标（深 / 浅）
├── autoloop_core/                 # 核心逻辑（插件根注入 sys.path 自包含）
│   ├── config.py
│   ├── engine.py
│   ├── prompt_composer.py
│   ├── adapter.py
│   ├── worker.py
│   └── __init__.py
└── ui/
    ├── __init__.py                # register_ui
    ├── cards.py                   # 配置卡 + 运行卡
    └── controller.py              # Worker 生命周期
```

## 与主程序的边界

卡片从当前窗口的能力池获取运行服务。

| 能力 | 用途 |
|---|---|
| `engine.stack` / `model.config` / `tool.execute` / `agent.read` | 创建配置并驱动独立对话执行栈 |
| `model.schema` | 获取自动循环可用的工具 |
| `workdir.write` / `workdir.read` | 切换项目目录并在结束后还原 |
| `ui.exclusive` | 运行期间独占输入 |
| `session.write` | 结束后把消息并入当前会话 |
| `ui.card.show` / `ui.card.hide` | 切换配置卡与运行卡，状态反馈保留在卡片内 |

## 使用方法

1. 在输入区点击工具栏 **♾** 按钮（或输入 `/autoloop:config`）
2. 弹出配置卡：填任务描述、调整循环上限
3. 点击「开始」→ 全屏切换到运行卡，显示进度（轮次 / token / 时长 / 阶段）
4. 运行中可点「停止」随时终止，归档时点「归档」收尾
5. 全局单会话：任一时刻仅一个 AutoLoop 循环在跑

## 依赖与运行要求

> **本插件为「主程序配套型」插件**，需要 DriFox 主程序提供 UI context services 与对话栈接口才能完整运行。

| 依赖 | 说明 |
|------|------|
| DriFox ≥ 0.5.0 | 主程序需支持 `UIPluginRegistry.load_plugin` + `main_widget._build_ui_services` 注入约定 |
| PyQt5 | UI 控件 |
| loguru | 日志 |
| watchfiles | 热重载 |

执行栈构建经主程序 services `conversation_stack()` 入口注入（EP2 契约：`app/plugins/contracts/conversation_stack.py`），`worker.py` 不再模块级 deep import `ConversationCore`/`ConversationExecutor`（仅 config 家族与 fallback 兼容路径保留少量延迟 import）。主程序需 ≥ 0.5.0 且提供该服务键。

## 热重载

- `ui/` / `autoloop_core/` 文件改动 → `watchfiles` 自动重载
- `register_ui` 入口显式清理 `sys.modules` 中的 `ui_plugin_autoloop.*` 与 `autoloop_core.*` 缓存，确保重新编译
- 运行中卸载插件 → `controller` 经卡片 `destroyed` 信号取消 worker 并收尾

## 智能体要点（`agents/auto_loop.md`）

- `mode: subagent` / `hidden: true`：不暴露给普通 `@` 切换，仅由 AutoLoop Worker 内部委派
- `steps: 100` + `permission: { "*": allow, "question/...": deny }`：禁用追问、todo 工具、子智能体委派，防止循环逃逸
- 三阶段规则（规划 / 执行 / 归档）与「接力文档 `SHARED_TASK_NOTES.md`」格式强制约束
- 每轮独立日志写入 `.autoloop/logs/round_XXX.md`，归档时同步到 `.autoloop/archive/latest/`

## 已知限制

- 全局单 AutoLoop 会话；多窗口也共享同一 worker 实例（按 `window_id` 隔离会话而非多实例）
- 规划阶段硬性禁用 `edit/bash/delete` 等修改工具（仅 `write` 写笔记 + 扫描工具），防止「规划时偷偷改代码」
- `MISSION_COMPLETE` 需连续 3 次输出才真正结束（防止智能体一次草率收尾）

## 安装

```bash
# Windows
xcopy plugins\autoloop %USERPROFILE%\.drifox\plugins\autoloop /E /I /Y
# Linux / macOS
cp -r plugins/autoloop ~/.drifox/plugins/autoloop
```

启动 DriFox，插件会被自动发现并加载（依赖主程序 UI services 与对话栈）。

## 许可证

MIT — 详见仓库根 LICENSE。

## Fox 运行时

自动循环通过宿主的 `engine.stack` 创建隔离执行栈。新版宿主默认使用 Fox，显式选择内置时下轮跟随切换。规划、执行和归档的工具范围与原先一致，交互工具继续由宿主过滤。循环内容不进入主对话学习库。旧版宿主可继续使用原执行栈。
