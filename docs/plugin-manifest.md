# 插件 manifest

`plugin.json` 是插件的「身份证」，是 DriFox 识别与加载插件的唯一入口。

## 位置

```
<plugin-name>/
└── .drifox-plugin/
    └── plugin.json
```

路径**必须**是 `<plugin-name>/.drifox-plugin/plugin.json`，**不能**换名。

## 必填字段

| 字段 | 类型 | 说明 |
|------|------|------|
| `name` | string | 插件名，必须与目录名一致，小写 kebab-case |
| `description` | string | 一句话说明插件功能（不超过 200 字） |
| `version` | string | 语义化版本（SemVer 2.0） |
| `components` | object | 启用的组件清单（至少启用一个） |

## 选填字段

| 字段 | 类型 | 说明 |
|------|------|------|
| `author` | object \| string | 作者信息，object 形如 `{"name": "x", "email": "x@y.z"}` |
| `homepage` | string (URI) | 插件主页 |
| `repository` | string (URI) | 源码仓库 |
| `license` | string | SPDX 标识符，默认 `GPL-3.0-or-later` |
| `type` | enum | `user`（用户插件，默认） \| `system`（系统级，受信任） |
| `keywords` | string[] | 检索关键词 |
| `drifox` | object | 兼容性声明，见下 |
| `dependencies` | object | 插件间依赖，见下 |
| `module_prefixes` | string[] | 自有共享顶层模块命名空间，见下 |

### `module_prefixes` 模块命名空间

插件把自己的目录注入 `sys.path`、以顶层名 import 自有包时（如 `biliscroll_core.*`），
这些模块会以共享名字滞留在 `sys.modules`，宿主热重载不知道它们属于谁，旧代码会
一直活到进程重启——这就是热重载盲区。声明后宿主在热重载/卸载时统一摘除：

```json
"module_prefixes": ["biliscroll_core"]
```

- 每项须为合法 Python 标识符（可含点分层级，如 `"foo.bar"`）
- 首段对应的包/模块必须真实存在于插件根或 `deps/` 下
- 同时是 AST 安全网的放行清单：未声明时，插件代码手动写 `sys.modules` 会被拒载
- 注意：插件目录名含连字符等非标识符字符时（如 `bili-scroll`），宿主不会按目录名
  隐式声明，共享顶层包必须显式声明在这单

### `components` 子字段（10 个 flag）

```json
"components": {
  "tools": true,       // tools/*.py → 内置工具（含 register(registry)）
  "commands": true,    // commands/<name>.md → 斜杠命令
  "agents": true,      // agents/<name>.md → @<name> 智能体
  "skills": true,      // skills/<name>/SKILL.md → AI 技能
  "themes": true,      // themes/<name>/*.yaml → 主题方案
  "hooks": true,       // hooks/hooks.json + <plugin>_hook.py
  "mcp": true,         // .mcp.json → MCP 服务器
  "lsp": true,         // .lsp.json → LSP 语言服务器
  "ui": true,          // ui/__init__.py → 浮动卡片 / 内容块渲染器 / 消息元素工厂
  "providers": true    // providers/*.py → AI 服务商定义（含 register(registry)）
}
```

启用 `true` 的组件必须有对应目录/文件（详见 [architecture.md](architecture.md) 的目录约定）。

