# 暗潮模组开发技能集

> Warhammer 40,000: Darktide 模组开发技能集，11 个技能覆盖从脚手架到线上诊断的完整链路。搬自 [deluxghost/darktide-skills](https://github.com/deluxghost/darktide-skills)（MIT）。

技能正文为英文原文，保留上游表述以便对照与后续同步；技能之间用 `darktide-skills:<name>` 命名空间互相引用。

## DriFox 快速命令

`/darktide-help --task=本地化 查找设置页中字幕开关的中文词条`

按当前任务定位暗潮模组脚手架、日志或本地化。输入 `--task=` 可选诊断、脚手架、本地化、界面，也可以直接描述需求。示例中的素材、文件名和链接可替换为自己的内容。

## 技能一览

| 技能 | 用途 |
|---|---|
| `darktide-modding` | DML/DMF 框架、加载顺序、hook、模组生命周期、游戏内重载 |
| `darktide-create-mod` | 从内置模板生成模组脚手架（`.mod` / `info.json` / Lua 入口） |
| `darktide-ui` | 游戏原生 Lua 界面：布局、渲染、输入与集合、生命周期集成 |
| `darktide-networking` | 联机模型、玩家角色、同步消息、后端 HTTP/gRPC 服务 |
| `darktide-diagnosis` | 从日志、运行时观察与源码定位崩溃、卡死、掉线、性能问题 |
| `darktide-dt-cli` | 在运行中的游戏里执行 Lua、读取并跟踪日志 |
| `darktide-source-search` | 获取并检索游戏 Lua 源码 |
| `darktide-localization-search` | 检索本地化文本与 key（建索引 + SQL 查询） |
| `darktide-extract-resources` | 从 bundle 提取资源，转换 DDS/OGG/JSON |
| `darktide-custom-assets` | 制作自定义模型/贴图/动画并在模组中加载 |
| `darktide-launch-game` | 绕过 Fatshark 启动器直接启动游戏，或隐藏/显示窗口 |

## 使用前提

- 游戏本体（Steam 或 Xbox App / PC Game Pass）
- 模组开发需 [Darktide Mod Loader](https://github.com/Darktide-Mod-Framework/Darktide-Mod-Loader) 与 [Darktide Mod Framework](https://github.com/Darktide-Mod-Framework/Darktide-Mod-Framework)
- `darktide-dt-cli` 依赖 [LuaExec](https://www.nexusmods.com/warhammer40kdarktide/mods/1016) 附带的 `dt-cli.exe`
- `darktide-extract-resources` 依赖 `limn` 等外部工具，详见技能内 `references/tools.md`
- 脚本提供 PowerShell 与 Python 两份实现，Windows 下可直接运行

## 目录

```
darktide-skills/
├── .drifox-plugin/plugin.json
├── skills/                 # 11 个技能
│   └── darktide-*/
│       ├── SKILL.md
│       ├── references/     # 按需加载的细节文档
│       ├── scripts/        # PowerShell + Python 脚本
│       └── assets/         # 模组模板
├── icon.svg / icon_dark.svg
└── LICENSE
```

## 来源与许可

- 上游：<https://github.com/deluxghost/darktide-skills>
- 许可：MIT，见 [LICENSE](LICENSE)
- 改动：合并为单插件、移除每个技能目录内重复的 LICENSE 与 `agents/openai.yaml`（OpenAI Codex 专用元数据，DriFox 不读）、技能交叉引用改为 `darktide-skills:<name>` 命名空间
