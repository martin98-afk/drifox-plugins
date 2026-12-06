# 插件发现与加载

DriFox 的插件市场负责下载安装包。开发时也可以手动安装，将插件目录放在当前实例数据目录的 `plugins/` 下，使 `plugins/<name>/.drifox-plugin/plugin.json` 可读。

## 找到当前实例的插件目录

| 启动方式 | 用户插件目录 |
|---|---|
| 设置了 `DRIFOX_DATA_DIR` | `<DRIFOX_DATA_DIR>/plugins/`，优先于下列默认值 |
| 从源码启动 | 相对于启动工作目录的 `.drifox/plugins/` |
| Windows 或 Linux 打包版 | `~/.drifox/plugins/` |
| macOS 应用 | `~/Library/Application Support/Drifox/.drifox/plugins/` |

例如从主仓库启动开发版，应将示例插件复制到主仓库的 `.drifox/plugins/example-plugin/`。含平台依赖的插件优先使用市场发布包。

## 发现与启用

宿主的 `PluginManager` 合并内置插件、兼容的 Claude 插件和当前实例的用户插件。用户插件与其他来源同名时，覆盖行为由宿主的用户插件覆盖设置控制。安全模式仅加载内置插件。

DriFox 优先读取 `.drifox-plugin/plugin.json`，也兼容 `.claude-plugin/plugin.json`。宿主对部分字段类型错误给出警告并使用缺省值。向本仓库贡献插件时，请使用 DriFox 清单并通过仓库的严格校验。

插件管理页可查看发现结果与启用状态。找不到手动安装的插件时，先确认当前实例的数据目录、解压后的目录层级和清单文件名，再重新扫描或重启 DriFox。已发现但功能不可用时，检查启用状态、平台要求、最低宿主版本以及插件 README 中列出的依赖和凭据。