| flag | 必需资源 | 详见 |
|------|---------|------|
| `tools` | `tools/*.py`（含 `register(registry)`） | [architecture.md](architecture.md#工具组件) |
| `commands` | `commands/*.md` | [commands.md](commands.md) |
| `agents` | `agents/*.md` | [agents.md](agents.md) |
| `skills` | `skills/<name>/SKILL.md` | [skills.md](skills.md) |
| `themes` | `themes/<name>/*.yaml` | [themes.md](themes.md) |
| `hooks` | `hooks/hooks.json` + `hooks/<plugin>_hook.py` | [hooks.md](hooks.md) |
| `mcp` | `.mcp.json`（插件根） | [mcp.md](mcp.md) |
| `lsp` | `.lsp.json`（插件根） | [lsp.md](lsp.md) |
| `ui` | `ui/__init__.py`（含 `register_ui(registry)`） + widget 模块 | [architecture.md](architecture.md#ui-组件) |
| `providers` | `providers/*.py`（含 `register(registry)`） + `providers/icons/`、`providers/icons_light/` | 服务商插件化（DriFox ProviderWatcher） |

### `drifox` 兼容性

```json
"drifox": {
  "min_version": "0.5.0",
  "max_version": "1.x",
  "events": [
    "SessionStart",
    "PostToolUse"
  ]
}
```

### `dependencies` 依赖

```json
"dependencies": {
  "evolver": ">=1.0.0",
  "code-review": "^2.1.0"
}
```

`dependencies.pip`（保留 key）声明需要随包分发的 pip 依赖，值为 `default` 与平台 key
（`win32`/`linux`/`darwin`）下的规格字符串或数组。这类依赖由构建期 `pip download`
拉取到 `deps/<platform>/`，**与运行环境二进制是两条独立通道**。

### `deps` 运行环境二进制

插件需要随包分发**可执行文件**（解释器、命令行工具、动态库闭包）时用 `deps.prepare`：

```json
"deps": {
  "prepare": {
    "win32":  { "script": "opsprep/win_minigit.py" },
    "linux":  { "script": "opsprep/unix_system.py" },
    "darwin": { "script": "opsprep/unix_system.py" }
  }
}
```

构建期 `tools/prepare_deps.py` 读这段声明，在**对应平台的 runner** 上执行脚本：

```
python <plugin>/<script> --platform <win32|linux|darwin> --dest <plugin>/deps/<platform> [--check]
```

约定：

- `--dest` 是唯一输出目录，产物落 `plugins/<name>/deps/<platform>/`，被 `.gitignore`
  的 `plugins/*/deps/` 规则忽略，**绝不入库**
- `--check` 用于幂等判断：已就绪时以 0 退出即可跳过重下
- 脚本退出码有语义：非 0 在 CI 里直接失败，`--strict-deps` 下不会被忽略
- 三平台必须齐备，缺任一平台该插件就不出包

参考实现：`plugins/git-runtime/`（Windows 裁剪 MinGit、Unix 从 runner 自带 git 拷闭包）、
`plugins/python-runtime/`（python-build-standalone + uv）。

⚠️ 在 windows-latest 上写准备脚本的三个必踩坑：

1. 默认 shell 是 **PowerShell**，workflow 里的命令不能写 bash 的反斜杠续行
2. `sys.stdout.encoding` 是 **cp1252**，脚本入口必须
   `sys.stdout.reconfigure(encoding="utf-8", errors="replace")`，否则第一处中文
   `print` 就抛 `UnicodeEncodeError`，而 Traceback 只指向那行 print，极难定位
3. `api-ms-win-*` / `ext-ms-win-*` 是 API Set 虚拟名，磁盘上没有实体文件，做 DLL
   依赖闭包时必须当系统库排除

完整指南见 [`docs/runtime-plugins.md`](runtime-plugins.md)。

## 完整示例

参考 [`evolver` 的 plugin.json](../plugins/evolver/.drifox-plugin/plugin.json)：

```json
{
    "name": "evolver",
    "description": "Evolver 自进化引擎集成插件 — 基于 GEP 协议的 AI Agent 进化能力。",
    "version": "1.0.0",
    "author": { "name": "EvoMap" },
    "homepage": "https://evomap.ai",
    "license": "GPL-3.0-or-later",
    "type": "user",
    "components": {
        "commands": true,
        "hooks": true,
        "skills": true
    }
}
```

另一个参考：system 插件（不在本仓库）的 7 个 flag 全部启用，type 为 `system`，license 为 `MIT`。

## JSON Schema

所有合法 manifest 都必须通过 [`schemas/plugin.schema.json`](../schemas/plugin.schema.json) 校验。

运行 `python tools/validate_plugins.py` 验证。

## 校验规则

- `name` 必须 `^[a-z][a-z0-9-]{1,63}$`
- `version` 必须符合 SemVer `^\d+\.\d+\.\d+(-[a-z0-9.-]+)?$`
- `components.*` 启用时，对应目录/文件必须存在
- `dependencies.*` 中被引用的插件也必须存在
- `module_prefixes.*` 每段须为合法标识符，且首段在插件根/deps/ 下真实存在

## 进程隔离 UI

支持该协议的 DriFox 宿主读取 `ui_process` 后只加载 UI 组件。不要在同一插件中还声明工具、服务或需要宿主实例的回调。多组件插件应先拆分入口并明确跨进程数据协议，否则这些入口不会加载。独立窗口、浮动卡片和欢迎页的 ID 必须与 `register_ui` 的登记严格对应，合计最多 16 个。

```json
{
  "components": {"ui": true},
  "ui_process": {
    "lazy": true,
    "cards": [{"id": "sample", "title": "示例", "container": "bottom"}],
    "tabs": [{"id": "sample-home", "title": "首页"}]
  }
}
```

- `lazy` 为真时在首次显示或请求渲染时创建子进程。宿主只复制 `ui/`，同插件代码使用相对导入，公共控件从 `drifox_zero.sdk` 获取。不要从临时快照的父目录推算用户数据路径。
- 窗口和卡片只支持本地 QWidget、像素和基本输入。可选的 `LIVE_SCHEMA`、`dump_live()` 和 `restore_live(version, data)` 用于传递 JSON 状态，恢复成功必须返回 `True`。参考 `plugins/game2048/ui/game2048_card.py`。其余未实现迁移的视图换代时会重建。
- 欢迎页使用 `register_welcome_tab`，只接收 `is_dark`，输出不得超过 512 KiB。渲染完成后宿主通知正在显示该页的窗口刷新。不要依赖宿主窗口、模型或会话对象。
- 旧宿主可能忽略声明。安装前确认宿主支持相应协议。子进程负责崩溃隔离，不限制文件访问或网络。对必须隔离的环境，在支持该开关的宿主启动前配置 `DRIFOX_REQUIRE_ISOLATED_UI=1`。未隔离的第三方 UI 将被拒绝，其他组件不受该开关保护。

可在 DriFox 主仓库运行以下命令，扫描清单并测试指定插件。只对可信工作区执行加载测试。

```bash
QT_QPA_PLATFORM=offscreen .venv/bin/python -m tools.verify_marketplace_isolation "$COMMUNITY" --artifacts /tmp/community-ui --cards game2048 breakout snake tetris memory-match minesweeper solitaire calendar sky-glide context-stats
```
