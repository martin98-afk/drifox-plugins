# DriFox 插件生态

[![License: GPL-3.0-or-later](https://img.shields.io/badge/license-GPL--3.0--or--later-blue.svg)](LICENSE)

本仓库收录 DriFox 插件。按用途浏览[完整插件索引](plugins/README.md)，点击名称即可查看每个插件的使用说明、依赖与配置。

## 快速开始

### 安装一个插件到 DriFox

打开 DriFox 的插件市场，搜索插件名称并安装。市场会根据平台选择发布包。安装完成后，在插件管理页确认启用状态。需要 API Key 或外部程序的插件在各自的 README 中列出配置步骤。

本地开发时，将完整插件目录复制到当前实例的数据目录下。例如，从 DriFox 源码目录启动时，示例插件的清单应位于 `.drifox/plugins/example-plugin/.drifox-plugin/plugin.json`。打包版、macOS 和自定义数据目录见[插件发现与加载](docs/plugin-registry.md)。

### 从哪里找实现

| 要找的内容 | 入口 |
|---|---|
| 命令、智能体、技能、主题、钩子、工具的目录示例 | [example-plugin](plugins/example-plugin/) |
| 设置卡布局与自动表单 | [设置卡规范](docs/settings-card.md) |
| 清单字段与组件开关 | [插件清单](docs/plugin-manifest.md) |
| 随包分发可执行运行时（git/python 等） | [运行环境插件](docs/runtime-plugins.md) |
| 宿主内置组件实现 | DriFox 主仓库的 `plugins/system-tools/`、`plugins/system-agents/`、`plugins/system-commands/` 等目录 |
| 市场数据与发布工具 | [市场清单](marketplace.json)、[构建脚本](tools/build_plugin_tarballs.py) |

### 开发一个新插件

1. 阅读 [docs/plugin-development.md](docs/plugin-development.md)
2. 复制 `plugins/example-plugin/` 作为起点
3. 修改 manifest (`plugins/<your-plugin>/.drifox-plugin/plugin.json`)，按需启用组件
4. 实现 tools / commands / agents / skills / themes / hooks / mcp / lsp / ui
5. 跑校验脚本：`python tools/validate_plugins.py`
6. 更新插件索引：`python tools/generate_marketplace.py --plugin-index`，市场发布流程见下文
7. 提交 PR

## 校验

```bash
# 需要 Python 3.10+ 和 jsonschema（pip install jsonschema）
python tools/validate_plugins.py
```

校验脚本会检查：

- 每个 `plugins/*/.drifox-plugin/plugin.json` 符合 [JSON Schema](schemas/plugin.schema.json)
- 启用的组件（tools/commands/agents/skills/themes/hooks/mcp/lsp/ui/providers）对应资源存在
- 钩子 Python 文件能通过 `ast.parse` 语法检查
- 插件根目录的 `.mcp.json` / `.lsp.json` 是合法 JSON
- 主题 yaml 文件可读，清单声明的图标文件存在
- agent frontmatter 关键字段合法
- ui 插件 `ui/__init__.py` 必须定义 `register_ui(registry)` 顶层函数
- `dependencies` 中引用的插件存在
- `marketplace.json` 与各 `plugin.json` 关键字段一致

## CI / CD

仓库自带 GitHub Actions 工作流（`.github/workflows/validate.yml`），在 PR 与 push main 时自动跑校验。**marketplace.json 的同步已实现全自动**：

1. **检测**：CI 跑 `generate_marketplace.py --check`，发现 `plugin.json` 与 `marketplace.json` 不一致时该 step 失败
2. **自动修复**：`auto-fix-marketplace` job 触发，重新生成 `marketplace.json` 并自动 commit / push：
   - **PR 场景**：push 回 PR head 分支
   - **push main 场景**：push 回 main，保证 main 始终 green
3. **防循环**：bot commit 携带 `[skip ci]`，GitHub Actions 原生跳过整个 workflow
4. **其他失败**：如果失败原因不是 marketplace 漂移（例如 schema / hooks 语法 / 链接断链），CI 会在 PR 留 comment（PR 场景）或让 job 失败（main 场景），不会自动 commit

> 开发者新增 / 修改插件后**无需手动跑 `generate_marketplace.py`**，CI 会自动帮你补上。

### tarball 发布（自动）

`.github/workflows/release-plugins.yml` 在 push 到 main 且改动涉及 `plugins/**` 或构建脚本时自动构建并发布单插件 tarball：

1. **检测**：`tools/detect_plugin_changes.py` 扫描 `plugins/*/.drifox-plugin/plugin.json`（真源是清单目录，不是 `marketplace.json`），挑出「版本从未发布过」或「版本与已发布 tarball 不一致」的插件。**新插件首次推送同样自动发布**，无需人工跑 build + publish
2. **构建**：`tools/build_plugin_tarballs.py --deps-source pip --strict-deps` 按平台拉取依赖并打包。三个平台都成功拉取且纯 Python 文件路径与内容一致，且没有平台专属依赖时，才合并为通用包
3. **冒烟门禁**：每个包构建完立即过 `tools/smoke_check_tarball.py`，未通过的包**不进索引、不发布**（宁可不发也不发残缺包）
4. **发布**：`tools/publish_plugin_tarballs.py` 上传到 GitHub Releases，同名包的 SHA-256 一致时跳过，内容不同时发布失败。工作流随后重新生成 `marketplace.json` 并推送到 `main`。

在 `pyside6` 上，普通 push 只同步源码。该分支的市场清单为经过适配的插件使用 `pyside6` 源码，源码一致的插件可复用主分支发布包。手动运行发布工作流前需先隔离 Release 标签、下载地址和清单写回分支。两个分支当前共用 `plugin-<插件名>-v<版本>` 标签。

冒烟检查项：依赖子模块存在性（AST 级）、平台归属（`.so`/`.pyd` 平台标签）、ABI 匹配（`cpython-3XX` 必须等于目标运行时）、包完整性。

> **不会触发发布的情况**：清单版本号未变。semver 是人的决定，CI 不替人猜——改了代码或依赖但忘了升版本，不会自动重发。这是刻意的。
>
> **静态校验的边界**：`.so` 文件名不含 CPU 架构（mac arm64 与 x86_64 同名），架构错配无法静态判定；也不做真实 import（跨平台产物可能含构建机无法加载的二进制，插件代码还依赖宿主模块）。

## marketplace.json 生成

`marketplace.json` 是插件市场清单，由脚本自动生成，**请勿手动编辑**：

```bash
# 从所有 plugin.json 汇总生成
python tools/generate_marketplace.py

# 检查 marketplace.json 是否与实际一致（CI 用）
python tools/generate_marketplace.py --check
```

`--check` 比对每个条目的生成字段，包括平台、宿主版本、安装来源和依赖。修改插件用途、组件或增删插件后，用 `python tools/generate_marketplace.py --plugin-index` 更新可浏览索引，用 `--plugin-index --check` 检查索引。市场发布包由发布流程上传后同步。

## 插件下载量统计

`marketplace.json` 中每个插件可含 `downloads` 字段（累计安装次数），统计链路全自动：

1. **客户端上报**：DriFox 客户端安装/更新插件成功后，后台线程向计数服务 `GET /hit/drifox-plugins-{插件名}` 计数 +1（尽力而为，失败不影响安装）
2. **定时拉取**：GitHub Actions（`.github/workflows/update-downloads.yml`，每 6 小时）运行 `python tools/fetch_downloads.py`，从计数服务读取各插件计数，缓存到 `downloads_cache.json`
3. **回写市场**：同一 workflow 再运行 `generate_marketplace.py`，把计数注入 `marketplace.json` 的 `downloads` 字段并自动提交
4. **客户端展示**：插件卡片与详情面板显示 `⬇ N`

本地手动更新统计：

```bash
python tools/fetch_downloads.py          # 拉取计数并更新 downloads_cache.json
python tools/fetch_downloads.py --check  # 仅检查计数服务可达性
python tools/generate_marketplace.py     # 重新生成 marketplace.json（注入 downloads）
```

> **计数服务**：经典 countapi.xyz 已不稳定，当前使用其开源替代 CountAPI（`countapi.mileshilliard.com`，免注册无鉴权）。服务地址与 key 命名规则在 `tools/downloads_stats.py` 与客户端 `installer.py` 中保持一致，切换服务时需同步修改两侧。
> **防刷说明**：计数服务无鉴权，计数可被伪造 URL 刷高；如需精确统计可换用带鉴权的自建服务（如 Cloudflare Worker + KV）。

## 贡献

欢迎通过 Issue 和 PR 贡献新插件或改进现有插件。详见 [CONTRIBUTING.md](CONTRIBUTING.md)。

## 许可证

本仓库整体采用 [GPL-3.0-or-later](LICENSE)。各插件可在自己的 `plugin.json` 中声明不同的 `license` 字段（system 插件声明的是 `MIT`）。
