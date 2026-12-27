# DriFox Zero 插件适配清单

本批从 283 个在架插件中找出 73 个直接导入旧 `app.*` 的插件。`hashline-edit` 停止维护，其余 72 个迁移或修复，完整名单见下表。另有两个只提供请求示例的生成命令下架，具体差异见[归档说明](../archive/README.md)。

## 如何复查

在本仓库根目录执行，`HOST` 指向当前 DriFox 主仓库，使用宿主开发虚拟环境。

```bash
HOST=/path/to/DriFox
"$HOST/.venv/bin/python" tools/audit_zero.py --host "$HOST"
"$HOST/.venv/bin/python" tools/generate_marketplace.py --plugin-index --check
```

检查器调用宿主的 `check_plugin`，将清单警告列入失败。它解析 Python 语法树并逐项检查 SDK 导出，拒绝宿主私有导入、旧 `services` 字典、`pool.legacy`、旧网关目录及旧平台接口。检查器不执行社区代码。技能、独立脚本、依赖、示例和测试不计入运行代码。静态检查不能覆盖动态生成的程序、设备驱动和外部账号。

## 检查结果

- 本批提交包含 280 个在架插件。检查 688 个运行文件，82 个插件使用了 100 个公开 SDK 符号，198 个没有直接导入宿主。清单与导入检查均无错误或警告。
- 228 份清单补写 `capabilities: []`，其中 227 份原来沿用隐式授权。44 个插件明确列出所需能力，236 个声明空列表。此字段控制能力池，同进程代码仍受运行环境的文件和网络权限约束。
- 受管更新增加权限时可能需要重新确认授权。网关由 `services` 组件加载。升级时检查 IM 服务、插件和平台开关是否启用，原有配置仍按插件名和字段名读取。
- 本地严格打包和冒烟检查覆盖 264 个通用包及 16 个 macOS 包。其他平台的依赖包、真实扫码和外部网络仍需相应环境验证。

## 影响行为的修复

| 入口 | 处理 |
| --- | --- |
| 目标模式 | 宿主按工具的注册来源核验会话授权。命令、预算和续跑恢复接收会话事件，撤掉读取权限后停止监听 |
| AutoLoop、任务看板 | 使用宿主执行栈，无法取得执行栈时报告不可用，保留工具限制 |
| 主动搭话 | 查询会话活动，发送时校验会话 ID，切换会话后不把别处的回复算入冷却时间 |
| 电脑控制 | UI 向能力池发布 `service.computer-use:progress`，仅公开 `post`，卸载时撤销 |
| 智能伙伴、项目信息看板、像素团队工作室 | 使用 SDK 配置表单，修复采集线程生命周期和窄窗布局，按卡片上下文识别切换标签页 |
| 子智能体编排、JSONL 存储、视觉代理、看屏幕 | 逐项声明配置读取、写入或子代理调用，按插件自身权限获取 |
| 自进化工具、工具定位 | 更新生成模板与隔离验证，工具发现识别被关闭的组件 |
| CodeBuddy 国际版、Discord、飞书 | 模型限额回写到当前加载的定义，修复私聊通道判断和缺失类型 |
| WebDAV 备份 | 恢复后通过宿主请求重启，失败时保留当前进程 |
| 成果展示 | 提供内置显式文件列表展示之外的目录批量收集，避免重复路径和为统计剩余数量扫描全部子目录 |

## 最后一批迁移

下列 16 个插件的 57 处旧导入均已移除。清单使用 API 2，最低宿主为 0.8.0。插件回调读取 `ctx["capabilities"]`，长期服务通过 `pool.inject` 获取当前加载实例的依赖。

| 插件 | 保留的功能与新入口 |
| --- | --- |
| `autoloop` | 通过 `engine.stack` 跟随默认运行时，配置卡与运行卡按窗口切换 |
| `bili-scroll` | 扫码弹窗用 `ui.post` 回到主线程，卸载时关闭弹窗 |
| `chinese-chess` | 自有设置信号同步棋盘，配置由能力池读写 |
| `computer-use` | `plugin.tools.manage` 核对工具是否注册，设置页切换自身组件，进度服务随插件撤销 |
| `cron-tasks` | 读取智能体提示词，用窗口和托盘通知。IM 会话、平台与发送分别授权 |
| `file-designer` | 工具通过 `ui.card.show` 在所属窗口展开预览并投递路径，重复打开不会收起 |
| `gateway-dingtalk`、`gateway-feishu`、`gateway-qq`、`gateway-wechat` | 保留扫码设置页和启停。批量保存凭据只触发一次重建，`platform.status` 只读本插件状态 |
| `magpie` | 使用本插件的配置能力保存与重置设置 |
| `meeting-notes` | 自填凭据和宿主实例仍可用。启用复用时调用 `service.voice-input:transcribe`，提交音频并接收转写和说话人分段，凭据留在语音听写插件 |
| `project-dashboard` | `project.roots` 优先当前项目，`ui.welcome.refresh` 仅刷新当前展示的本插件欢迎页 |
| `self-evolver` | 通过 `log.routes` 取得子系统名称，生成脚本和子进程校验使用公开 SDK |
| `speak-up` | 自管字段显式声明，保留会话忙闲和冷却判断 |
| `webdav-backup` | 保留增量备份选项，配置读写不再自行解析宿主存储 |

同批联动更新 `voice-input`、`taskboard`、`group-channel`、`quick-screenshot` 和另外四个网关 `gateway-discord`、`gateway-slack`、`gateway-telegram`、`gateway-wecom`。八个平台均通过 `service.system-im:register_platform` 注册，停用 IM 后撤销，恢复后重新绑定。飞书、Discord 和 Telegram 通过可选的 `service.system-im:capture_group` 留存群消息。

## 本批有旧导入的 72 个保留插件

最低宿主版本为 0.8.0。表中最后一列按改动前的静态导入语句计数，同一条语句可包含多个符号。

| 插件 | 本批版本 | 原有旧导入数 |
| --- | --- | ---: |
| `autoloop` | 1.2.1 | 21 |
| `biaoqingbao` | 0.3.2 | 2 |
| `bili-scroll` | 0.5.14 | 21 |
| `blender` | 1.0.1 | 1 |
| `chat-companion` | 0.6.0 | 1 |
| `chinese-chess` | 0.4.8 | 11 |
| `codebuddy-intl` | 0.5.4 | 3 |
| `codegraph-tools` | 1.0.2 | 2 |
| `codex-acp` | 0.2.1 | 1 |
| `command-code` | 0.2.1 | 1 |
| `computer-use` | 0.2.3 | 9 |
| `context-insight` | 1.2.0 | 2 |
| `cron-tasks` | 0.5.14 | 23 |
| `diagnostics-pack` | 0.2.0 | 6 |
| `downloader` | 1.0.3 | 8 |
| `dsh-super-injector` | 1.0.2 | 3 |
| `ffmpeg-runtime` | 1.0.1 | 1 |
| `file-designer` | 0.7.6 | 11 |
| `gateway-dingtalk` | 1.6.5 | 15 |
| `gateway-discord` | 1.6.3 | 5 |
| `gateway-feishu` | 1.10.6 | 18 |
| `gateway-qq` | 1.6.5 | 16 |
| `gateway-slack` | 1.3.3 | 3 |
| `gateway-telegram` | 1.6.4 | 5 |
| `gateway-wechat` | 0.9.6 | 17 |
| `gateway-wecom` | 1.4.3 | 3 |
| `git-dashboard` | 0.1.6 | 1 |
| `git-panel` | 2.10.5 | 9 |
| `git-runtime` | 1.0.2 | 1 |
| `gongwen` | 1.0.2 | 1 |
| `grok-oauth` | 0.1.2 | 2 |
| `group-channel` | 0.3.5 | 5 |
| `ip-switcher` | 0.1.6 | 2 |
| `jimeng` | 1.2.2 | 2 |
| `jsonl-storage` | 0.2.1 | 2 |
| `linksapi` | 0.1.1 | 1 |
| `live-data` | 0.1.3 | 1 |
| `magpie` | 0.7.6 | 7 |
| `meeting-notes` | 0.4.8 | 16 |
| `mobile-remote` | 0.5.6 | 6 |
| `multimodal-providers` | 0.2.1 | 6 |
| `music-studio` | 1.4.6 | 2 |
| `node-runtime` | 1.0.2 | 1 |
| `notch-chat` | 0.1.4 | 4 |
| `notes` | 1.0.1 | 2 |
| `ollama` | 1.0.1 | 1 |
| `openai` | 1.0.1 | 1 |
| `openhanako-adapter` | 0.4.2 | 4 |
| `pixel-team-studio` | 0.5.0 | 15 |
| `ppt-deck` | 1.1.2 | 1 |
| `project-dashboard` | 0.2.8 | 2 |
| `prompt-enhancer` | 0.8.4 | 12 |
| `python-runtime` | 1.0.4 | 1 |
| `quick-screenshot` | 0.2.9 | 4 |
| `rjfw-provider` | 1.0.1 | 1 |
| `sag-wiki` | 2.0.1 | 1 |
| `see-now` | 0.2.2 | 2 |
| `self-evolver` | 0.10.3 | 20 |
| `showcase` | 1.0.2 | 1 |
| `speak-up` | 0.1.5 | 7 |
| `ssh-toolkit` | 0.4.9 | 7 |
| `taskboard` | 0.4.1 | 12 |
| `tencent-hunyuan` | 0.1.1 | 1 |
| `tool-locator` | 0.2.2 | 5 |
| `vision-proxy` | 0.2.6 | 7 |
| `voice-input` | 0.7.7 | 10 |
| `voice-reply` | 1.8.7 | 11 |
| `webdav-backup` | 0.8.8 | 10 |
| `win-powershell` | 1.0.10 | 1 |
| `workbuddy` | 1.4.7 | 7 |
| `workflow` | 0.2.2 | 10 |
| `yimoyiyang` | 1.2.1 | 4 |
