# Changelog

## Unreleased

### 棱镜 · Prism 1.0.3（2027-01-01）

- 修复热重载后欢迎页和会话消息列表被实色背景覆盖的问题。切换会话时重新识别滚动视口与消息列，保持壁纸和消息渐隐连续，停用时恢复原背景。

### 棱镜 · Prism 1.0.2（2027-01-01）

- 修复长对话滚动时输入框外出现的黑色方块。壁纸可以透过圆角周围的留白，消息仍会在输入框下方渐隐。

### 棱镜 · Prism 1.0.1（2027-01-01）

- 修复新对话静置 5 秒或使用静态背景时字符波纹冻结。壁纸暂停后，波纹按低频局部刷新，鼠标移出聊天区后也有起伏。
- 支持调节波纹的显示范围、强度、速度和半径。视频默认上限 20 fps，可在动效中调整。保留旧版开关偏好。

### 棱镜 · Prism 1.0.0（2027-01-01）

- 在 DriFox 现有 Qt 聊天窗口中加入极光动态壁纸、六幅风景、半透明消息气泡、输入框边光与像素伙伴。通过右上角棱镜或 Alt + Shift + P 调节，停用插件可恢复原界面。
- 支持本机图片与静音视频、深浅色偏好和失焦暂停。附带上游壁纸绘制源码、许可证及署名。

### 星际观测站 1.3.6（2027-01-01）

- 恢复聊天区左上角的悬浮按钮，聊天区变窄或变矮时自动收为星舰图标。保留侧栏「插件扩展」和 `/orion` 两个入口。

### Blender 建模 1.2.4（2027-01-01）

- `blender_build` 支持用 `code_file` 复用工作目录内已审阅的 Python 建模脚本，配合 `edits` 只传改动的几行。每次执行独立副本，保留原脚本和工程。
- 建模脚本报错且尚未生成工程时，返回可复用的脚本路径和重试方法。增量脚本提示继续传入原始模型。替换原文缺失或不唯一时会在启动前停止。

### Blender 建模 1.2.3（2027-01-01）

- 修复建模时模型多传 `formatsExtra: {}` 或 `profiles: null` 导致整段脚本无法执行的问题。自由建模、按尺寸装配和截面放样只忽略未声明的空占位，保留原始代码、视角、导出格式和有效的空数组。
- 未声明的非空字段会在启动前列出，提示原样保留建模代码并修正参数。正式字段及零件内部的参数仍按原规则校验。
- 同时请求多张预览时，缺少活动相机只跳过 `scene`，其余视角正常生成，结果会列出未生成的视角。单独请求原场景画面时仍会提示设置相机。

### Blender 建模 1.2.2（2027-01-01）

- 兼容部分主程序在安装后首轮把工具变更通知传给钩子的情况。仍会提示检查不可见的工具，拦截常见的重复安装和直接运行命令。
- 引导模型用建模工具给出的尺寸与路径交付，保留各版草稿。补充对用 Bash 删除默认目录下工程版本、用脚本解析 GLB 的检查。说明两项 MCP 服务的用途和默认连接方式，保留既有偏好。

### 语音输入 0.9.2（2027-01-01）

- macOS 26 及以上默认左键使用本机普通话识别，保留已手动关闭的选择与全部云端配置。本机识别失败不会自动上传。Windows 和较早的 macOS 继续使用云端服务。

### 语音输入 0.9.1（2027-01-01）

- 优化语音听写设置卡的深色对比和窄屏布局，保留展开按钮、获取 Key 链接及恢复默认入口。测试结果独占一行，随卡片宽度换行并支持选中复制。

### 语音输入 0.9.0（2027-01-01）

- macOS 26 及以上可右键麦克风使用系统本机普通话识别，或在设置中开启「本机识别」并检查运行环境。需要匹配的 Xcode 命令行工具和已安装的中文模型。独立开关保留原云端配置。
- 云端识别失败后支持用同一段录音切换到本机，手动切换后不会再上传。服务商报告余额不足时给出明确提示。详见[语音输入说明](plugins/voice-input/)。

### Blender 建模 1.2.1（2027-01-01）

- 安装后查不到 Blender 工具时，提示先到「能力管理 → 工具 → Blender 建模」检查工具组、单项和会话权限，避免误判为缺少引擎。钩子仅提供提示，不改开关和 MCP 偏好，不增加权限。

### 语音输入 0.8.0（2027-01-01）

- 听写浮窗显示倒计时、识别服务和等待时间，macOS 增加实时麦克风电平。识别期间可取消，失败后可在 60 秒内用原录音重试。拦截过短、损坏和数字静音录音。
- 回填绑定发起窗口和对话，草稿或光标变动后等待确认。取消、窗口销毁和插件卸载时释放录音设备，忽略迟到的结果。
- 连接测试与听写使用相同的服务响应校验，修正跟随实例默认模型、旧配置切换模型和设置写入失败时的回显。详见[语音输入说明](plugins/voice-input/)。

### DriFox 代码审查 1.3.0（2027-01-01）

- 使用支持进度回调的 DriFox 主程序时，私下审查和追问可逐段显示回复。阅读上文时保留滚动位置，点击报告中标出的已加载文件路径和行号可定位到差异。
- 差异加载中可以直接发送或取消。停止后立即恢复输入，迟到的回复不会影响下一轮。失败时保留问题与引用，区分余额、授权、超时、上下文和输出上限等原因。兼容旧版主程序，无新增权限。

### Blender 建模 1.2.0（2027-01-01）

- 普通建模主动查找插件工具，默认只查本机程序。增加自定义路径设置与用户目录便携版识别。缺少引擎时通过 DriFox 提问卡单次确认，拒绝、超时或 AI 代答均不下载。拦截建模对话中常见的命令行重复安装和脚本执行。
- 点名 MCP 或要操作已打开的 Blender 时，按需连接随包的 `blender-live`。通过本机 Python 标准库查询场景、读取物体、截取视口及执行经审阅的代码。原有上游连接器只使用本地缓存。
- 后台建模采用 Blender 离线模式。`blender_build` 可按名称核对部件表面接触，返回采样距离和方向。`df.touch` 可平移部件使其贴合，复查失败时恢复原位。用法和执行权限见[插件说明](plugins/blender/)。

### DriFox 代码审查 1.2.0（2027-01-01）

- 在支持 `service.integrations:github_review` 的主程序上复用「个人信息」中的 GitHub OAuth 登录。凭据保留在宿主。切换或退出账号后，旧审查页不能继续写入。
- 可以在空收件箱和账号菜单直接发起 GitHub 设备授权，复制验证码、取消、重试或退出独立账号。不会绑定云同步。保留个人令牌、GitHub CLI、访客浏览及 GitLab 原有连接方式。

### Blender 建模 1.1.1（2027-01-01）

- 板件和圆柱可直接按尺寸加工通孔、盲孔及四角孔，工程保留可调的布尔修改器。自由建模补充斜杆、螺旋曲线、任意方向钻孔与布尔运算。非闭合路径的管线焊接端盖，原始曲线仍可编辑。
- 改进居中定位、层高检查和错误反馈。模型可逐行提交 Python，减少多行代码换行错误。准备环境时自动跳过已确认过旧的本机 Blender，保留用户手动指定的路径。

### Blender 建模 1.1.0（2027-01-01）

- 新增 `/blender`，使用当前会话模型在后台建模。优先复用本机 Blender，缺少程序时可授权下载并校验官方便携版。普通建模无需打开窗口、安装 addon 或启动 MCP。
- 支持按尺寸装配、连续截面放样、空心容器、带纹理的材质和自定义 Blender Python。读取旧工程改版时另存新目录，交付多视角预览、尺寸和网格报告，可导出 GLB、STL、OBJ、FBX。
- 保留已有窗口的实时编辑，新增场景查询。执行 Python 前请核对代码和文件路径。用法和授权范围见 [插件说明](plugins/blender/)。

### DriFox 代码审查 1.1.0（2027-01-01）

- 私下审查与追问改为使用 DriFox 的 `model.complete`。默认跟随当前会话，也可在插件设置中单独选模型。移除 Codex 调用、可执行文件路径设置和临时补丁文件，不再依赖外部助手。
- 大补丁分批前显示预计调用次数。支持取消、部分结果提示和最近两轮审查问答。保留 `codex-review` 安装标识、原有命令和本地草稿。

### Codex 代码审查 1.0.1（2027-01-01）

- 修复较矮窗口里时间线图标覆盖私下审查输入框的问题。聊天抽屉随输入框高度调整，审查期间可以直接停止。关闭抽屉后任务完成只提示一次。

### Codex 代码审查 1.0.0（2027-01-01）

- 在 DriFox 侧栏或用 `/codex-review` 打开 GitHub PR 和 GitLab MR 收件箱、概览、活动与文件差异。
- 支持逐行和多行讨论、本地草稿、提交审查、应用建议、管理审查人和标签、合并及自动合并。提交前校验版本，GitLab 部分成功时保留剩余草稿。
- 可调用本机 Codex 私下复核选定差异。支持从已有本机 Git 对象补齐超过 3,000 个文件的 GitHub PR。使用范围和账号配置见 [插件说明](plugins/codex-review/)。

### IM 账号隔离（2026-12-31）

- gateway-wechat 0.10.1、gateway-slack 1.4.1、gateway-feishu 1.11.1、gateway-qq 1.6.10、gateway-dingtalk 1.6.10、gateway-wecom 1.4.7、gateway-discord 1.6.7、gateway-telegram 1.6.8。
- 新宿主可按机器人分开路由与回执。未标记账号的历史保留在桌面端，不自动归给新账号。微信更换登录凭据可能新建会话。

### IM 网关可靠性更新（2026-12-31）

- gateway-wechat 0.10.0 · 微信优先使用客户端消息 ID，缺失时使用平台消息 ID。轮询游标按登录凭据隔离，连续批次交给宿主后才原子保存。旧宿主等待处理完成后确认。升级首次使用会沿用原有游标。
- gateway-feishu 1.11.0 · 飞书核对卡片及纯文本回退的每一段回执。长回答超过 30000 字符时追加后续消息。新版帮助、会话、模型、角色及待补发列表支持按钮，群聊按钮沿用群聊会话。重连前的旧卡片请先重新输入命令。
- gateway-qq 1.6.9 · QQ 发送分片前预留序号，失败后不重复已用序号。最终流前缀不匹配时回退普通消息，长正文透传实际发送结果。状态查询不再结束生成中的流。
- gateway-dingtalk 1.6.9 · 钉钉核对会话回复地址有效期、平台业务码和卡片更新回执，超长正文分段续发。缺少消息 ID 时不再用正文作为去重键。当前 Webhook 不支持原生附件上传时明确报告失败。
- gateway-slack 1.4.0 · Slack 接入 Socket Mode。为应用启用 Socket Mode 并配置具有 connections:write 权限的 App Token，订阅 message.im 和 app_mention，向机器人授权 im:history、app_mentions:read、chat:write 后重新安装到工作区。私聊和群内提及可在原线程回复。流式只追加新增文字，超长部分继续分片。仅有 Bot Token 时可主动发送，无法接收事件。
- gateway-wecom 1.4.6 · 企业微信逐段核对主动消息和流式续发结果，后续分片被拒绝时报告投递失败。重连时清理旧回调凭据和流状态。
- gateway-telegram 1.6.7 · Telegram 的普通回复与流式续发遇到 HTML 解析拒绝时退回原文，保留回复目标和主题信息。网络超时不重发同一分片，过期流句柄不再修改新消息。
- gateway-discord 1.6.6 · Discord 普通消息的超长单段按实际上限分片并保留换行。旧流不能更新或移除新占位消息，续发异常时报告已提交的部分。

### 飞书网关 1.10.12（2026-12-31）

- 清理断开连接遗留的 SDK 缓存定时器和专用事件循环，避免退出时出现未完成任务。再次启用同一适配器后可继续自动重连。

### 本地 ACP 助手 0.3.4 与飞书网关 1.10.11（2026-12-31）

- ACP 优先加载当前平台安装包内的 Codex 和 Claude Code 适配器，兼容旧版公共目录，避免首次执行重复下载。
- 飞书 SDK 在输出连接日志前去除 WebSocket 地址中的查询参数，保留连接编号和故障信息。

### 本地 ACP 助手 0.3.3 与飞书网关 1.10.10（2026-12-31）

- 本地 ACP 助手将执行器从旧界面入口迁至后端，保留多助手选择、离线自检、自定义命令和原有权限策略。插件清单校验支持 `subagent_executors` 组件。
- 飞书网关主动断开时先结束接收任务，避免 SDK 将正常关闭报成异常。等待连接和线程退出时，网关可以继续调度其他平台。

### 前端插槽迁移（2026-12-30）

- 58 个界面插件改用 `ui.slots` 注册窗口、浮动卡片、工作台和其他界面入口，最低宿主版本为 DriFox 0.8.3。请先升级宿主，再更新这些插件。
- 手机远程对话升级至 0.6.3。亿模亿样升级至 1.3.0，改进布局、筛选和状态恢复。SillyTavern 改进初始化失败提示与服务商凭证处理。
- 更新 self-evolver 和 dsh-plugin-migrator 的界面插件模板，生成代码统一通过前端插槽注册。

### 手机远程对话 0.6.2（2026-12-30）

- 修复公网隧道将未变化的状态响应从 304 转为 520，导致手机反复等待重连的问题。旧页面仍可使用，刷新一次即可启用轻量同步。
- 网络短暂抖动时保留当前对话，切回前台立即同步。工作记录脚本加载失败不再阻断会话和待处理提示，页面显示错误和断网分别提示。

### 手机远程对话 0.6.1（2026-12-30）

- 停止服务时关闭已建立的 HTTP 连接，防止公网代理在热更新后继续访问旧版本的配对接口和设备记录。

### 手机远程对话 0.6.0（2026-12-30）

- 增加可选固定安全码，保留一次性邀请。切换或重设时断开旧设备。临时公网地址在通过回连验证后展示。
- 支持生成中逐段查看正文、补充本轮、排队发送、断线续看和按会话保留草稿。工作记录可查阅工具输出、引用差异片段。
- 修复后台会话等待提问或授权时手机缺少入口与提交反馈的问题。会话列表置顶待处理请求，人工授权保留桌面安全校验。

### Git 面板与星际观测站（2026-12-29）

- Git 面板 2.10.8 修复了浅色主题下「初始化仓库」按钮文字不可见的问题，悬停时会说明仓库只在本地创建。
- 星际观测站 1.3.4 在源码启动时也会检查当前 Python 解释器，修复虚拟环境已安装图形依赖却没有星空背景的问题。渲染异常提示移到标题下方。

### 社区插件批量更新（2026-12-29）

- 升级 282 个已发布插件的补丁版本，新增酒馆 SillyTavern 0.1.1。本次共 283 个插件，完整清单见[插件索引](plugins/README.md)。
- 优化插件工作页、设置、搜索和连接反馈，调整插件内提示条的位置。星际观测站改从侧栏或 `/orion` 打开。
- Magpie 0.7.8 支持首次打开时下载本地程序，用户授权后可在内嵌页面添加模型来源、查阅 DriFox 会话。自动同步模型需要宿主提供 `ui.provider.connect_local`，旧版可[手动配置服务商](plugins/magpie/README.md#自动接入与手动配置)。
- 本地 ACP 助手 0.3.2 保留自动发现和进度反馈，协议错误显示失败阶段。朗坤 Codex 1.0.1 按已声明的 DriFox 0.8.0 最低版本改用公开 SDK。

### DriFox 0.8.0 社区插件接入

- 最后 16 个插件移除全部 57 处旧导入。任务看板、群聊频道和快速截图也改用窗口能力池。完整版本与变更见[适配清单](docs/zero-compatibility.md)。
- 八个网关通过 IM 服务注册，保留扫码、开关和群消息归档。定时任务从 IM 查询平台与会话，按需发送通知。
- 文件预览按窗口展开，扫码弹窗随卸载关闭，项目看板只刷新正在显示的欢迎页。语音听写为会议纪要提供转写和说话人分段，不再需要读取其他插件的密钥。

### DriFox Zero 适配与退役

- 本批 72 个插件迁移或修复旧宿主调用，最低宿主版本统一为 0.8.0。当前市场的 280 个插件均显式声明所申请的能力，未使用能力池的插件声明空列表。见[适配明细](docs/zero-compatibility.md)。
- 电脑控制改用可撤销的进度服务。目标模式恢复会话预算和命令监听。主动搭话按会话核对忙闲与回复归属。CodeBuddy 国际版将动态限额写入本次注册的模型配置。
- 成果展示保留目录批量收集，去重并在发现第 51 个文件时停止。语音识别回归覆盖当前上传与错误处理，移除已不存在的 Whisper 后端测试。
- 退役 `hashline-edit`、`ai-image-gen` 和 `ai-video-gen`，历史实现与替代入口见[归档说明](archive/README.md)。

### 插件市场清理

- 归档六个已由宿主提供的服务商插件，以及旧会话树、侧边聊天、用量面板和市场推荐插件。开发模板移至 `examples/example-plugin/`。各项替代入口与差异见[迁移说明](archive/README.md)。
- 欢迎卡片会话统计 0.2.0 在近 14 天趋势图上方增加会话数、项目数、每会话平均消息数和压缩比例。保留原有 tab ID。自进化工具集 0.10.3 改用上下文洞察作为浮动卡片示例。
- OAIPro 0.2.1 移除旧版宿主私有导入，复用内置传输通道，保留专属模型路由。仅匹配该服务商域名及其子域名。

### Fox 运行时与可选服务

- AutoLoop 1.2.1 和任务看板 0.4.1 通过宿主执行栈跟随默认运行时，保留阶段工具过滤和任务看板的 Hook 策略。
- 上下文洞察 1.2.0、目标模式 0.3.0、智能伙伴 0.6.0 和像素团队工作室 0.5.0 按会话显示最近一轮 Fox 的数据。伙伴会话关闭后保留草稿，避免误发给另一个会话。
- Token 用量 0.2.0 和诊断包 0.2.0 读取本次加载以来的主回合汇总，和服务商用量分开。缺少 Fox 服务时保留原功能。

### 文件设计 0.7.4

- 同步本地文件打开拦截修复：`file://` URI 按标准方式解析，正确处理路径中的空格、`#` 与 `#anchor` 后缀转义并拒绝 NUL 字节，避免远程主机 URI 被当成本地文件。
- 修复预览窗口已经打开时点击下一个文件会被误收起的问题：仅在窗口未创建或不可见时执行切换。

### 原生卡片与独立业务进程

- 打砖块 0.3.3、贪吃蛇 0.3.3、俄罗斯方块 0.3.3、2048 0.3.3、记忆翻牌 0.3.3、扫雷 0.1.3、接龙 0.1.4、日历 1.1.5、滑翔鸟 0.1.5、欢迎卡片用量统计 0.1.4。最低宿主版本标记为 0.8.0，卡片需要含 `ui_worker` 支持的宿主构建。
- 前七个 Qt 卡片恢复原生布局与输入。业务状态在各自工作进程中维护，独立进程按需启动。打砖块直接连接画布鼠标信号，接龙在本地绘制拖影。日历、滑翔鸟和用量统计保留 `ui_process` 返回 HTML 的方式。
- 2048 支持进程换代时保留棋盘与分数状态；欢迎卡片用量统计在独立进程中通过 `DRIFOX_DATA_DIR` 定位会话数据库。

### 提示词优化工坊 0.8.3
- 工坊的宿主调用统一改用公开 SDK 和清单声明的能力。工具栏右键和弹窗设置按钮直达同一个独立设置页。返回工坊保留草稿和所选角度。
- 使用 `config_keys` 沿用原有配置，避免生成第二套表单。快捷优化完成前切换对话时，结果只复制到剪贴板，避免改动其他会话。
- 需要配套更新主程序，支持 `ui.settings.open`、`ui.settings.close`、输入框订阅、保留附件的写回和独立页高度适配。

### 提示词优化工坊 0.8.2
- 设置页的偏好栏、角度列表和编辑区使用透明背景，文字、边框、按钮和选中项随系统设置切换主题。修复深色主题互切后模型选择器仍显示旧配色的问题。
- 下拉菜单沿用模型选择器的实底、圆角和选中样式，去掉双边框，短菜单按内容收窄，长列表重新展开时定位到已选项。深色主题下的下拉箭头改用明亮前景色。

### 提示词优化工坊 0.8.1
- 修复系统设置里「提示词工坊」页高度为零导致的空白，窗口缩放时同步调整页面高度，重新进入时刷新工坊偏好。
- 模型、执行偏好与角度管理合并到「系统设置 → 提示词工坊」，沿用已有模型配置。弹窗右上角和输入按钮右键菜单直达同一页，返回工坊时同步关闭系统设置。
- 修复仅修改一项偏好时重置其他偏好，以及关闭通用规则后多角度请求仍提及该规则的问题。

### 提示词优化工坊 0.8.0
- 打开工坊可直接编辑草稿，以通用优化、精简表达、梳理结构或补充细节开始。专业角度移到二级列表，保留多选、串行和多版对照。
- 修正 WebChannel 异步回包处理、列表滚动和小窗口排版。各版本独立保存手改内容，继续修改沿用当前版本，原题可预览后再写入。
- 修正生成状态、停止、重试、截断提示和输入框冲突确认。统一快捷入口与工坊的模型选择及输出上限，修复表情符号影响附件位置和备份轮换的问题。
### 插件界面
- 本次更新涉及的 44 个插件均升级补丁版本，最低宿主版本统一为 0.8.0。UI 设计技能的 Qt 示例同步采用原生控件。
- 43 个插件改用 DriFox UI SDK 与原生 PyQt5。设置卡复用宿主的折叠动画，菜单、图标和遮罩表单跟随宿主主题。请配套使用提供这些控件的新版宿主。
### Token 用量统计 0.1.9
- 适配主仓库 append-only 消息日志（`df-log-v1:<head>`）：从 `session_message_events` + `session_message_objects` 重放当前消息取真实 API usage；增量指纹追加日志版本 `head`（`message_count` 释放消息体后只反映内存窗口，同秒追加不再漏扫）。
### 上下文用量统计 0.2.1
- 适配主仓库 append-only 消息日志（`df-log-v1:<head>`）：消息量按 `session_message_events` 区间替换重放；`context_usage=0` 时重放 `session_message_objects` 解压估算 token，旧格式 zstd BLOB 同样解压后估算。
### 欢迎卡片用量统计 0.1.2
- 适配主仓库 append-only 消息日志（`df-log-v1:<head>`）：消息量按 `session_message_events` 区间替换重放当前消息数（`sessions.message_count` 在释放消息体后只反映窗口内消息，不再可信）；token 回退估算重放 `session_message_objects` 并解压 `ZSTD\x01` 正文，旧格式 zstd BLOB 同样解压后估算。
### 文件设计器 0.7.1
- 修复标注角标被插入原文 DOM 导致正文位移/变形的问题：角标改画在视口固定覆盖层，与内置浏览器批注同款 26px 蓝色气泡，悬浮显示高亮框，点角标可编辑/删除。
- 标注编辑框改为内置浏览器同款白色胶囊（300px 宽，跟随点击位置，Enter 保存 / Esc 取消 / 点外部保存），清空标注仍走页面内确认。
- 新增标注样式提取：保存时读取元素承载文本的计算样式（字号 / 字体 / 字重 / 颜色 / 行高 / 对齐等，过滤噪声值），随引用附件回填给模型对照修改。
### 文件设计器 0.7.0
- **整窗 WebView 外壳**：移除全部 Qt 工具栏、菜单、状态栏与确认框，顶栏、菜单、确认弹窗、状态条、拖放遮罩与空态页全部在页面内绘制，跟随宿主主题即时换肤。
- **界面美化**：Word / PPT / Excel / CSV / XMind / Mermaid / 通用渲染器的标注框、角标、容器与页签统一圆角、阴影和主题色。
- **标注跟随鼠标**：单选与框选的注释框按鼠标点击位置弹出，并自动夹在视口内。
- **引用附件注入**：拾取与标注结果改为以引用附件形式放进输入框（与 system-browser 批注同一条能力），清空标注改在页面内确认。
### 会议纪要 0.4.4
- 修复宿主窄侧栏下「导入音频」按钮文字被裁成「入音」的问题：按可用宽度在「导入音频」与「导入」之间自动切换，按钮行间距 8px 收到 6px。
### 文件设计器 0.6.3
- 在 DriFox 0.8 的 Servo 宿主中，大型预览文档可以直接加载并通过 WebChannel 拾取元素。相对图片路径沿用预览资源目录。
### 手机远程对话 0.5.1

- 修复设置卡生成二维码后高度不刷新，二维码被压扁、需切走再切回才正常的问题。

### 手机远程对话 0.5.0

- 聊天页顶部显示所看会话的项目，项目筛选框在窄屏与横屏下完整显示。
- 支持从手机多选附件、移除待发文件，以及给指定会话发送纯附件或图文消息。

### 手机远程对话 0.4.0

- 手机历史、翻页和流式显示过滤内部 hook 通知。
- 可从输入框旁切换当前窗口下一轮使用的聊天模型。

### 手机远程对话 0.3.0
- 手机上可按项目找历史、搜索标题、分页浏览和在所选项目中新建会话。
- 流式更新保留已展开的工具输出，聊天按会话保存草稿，支持阅读代码块与返回最新消息。
- 连接设置优先展示网络、手机地址与二维码，窄窗口也能操作复制和重新生成。

### 手机远程对话 0.2.0
- 设置页支持一次性二维码、Cloudflare 临时公网隧道和固定 HTTPS 入口。
- 重做手机会话页，补齐生成状态、历史窗口恢复、逐题回答、断线同步与发送失败草稿。
- 局域网开关改为立即应用，设置卡显示可扫描的网卡地址。
- 新建会话传入宿主要求的当前会话 ID，窗口与授权操作在 Qt 主线程执行。

### 🔧 58 个插件统一迁移到插件 SDK 契约面
- **依赖面收敛**：把 57 个插件里分散的 `app.core.*` / `app.utils.*` / `app.tools.*` / `app.widgets.*` / `app.gateway.*` import 统一换成 `app.plugins.sdk`（`ToolResult`、`Colors`、`theme_manager`、`BasePlatformAdapter`、`PluginConfigStore` 等），主程序内部模块重构不再波及插件
- **接口签名对齐**：provider/gateway/tools/ui 各类插件同步调整到新签名，`app.plugins.sdk` 新增的平台适配基类与工具注册入口全部接上
- **最低宿主门槛**：用到仅存在于新版 `sdk.py` 符号（`BasePlatformAdapter`、`theme_manager`、`FunctionCommandHandlers`、`plugin_roots` 等）的 24 个插件把 `min_host_version` 抬到 `0.7.9`；其余 34 个抬到 `0.6.10`（`sdk.py` 首次进入发行版的版本）
- **版本号**：58 个插件 `version` 统一 patch 递增（group-channel 保持 0.3.0，本批功能改动已单独升过）
- **验证**：`tools/validate_plugins.py --strict` 的 schema 与组件校验全通过；`marketplace.json` 由 CI 的 tarball 发布链重新生成（本地生成会被 tarball 版本一致性守门拒绝）

### ✨ command-code 0.2.0：接入官方用量与余额查询，图标换成官方 mark
- **用量三环**：走 `cmd` CLI 自己用的 alpha 接口（`/alpha/billing/credits`、`/alpha/billing/subscriptions`、`/alpha/usage/summary`），只是只读 `GET`，不消耗额度。5小时/每周取 `windowLimits.{fiveHour,weekly}` 的 `used/cap`；每月发放额由「三类剩余 credit 之和 + 本周期 `totalCost`」反推，`summary` 不可用时该层隐藏，而不是恒定 0%
- **余额**：`monthlyCredits + purchasedCredits + freeCredits` 之和，美元
- **org 作用域**：`/alpha/whoami` 返回 `org.id` 时，计费查询自动带 `?orgId=`
- **图标**：替换掉自绘的蓝色方块，改用官网内联 SVG 的真实 mark（左侧填充条 + 圆角框内返回箭头），深色/浅色两套分别出白版与黑版
- **实测**：2026-12-05 individual-goat 账号真机校验，`monthly` 的 `reset_sec` 与 `currentPeriodEnd=2027-01-05` 一致，余额 $70

### 群聊频道 0.3.0

- 成员可自主沉默、发言、引用任意对话或邀请其他成员；用户插话后会按新消息继续讨论。
- 用户和成员都可以在原消息上添加 emoji 反应，助手可以选择只回应表情，引用与反应按消息 ID 持久化。
- 用户快速连续发送的消息会在 240 毫秒窗口内合并，纯表情回应不消耗文字发言配额，同轮成员可看到刚产生的引用和反应。
- 定时主动讨论使用同一套发言规则。项目工具跟随当前窗口和频道权限，主动讨论最多使用只读工具。
- 新增八张内置图片表情，插件设置可逐项启停，图片和引用保存在频道历史中。

### ✨ meeting-notes 0.4.0：列表压成两行 + 收起态首字方块，最低宿主提到 0.7.9
- **列表项**：两行（标题 + 时间·时长·段数），长标题以 … 收尾；行高随宿主字号自适应，14px 档单条约 54px、20px 档约 69px
- **搜索**：搜索框改为按需展开，导入音频右侧加放大镜按钮，点击才在下方露出搜索框；收起时清空关键字
- **收起态（46px 窄条）**：每条会议变成 40px 首字方块，右上角状态点（红=录音中、绿=有纪要），选中用主题色描边；新建入口改成同尺寸虚线「+」，替换掉原来的空白色块
- **兼容**：min_host_version 提到 0.7.9（依赖常驻标题栏列表与卡片联动接口）
- **接入**：注册 titlebar list，把同一份会议导航挂进宿主侧栏，展开/收起共用同一份选中状态
- **验证**：smoke_ui_card 通过；render_preview 新增侧栏展开/收起与 14px、20px 两档字号预览；validate_plugins OK（marketplace 版本由 CI 同步）

### ✨ codex-acp 0.2.0：独立 Codex ACP 子代理插件与主题图标
- 插件标识从 acp-stdio 更名为 codex-acp，后续 Claude、DSH 等外部代理分别使用独立插件和独立配置。
- 新增浅色与深色主题图标，两个预设改为 codex-check 与 codex-external。
- 市场构建继续由三平台 CI 准备 Node.js、Codex ACP 和对应平台依赖，安装包不把第三方运行依赖提交到源码仓库。


### 🔧 git-panel 2.9.3：字体跟随宿主设置，推送/拉取提示不再压低消息卡片
- **症状一（字体）**：侧栏文字明显不是系统界面字体，且部分控件字号偏大
- **根因一**：`_cached_ff` 取 `QFontDatabase.systemFont(GeneralFont)`，中文 Windows 返回宋体（SimSun），而宿主界面走 `QApplication.font("QMenu")`（Microsoft YaHei UI）；另 `QFont(ff, fs)` 的第二参是磅值，`ctx.font_size` 是像素值，14pt≈18.7px 使 FuentLabel 等无 QSS 字号约束的控件放大约 33%
- **修复一**：字体改为跟随 `ctx.font_family`（即宿主「界面字体」设置，未设置时回落 `QApplication.font("QMenu")`）；新增 `_pixel_font()` 统一走 `setPixelSize`，6 处 `QFont(ff, n)` 全部替换
- **症状二（消息卡片）**：每次推送/拉取完成，主程序消息卡片样式错乱
- **根因二**：宿主 `card_viewers._DialogEventFilter._POPUP_KEYWORDS` 含 `"InfoBar"`，InfoBar 一 show 就走 `lower()` 分支把消息卡片一路下移，而恢复逻辑只在 `_hidden_dialogs` 登记过时触发，InfoBar 不登记 → 卡片层级永久丢失（实测 z 序 1→0 且关闭后不回）
- **修复二**：宿主侧从 `_POPUP_KEYWORDS` 移除 `"InfoBar"`（非模态通知本不需要防原生 HWND 穿透），新增 `tests/widgets/test_infobar_no_card_lower.py` 4 条回归；插件侧 InfoBar 位置由 `TOP` 改 `BOTTOM`，对齐宿主全部调用点，不再遮挡对话区首条消息卡
- **性能**：轮询每 5 秒的 `_apply_latest_theme` 增加变化检测，重复不再重设 `setFont`、不再从磁盘重解析 icon SVG、不再重写 header 样式表
- **验证**：`plugins/git-panel/tests` 72 passed（4 subtests）；宿主新增回归 4 passed；宿主 `test_mask_dialog_scroll_restore.py` 3 failed 为改动前既有失败，非本轮回归

### ✨ git-panel 2.9.2：标题行合并存储库区，同步按钮改为只读领先/落后标签
- **标题行**：「存储库」折叠区（标题行 + 数据行）整体并入顶部标题行，一行内依次为仓库图标、仓库名、分支图标、分支名、领先/落后、更多、关闭；省出两行高度。原「源代码管理」标题位改由仓库名占用，无仓库时退回该标题文字（空状态下不隐藏这一位，避免整行只剩右侧按钮）
- **同步按钮**：原 `_repo_sync` 是带刷新图标的 `QToolButton`，点击先拉后推；改为只读 `QLabel`，只显示 `N↓ N↑`，无差异时隐藏不占位。同步操作仍可从「图」标题栏的 fetch/pull/push/refresh 与「更多 → 同步更改」触发，功能无损失
- **连带**：`_repo_heading` / `_repo_header` / `_repo_row` 三处控件与 `_sync_panes` 里的折叠联动分支一并删除；`_set_sync_busy` 不再切换该按钮的 enabled
- **验证**：`plugins/git-panel/tests` 71 passed（4 subtests），新增 `test_header_holds_repo_branch_and_ahead_behind_label` 断言标题行三要素与标签隐藏；offscreen 渲染实测有仓库（`DriFoxPlugins · main*`）、空仓库（回退「源代码管理」）、模拟 `2↓ 1↑` 三种状态

### 🔧 git-panel 2.9.1：分区标题栏整行可点折叠
- **症状**：「存储库 / 更改 / 图」三行只有标题文字能点折叠，同一行空白处与行尾按钮之间的留白点了没反应
- **修复**：标题栏改由 `_PaneHeaderBar` 接管鼠标释放，落在行内空白/边距时等价点击标题按钮，光标改手型提示可点
- **边界**：右侧筛选/视图/刷新与 fetch/pull/push/refresh 仍由按钮自己消费事件，不触发折叠；禁用按钮即使 ignore 事件也被 `childAt` 判据挡住
- **验证**：offscreen 实测三行折叠/展开与按钮功能，`plugins/git-panel/tests` 70 passed

### 插件发现、安装与日常使用

- B站日报 0.5.8 在值班线程异常结束时恢复操作按钮，忽略超时读取的迟到结果，关闭工作台后后台线程可以正常结束。
- git-workflow 1.0.2 和 python-pro 1.0.2 适配宿主的工具名和参数。提交检查支持中文、多行消息和破坏性变更标记，Python 检查跳过失败的写入。
- 插件目录索引从清单生成，按组件收录每个插件，安装说明列出各平台、源码版和自定义数据目录。
- 跨平台构建按文件内容判断纯 Python 依赖能否合并。市场一致性检查覆盖安装来源、平台和依赖，插件校验会识别切换分支留下的纯缓存目录。

### 🔧 git-panel 2.5.4：AI 生成提交描述不再写未暂存的改动
- **症状**：只暂存了一部分文件时，AI 生成的提交描述会提到工作区里没暂存的其他改动，看起来像「未暂存内容也被一起提交了」
- **根因**：生成链路本身只读暂存区（`git diff --cached`），提交也只走 index（`git commit -m`，无 `-a`）；但提示词没划定提交范围，模型会按仓库名与文件名「合理推测」未提供的改动，输出越界
- **修复**：`_build_commit_user_prompt` 顶部新增「# 提交范围（硬约束）」，声明本次提交仅含列出的 N 个暂存文件、清单外内容禁止描述或提及；系统提示词补同样的边界句（代码默认值与 manifest `config_schema` 内嵌默认值同步）；生成成功提示改为回显「依据：a.py、b.py 等 N 个暂存文件」，可直接核对本次生成范围
- **验证**：`tests/test_ui_p1.py` 加断言（硬约束段须在「# 仓库详情」之前）；`plugins/git-panel/tests` 56 passed；隔离仓库实测暂存 f1、不暂存 f2 时 prompt 只含 f1
### 🔧 file-designer v0.6.1：预览图片拖出恒名 download.png，多图在输入框互相覆盖
- **症状**：从预览窗把图片拖进输入框，所有图片都叫 `download.png`，多张叠在一起分不清
- **根因**：预览页图片是内联 `data:` URI，Chromium 对 data: 图片拖拽一律按 `download.<ext>` 命名（crbug 40556755，`download` 属性对 data scheme 无效），插件侧无法指定文件名
- **修复**：渲染前把 base64 图片落盘为 `plugin_data/file-designer/preview_assets/<文档名>_NN.<ext>`，页面改引用相对路径（docx / pptx / 通用格式统一在 `_load_html` 前改写）；同一张图（base64 相同）复用同一文件；含落盘资产的页面强制走 `file://` 加载（`setHtml` 的 http baseUrl 下 file 子资源按跨源被拦，实测 `naturalWidth=0`）
- **清理时机**：`preview_assets/` 在下一次打开文档时整体重置；关闭预览卡片不清目录
- **性能**：39.2MB / 200 图实测加载 1.77s → 0.30s（落盘 216ms + 页面 0.08s）；小文档（0.52MB / 2 图）因 `file://` 固定导航开销慢约 0.25s；无图文档仍走 `setHtml` 不变
- **验证**：新增 `tests/test_preview_assets.py` 5 例（唯一命名 / 同图复用 / 非图片 data URI 不动 / pptx JSON 资产 / reset 清理）；`plugins/file-designer/tests` 109 passed
### ✨ browser v1.8.0：收藏栏显示网页图标，修复删除收藏不刷新，历史弹窗放大
- **收藏图标**：`bookmarks` 表新增 `icon` 列（base64 PNG），旧库首次打开自动 `ALTER TABLE` 迁移、原有收藏不丢；星标收藏、收藏面板「收藏当前页」、Ctrl+D 三个入口写入当前页 favicon，页面 `iconChanged` 时回填旧收藏缺失的图标；收藏栏、溢出面板、收藏面板列表统一 16px 显示，旧收藏在该网页打开过一次后自动补图
- **修复**：收藏面板删除/新增后只重载面板自身，顶部收藏栏仍显示旧数据 —— 改为操作后调 `owner._refresh_bookmarks()` 同步
- **历史弹窗**：420x270 → 500x380，搜索框宽度不变
- **地址栏**：URL 输入框最小宽度不再受限（默认 `QLineEdit.minimumSizeHint` 约 22px 卡住压缩，覆盖后返回 0），可随卡片任意压窄
- **验证**：旧库迁移 / 图标编解码往返 / 删除后刷新三组 offscreen 脚本通过；`ruff` 无告警；`plugins/browser/tests` 5 passed；`validate_plugins.py plugins/browser` OK
### 🔧 gateway-feishu 1.9.0：修流式卡片两处 API 误用（流式不生效）
- **症状**：飞书回复不走流式卡片，先收到「🤔 正在思考，请稍候...」再一次性整段发出；gateway.log 报 `start_stream failed: HTTP 400 code=9499 ... {"streaming_mode":true}`
- **根因**：`cardkit/v1/cards/{id}/settings` 要求 `settings` 是 JSON 字符串、且内容包在 `config` 段，代码传的是裸对象；元素内容接口 `elements/{id}/content` 只接受 PUT，代码用 POST（404 page not found），开流后第一帧即熔断
- **修复**：settings 改为 `json.dumps({"config": {"streaming_mode": ..., "update_multi": True}})`（`update_multi` 是流式必须项）；`update_stream` / `finish_stream` 的内容更新由 POST 改 PUT
- **验证**：真实 app 实测建卡 200 → PATCH settings 200 → PUT content 200（连续两次，sequence 递增）→ 关闭流式 200
### 🔧 gateway-feishu 1.9.0 / gateway-wechat 0.8.0 / gateway-qq 1.5.0 / gateway-dingtalk 1.5.0：适配 system-im 插件化，min_host_version 抬到 0.7.2
- **症状**：宿主 v0.7.2 把 IM 网关抽成 `system-im` 系统插件后，已装的 gateway-* 插件连平台即报 `No module named 'app.gateway.config'`（飞书连接阶段）、点设置卡启停/扫码登录报 `No module named 'app.gateway.manager'`，平台恒不连接
- **根因**：宿主重构把 `app/gateway/{config,manager,text_split}.py` 整体移入 `plugins/system-im/core/`，旧路径不留兼容层；四个插件仍按老路径 import
- **修复**：平台管理器改走宿主稳定入口 `app.core.services.gateway_access.get_platform_manager`（经 `WindowServiceRegistry` 全局槽取服务，不触达插件内部模块）；飞书连接时重读配置改用本插件 `_build_config()`（旧路径最终调的就是它）；长文本分片（飞书/微信）改为插件自带实现，规则与 `system_im_core.text_split.split_message` 等价（微信保留 `prefer_paragraph`）；四个插件补 `min_host_version: 0.7.2`
- **兼容**：`<0.7.2` 宿主会整插件拒载；slack / discord / telegram / wecom 只依赖未变的 `app.gateway.base`、`group_history`，不改
- **验证**：`validate_plugins.py` 四个插件 OK；分片新实现与原实现 400 组样本对拍 0 差异；模块加载 + `_build_config()` + 分片调用冒烟通过
### 🔧 context-insight v1.1.1：索引增量扫描，打开插件不再全量解析会话
- **症状**：每次打开洞察页或会话页都要遍历全库会话、把每个会话的完整消息读出来重算，本机 129 个会话约 2.1s，会话越多越慢
- **根因**：`cached_summaries()` 首次调用恒空，UI 必然同步等一次全库扫描；`IndexWorker` 为判指纹对每条会话调 `session()` 读全量 messages；`pricing._norm_model` 没有缓存，单次扫描被调 97.8 万次、占 analyze 耗时 74%
- **修复**：轻量列表的 `last_time + message_count` 直接作内容指纹，命中即复用旧摘要、零全量读取；标题/项目/团队归属等元数据单独覆盖到旧摘要，不触发重算；首帧先渲染磁盘 `index.json` 快照，后台再增量校验（15 秒节流，手动刷新强制绕过）；洞察页与会话页扫描互斥，不再并发全库扫；`_norm_model` 加 lru_cache 并预建归一化价格索引，价格表探测 2 秒节流
- **实测**：129 会话库再次打开 2126ms → 6~19ms，首轮冷扫 2126ms → 948ms，单会话 analyze 均值 9.8ms → 5.5ms
- **兼容**：索引 version 升 3，升级后首次打开会全量重算一次
- **验证**：新增 `tests/test_context_insight_incremental.py` 5 例（首轮全读 / 次轮零读 / 内容变化只重算该条 / 仅改标题不重算且标题已更新 / 无指纹保守回退 / 索引落盘可复用）；缓存摘要与实时重算数值 0 处差异；`validate_plugins.py` context-insight OK
### ✨ context-insight v1.1.0：编队 tab 新增团队消息轨迹泳道图（复刻 dsh-context pulse 语义）
- **形态**：每个团队成员一条横泳道，任务/回复邮件按时间沿 x 轴展开，贝塞尔弧线从发件人泳道连到收件人泳道；泳道头像点击筛选、事件点点击在条带下方展开详情、hover 出摘要 tooltip；横滚默认锚到最新，主题/字号随宿主缩放
- **数据源**：宿主 TeamManager 邮箱——`team.read` 白名单新增 `get_mailbox_mails`（DriFox 0.7.3+，源码主程序已同步改 `facets.py`），逐成员聚合 task/reply 邮件归一成事件流
- **快照回放**：DriFox 邮箱是「在线信箱」语义（成员离队整目录删除），聚合结果按 `mail_id` 增量落 `plugin_data/context-insight/teamcomms/<run_id>.jsonl`（单 run 上限 2000 条）；团队解散后打开历史会话仍能回放全程轨迹，泳道名单从快照事件反推，leader 按 task 发送数推定
- **新文件**：`ui/lanechart.py`（QPainter 泳道组件：固定标签列 + 横滚画布）、`ui/teamcomms.py`（聚合/快照/回放）；`fleet.py` 编队顶部接线、`panel.py` `_render_fleet` 聚合接线
- **依赖**：manifest `min_host_version` 升 0.7.3（`team.read` 能力早已声明，本次扩的白名单对插件透明）
- **验证**：聚合/快照/回放/名单/布局 offscreen 冒烟 20 项全过（`D:\work\DriFox\.venv`）；宿主 facets 契约测试 13 passed

### 🔧 voice-reply v1.8.1 / voice-input v0.7.1 / meeting-notes v0.2.1：配置来源可选到具体模型
- **症状**：上一版的「配置来源」下拉只能选到服务商实例，多模型实例（如硅基流动语音合成的 CosyVoice2 / Fish-Speech / MOSS-TTSD）无法指定用哪个，实际只能跑实例默认模型
- **修复**：每个实例先出一项「实例默认模型」（query 为纯配置 ID，旧配置照常回显），再按 `model.enumerate` 逐模型展开，query 用宿主原生支持的 `<配置ID>:<模型名>` 格式；缺 `model.enumerate` 能力的旧宿主只出默认项。voice-reply / voice-input manifest 补 `model.enumerate` 声明
- **说明**：这三个版本号的 tarball 已在上一提交由 CI 发布，同版本号收不到修复，故按 patch 升版本
- **验证**：多模型展开 / chat 实例过滤 / query 透传 / 旧宿主降级 四类分支全过；插件测试 44 passed；`validate_plugins.py` 四插件 OK
### ✨ voice-reply v1.8.0 / voice-input v0.7.0 / meeting-notes v0.2.0：改用主程序已配置的多模态服务商（带完整回退）
- **背景**：`multimodal-providers` 插件把 12 条图像/视频/语音服务商声明交还市场，但消费侧（朗读/听写/纪要）仍各存一份 API Key，两份配置各活各的
- **接入**：三个 UI 插件的设置卡新增「配置来源」下拉，列出主程序「服务商设置」里能力类型匹配的实例；选中后经 `model.config_for(config_id, capability_type=...)` 取该实例的 `API_URL`/`API_KEY`(明文)/`模型名称`。voice-reply 额外把音色值前缀换成宿主模型名（`模型:音色` 格式网关下前缀不换会报音色不存在）
- **回退**：未选、实例被删、实例没填 Key、能力未授权、或旧宿主 `TypeError` 退回旧签名而解析出 chat 实例——一律沿用原配置，行为与接入前完全一致。meeting-notes 优先级：宿主实例 > 本插件自填 Key > 复用 voice-input 的 Key；voice-input 把宿主实例排识别链首位、自存 Key 继续作后备
- **不进链路**：`minimax-h3` / `gpt-image-2` / `voice-clone` 是 commands/skills 型，宿主不向子进程注入能力池，强行接入只会变成假接入
- **依赖**：宿主 `ProviderDef.capability_type`（DriFox 0.7.1+）与 `model.config_for` 能力；三插件 manifest 已补 `provider.list` / `model.config_for` 声明
- **验证**：三插件接入分支脚本各 5~6 条（无能力/chat 实例/正常接管/链首顺序/Key 优先级/端点回退）全过；`plugins/meeting-notes/tests` + `plugins/voice-input/tests` 44 passed；`validate_plugins.py` 三插件 OK

### ✨ meeting-notes v0.1.3：左侧列表支持拖拽外部音频文件直接导入会议
- **交互**：音频文件拖到左侧列表区，边框高亮提示，松手即导入成一场会议并自动分段识别出纪要；与「导入音频」按钮走同一条链路（状态机检查、Key 检查、后台转码、精转收尾全复用）
- **规则**：多文件只取第一个并提示；录音/整理中拖入提示先结束当前任务；支持的格式与文件框一致（wav/m4a/mp3/aac/flac/ogg/wma/amr/opus，扩展名两处共用同一份常量）
- **验证**：offscreen 冒烟全过；拖拽 5 分支定向验证（accept+高亮 / 非音频 ignore / Leave 恢复 / Drop 汇入导入链且无 Key 拦停 / txt ignore）
### 🔧 meeting-notes v0.1.1：打包版缺 stdlib wave 导致整个 UI 加载失败
- **症状**：打包版宿主（PyInstaller）里 `[UIPluginRegistry] Failed to load UI for meeting-notes: No module named 'wave'`，卡片与设置面板全部不出现；源码跑（venv 3.14）正常
- **根因**：打包版只收集主程序用到的 stdlib 子集，`_internal/base_library.zip` 实测无 `wave.py`；`ui/store.py` 顶层 `import wave` 直接炸掉 `ui/__init__.py` 整条导入链
- **修复**：`store.py` 捕获 `ModuleNotFoundError` 后从插件自带 `deps/_pystdlib_xml/wave.py` 接管导入（frozen finder 在 `sys.meta_path` 前面，只塞 `sys.path` 不生效，自带 finder）；`tools/smoke_check_tarball.py` 的 `STDLIB_SHIM_PLUGINS` 加 `meeting-notes → _pystdlib_xml/wave.py`，CI 构建时按清单从 3.14 stdlib 生成副本，门禁校验包内必带
- **验证**：安装副本热重载后日志 `[meeting-notes] 已注册 full 卡片`，UI 在打包版宿主内正常加载
### 🔧 gateway-qq v1.2.2：重连竞态修复（多监听任务并发 receive 与 session 泄漏）
- **症状**：断线后日志风暴——`Concurrent call to receive() is not allowed`、`'NoneType' object has no attribute 'receive'`、一秒内多路 `Reconnecting in 2s/5s/10s/30s` 交错、成串 `Unclosed client session`，退避不收敛
- **根因**：`_listen_loop` 自身调 `_handle_reconnect`，而重连内的 `connect()` 成功又 create_task 新监听任务；旧任务重连返回后 continue 回循环头，与新任务并发读同一 ws（aiohttp 禁止）。每个监听任务断线/崩溃各开一个重连循环（任务滚雪球），并发 connect 互相覆盖 `_session`/`_ws` 引致泄漏与 NoneType 崩溃；共享 `_backoff_idx` 被成功路径重置，退避失效
- **修复**：断线分支重连后 return（任务随 ws 世代终结）；`_handle_reconnect` 加 `_reconnecting` 互斥；`connect()` 前置 cancel 残留任务并 cleanup 旧连接资源；`_recv_json` 对 `_ws is None` 返 None 走断线路径；新增 CancelledError 清理路径；4 处 `logger.error(..., exc_info=True)` 改 `logger.exception`（loguru 无该参数，traceback 一直被静默丢弃，`Connection failed:` 恒为空）
- **验证**：asyncio harness 脚本化 ws 生命周期（秒断/连接失败/稳定连接），改前监听任务峰值 3、并发 receive 违规 3；改后峰值 1、违规 0、session 创建=关闭；py_compile 通过

### 🔧 browser v1.7.1 / bili-scroll v0.3.1：MCP handler 二次解包致 tools/call 全数失败
- **症状**：gateway 迁移后 tools/list 正常（15 个工具可见），AI 侧任何 `mcp__browser__*` 调用一律返回「未知工具: 」（工具名为空），curl 直打 gateway 传标准 `params.name` 同样失败
- **根因**：两端解包约定不一致——宿主 `LocalMcpGateway._dispatch` 的 tools/call 分支传给 handler 的已是**已解包的 params**（`{"name": ..., "arguments": ...}`），而两插件 `mcp_handler.py::mcp_handle` 又按完整 JSON-RPC req 再剥一层 `req["params"]`，恒得空 dict，`name` 永远为空，落进兜底分支「未知工具: {name}」。中转报错文案与兜底分支吻合掩盖了「调用已穿透到下游」这一事实
- **修复**：两插件 `mcp_handle` 入参改名 `params` 并直接取 `name`/`arguments`，docstring 更正为「入参即 tools/call 的 params」
- **验证**：stub 依赖单测两个 handler 的 name/arguments 解包与未知工具分支；curl 直打 gateway `browser_status` 返回真实浏览器状态；AI 侧完整链路（tool_execute → 客户端 → gateway → handler → 真实浏览器）导航 example.com 并读回页面全文；安装副本热重载后无需重启宿主即生效

### ✨ browser v1.7.0 / bili-scroll v0.3.0：MCP 工具迁入宿主进程内 gateway，去掉外部 python 子进程
- **症状**：macOS 打包版连接 `browser` / `bili` MCP 报「未找到能 import mcp 的 python 解释器」。`.mcp.json` 的 `command: python3` 命中系统 python（无 `mcp`/`httpx`），`mcp/server.py::_bootstrap` 的候选清单只有 Windows venv 布局，打包版 `bridge.json` 的 `python_executable` 恒为空；宿主 `py→python3` 回落只保证命令能启动，把失败从 `Errno 2` 挪成自引导失败
- **根因**：stdio 传输规定 client 必须 spawn 独立子进程，而打包版把 mcp SDK 编进 exe 的 PYZ（FrozenImporter 内存加载），bundle 内无独立 python 可执行文件，外部子进程读不到；插件工具实现本就在宿主主进程内
- **修复**：两插件 `.mcp.json` 改 `type: http` + `url: ${LOCAL_MCP}/<name>`，`plugin.json` 声明 `mcp.register` 能力，`register_ui` 经 `caps_for("mcp.register")` 把 `ui/mcp_handler.py` 的 handler 登记进宿主 `LocalMcpGateway`；宿主连接前把占位符替换成运行时 `:0` 端口地址，走现成 `streamablehttp_client` 纯 JSON 分支。工具实现直接复用各插件已有的 `_OP_HANDLERS` / `bili_impl.IMPLS`（动态工具表），零 HTTP 自调用、不 import mcp SDK
- **清理**：删两插件 `mcp/server.py` 转发壳；`ui/control_server.py` 删 `_find_python` / `_resolve_python` / `_nowindow_kwargs` 与 `bridge.json` 的 `python_executable`（消掉启动期 2s 解释器探测 spawn），保留 `/api/*` 兼容端点；`docs/mcp.md` 与两插件 README 同步架构说明
- **依赖**：宿主 `LocalMcpGateway` + `mcp.register` 能力（主仓 `08b289c2` / `b46fb6ad` 引入，尚未发版）；旧宿主不支持该能力时插件记 warning 降级，浏览器其余功能不受影响。两插件 `min_host_version` 待宿主发版后按实际版本号回填
- **验证**：两插件 Python 文件 py_compile 通过、4 个 JSON 配置可解析、孤立 import 静态检查为零；宿主侧 gateway 9 个单测全过，真实 SDK 客户端 `initialize → list_tools → call_tool` 三步握手通过。插件仓端到端待宿主新版本打包后实测

### 🔧 29 个迁移动画主题 v1.0.1：欢迎卡片条目 alpha 修正
- **症状**：这批动画主题下，欢迎页「最近会话 / 最活跃会话」条目（`.session-item`）完全不透明，实底盖住背景动画，hover 态同样全实
- **根因**：主题 yaml 的 `hover_bg` / `selected_bg` 写成 0-255 整数 alpha（如 `rgba(99, 115, 63, 31)`），这两个 token 经 `--accent-soft` / `--accent-soft-strong` 直接注入 WebView CSS；Chromium 的 rgba alpha 只认 0-1，31 被 clamp 到 1 = 完全不透明。Qt QSS 两种写法都接受，所以 Qt 控件侧看不出问题，只在 WebView 内炸
- **修复**：29 个插件共 39 个主题 yaml（含 light/dark 变体）的 `hover_bg` 改 0.10~0.12、`selected_bg` 改 0.20~0.26，对齐 midnight 写法；Qt 侧探针实测 0.12 与 31 渲染等价
- **验证**：全库整数 alpha 的 hover/selected 归零；Edge headless `getComputedStyle` 确认 `--accent-soft` 计算值为 `rgba(..., 0.12)`；58 个主题 yaml 全部解析通过
### 🔧 kling-ai-plugin v1.0.1：端点要求 OAuth，补授权声明修复连接失败
- **症状**：启用后热连接失败，日志 ConnectError 与 401 Unauthorized 交替出现，设置卡红灯
- **根因**：`kling.ai/mcp/plugin` 按 MCP 规范回 401 + `WWW-Authenticate: Bearer resource_metadata=...oauth-protected-resource/mcp/plugin`，要求 OAuth 授权码流程；插件 `.mcp.json` 缺 `auth` 声明，宿主不触发授权（README「无需密钥直连」沿用 WorkBuddy 市场宣传语，实测不成立）；ConnectError 另有系统代理瞬时抖动成分（httpx trust_env 读 WinINET 注册表代理，curl 不读）
- **修复**：`.mcp.json` 补 `auth: {type: oauth, client_name: DriFox, scope: ""}`，宿主走 DCR+PKCE 浏览器授权，token 持久化自动刷新；README 认证段更正
- **依赖**：宿主 OAuth 支持 v0.6.7 引入，`min_host_version` 0.5.0 → 0.6.7
- **验证**：端点 401 头带 resource_metadata；授权服务器元数据齐全（registration_endpoint/token_endpoint/S256/refresh_token/public client）；端到端授权待宿主内点启用实测
### 🔧 cyberpunk-2077-somi v1.0.1：前景人物与背景构图对齐
- **症状**：角色剪影与场景背景对不上，位置随窗口尺寸漂移，调 offset 也补不回来
- **根因**：`decorations` 的 reference 是 `chat_scroll_area.viewport()` 且等比 fit，而 `scene` 是 `_chat_frame` 矩形 + `setScaledContents` 拉伸；同一张壁纸拆出的两层变换不同，错位量随窗口尺寸非线性变化
- **修复**：改用宿主的 `scene.foreground`（与背景同矩形、同拉伸，Z 序在 dim 之上不被压暗）；`opacity` 0.55 → 1.0 还原原壁纸观感
- **依赖**：宿主 >= 0.6.15 即可安装；`scene.foreground` 为 0.6.16 新增，旧宿主忽略该字段、只显示背景（优雅降级）
- **验证**：宿主 `tests/widgets` 28 条通过，离屏渲染与壁纸原图构图一致
### ✨ file-designer v0.6.0：拾取/标注支持框选多元素
- **变更**：拾取/标注态左键拖拽框选（位移 >4px 出选框，矩形相交收集命中，六格式共用一套 JS，单击选单个行为不变）；拾取多元素一张选框合并截图 + 逐元素连号回填（新桥槽 `pick_many`，截图仅首条携带）；标注组合化——框选多元素一条注释挂整组（数据条目 `anchor` → `anchors[]`，note-box 按 seq 定位编辑/更新/删除，存量单 anchor JSON 读取时归一化兼容，重开恢复不受影响）
- **验证**：插件单测 104 passed（新增归一化/组合标注/批量拾取/marquee 注入 12 例）+ ruff 清零

### 🔧 file-designer v0.5.2：移除 open_docx 旧名工具
- **变更**：删 `_LEGACY_SCHEMA` 与 `open_docx` 注册，工具清单只留 `open_file`（v0.4.0 起的兼容别名退役）；测试补「注册清单只含 open_file」断言锁定接口面
- **验证**：插件单测 94 passed

### 🔧 file-designer v0.5.1：tools 相对导入致工具从未注册，改动态加载 formats
- **症状**：热重载日志反复报 `[PluginToolLoader] 插件 file-designer 新模块加载失败，保留旧注册: attempted relative import with no known parent package`
- **根因**：`tools/file_tools.py` 模块级 `from ..ui.formats import ...`。宿主 PluginToolLoader 以顶层模块名 exec tools/*.py（无父包，`__package__` 空），相对导入必炸；试加载失败走 last-known-good 保留旧注册。该 import 自 v0.4.0 引入，冷启动同样失败——open_file/open_docx 实际从未注册成功，仅表现为热重载警告
- **修复**：删模块级相对导入，新增 `_load_formats()` 运行时加载：优先 `importlib.import_module("ui_plugin_file_designer.formats")` 复用 UI 侧已注册模块（单一状态源，UI 重载自动跟随），UI 未加载时按路径 spec_from_file_location 兜底独立副本（formats 为模块级静态注册表，副本内容恒等）
- **验证**：宿主 `_load_module` 真函数全链路（AST guard→register→impl 后缀校验→状态源复用）4 项通过；插件单测 93 passed（含新增 `tests/test_file_tools.py` 4 例回归）

### 🔧 tarball 冒烟门禁：识别编译扩展子模块，修 file-designer 三平台包误杀
- **症状**：push `44e327b3` 后 CI Release Plugin Tarballs 失败，三平台包都已产出（14.76/13.73/12.54 MB）却被 strict-deps 全部拒绝发布
- **根因**：`smoke_check_tarball._module_exists` 只按 `.py` / 包目录 / `__init__.py` 重导出判定子模块存在性。`lxml.etree` 落盘形态是 `etree.cpython-314-*.so` / `etree.cp314-win_amd64.pyd`，三种候选全不命中，于是报「lxml 已 vendored 但缺 etree」，对三平台各报 6 处，全部包被剔除
- **修复**：新增 `_ext_module_names()`，用既有 `_EXT_RE` 剥掉 ABI/平台标签取模块名，作为第 5 条存在性候选。同名前缀、嵌套目录、其它包的扩展均不算命中
- **顺带**：`TestSmokeGateFailClosed` 既有失败修好 —— `setattr(sys,'modules',{**sys.modules})` 换整个 dict 后 CPython import 仍读旧 dict，模拟的 `None` 不生效；改 `monkeypatch.setitem` 直接改原 dict
- **CI 触发面**：`release-plugins.yml` 的 `push.paths` 补 `tools/smoke_check_tarball.py`，此前改门禁脚本不会重跑发布
- **验证**：本地构造三平台 file-designer 形态包 `smoke_check` 全通过；`tests/test_tarball_pipeline.py` 15 passed、插件单测 88 passed、223 插件清单校验通过

### ✨ docx-designer → file-designer v0.4.0：多格式文件设计
- **改名与迁移**：插件目录 `plugins/docx-designer` → `plugins/file-designer`，浮卡 `plugin_name`/`card_id` 同步改名、title「文件设计」；注册时若 `plugin_data/file-designer/` 不存在而旧目录存在则整目录复制，历史 picks 截图与标注 JSON 沿用；`tools/docx_tools.py` → `tools/file_tools.py`，`open_file` 为主工具、`open_docx` 保留兼容别名；不保留 `/docx-designer` 命令别名
- **新增 4 类格式**（统一 HTML 管线 + `ui/formats.py` 格式注册表）：xmind（content.json / content.xml 双形态 → 自绘 SVG 导图）、xlsx/xlsm（openpyxl 数据优先，合并单元格/列宽/多 sheet）、csv（utf-8-sig→utf-8→gb18030→latin-1 编码链 + Sniffer 探分隔符）、mermaid（`.mmd`/`.mermaid`，内联 `assets/mermaid.min.js` v10.9.1 渲染 SVG + 源码行列表）；四者共用 `_BOOT_JS/_PICK_JS/_ANNOTATE_JS` 与 note-box，元素挂 `data-anchor` 即自动具备拾取/标注/截图/回填
- **锚点契约**：xmind `s{sheet}/n/{节点路径}`、xlsx `s{sheet}!B3`、csv `r{行}c{列}` / `table`、mermaid `L{行号}`；`pick_format.py` 按 mode 扩展描述头与锚点规则说明，lookup 回填层级路径/表头/整行/上下文
- **注入语义不变**：只回填对话输入框（锚点+文本+上下文+截图），不写回源文件
- **防护上限**：xlsx 2000 行 × 200 列、csv 5000 行 × 200 列、xmind 800 节点，超出截断并在状态栏提示
- **依赖与资源**：manifest 加 `openpyxl>=3.1.0`；`assets/mermaid.min.js` 3.3MB 随插件打包，库缺失/初始化失败降级为源码视图
- **验证**：插件单测 88 条全绿（`python -m pytest plugins/file-designer/tests/ -q --noconftest`）；按注册表真实分派 4 类通用格式验 parse→render→lookup→回填契约；Edge headless `--dump-dom --virtual-time-budget` 离屏确认 mermaid.min.js 渲染出 SVG 且节点挂 `L{行号}` 锚点（Qt5 WebEngine / Chromium 87 兼容性仍待宿主内实测）
- **市场**：`marketplace.json` 条目改名、version 0.4.0、`downloads_cache.json` 的 `docx-designer: 12` 迁为 `file-designer: 12`；CI 按新名首次发布三平台 tarball。注意计数服务 key 按插件名生成（`drifox-plugins-<name>`），远端新 key 从 0 开始，本地缓存的 12 在下次 `fetch_downloads.py` 成功拉取后会被远端值覆盖

### 🚀 发布流程：新插件自动发布 + tarball 冒烟门禁
- **新插件首次推送即自动发布**：`tools/detect_plugin_changes.py` 的真源从 `marketplace.json` 改为 `plugins/*/.drifox-plugin/plugin.json`。此前新插件因清单里还没有 tarball 字段而被跳过，必须人工跑 build + publish；现在按「版本未发布过 / 版本不一致」判定，新插件与改版插件走同一条自动链路
- **新增 `tools/smoke_check_tarball.py`**：发布前逐包体检，`build_plugin_tarballs.py` 已接入（未通过的包从索引剔除、不发布）。检查项：
  - **依赖子模块存在性**：业务代码 `from X.Y import Z` 时，若 X 属于包内 vendored 依赖，则 Z 必须真实存在于 X.Y 下（含 `__init__.py` 重导出，做 AST 内容级校验而非仅看文件存在）
  - **平台归属**：包内 `.so`/`.pyd` 的平台标签必须与包名一致，交叉污染（darwin 包装了 win_amd64）直接拦下
  - **ABI 匹配**：二进制扩展的 `cpython-3XX` 标签必须等于目标运行时（cp314）；CI 在 py3.12 上拉错 wheel 会被拦下
  - **包完整性**：tarball 可解压、`.drifox-plugin/plugin.json` 存在且可解析
  - **依赖缺失提示**：声明了 pip 依赖却无 `deps/` 目录时告警
- **为什么需要**：2026-11 bili-scroll v0.2.2 事故——manifest 的 pip 包名写成停更的 `bilibili_api`，业务代码要的是 `bilibili-api-python` 17.x。CI 一路绿灯发了三平台包，用户装完才发现 `from bilibili_api import login_v2` 直接 ImportError，插件 UI 与 MCP 控制端点双双失效。静态检查在旧包上精确复现该错误、在新包上放行
- **取舍**：只用单 runner（ubuntu）做静态校验，不引入三平台 runner。原因：macOS runner 按 10 倍额度计费，而 217/223 个插件是纯 Python；真实 import 在 CI 上对含原生扩展的包必然是假阳性（cp314 的 `.so` 无法在 py3.12 加载），插件业务代码还依赖 DriFox 宿主模块。明确验不了的一项：`.so` 文件名不含 CPU 架构（mac arm64 与 x86_64 同名），架构错配无法静态判定
### 🔧 bili-scroll v0.2.4：MCP 壳 bridge.json 验活，修 app 重启后首连崩溃
- **症状**：app 重启后 `bili` MCP 首连必失败，日志报 `连接服务器 'bili' 失败: Expecting value: line 1 column 1 (char 0)`；手动重连一次即恢复。spawn 到失败仅约 2 秒，且无任何子进程 stderr 输出
- **根因**：MCP 壳 `server.py` 的 `_main` 对 `bridge.json` 只查**存在性**。app 重启后磁盘上残留的是上次实例写的过期文件（端口/token 已失效），壳据此跳过等待直接开始 stdio 握手——握手本身不需要控制端点所以成功；随后 `list_tools` 按 bridge.json 里的旧端口发请求，连接失败使壳进程崩溃退出，客户端读到 EOF，SDK 把空流报成 JSON 解析错误。等插件 UI 加载、控制端点重启并重写 `bridge.json` 后重连即成功，形成「首连必败、重连就好」的模式
- **修复**：`_main` 先经 `_endpoint_alive()` 对 bridge.json 里的端口做 `/healthz` 验活；文件不存在或端点不通一律走 `_wait_bridge()` 轮询（每轮重读端口），等端点就绪后才握手。含原生扩展解释器（`py -3` 指向系统 Python 3.12）时控制端点未就绪的场景同样被覆盖
- **验证**：`_endpoint_alive` 有效/过期判定单测通过；真实 spawn 壳进程 + initialize 握手成功（serverInfo `bili-scroll 1.28.1`）；app 内实连 62 工具稳定
### 🔧 bili-scroll v0.2.3：依赖包名修正 + MCP 入口跨平台
- **症状**：macOS / Linux 上开启 `bili` MCP 报 `[Errno 2] No such file or directory: 'py'`；即便能起壳，插件 UI 装载也报 `ImportError: cannot import name 'login_v2' from 'bilibili_api'`，控制端点起不来导致 MCP 拿不到工具表
- **根因（依赖）**：`dependencies.pip` 写的是 PyPI 包名 `bilibili_api`（MoyuScript 的老包，停更在 9.1.0/2021），而 vendor 代码 `mcp_server.py` / `bili_impl.py` 用的是 `bilibili-api-python`（Nemo2011 fork，17.x）的 API，`login_v2` / `opus` / `homepage` 老包一概没有。CI 按 manifest 拉依赖，于是每个平台打包进去的都是老 SDK
- **根因（入口）**：`.mcp.json` 写死 `command: py` + `args: [-3, …]`，这是 Windows Python launcher 专属写法，macOS/Linux 无此命令
- **修复**：依赖改为 `bilibili-api-python>=17.4.1,<18`（与 `vendor/bilibili-mcp/requirements.txt` 对齐）；`.mcp.json` 入口改为 `python3`，去掉 `-3`（壳内 `_bootstrap` 仍会按 bridge.json 自举到带 mcp/httpx 的解释器）
- **验证**：本地 deps 换装 17.4.2 后 `bili_impl` 导入成功、patch ⑨ 正常打上、62 个工具注册；控制端点 `/healthz` 与 `/api/tools` 正常；stdio MCP 壳端到端握手成功并拉到 62 个工具
### 🔧 browser v1.6.2：MCP 入口跨平台
- `.mcp.json` 的 `command: py` + `args: [-3, …]` 为 Windows Python launcher 专属写法，macOS/Linux 上 MCP 直接报 `[Errno 2] No such file or directory: 'py'`；改 `python3` 并去掉 `-3`（壳内 `_bootstrap` 自举机制不变）
### 🔧 live-data v0.1.1：修复四工具全部返回「未知工具：」的致命分发 bug
- **症状**：finance_live / dev_live / weather_live / misc_live 任一调用都返回「未知工具：」（名为空），插件自上架以来从未真正执行过；schema 注入与注册均正常，仅执行层失败
- **根因**：四工具共用单一 `_impl`，靠 `getattr(tool_ctx, "tool_name")` 区分；但宿主注入的 tool_ctx 是 dict 且不含工具名（kwargs 也无 `__tool__` 键），getattr 对 dict 恒返回默认值空串，全部落入「未知工具：{tool}」兜底分支
- **修复**：每工具注册独立包装函数硬编码名字（`_finance_live_impl` 等），共享 `_run_tool` 做分发与异常归一；删除不可达的 getattr/`__tool__` 取名逻辑
- **验证**：新增 7 条分发回归测试（含 ToolExecutor 端到端 seam）全绿；运行时 10 个真实分支逐一联网实测全通（汇率/股票/指数/金价/npm/PyPI/GitHub/天气/B站/IP）

### 🔧 docx-designer v0.3.1：大表格分页丢内容 + 拖拽失效修复
- **pptx 大文件预览空白**：`setHtml` 超 ~2MB 静默不渲染（光大售前 PPT 渲染出 39MB HTML，表现为状态栏「已打开」但内容不刷新）；>1.5MB 自动改走本地文件加载（`plugin_data/docx-designer/preview_a/b.html` 轮换防缓存），qwebchannel.js 用 QFile 读 qrc 资源内联进页面，file:// 加载下拾取/标注桥照常可用；另图片按 blob 哈希去重（同一 logo 多页/多层复用只嵌一份）
- **pptx 版式/母版背景丢失**：此前只渲染 slide 自身形状（模板背景图/装饰件在版式的非占位符形状里，MindSpore 封面山景图整张丢失）；现在版式与母版非占位符形状垫底渲染（`showMasterSp="0"` 时跳过母版层），背景填充链 slide→layout→master 逐级取（支持图片填充）；版式/母版锚点 `:L`/`:M` 前缀区分
- **多段单元格整段丢失**：单元格解析此前只回传首段 runs，渲染层随之丢掉其余段落（简历类文档正文几乎全在大表格单元格里）；改为逐段落收集：块级 `<p class=cp>` 渲染 + 平铺 runs（`\n` 分隔）兜底页眉页脚；页眉页脚表格同链路受益
- **超页大表格被裁剪**：JS 装箱分页的溢出处理只在页内已有多个元素时才把元素挪到新页，单元素超页高时直接留下被 `overflow:hidden` 裁剪（29 行简历大表第 20 行后全部不可见）；新增 `_splitTable`：表格溢出时**在当前页就地按行装箱拆页**（以页面 body 实测高度为界，页 1 剩余空间被表格首行填满，同 Word 行为），断点回退到整行网格起点（colspan 和 ≥ 总列数才断，避免切碎 rowspan），单行超页时按段落拆行续排（单元格逐段落渲染为块级 `<p class=cp>`，续行重复原单元格结构、尾段搬入下页），无法再拆才硬断兜底；无头 Chrome 实测各页 body scrollHeight=clientHeight 零溢出
- **拖拽打开失效**：预览区被 QWebEngineView 铺满，拖拽事件第一接收者是 WebEngine 内部 delegate（focusProxy），落在窗口的 dragEnterEvent/dropEvent 永远收不到；按宿主 card_viewers 同款模式在 delegate 上幂等装 eventFilter（loadFinished/showEvent 补装，防 delegate 重建），拦截 URL 拖拽转 `dropEvent`（同时阻止 Chromium 用拖入文件导航覆盖预览），非 .docx/.pptx 拖入给状态栏提示
- **验证**：真实 3 页简历经无头 Chrome 跑分页 → 29 行拆进 5 页、全量文本探针命中；测试 39→42 条（多段单元格 runs/`<br>` 渲染/分页 JS 拆表分支）

### ✨ docx-designer v0.3.0：pptx 预览与拾取标注
- **pptx 预览**：python-pptx 解析 → 固定画布绝对定位渲染（每页一张 slide）；文本框/占位符（字号/颜色/加粗/对齐/行距，版式占位符回退）、图片、表格、形状填充；图表/媒体降级占位
- **拾取/标注**：pptx 锚点 \`幻灯片:元素\`（0 起），复用同一套拾取回填、截图、标注持久化与发送流程；\`format_pick\`/\`format_annotations\` 按 pptx 语义描述
- **接入**：打开对话框与拖拽支持 \`.pptx\`；≡ 菜单缩放对幻灯片生效（deck zoom）
- **依赖**：deps 预置 python-pptx 1.0.2 + Pillow 13（cp314 win32）+ XlsxWriter；测试新增 4 条（解析/字体回退/表格/渲染）

### ✨ docx-designer v0.2.5：docx 文档设计模式（预览 + 拾取 + 标注）
- **预览**：python-docx XML 流解析 → 自生成 HTML（QWebEngineView 分页视图，sectPr 页面尺寸/边距 + JS 装箱分页 + 页眉页脚随页重复）；样式链继承（basedOn）、多级编号（numbering.xml 状态机，中文数字/字母/罗马）、段落属性（对齐/缩进/段距/行距）、run 字号颜色字体、表格 vMerge/gridSpan 与 tblGrid 列宽、内嵌图片、OMML 公式 HTML/CSS 模拟
- **拾取**：「拾取」态点击元素 → 锚点（body 块索引）+ 类型/样式 + 全文文本 + 区域截图回填输入框（QWebChannel），连续拾取连续追加
- **标注**：「标注」态点击元素写注释（角标编号 + 悬浮 tooltip），标注按文档路径持久化（重开恢复），悬浮可改；「≡ → 发送标注」把全部注释一次性回填供模型逐条修改
- **拦截**：系统打开 .docx 默认进预览窗口（os.startfile / QDesktopServices 链式代理，独立标记不干扰 browser 接管）；≡ → 「用系统程序打开」走 ShellExecuteW/open/xdg-open 系统级绕代理
- **样式还原修复**：页眉页脚此前只解析不渲染（`window.__hdrftr` 未被分页 JS 读取）→ 页眉改结构化表格还原（列宽/rowspan/边框），PAGE/NUMPAGES 域填真实页码，页脚 logo 按原尺寸左对齐，多节文档段落级 sectPr 兜底；样式链 basedOn 合并方向修正（基类先、子类覆盖），Title/Subtitle 字号与居中不再被正文样式覆盖；空 `<w:ind/>` 不再误清继承缩进，无 pStyle 段落补默认样式（1.5 行距/首行缩进 2 字符）；run 支持 szCs/bCs/iCs；段落边框 pBdr 转 CSS；显式分页（pageBreakBefore / br type=page / 分节符）生效且不产生空白页
- **标注管理**：注释浮框新增「删除」按钮（单条），≡ 菜单新增「清空标注」（确认后清空）；删除后序号自动重排并落盘
- **菜单字体**：≡ 下拉显式 setFont + QSS，跟随主题/系统字体
- **分页/域修复**：`pageBreakBefore w:val="0"` 不再误判分页（目录不再每项一页、正文不再错位）；域类型按指令首词精确匹配（PAGEREF 目录页码不再被替换成当前页）；页脚文本框内 PAGE 域正确转 `{{page}}`
- **页眉页脚拾取/标注**：页眉页脚容器挂 `data-anchor="header"/"footer"`，同锚点多页同步角标；回填与发送文本标 [页眉]/[页脚]
- **重新加载**：≡ 菜单新增「重新加载文档」，外部编辑后刷新预览并保留拾取计数与标注
- **确认弹窗**：清空标注改用宿主统一 `ConfirmDialog`（MaskDialogBase 遮罩风格），不再用 QMessageBox
- **依赖**：python-docx + lxml（deps/ 预置 cp314 win32）；测试 35 条（解析/渲染/标注格式/页眉页脚/拦截判定）
### ✨ browser v1.6.0：拦截本地 PDF 打开进内置浏览器
- **拦截**：本地 .pdf（磁盘路径 / file://）默认进内置浏览器（WebEngine PdfViewerEnabled 内嵌渲染），配置键 \`intercept_pdf\`（默认开，拦截设置面板可关）
- **实现**：redirect_config 新增 \`_is_local_pdf\` 判定（\`_is_local_html\` 重构为通用 \`_is_local_doc\`）；\`_page_factory\` 开启 \`PdfViewerEnabled\`（Qt 5.13+，缺失时防御性跳过）
- **测试**：新增 \`tests/test_redirect_pdf.py\` 5 条（判定/开关/总闸/html 回归）
### 🔧 browser v1.5.3：用户数据迁到 `plugin_data/browser/`，插件更新不再丢
- **问题**：书签/历史/下载记录（`browser.db`）、拦截配置（`browser-redirect.json`）、登录态 `profile/`、拾取截图 `picks/`、MCP 截图 `screenshots/` 全落在插件安装目录 `~/.drifox/plugins/browser/data/`，而插件升级是整目录替换，更新即丢
- **修复**：新增 `ui/paths.py` 统一解析落点，走能力池 `storage.data_dir`（返回 app_data 根）自拼 `plugin_data/browser/`；能力池不可用（MCP 子进程 / 纯逻辑单测）回退 `~/.drifox`。`data.py`、`profile_manager.py`、`redirect_config.py`、`design_mode.py`、`control_server.py` 五处路径全部改走它，`cache/` 可再生不迁
- **迁移**：首次访问自动把旧目录的 `browser.db` / `browser-redirect.json` / `picks` / `screenshots` / `profile` 复制到新位置，**复制不删**，旧目录留作回滚；全部成功才写 `.migrated-from-plugin-dir` 标记，被文件锁打断则下次重试
- **注意**：登录态 profile 要重启 DriFox 才切到新路径（运行中的 WebEngine 仍持有旧 profile 实例）
- **测试**：新增 `tests/test_browser_paths.py` 6 条（落点、helper 同源、文件+目录迁移、只迁一次、目标已有内容不覆盖、无旧目录空跑），`6 passed`

### 🔧 browser v1.5.2：外部打开彻底绕开代理链（v1.5.1 未修净）
- **v1.5.1 为何不够**：剥链只认 `_drifox_redirect` 标记，而实机上收到的 `resolved` 是一个**丢了标记的旧版代理**（`<function _redirect_os_startfile at ...>`），被当成原生入口直接调用，于是又走拦截进内置浏览器；日志实锤 `resolved=<function _redirect_os_startfile>`、`stash=None`
- **根因**：`install_redirect` 接管时用 `elif _orig_os_startfile is None: = prev_sf` 兜底，把「无标记的旧代理」存成了原始入口；安装日志里那次也没打印「接管热重载遗留的 os.startfile 代理」
- **修复**：代理判定改为「`_drifox_redirect` 标记 **或** `__name__` 命中 `_redirect_os_startfile` / `_redirect_webbrowser_open` / `_redirect_execute_bash` 或类身份」，`_strip_proxy_chain(fn, attr)` 逐层剥到原生（8 层上限防自环），webbrowser / QDesktopServices / os.startfile 三处接管统一走它
- **外部打开**：`open_url_external()` 不再依赖 `os.startfile` 的代理链，直接 `ShellExecuteW`（Win）/ `open`（macOS）/ `xdg-open`（Linux），从根上断掉回环
- **兜底**：`_orig_os_startfile` 为 None 时 `_redirect_os_startfile` 内部改走 `_shell_open`，不再 `TypeError`
- **验证**：探针复现实机现场（新代理 → 无标记旧代理 → 原生），三层接管后解析出 `<built-in function startfile>`，自环返回 None，原生原样返回；`py_compile` 通过

### 🔧 browser v1.5.1：修复「在外部浏览器打开」回环到内置浏览器
- **问题**：工具栏外链按钮走 `open_url_external()`，原实现只取一层 `_drifox_orig_startfile`。热重载接管若把旧代理当成「原始入口」存下，取回的 orig 本身仍是拦截代理，调用后重新走 `_try_intercept` → 内置浏览器新标签，而函数末尾照旧 `return True`，状态栏还报「已在系统默认浏览器打开」
- **修复**：新增 `_unwrap_startfile()` 沿 `_drifox_orig_startfile` 逐层剥代理（最多 8 层，兼容自环），剥不干净退回模块 stash `_orig_os_startfile`；仍不可用则 Windows 走 `ctypes.windll.shell32.ShellExecuteW`（不经过 Python 层任何 patch，必然落到系统默认浏览器）
- **诊断**：新增 `[browser-external]` 日志，每次外部打开打印 `os.startfile` / resolved / stash 三个对象，代理链异常可直接定位
- **验证**：剥链逻辑用四种代理形态（双层代理 / 断链 / 原生 / 自环）探针验证全通过；`py_compile` 通过

### ✨ browser v1.5.0：Design Mode（点页面元素直接进对话输入框）
- **交互**：工具栏 `⌖` 按钮、`Ctrl+Shift+C`、右键菜单「选取此元素」三条入口；鼠标移动高亮元素，点击后把 HTML、过滤后的计算样式、元素截图（外扩 40px）追加到输入框，可连续点多个，`Esc` 退出
- **实现**：事件挂在 `view.focusProxy()` 上（Qt WebEngine 实际渲染控件），页面内只跑无状态 `runJavaScript` 查询，高亮框是 Python 侧透明 QWidget，不污染页面 DOM
- **回填**：走能力池 `caps_for("input.write")`，首次覆盖后续追加，`focus=False` 保证不抢焦点（否则无法连续拾取）
- **限制**：closed shadow DOM 只能选到宿主，跨域 iframe 只能选到容器，拿不到 matchedCSSRules（那需要 CDP）
- **附带**：刷新/停止按钮移到地址栏右侧
- **验证**：`tests/test_browser_design_mode.py` 11 条纯函数单测通过；`validate_plugins.py` OK

### 🔧 ssh-toolkit v0.4.4：本地路径黑名单豁免 `~/.drifox/workspaces`（项目工作区误伤）
- **问题**：`~/.drifox` 整棵在硬黑名单，DriFox 项目工作区 `~/.drifox/workspaces/<proj>` 恰在其下，ssh_upload/ssh_download 对工作区文件一律拒绝，`allow_paths` 显式放行也救不回（硬黑名单优先于边界判定）
- **修复**：`tools/_guard.py` 新增 `_EXEMPT_SUBTREES` 豁免子树，仅放行 `~/.drifox/workspaces`；`_dir_blocked` 命中豁免子树即跳过目录黑名单。`.drifox` 根下其余位置（connections.json 等凭据落盘）仍拒绝；凭据文件名黑名单（.env / *.pem / sessions.db…）与 workdir/allow_paths 边界在豁免子树内仍生效
- **测试**：`tests/test_guard.py` 新增 `test_drifox_workspaces_exempt_from_block_dirs`（豁免子树内放行 / 子树外 connections.json 仍拒 / 子树内 .env 仍拒）；ssh-toolkit 全量 70 passed, 1 skipped

### 🔧 ssh-toolkit v0.4.3：`ssh_exec` 的 schema 说明写入 tmux 长期会话指引
- **问题**：插件执行链路固定 `client.exec_command()` + 同步轮询到进程退出，超时即关通道，长任务（编译、训练、服务）随通道一起死。此前 README 里没有任何 tmux 说明，AI 读不到 `registry.register` 之外的文档，实际会直接 `ssh_exec("make")` 然后超时失败
- **修复**：`tools/exec_tool.py` 的 `ssh_exec` schema description 直接写入判据与四条命令——`has-session || new-session -d`、`send-keys ... Enter`、`capture-pane -pt S -S -300`、`list-panes -F '#{pane_dead}'`，并附 `cmd; echo __RC=$?` 取退出码写法；同时写明两条硬约束（禁 `tmux attach`，它永不返回；`exec_command` 走非 login shell，PATH 不全时用 `bash -lc` 包一层）
- **为何放 schema**：工具说明是 AI 唯一能读到的位置；README 面向人类，对模型不可见
- **文档**：README 新增「tmux 长期会话」一节，含同一套命令、退出码取法与本插件场景下四个限制（禁 attach / PATH 不全 / 无 cwd env 参数 / 会话名靠约定），供人查阅
- **无行为变更**：仅说明文本与文档，不改执行链路；`python -m py_compile` 通过

### ✨ 新增 chrome-classics v1.0.0：Chrome 热门主题移植（四套主题，两套带壁纸）
- **来源**：Chrome Web Store 主题分类榜单（`chromewebstore.google.com/category/themes`）+ 主题详情页安装量。经 CRX 下载（`clients2.google.com/service/update2/crx`）剥离头部解 zip，读 `manifest.json` 的 `theme.colors` 原色值与 NTP 壁纸
- **四套主题**：`slinky-grey` 斯林基·中性灰（上游 Slinky Elegant，900K/★4.5，零彩色只靠灰阶）、`amoled-black` 真黑·AMOLED（Into The Black Hole，600K/★4.6，`#000` 底靠 4~9% 白叠加建层次）、`shaded-purple` 紫雾（Shaded Purple，100K/★4.7，含原壁纸）、`forest-sunset` 森林日落（Forest environment，100K/★4.4，1920×1080 插画）
- **背景图**：`shaded-purple` / `forest-sunset` 从上游 NTP 壁纸生成 `scene.jpg`（长边 1600，JPEG Q88）与 `sidebar.jpg`（居中竖裁 1:4 → 480×1920，森林加高斯模糊 0.6）。两套纯色上游无壁纸，只用纯色层
- **关键坑（已规避）**：`design_tokens._COLOR_ALIASES` 把 `accent`/`text_primary`/`selected_bg`/`hover_bg` 当作别名**来源**，故 yaml 里写 `text_accent`/`text_secondary_hover`/`tab_active_bg`/`tab_hover_bg` 全部静默失效（白名单里有名但不会被读）；`input_glow_preset` 在 `refresh()` 第 4 步会覆盖同名单个发光 token，写 preset + 自定义值等于自定义值无效。本插件因此不写 preset，直接写六个 `input_glow_*` 强度值
- **验证**：`validate_plugins.py` OK；yaml 解析 + 颜色格式 + 图片存在性 + int token 未加引号全过（105 token/套，零死 token）；PySide6 离屏渲染四张预览图确认卡片/描边/输入框层次可分辨；`generate_marketplace.py` 已收录（218 插件）

### ✨ 新增 showcase v1.0.0：成果展示工具（模型主动把文件/图片推成果栏）
- **形态**：纯 `tools` 插件，零 UI 组件。宿主侧 `ToolResult.artifacts` 即自动挂消息卡片成果栏（`app/widgets/inline_artifact_panel.py` 五类 kind 分控件渲染），无需声明 `ui.artifacts.show`
- **工具**：`showcase(paths, caption?)` — `paths` 支持混合文件与目录（目录递归只收图片/视频/网页/文本这些可预览扩展名，避免把代码仓库推上成果栏）；单文件时 `caption` 落到条目上；单次上限 50 项（对齐 `normalize_artifact_items` 落库上限），超出提示剩余数量
- **与 workbuddy `present_files` 的差异**：后者只把清单渲染进正文并写自有 `_state` 面板，不走宿主成果栏；本插件直接产出 `artifacts` 条目，图片有缩略图、条目可单击预览/双击打开/拖拽导出
- **降级**：老宿主无 `artifacts` 字段时 `TypeError` 兜底，退化为正文列出路径，不失败
- **验证**：`plugins/showcase/tests/test_showcase_tool.py` 10 组用例（单图带说明/目录递归去二进制/绝对路径/缺失/空参/上限截断/预览摘要闭包/schema/register 契约）全过；`test_showcase_load.py` 经宿主 `PluginToolLoader.load_plugin_tools` 真实加载，注册为 `plugin:showcase`、danger=safe、schema 进入工具列表；`validate_plugins.py` OK；`generate_marketplace.py` 已收录

### ✨ jimeng v1.2.0：成品与登录暂存改落 `plugin_data`，不再写插件安装目录
- **改动**：`tools/jimeng.py` 的路径根由 `<app_data>/plugins/jimeng` 改为 `<app_data>/plugin_data/jimeng`（函数 `_plugin_dir` 更名 `_data_dir`），成品默认落 `plugin_data/jimeng/generated/`，登录暂存落 `plugin_data/jimeng/pending_login.json`
- **原因**：插件安装目录随升级/重装被覆盖，可能只读；成品属于用户数据，按项目约定应放 `plugin_data/<name>/`
- **同步**：`_workdir()` 回退目录、`download_dir` 参数 schema 描述、README 两处路径说明
- **验证**：pytest 48 例全过；`validate_plugins.py` OK；`generate_marketplace.py --check` 一致（jimeng 1.2.0）
### ✨ jimeng v1.1.0：登录全程自动化（傻瓜式）
- **login 一条龙**：调 `action=login` 即自动调起系统默认浏览器进入授权页（`webbrowser.open`，跨平台），并原地阻塞等待授权完成（CLI `--poll=120`），成功直接返回登录结果；验证码已随链接自动带上，用户只需登录+点同意
- **超时续接**：120s 未完成返回 pending，再调 `login` / `checklogin` 继续阻塞等待（`checklogin` 默认 poll 30→120）；仅无桌面会话导致浏览器调不起时才降级为手动打开链接
- **工具 schema 写明触发场景**：画图/海报/插画/视频/动画/放大图片及即梦、Dreamina、文生图、图生视频、seedance 等关键词
- **SKILL.md 瘦身**：删除登录操作说明（工具层全自动），仅保留一行兜底；「常见错误」表同步
- **验证**：pytest 48 例全过（3.13）；实测真实授权链路（浏览器拉起 → 登录 → 点同意 → 阻塞返回成功）
### ✨ code-animation-styles：新增插件图标
- **来源**：即梦 text2image，5.0Pro（2k，1:1），提示词为「深蓝→紫罗兰磨砂渐变圆角方形 + 白色代码括号与贝塞尔动画轨迹三球」，4 张备选选构图最规整者
- **处理**：System.Drawing 裁中央方形（避开左上角「AI生成」水印）→ 256×256 高质量缩放 → 圆角透明（半径 22.6%），light/dark 同图
- **manifest**：补 `icon` 字段（light/dark）；v0.1.1 换用 5.0Pro 重生成图标（初版 5.0 默认模型质感不足且水印入画）
### ✨ 新增 code-animation-styles v0.1.0：341 种代码动画风格提示词库（纯技能形态）
- **内容**：十大系列 341 种风格提示词（AG 代码样片 26 / M 动态风格 40 / K 卡通画风 38 / Z 中国风 15 / H 现成版式 12 / L Lemo-Opuscar 59 / V mg-styles-15 15 / X code-video 31 / R 照参考学来的 7 / O 奥斯卡 98 部 98），193 种带静帧 jpg；附离线挑选页 `风格挑选.html`（自包含，双击即用）
- **形态**：纯技能插件（仅 `skills` 组件）。`SKILL.md` 只留路由面（触发/第一动作/渐进加载/边界硬停止），工作流契约（每步输入/输出/转移条件/失败路线）下沉 `references/workflow.md`，提示词详略分寸与公共函数内联规则在 `references/prompt-craft.md`，触发评测（正反例 + 2 真实任务 + 1 UI 动效边界任务）在 `evals/trigger-eval.json`
- **数据资产自包含于技能目录**：`skills/code-animation/styles/`，AI 检索入口为 `styles/INDEX.md` 全量索引（341 条：编号/名称/适合/关键词/静帧标记）；M 系列 8 个风格上游文件名即无名称（如 `M14_.md`），INDEX 按编号收录
- **来源与许可**：内容源自社区开源整理（含 Lemo-Opuscar / mg-styles-15 / code-video 三个 MIT 项目），来源说明与第三方 LICENSE 原样保留在 `styles/许可与来源.md`、`styles/第三方许可/`；原作者约定「免费使用、禁止包装成课程/付费 skills 出售」已在 README 完整保留，本插件免费分发
- **数据处理**：从夸克网盘分享包（74.6 MB）提取，剔除 `示例/` 下三个演示 mp4（约 60 MB，AI 用不到），插件体积 14 MB
- **验证**：`validate_plugins.py`（Python 3.10）216 插件通过，本插件 OK；`generate_marketplace.py` 重新生成 marketplace.json（216 条）

### 🗑️ 移除 designkit 插件（服务端封锁第三方 MCP 客户端，实测不可用）
- **症状**：插件启用后连接报 `401 Unauthorized`，端点 `https://designkitmcp.designkit.com/mcp/workbuddy` 返回 `WWW-Authenticate: Bearer resource_metadata=...`
- **实测结论**：`/.well-known/oauth-authorization-server` 声明了 `registration_endpoint`，但 `POST /oauth/register` 对任意 client metadata 一律 `400 invalid_client_metadata`（试穿 12 种 body 组合 + 6 种 UA 伪装）。对照 `POST https://mcp.canva.com/register` 同参数返回 `201` 签发 client_id，排除客户端实现问题。`token_endpoint_auth_methods_supported` 仅 `["none"]`、无 `client_credentials`，token 只能由服务端白名单里的 client 走浏览器授权码流程签发
- **另一条链路**：WorkBuddy 自己的 designkit 连接器不走该 MCP 端点，走 `npm install -g meitu-designkit-cli` + designkit 自有 gateway（`~/.workbuddy/connectors-marketplace/connectors/designkit-buddy-cli/cli.json`），两条独立的授权链
- **移除内容**：删除 `plugins/designkit/`（manifest / `.mcp.json` / README / icon / 内置 3 个 skill 文件）；`downloads_cache.json` 剔同名条目；`marketplace.json` 重新生成（212 → 211）
- **验证**：`validate_plugins.py` 211 插件全过；`generate_marketplace.py --check` 一致
### 🔧 voice-input v0.6.2：修 macOS 结束录音必闪退——autorelease pool 跨事件持有触发 badPop

- **症状**：macOS 上点麦克风能正常开始录音（浮窗计时正常），点结束的瞬间整个 Drifox 闪退，Python 日志无任何异常栈
- **根因**：`ui/recorder_mac.py` 把 `NSAutoreleasePool` 作为实例字段跨事件持有（`start()` 建池存 `self._pool`，`stop_and_save()` 才 drain）。objc 的池是栈式的，Qt 每个事件派发结束都会 pop 自己的池，位于其上层的本池被连带销毁；下一次事件再 `drain` 就走到 `AutoreleasePoolPage::badPop` → `_objc_fatal` → SIGABRT。崩溃报告栈指纹：`_CFAutoreleasePoolPop → -[NSAutoreleasePool drain] → badPop → _objc_fatal → abort_with_reason`，faulting thread 为 `com.apple.main-thread`（主线程，故整个 App 挂掉）
- **修复**：新增 `_autorelease_pool()` 上下文管理器，池与 objc 调用同同步块进出；`start()` / `close()` 各自开池，删除 `_pool` 字段；`stop_and_save()` 改为先 `close()`（内含 stop + release）再打日志，不再有裸 objc 调用在池外
- **回归测试**：新增 `tests/smoke_recorder_mac.py`，在子进程内用 objc 手工 push/pop 池模拟 Qt 每事件语义，跑 3 轮「开始 → 200 次事件 → 停止 → 200 次事件」，同时断言 WAV 头为 16000Hz/1ch/16bit 且数据区非空（防「不崩但录空」的假通过）；非 macOS 或未授权麦克风自动 skip
- **验证**：修复前 `exit=-6`（SIGABRT，stderr 打印 `Invalid or prematurely-freed autorelease pool`），修复后 3 轮全绿；另做 5 轮压力测试（每轮穿插 600 次事件）零崩溃；录音数据有效性实测 3.24 秒录得 104778 字节、时长 3.15s、头 16000Hz/1ch/16bit，与预期 103635 字节吻合；`validate_plugins.py --strict` 中 voice-input 为 OK，`generate_marketplace.py --check` 一致
### ✨ git-panel v2.3.0：AI 生成按钮生成中变停止按钮，可点击取消（原禁用无反馈）
- **改动**：`ui/cards.py` AI 生成启动后按钮切 `AppIcon.PAUSE` 停止图标（原 `setEnabled(False)` 静默禁用，视觉上卡住不动），tooltip 提示「点击停止」；再次点击触发 `_on_ai_cancel`
- **取消链路**：`_AIGenerateTask` 新增 `cancel()`：置位取消事件 + 对活跃 `EngineSession` 调 `cancel()`（宿主契约：turn 随后以 cancelled=True 返回，非阻塞）
- **run 循环改造**：整段 `done.wait(150s)` 改 0.2s 分段轮询，等待期间发现停止立即 `session.cancel()` 打断；重试退避 `time.sleep` 改 `Event.wait`（停止立即生效，不再白等退避秒数）；取消后一律静默 return，迟到结果不回填输入框、不弹错误条
- **验证**：插件 30 例测试全绿；pyright 零新增报错
### ✨ magpie v0.6.0：入口从标题栏常驻 tab 收拢到侧边栏「自定义插件」分组
- **改动**：`ui/__init__.py` 删 `register_titlebar_tab`，改 `register_sidebar_item(group="custom", card_id="magpie:web")`；full 卡与命令 `/magpie:web` 不变；已注册独立 sidebar 项，宿主跳过该卡侧栏兼容派生（`sidebar_plugin_names` 优先），不重复列条目
- **假死自愈保留**：webview 原生化「状态可见、容器不可见」死锁与入口无关，手写 on_click 的自愈探测（先 hide_card 清假状态再 toggle）原样搬到侧栏回调（签名 `(_context)`，对齐 sidebar 回调约定）
- **命令去重**：floating card 与 sidebar item 同 id "magpie:web" 各登记一次命令，账本保首个（card 语义，带 per-window context），无漂移
- **验证**：桩测试 smoke_ui_full_card.py 改断言侧栏注册（item_id/group/card_id/on_click 触发 toggle）通过
### ✨ 新增 13 个专家智能体插件（243 个 @智能体，源自 WorkBuddy 专家市场）
- **专家插件**：experts-tencent / product / engineering / data / finance / marketing / content / sales / ops / quality / legal / consulting / game（按 WorkBuddy 15 分类拆包，campus 与 global 两分类上游 prompt 全缺故未建）
- **数据源**：expert_center.json（429 个专家清单）公开可下；prompt 文件 243 个成功（`baseUrl+/plugins/<plugin>/agents/<name>.md`），185 个上游 COS 404（清单先行、内容未上线，含腾讯专区 9 个），各插件 README 已附缺失名单，待上游补全后重跑 `.test/build_experts.py` 同步
- **形态**：每个专家 = `agents/<name>.md`（frontmatter name/description 原样保留，@ 名按文件名全局去重）；精选场景 27/30 个专家已随分类入库
- **验证**：validate_plugins 全量 205 插件通过
### ✨ 新增 10 个远程 MCP 连接器插件（源自 WorkBuddy 连接器市场）
- **插件**：canva / designkit / fosunwealth / futu-mcp / kdocs / kling-ai-plugin / moomoo-mcp / slack-mcp / tiktok / tripo-3d
- **来源**：WorkBuddy 连接器市场整包（download.codebuddy.ai/connector-agent-plugins/connector-plugins.zip），逐个提取 mcp.json 端点、plugin.json 描述/示例与 ai.workbuddy/assets 图标
- **形态**：统一远程 streamable HTTP MCP（`type: http`），`enabled: false`，用户在设置 → MCP 连接器手动启用
- **认证**：canva / kdocs / slack-mcp / tripo-3d 走 `auth.oauth`；designkit / fosunwealth / futu-mcp / kling-ai-plugin / moomoo-mcp / tiktok 直连（首次使用按工具返回指引授权）
- **技能**：8 个插件随包内置 11 个服务方 AI 技能（canva / designkit / fosunwealth / futu-mcp / kdocs×1 / kling-ai×3 / moomoo-mcp / tripo-3d×2，含 kdocs 569 文件 references 全量 API 指引），manifest 补 `components.skills: true`；frontmatter 扫描确认无 WorkBuddy 专有工具引用
- **验证**：validate_plugins 191 插件全过；marketplace.json 重新生成（顺带修正 jimeng 版本漂移 1.0.0 → 1.0.1）
- **wecom-unified 不收录**：CLI 为 WorkBuddy 定制（a2a 构建依赖宿主网关，vendor 构建直连官方 API 但无 auth 子命令，token 由 WorkBuddy 云端凭其账号态签发，DriFox 下无授权链路）；待企业微信侧有可用凭证来源再评估
- **调研备注**：WorkBuddy 内置 sheetagent MCP 实测为假本地（依赖宿主 editorsdk 127.0.0.1:39099），未移植；市场内 dingtalk/feishu/wecom/tmeet 为 CLI 形态、github/notion/linear/edgeone-pages 库内已有对应，均不重复接入
### 🔧 token-usage v0.1.5：统计口径由「会话内增量」改为「全量求和」——原口径比真实账单小 93.5 倍
- **症状**：用量页签显示的数字远低于实际花费（用户反馈「少得太多，是不是没叠加」）
- **根因**：v0.1.4 采用「净占用/增量」口径，每轮 input 减去同会话上一轮 input。设计动机是 DriFox 每轮请求都会重发整个上下文，直接求和会把同一份上下文重复计几十次。但**服务商就是按全量计费的**，扣掉重发量后得到的「净新增输入」与账单不是同一个量级。实测开发库（590 会话 / 43145 次请求）：prompt 中位数 93K、p90 227K、单会话中位 43 轮，增量口径只保留全量的 1.07%
- **修复**：`ui/data.py` 的 `collect()` 改为每轮 `usage.input` 原样累加，删除 `prev_prompt` 增量基线与 `max(0, prompt - prev_prompt)` 计算。30 天窗口 input 由 18,909,091 升至 2,128,068,413（93.5 倍）；output 与请求次数不变
- **已知失真**（用户确认保留）：API 不返回 usage 时宿主回退本地估算并打 `estimated: True`（实测约 5000 条），这些记录同样计入统计，不做剔除
### 🔧 win-powershell v1.0.8：修超时只杀主进程致孙进程变孤儿，且收尸阶段白等 15s
- **症状**：设置 `timeout` 后超时的命令（如 `npm run dev`、`python -m http.server`）被判定超时，但其拉起的孙进程继续存活占端口与 CPU；且超时最坏要 20s 才返回，远超用户设定的上限
- **根因**：`subprocess.run(timeout=)` 超时时只杀 `pwsh` 主进程，Windows 无 POSIX 进程组语义，孙进程不在 kill 范围；收尸 `communicate(timeout=15)` 在孙进程杀不掉时等满 15s（5 + 15 = 20.1s），护栏退化成 `timeout + 15`
- **修复**：改 `Popen` + `communicate(timeout=)` 拿到 pid，超时时 `taskkill /PID <pid> /T /F` 连带杀树；收尸窗口从 15s 收到 2s（`taskkill` 是同步强杀，返回时杀树已完成，长等无意义），仍杀不掉的 detached 孙进程不再拖累返回；`FileNotFoundError` 捕获挪到独立 try；schema 的 `timeout` 补全默认 120、范围 1-3600 与连带杀树语义
- **实测**（宿主真实工具调用）：杀树生效 5.3s 返回且孙进程 `alive=0`；detached 孙进程杀不掉时 7.1s 返回（修复前 20.1s）、`alive=1`；正常路径 7 例回归全绿（正常输出 / 无输出 / 非零退出码 / stderr 混合 / 空命令 / timeout 夹紧 / 显式 timeout）；marker 文件确认孙进程确已启动，排除「压根没跑起来」的假阴性
- **排障中发现并修掉的引入缺陷**：`communicate()` 返回 `(None, None)` 时，原 `proc.stdout or b""` 兜底会把 `BufferedReader` 对象当字节下传，触发 `AttributeError`（`subprocess.run` 改 `Popen` 的连带效应，原模式永远拿到 bytes）
### 🔧 ssh-toolkit v0.3.0：修 paramiko 加密四件套全为 Windows 产物致 macOS 完全不可用
- **症状**：macOS 上插件无法做任何 SSH 操作。四个加密依赖浅层 `import` 假成功（顶层包 `__init__.py` 不触发原生扩展加载），深层使用时才炸：`nacl.bindings` 报 `No module named 'nacl._sodium'`、cryptography 报 `cannot import name 'exceptions' from '_rust'`、cffi 报 `Version mismatch`、bcrypt 目录整个缺失 → paramiko 完全不可用
- **根因（与前三个 gateway 插件同源，且更彻底）**：deps/ 公共路径混放 Windows 产物 —— `nacl/_sodium.pyd`、`cryptography/.../_rust.pyd` 均为 Windows PE；`_cffi_backend.cp314-win_amd64.pyd` 只在 `deps/win32/`（顶层 cffi 纯 Python 配不到正确 backend）；bcrypt 包目录**完全缺失**（manifest 声明了 darwin/linux 依赖但未 vendor，内容只在 `deps/win32/`）→ paramiko 的加密四件套一个都不可用
- **修复**：新增 `deps/darwin/`（bcrypt 5.0.0 universal2 / cffi 2.1.1 arm64 含 `_cffi_backend.cpython-314-darwin.so` / cryptography 50.0.0 arm64 Rust 扩展 / PyNaCl 1.6.2 universal2 含 `_sodium.so`）；顶层移走 Windows 版 `nacl/` `cryptography/` 及对应 dist-info；保留纯 Python 的 `cffi/`（配 darwin/win32 的 backend）、`invoke/` `paramiko/` `pycparser/`
- **附带修复**：`tests/conftest.py` 原硬编码只注入 `win32`，改为按 `sys.platform` 选当前平台目录优先（darwin/win32/linux），与宿主 `deps_loader` 同语义
- **实机验证**（模拟宿主注入顺序 `deps/darwin` 优先）：四件套深层加载全通；paramiko 5.0.0 加载成功；RSA 2048 密钥生成（过 cryptography/openssl 全链路）；Ed25519 签名验证（过 nacl/_sodium）；bcrypt 哈希（过 _bcrypt）。插件自带测试 47 例全绿（修复前因 conftest 硬编码 + bcrypt 缺失而大面积失败/INTERNALERROR）
### 🔧 gateway-dingtalk / gateway-discord：deps 按平台分目录 — 修顶层 Windows 产物 + 依赖残缺
- **症状**：非 Windows 平台装这两个网关插件后，平台注册不进 `GatewayPlatformRegistry`（表现为「配置 enabled=true 但日志只有『无启用平台』」）
- **根因（与 gateway-feishu `f1696ea8` 同源）**：`deps/` 是公共路径（所有平台都从这里加载），而仓库里提交的是在 Windows 上打包的产物 —— 顶层混放 `.pyd`，非 Windows 平台 import 时抛 `OSError: Cannot load native module`，插件模块加载失败
- **本次排查额外发现两类更严重的缺陷**（两个插件都有）：
  - **依赖残缺**：gateway-dingtalk 顶层 4 个包的**包目录完全缺失**，只剩 dist-info（`frozenlist` / `multidict` / `propcache` / `yarl`），其内容仅在 `deps/win32/` 里存在 → 任何平台（含 Windows）实际都跑不起来；gateway-discord 顶层的 `discord/` 是残缺纯 Python 部分（149 文件 vs `win32/discord/` 的 243 文件）→ 缺失的 94 个文件各平台都加载不了
  - **孤立 dist-info**：包目录不存在却留着 dist-info，会让宿主 `missing_pip_deps` 误判「依赖已就绪」（该函数按顶层同名目录存在与否判定）→ 自动安装被跳过，插件永久缺依赖
- **修复**（统一方案：顶层只留纯 Python，原生扩展按平台分目录）
  - gateway-dingtalk：新增 `deps/darwin/`（7 包 11 个 `.so`：aiohttp 3.14.3 / charset-normalizer 3.5.1 / frozenlist 1.8.0 / multidict 6.7.1 / propcache 0.5.2 / websockets 17.0.1 / yarl 1.24.5）；顶层移走 3 个含 Windows 原生扩展的包 + 4 个孤立 dist-info
  - gateway-discord：新增 `deps/darwin/`（7 包 9 个 `.so`：aiohttp 3.13.5 / audioop-lts 0.2.2 / discord.py 2.7.1 / frozenlist 1.8.0 / multidict 6.7.1 / propcache 0.5.2 / yarl 1.24.5）；顶层移走残缺 `discord/` 与 aiohttp + 5 个孤立 dist-info
  - 两者 `deps/win32/` 均原样保留
- **实机验证**（模拟宿主 `deps_loader` 注入顺序：`deps/darwin` 优先于 `deps/`）：两插件的全部依赖均解析到 `deps/darwin/`；C 扩展实测可用（`multidict._multidict` / `yarl._quoting` / `audioop.getsample`）；`dingtalk_stream` 与 `discord.py 2.7.1` 均正常 import
- **注**：`darwin/discord/bin/libopus-0.x{64,86}.dll` 是上游 `discord.py` wheel 自带的跨平台辅助文件（其 `opus.py` 在 win32 走 `bin/*.dll`、其他平台走系统 libopus），保留以与上游一致
- **Linux 支持说明**：两插件 manifest 均已声明 `dependencies.pip.linux`，由宿主 DepsInstaller 安装时自动补 `deps/linux/`（其 wheel tag 平台串台缺陷已由 DriFox 主仓库 `bbba3a30` 修复）。本次不改 Linux 因 deps 目录命名不含 CPU 架构（`deps/linux/` 装不下 x86_64 与 aarch64 两份 `.so`），需先扩展宿主约定
### 🔧 gateway-feishu v1.2.3：修宿主打包环境 TLS 校验失败致长连接从未建立 + 日志盲区 + 断线补偿
- **症状**：飞书机器人「发了没反应」。宿主日志显示 `[Base Platform] Started` / `[Feishu] Connected successfully (WebSocket)`，看起来一切正常，但进程 `lsof` 只有 localhost 两条连接、**零外部 TCP**；消息发出后 `[Gateway] Processing message` 一条不出现
- **根因（CA 验证失败，真因）**：DriFox 打包环境（PyInstaller）下 OpenSSL 默认 CA 路径解析失效，`wss://msg-frontier.feishu.cn` 在 TLS 握手阶段即挂，报 `[SSL: CERTIFICATE_VERIFY_FAILED] self-signed certificate in certificate chain`。长连接从未建立 → 消息全丢。同源错误也命中宿主 `urllib`（Installer 上报下载量失败）
- **假信号（误导排查的关键）**：`connect()` 的 `self._connected = True` 在起 WS 线程后**无条件置位**，不校验真实连接结果；`[Base Platform] Started` 也只在 `connect()` 返回 True 后打，而 True 来自上述硬编码。故「连接成功」日志与「实际零连接」并存，误导排查方向（期间误判两轮：先归因依赖装错平台、再归因连接被测试实例挤掉）
- **修复一（CA 分层兜底）**：模块顶层 `_ensure_ca_bundle()` + `_ssl_context()` + `_patch_lark_ws_connect()`
  - 探测顺序：`SSL_CERT_FILE` 已设 → 尊重；默认 context 能加载证书 → 不介入；有 truststore → 用系统信任库（可解企业代理自签 CA）；否则回退 certifi `cacert.pem` 写 `SSL_CERT_FILE`（实测 121 张根证书，宿主打包环境自带 `Contents/Frameworks/certifi/cacert.pem` 可用）
  - lark SDK 的 `_ws_connect_kwargs()` 硬编码只返回 `{"proxy": None}`、不暴露 ssl 入口，故包装该模块级函数补 `ssl` 键（websockets 15 从 `**kwargs` 取 `kwargs["ssl"]`，见 `asyncio/client.py` 的 `setdefault("ssl", True)` 分支）
- **修复二（日志桥接，可观测性）**：插件原用 `logging.getLogger(__name__)`，而宿主日志系统只给 loguru 配 sink（无 InterceptHandler）→ `[Feishu]` / lark SDK 的 `[Lark] connect failed, err: ...` **一条都不落盘**，排查全程盲猜。新增 `_bridge_lark_logging()`：给 root logger 挂转发器，把 `Lark` 一族记录按级转入 loguru（DEBUG 保留，因 sink 级别为 DEBUG；降 TRACE 会被过滤）
- **修复三（被动断线补偿）**：lark SDK 的 auto_reconnect 只覆盖自身驱动协程内的重连窗口；驱动协程退出后 `start()` 返回、ws 线程结束、loop 关闭，而 `_connected` 仍为 True 无人复位 → 宿主停在「假连接」直到重启。新增 `_schedule_ws_reconnect()`（线性退避 2/4/6/8/10s，上限 `_max_reconnect_attempts`，可被 `_stop_event` 打断）+ 抽出 `_spawn_ws_thread()` 供首次连接与重连共用；`connect()` 重置退避计数
- **附带**：`_on_feishu_message` 三处链路打点（收到原始消息 / 消息待分发含 `handler_set`/`loop_running` / 已投递至宿主 handler），用于区分「WS 没收到」与「收到后 handler 丢失」
- **测试**：新增 `tests/test_feishu_host_selfheal.py` 12 例 —— CA 三分支（显式环境变量尊重 / 默认可用不介入 / 失效回退 certifi）+ truststore 优先分支；日志桥接（转发 / 级别保留 / 只转发 Lark 族不吸噪音 / 幂等）；重连（拉起新线程 / 尊重 stop_event / 达上限复位 `_connected` / connect 重置计数，末者走 AST 断言重置早于起线程）
- **实机验证**：修复后宿主日志出现 `[Lark] connected to wss://msg-frontier.feishu.cn/ws/v2?...` + `ping success` + `receive pong`（此前从未落盘），`lsof` 确认 `198.18.0.1:55730->198.18.0.148:443 (ESTABLISHED)`；发消息后完整链路贯通：`收到原始消息` → `消息待分发 handler_set=True` → `已投递至宿主 handler` → `[Gateway] Processing message` → `AI completed, response_len=59`
- **已知存量问题（未处理，非本次引入）**：`tests/test_gateway_feishu_lifecycle.py` 3 例失败（`test_disconnect_stops_ws_thread_and_loops` / `test_disconnect_is_idempotent` / `test_connect_defensive_cleanup_when_thread_alive`，报 `No module named 'lark_oapi'`）—— 把本次改动 stash 后基线同样失败
- **验证**：新增 12 例全绿；`tools/validate_plugins.py --strict` 中 gateway-feishu 为 OK；`tools/generate_marketplace.py` 一致性通过
### 🔧 project-dashboard v0.2.4：修「切到项目看板 tab 却显示会话内容」+ QThread 析构致命错误
- **症状**：欢迎卡片点「📊 项目看板」tab，body 显示的是会话列表；日志只有 `[project-dashboard] UI components registered`，`collect done` / `collect error` 从未出现
- **根因一（Python 模块名撞车，主因）**：宿主 `UIPluginRegistry.load_plugin` 把每个插件的 ui 目录逐个 `sys.path.insert(0, ...)`，后加载者排前面。本插件 `ui/__init__.py` 用顶层裸名 `from collector import build_cache_key`，而 token-usage（本机同期装）也有 `ui/collector.py` → 本插件拿到的是**对方的** collector（其 `build_cache_key()` 无参，本插件传 `project_root`）→ `TypeError` 冒到宿主 `_render_welcome_body` 的 `except Exception: pass` → 函数末尾回退 `_render_sessions_body` → 用户看到会话列表。全程零日志
- **取证**：照抄宿主加载顺序与 `str(Path/"ui")` 路径形式的最小夹具：`sys.path[0:2] = [token-usage/ui, project-dashboard/ui]`，`collector 解析到 = .../token-usage/ui/collector.py`，`build_cache_key 签名 = () -> tuple`，`render 抛 TypeError: takes 0 positional arguments but 1 was given`
- **根因二（QThread 析构 UB，潜伏）**：`start()` 把 `w.finished` 同时接到 `_on_done`（首行 `self._thread = None` → QThread 失去最后引用即刻析构）与 `t.quit`（异步生效，此刻 `exec()` 仍在跑）→ Qt `qFatal: QThread: Destroyed while thread is still running`，缓存写入等后续代码到不了。这是 token-usage 在 v0.1.3（`a9cd0d34`）修过的同一类坑，project-dashboard 未跟上
- **修复一**：`ui/__init__.py` 与 `ui/collector.py` 的本插件子模块引用全部改相对导入（`from .dashboard import` / `from .collector import`），并删除 `register_ui` 里的 `sys.path.insert(0, ui_dir)` —— 宿主 spec 按文件路径加载 `ui/__init__.py`，`submodule_search_locations` 自动带上 ui 目录，相对导入可用
- **修复二**：对齐 token-usage 的线程模型 —— ①采集线程退出改由 `worker.run()` 内 `QThread.currentThread().quit()`（先 quit 再 emit，`quit` 由本线程 exec 消费，线程安全）；②缓存写入/日志前移到 worker 线程的 `_finalize_collect()`（就地生效，不经跨线程信号）；③`_on_done` 降级为幂等兜底；④采集完成通知优先走 `UIEventBus(EV_WELCOME_TAB_REFRESHED)`（任意线程发布安全），回退分支加主线程守卫
- **回归测试**：新增 `tests/test_project_dashboard.py` 12 例 —— AST 断言禁止顶层裸名导入/禁止 `register_ui` 动 `sys.path`、`run()` 内 `quit` 必须早于 `emit`；模块解析断言（`collector`/`dashboard` 必须指向本插件）；撞车场景端到端（project-dashboard + token-usage 同载，render_func 不得抛异常）；`_finalize_collect` 无信号收尾；`worker.run()` 直调（等价信号投进死线程）后缓存仍就绪；`_scan_files` 跳过噪音目录；`build_options` 四宫格结构可 JSON 序列化
- **测试有效性**：注入 3 处变异（`from .dashboard` 还原为 `from dashboard`、`register_ui` 恢复 `sys.path.insert`、`quit` 挪到 `emit` 之后）全部精确打红，还原后 12 例全绿
- **实机/夹具验证**：修复前夹具 `TypeError` + 回退会话列表；修复后 `collector 解析到本插件`、`build_cache_key 签名 (project_root: str, ...)`、`render` 正常返回占位并在采集后出图（`CHART-OK`）；`_finalize_collect` → `_release` → `_on_done` → `run` EXIT 顺序无 Qt FATAL
- **已知存量问题（未处理，非本次引入）**：`dashboard.py` 的 `names`/`files` 两个未使用变量（ruff F841，基线即有）；`tests/test_context_stats.py` 6 例失败（干净基线同样失败）
- **验证**：`ruff check` 本插件无新增告警；`tools/validate_plugins.py --strict` 中 project-dashboard 为 OK；`tests/test_project_dashboard.py` 12 例 + `tests/test_token_usage.py` 68 例全绿

## 2.11.9 (2026-10-15)
### 🔧 token-usage v0.1.4：修热力图悬停提示超出可视区被裁剪
- **症状**：欢迎卡片「🔢 用量」tab 里悬停热力图格子，tooltip 被容器裁掉 —— 截图显示右侧近边缘列的提示右半截消失
- **根因（纯 CSS 伪元素无法测量自身几何）**：tooltip 走 `.tu-cell:hover::after` + `content:attr(data-tip)` 居中展开，伪元素测不到自身宽度，只能靠 `.tu-week:nth-last-child(-n+3)` 硬编码「右侧 3 列翻到左边」。但卡片宽度是动态的（主程序按 `parent_width - 20` 算，下限 320px），列宽随宽度变化，近边缘列（如截图中的第 51 列）仍在兜底范围之外 → 提示右半截溢出，被骨架的 `html{overflow:hidden}` 裁掉。左侧边缘列同样无兜底
- **取证**：离线探针逐列 hover 53 列并读几何 —— 旧实现全部走伪元素（`getComputedStyle(cell,'::after').width` ≈ 140-145px），右边缘仅 3 列翻转；用户截图被裁的列落在翻转范围之外，闭合证据链
- **修复（JS 自绘 + 视口双向钳制）**：`data-tip` 只存文案；`.tu-grid` 上加内联委托事件（`onmouseover` / `onmouseout`），驱动 JS 自绘的 `#tu-tip`（`position: fixed` 挂 `body`）。展示时 `getBoundingClientRect()` 实测格子与 tooltip 尺寸，左右用 `Math.max(4, Math.min(centered, innerWidth - w - 4))` 钳制、上方放不下则翻到下方、下方也超界则贴底 —— 侧边列、底行、窄窗口都不会溢出。删除旧的伪元素规则与 `nth-last-child` 硬编码
- **为什么用内联事件属性而非 `<script>`**：宿主经 `innerHTML` 注入插件片段，HTML 规范下 `<script>` 不执行（同 calendar 插件用 `onclick` 切月视图），故事件挂在 `.tu-grid` 属性上（一个属性覆盖全部格子，省 HTML 体积）。已验证内联属性含 `<`/`>`/`&&`/引号时穿过宿主 markdown→HTML 管线不被转义破坏
- **为什么用 `fixed` + `body`**：宿主骨架的 `html`/`body` 无 `transform`/`perspective`/`filter`（已核实），`fixed` 相对视口可靠；挂在 `body` 下则不被 `#content-placeholder` 的局部 overflow 裁切
- **回归测试**：68 例（原 66 + tooltip 新断言组）——新增 `test_tooltip_is_js_drawn_not_pseudo_element`（必须用 `#tu-tip`，禁止回退 `:hover::after` / `attr(data-tip)` / `nth-last-child`）、`test_heatmap_binds_delegated_mouse_events`（委托事件就位、片段内不得出现 `<script>`）、`test_tooltip_js_clamps_to_viewport`（必须实测 `getBoundingClientRect`/`offsetWidth`/`innerWidth` 且含 min/max 钳制）、`test_tooltip_js_hides_on_leave_and_on_non_tip`（mouseout 判据限定 `.tu-cell[data-tip]`，悬停非 tip 元素主动隐藏）；原 `test_tooltip_css_present` / `test_tooltip_edge_columns_flip_anchor` 换代为对应新断言
- **测试有效性**：注入 8 处变异（退回伪元素、去掉视口钳制、写死尺寸不实测、摘掉事件委托、mouseout 判据放宽、去掉 `pointer-events:none`、非 tip 元素不隐藏、配色占位符未填），8 处全部精确打红
- **实机验证**：①宿主同版本 QtWebEngine 5.15.2（Chromium 83.0.4103.122）离屏冒烟 —— 7 个采样列（含左右边缘）tooltip 全部落在视口内（左列钳到 x=4、右列钳到 `vw-4`），`fixed` 生效，mouseout 正确隐藏，无 JS 错误；②边界场景（模拟宿主 `updateContent` 整体替换 DOM）—— 重渲染后 tooltip 跟随新节点重新定位、离格隐藏、清空内容不残留；③playwright 53 列全量 hover，几何断言全部在视口内（`bad=0`）
- **验证**：`ruff check` 通过；`tools/validate_plugins.py --strict` 中 token-usage 为 OK；`tools/generate_marketplace.py --check` 一致

## 2.11.8 (2026-10-14)
### 🔧 token-usage v0.1.3：修打包版市场安装后用量页签永远卡「正在统计」
- **症状**：打包版 DriFox 里从市场安装 token-usage 后，「🔢 用量」tab 永远停在「正在统计 API 用量…」；日志只有 `[token-usage] 采集已启动`，永远等不到「采集完成」。开发版（插件随仓库加载/热重载）不触发
- **根因（QObject 线程亲和 + 死线程信号投递）**：`register_ui()` 尾部的预热 `start()` 在**市场安装 worker 线程**执行 —— 安装器用 `QTimer.singleShot(0, reload)` 触发重载，而 `QTimer` 归**调用线程**所有（安装 worker 线程有 `exec()` 事件循环，回调会执行但不在主线程）。于是 `_collector` 单例诞生在安装 worker 线程；采集 QThread 0.6s 跑完后 `finished.emit()` 是 queued 信号，投给 `_collector` 所在线程 —— 该线程任务完成后已 `quit()` 退出事件循环，**排队给死线程的事件永不消费**：`_on_done` 不执行 → 缓存永不写入、`_running` 永不清零 → 后续每次 `start()` 被 `is_running()` 拦截 → 页签永久加载占位
- **取证路径**：打包宿主日志「采集已启动」有、「采集完成/异常/错误」全无 → worker 线程 CPU 时间 0.625s ≈ dev 实测 0.79s，说明 `collect()` 正常跑完 → 断点在 emit 之后的信号投递环节 → 逆向安装器线程模型（`_MarketplaceWorker` moveToThread + `QTimer.singleShot` 归属）闭合证据链
- **修复**：数据就绪与信号投递解耦 —— ①缓存写入/日志/状态清理前移到 worker 线程的 `_finalize_collect()`（锁保护，就地生效，不经任何跨线程信号）；②采集线程退出改为 `run()` 内 `QThread.currentThread().quit()`（quit 线程安全，退出事件由本线程 exec 消费），不再依赖 `finished -> thread.quit` 的 queued 连接；③`notify_refresh()` 回退分支（直接摸 UIPluginRegistry）加主线程守卫，worker 线程触发时跳过（缓存已写好，下次打开页签 `get_cached()` 命中）；④`_on_done` 保留为幂等兜底（receiver 线程存活场景的重复通知，无害）
- **回归测试**：新增 2 例（66 例总数）——`test_finalize_collect_writes_cache_without_signal`（收尾函数就地生效，无 Qt 信号参与）、`test_worker_run_finalizes_even_when_signal_never_delivered`（同步直调 `worker.run()` 等价「信号投进死线程」极端场景，断言缓存命中 + `_thread` 清零 + `is_running()` False）。注入变异（删除 `_finalize_collect` 调用）精确打红
- **验证**：`ruff check` 通过；`tools/validate_plugins.py --strict` 中 token-usage 为 OK；`tools/generate_marketplace.py --check` 一致

## 2.11.7 (2026-10-14)
### 🔢 token-usage v0.1.0：欢迎卡片新增「🔢 用量」tab — 30 天四指标 + GitHub 风格年度热力图
- **版本**：v0.1.1
- **版式**：照 GitHub 个人主页贡献图设计 —— 顶部标题 + 右上「刷新用量」，面板内先「过去 30 天」四指标（总/输入/输出 Token、请求次数），分隔线下「每日活动」365 天热力图（按周分列、7 行 = 周一至周日）+ 色阶图例。**纯 HTML 网格，不依赖 echarts**（无图表 vendor 加载开销）
- **口径（增量，用户确认）**：输入 Token = 每轮 `prompt_tokens` **减去同会话上一轮**（首轮全额）；输出 Token = 每轮 `output` 之和；请求次数 = 带 `token_usage` 的消息条数。DriFox 每轮请求重发整个上下文，直接求和等于把同一份上下文重复计几十次（实测输入占比 99.4%，总 262M）；扣增量后输入占比降到 60.5%（总 3.8M / 输入 2.3M / 输出 1.5M），输入输出回到同量级。prompt 回退（上下文压缩后变小）按 0 计，不产生负数
- **数据源**：`sessions.messages` 里的**真实 API usage**（`token_usage.input/output`），而非 `sessions.context_usage`（本地估算，算不出输入输出拆分）。该字段是 zstd 压缩 blob（4 字节 magic `ZSTD` + 版本 + frame，见主程序 `app/core/store/serde.py`），本插件两种格式都兼容
- **异步采集**：全库解压扫描 476 会话 / 85MB 实测 0.6s，走 QThread（`collector.py`），主线程同步会卡 UI。首次打开显示「加载中」占位，完成后经 `UIEventBus.publish(EV_WELCOME_TAB_REFRESHED)` 触发卡片重渲染。error 结果带 60s TTL
- **db 路径探测**：优先问宿主 `app.utils.utils.get_app_data_dir()`（覆盖 `DRIFOX_DATA_DIR` / 开发态 / 打包态 / macOS 四条分支），再退回 `.drifox/sessions.db`、`~/.drifox/sessions.db`；候选库需含 `sessions` 表才算有效，避开同名空壳库抢占真实库
- **Chromium 83 兼容**（Qt 5.15.2 的 WebEngine）：不用 flex `gap`（间距走 margin）、不用 `aspect-ratio`（格子用 `width:100% + padding-bottom:100%` 撑正方形）、不用写死 px 列宽（列宽 `flex:1 1 0` 均分容器，卡片宽度是动态的 `parent_width - 20`，下限 320px）。月标签按「本月起始周 → 下月起始周」flex 跨度分配空间，窄容器（`@media (max-width:560px)`）隐藏「月」后缀只留数字，避免「10月11月」粘连
- **色阶**：按当日总 Token 的**分位数**分 5 档（抗单日尖峰，样本 <8 时退化为等距切分）。**明暗两版统一为「越深 = 越多」**（档1 最亮 → 档5 最深），暗色档5 与背景保持 2.3 倍亮度差避免沉进背景
- **刷新**：「刷新用量」挂 `.context-tag[data-type="tu-refresh"]`，经主程序 `dispatch_welcome_action` 派发回插件，丢弃缓存强制重采。旧主程序缺该扩展点时页签仍可用，只是刷新按钮无响应（有 warning）
- **回归测试**：`tests/test_token_usage.py` 64 例，覆盖 zstd/裸 JSON/损坏数据三种格式、增量口径（含基线按会话独立、压缩回退按 0、跨会话隔离）、缓存 TTL 与 staleness 判据、窗口补零、数字缩写、色阶分位与**方向单调性**（明暗两版均须越深越多，且档间亮度差 ≥15）、热力图周列对齐（周一起始、恰好 365 格）、CSS 有效性、tooltip 规则与配色。**已验证测试有效性**：注入 22 处回归（CSS 双花括号、口径退回全量、基线跨会话共享、prompt 回退负数、列宽/格子写死 px、暗色色阶退回半透明、色阶方向反转、档位沉底/挤叠、窄屏 media query 失效、zstd 解压失效、缓存读时重算 key、TTL 失效、invalidate 空转、tooltip 退回原生 title / CSS 丢失 / 配色未注入 / 拦截鼠标等），21 处精确打红，1 处为无效变异
- **踩坑记录 1（CSS 双花括号）**：CSS 模板最初写成 `.tu-wrap {{ ... }}`（f-string 残留写法）却配 `.replace()` 填充，双花括号从未折叠 → 整份样式表失效、页面全部退回浏览器默认样式，而字符串断言型测试完全查不出来。已补 `test_css_has_single_brace_rules` 锁死，并改用无头 Chrome 截图逐版核对
- **修复 1（永远卡在「加载中」）**：缓存 key 自相矛盾 —— `get_cached()` 读取时重算 `(db mtime_ns, 日期)`，而采集完成写入的 key 是那一刻的 mtime；对话持续写库使 mtime 不断变化，两次 key 永远不等 → 每次都判未命中 → 每次重起线程 → 采集完 mtime 又变，永远追不上。读路径改为只按 TTL（60s）判，db 变化交给新增的 `_is_stale()` 单独判断，写/读不再共用易变 key。诊断依据：日志里「采集已启动」有而「采集完成」无
- **修复 2（tooltip 在浅色下不可控）**：原先用原生 `title` 属性，由操作系统绘制，浅色主题下是黑底 + 系统默认大字号，且明暗跟随 OS 而非 Qt 主题。改为纯 CSS `::after` + `attr(data-tip)`，配色直接取自 context-stats 的 echarts `tooltip_bg` / `tooltip_border`，两插件观感一致；右边缘 3 列的 tooltip 翻到左侧展开避免被容器裁掉；`pointer-events: none` 保证不拦截点击
- **修复 3（暗色色阶方向反了）**：暗色版最初做成「越亮 = 越多」，与浅色的「越深 = 越多」语义相反（用户反馈「颜色反了，应该越深代表越多」）。改为明暗同语义：档1 最亮 → 档5 最深，两版亮度均单调递减（暗 174.8 → 69.2，浅 212.7 → 74.5）。深色底上有固有约束——越深越接近背景（#1e1e1e 亮度 30），一味求深会让用量最高的日子最不显眼，故档5 停在 #1f4a86（与背景差 39，约 2.3 倍背景亮度），档间亮度差保持约 25 以维持 5 档可分辨
- **踩坑记录 3（核对脚本自己出错两次）**：验证 tooltip 时，给全部 371 个格子加 force 类导致提示叠成一团；改选第 820 格则永远选不中（共 371 格）。最终改用页内 JS 输出 `getComputedStyle` 诊断到 DOM 再截图，确认 `content` / `position` / `backgroundColor` 全部生效才收工
- **验证**：`ruff check` 通过；`tools/validate_plugins.py --strict` 中 token-usage 为 OK；`tools/generate_marketplace.py --check` 一致（marketplace.json 已随 manifest 收录）

## 2.11.6 (2026-10-14)
### 🔊 voice-reply v1.4.0：朗读只读正文，剔除思考过程/工具结果/代码/机器串，上限 500 → 2000 字
- **动机**：原实现取 `card.get_plain_text()`，对助手卡片等价于 `content_to_text(..., include_tool_results=True)` —— 工具调用结果（`[tool:read_file] ...`）与代码片段被一起朗读；思考过程虽不在块列表里，历史消息/扁平文本路径仍可能混入。用户原话：「朗读的内容需要过滤，只朗读正文，并且需要进行内容过滤」
- **正文口径**：新增 `ui/tts_text.py`（纯函数、无 Qt 依赖），优先读卡片 `_content_data` 块列表，**只保留 `type == "text"` 块** —— `reasoning`（思考过程）、`tool_result`（工具调用与结果）、`custom`（echarts 等自定义渲染块）、图片块一律不进朗读。块列表不可用时退回 `get_plain_text()`，此时文本已混入工具结果，靠正则补刀（内联 `<think>…</think>` 整段删、`[tool:xxx]` 开头的行整行删）
- **清洗口径**（朗读器会把符号读成人话、把机器串读成乱码）：代码块整体替换为「代码略」提示音；行内代码去反引号、图片留 alt、链接留文字；粗体/斜体/删除线/标题/有序与无序列表/引用/分隔线/表格竖线去标记（新增删除线、有序列表序号、引用尖括号、分隔线、脚注引用）；裸 URL 与 data URI 删除（尾部排除中文标点，避免吞掉句末「。」）；超长 base64/哈希/路径串、HTML 标签、emoji 与装饰符号、控制字符删除；连续标点折叠为单个停顿
- **上限调整**：`_MAX_TEXT_LEN` 500 → `MAX_TEXT_LEN` 2000（`ui/tts_text.py`），原上限常把长回复切断在句中。`tts_engine.py` 超时注释同步（50 秒兜底对 2000 字仍宽裕）
- **空正文提示**：文案从「本条消息没有可朗读的文本」改为「…没有可朗读的正文」（只含思考/工具结果的消息现在会命中这条）
- **回归测试**：新增 `tests/test_voice_reply_tts_text.py` 19 例，覆盖块类型过滤（reasoning/tool_result/custom/image 不进场）、纯思考与纯工具消息为空、兜底路径的 think 段与 `[tool:]` 行补刀、URL/data URI/base64/HTML/emoji/控制字符清洗、markdown 结构标记清除、2000 字截断。已验证测试有效性：分别破坏「块类型过滤」「URL 清洗」「base64 清洗」「emoji 清洗」「think 段清洗」「工具行清洗」「引用标记清洗」共 7 个点，各自精确打红 1 例，恢复后 19/19 通过
- **验证**：`ruff check` 通过；`tools/validate_plugins.py --strict` 中 voice-reply 为 OK；`tools/generate_marketplace.py --check` 一致（marketplace.json 版本号已随 manifest 同步到 1.4.0）

## 2.11.5 (2026-10-11)
### ✨ voice-input v0.5.0：新增 macOS 录音后端，修 WAV 解析漏读填充块致时长统计失败
- **症状**：macOS 上点麦克风按钮无任何反应，日志报 `module 'ctypes' has no attribute 'windll'`
- **根因**：`ui/recorder.py` 全文件基于 Windows winmm（`ctypes.windll.winmm.mciSendStringW`）。`ctypes.windll` 是 Windows 专属属性，macOS 的 ctypes 无此符号，模块顶层绑定即抛 `AttributeError`，`ui/__init__.py` 的 try/except 接住后静默 return，按钮点了永远没反应
- **修复**：新增 `ui/recorder_mac.py` —— ctypes 直调 libobjc + AVFoundation 构造 `AVAudioRecorder`（16kHz/16bit/单声道，与 winmm 参数一致），零第三方依赖。不走 pyobjc 的原因：宿主 PyInstaller 只收集了 objc/Foundation/AppKit/CoreFoundation/Quartz，**AVFoundation 未打包**，`import AVFoundation` 必失败；ctypes 直调系统框架不依赖打包结果。`ui/__init__.py` 新增 `_make_recorder()` 按 `sys.platform` 分派（winmm 模块顶层绑 win 专属符号，非 Windows 必须绕开其 import）
- **附带修复**：`AVAudioRecorder` 会在 `fmt` 块前插 `JUNK` + `FLLR` 填充块，实测 data 块偏移到 4096 字节，而原 `wav_utils` 只读前 64 字节头 → 时长统计恒为「读取失败」。头部读取改 8192 字节，解析循环补「body 越界收尾」防死循环
- **重构**：WAV 头解析与电平统计抽到 `ui/wav_utils.py`（两端共用），`recorder.py` 从 206 行瘦到 99 行
- **macOS 权限前置**：TCC 麦克风授权由宿主 app 决定，缺 `NSMicrophoneUsageDescription` 时系统不弹窗直接拒绝、录音全程数字静音（peak=0）。插件侧新增授权状态探测与首次使用提示，被拒时抛带指引的 `RuntimeError`（宿主侧配套见主仓 build.py）
- **平台声明**：manifest 新增 `platforms: ["windows", "darwin"]`（Linux 未实现），市场卡片对不兼容平台置灰
- **回归测试**：新增 `tests/test_voice_input_wav_utils.py` 10 用例（标准 winmm 布局 / AVAudioRecorder 填充块布局 / 截断头不挂死 / 时长按实际文件大小 / 静音与信号电平 / 非 16bit 降级）。已验证测试有效性：把头部读取退回 64 字节后 2 例精确失败，恢复后 10/10 通过
- **验证**：`ruff check plugins/voice-input/` 通过；`validate_plugins.py --strict` 中 voice-input 为 OK；macOS 真机跑通 start → 1.2 秒 → stop_and_save 全链路（WAV 42996 字节、时长 1.2s、格式 16000Hz/1ch/16bit）

## 2.11.4 (2026-10-11)
### 🐛 webdav-backup v0.8.2：403 配额/限流被误报为「认证失败」，误导排查方向
- **症状**：坚果云上传返回 403，界面提示「认证失败(401/403)：请确认使用「应用密码」而非登录密码」，而凭证完全正常
- **根因**：`engine.py` 把 401 与 403 合并处理（`if e.status in (401, 403)`）并统一套用认证文案。坚果云在配额/限流类拒绝时返回 403 + `<s:exception>TrafficRateExhausted</s:exception>`（本周期上传流量超额），被错误归因到密码
- **诊断证据**：用磁盘真实凭证直连，PROPFIND/MKCOL/PUT/GET/DELETE 全链路通过；用真实备份大小（124MB）PUT 复现 403，响应体明确为 `TrafficRateExhausted`；云端 10 份备份合计约 900MB（免费版额度 1GB），且 `drifox-backup-20261011-093108.zip` 经 Range 读尾部校验确认是**上传中断的残包**
- **修复**：`WebDAVError` 新增 `detail`（响应体片段，保留 1000 字符）与 `dav_exception`（从 `<s:exception>` 抽取的 DAV 专有异常名）；`webdav.py` 抛错时填充两字段；`engine.py` 新增 `_describe_webdav_error()` 统一映射——401 才归因认证，403 按 `TrafficRateExhausted` / `OverQuota` 区分流量与空间，未知 403 带出服务器原文，507 归因空间不足。`run_test` / `run_backup` / `run_restore` / `run_list` 四条路径统一走该映射
- **回归测试**：新增 `tests/test_webdav_backup_error_map.py` 9 用例（异常名抽取、401/403/507/无状态码映射、旧构造签名兼容）。已验证测试有效性：在修复前代码上 9/9 失败，修复后 9/9 通过
- **验证**：`ruff check --select F,E9` 通过；`validate_plugins.py --strict` 中 webdav-backup 为 OK

## 2.11.3 (2026-10-11)
### 🔗 webdav-backup v0.8.1：设置卡新增「应用密码怎么拿」外链
- **动机**：坚果云必须用「应用密码」而非登录密码，原说明只是纯文字路径（账户信息 → 安全选项 → 添加应用密码），用户要自己摸索
- **改动**：`config_schema` 在「密码」字段后新增 `type: "link"` 字段，指向坚果云帮助中心官方图文教程 `https://help.jianguoyun.com/?p=2064`（第三方应用授权 WebDAV 开启方法）；密码字段 description 同步改为引导至该链接
- **范围**：`server_url` 输入框保留（Nextcloud / 群晖 / 自建 WebDAV 地址各不相同，删字段会把插件退化为坚果云专用）
- **验证**：经主程序 `parse_config_schema` 实测解析通过（9 字段，link 字段 url 合法）；`tools/validate_plugins.py --strict` 中 webdav-backup 为 OK

## 2.11.2 (2026-10-11)
### 🎛 webdav-backup v0.8.0：卡片重排为左右分栏，恢复现场迁入 `.drifox/restore`，收尾指引可视化
- **范围收窄**：移除「团队 / 项目 / 截图 / 本地备份」4 类备份选项（`config.py` 白名单同步删除，仅剩 8 类）；旧配置中的 `inc_teams` 等残留键不再被读取
- **布局重排**：英雄头下方独立工具条承载「立即备份 / 测试连接 / 刷新列表」（测试结果靠右、恢复后追加「重启 DriFox」）；主区改为左右分栏——左侧云端备份列表（区域内滚动，卡片高度不再随份数增长），右侧备份范围勾选改单列 + 额外包含 + 说明尾注
- **恢复现场迁出 temp**：统一落 `<数据目录>/restore/`——完成脚本 `restore-<ts>.bat`（原 `finish_restore-*.bat`）、待应用文件 `pending-<ts>/`、旧文件副本 `rollback-<ts>/`；`restore/` 目录显式排除出备份范围
- **收尾指引**：恢复存在被占用文件时自动用资源管理器定位脚本，并弹 `FormDialog` 对话框给出三步编号指引、脚本绝对路径与回滚副本说明，按钮「打开所在文件夹 / 稍后再说」；弹窗失败时回退为状态行文字提示。新增 `engine.reveal_path()`（Win `explorer /select`、macOS `open -R`、Linux `xdg-open`）与 `engine.get_restore_root()`
- **验证**：`ruff check --select F,E9` 通过；离屏构造自检 20 项全通过（白名单 8 项、恢复现场常量、去 tempfile 化、卡片左右栏构造、对话框文本与按钮文案）；`tools/validate_plugins.py --strict` 中 webdav-backup 为 OK

## 2.11.1 (2026-09-15)
### 🐛 prompt-enhancer v0.3.0 / git-panel v2.0.1：修复密钥加密后插件拿到密文 API Key 导致 401
- **根因**：两插件直读 `~/.drifox/app.config` 的 `LLM.SavedProviders[*].API_KEY`。主程序引入 `SecretMode` 后，`password` 模式该字段是 `enc:v2:…` 密文、`keyring` 模式是空串（密钥已入系统凭证库），插件把密文当 Bearer token 发出 → `401 log in fail: Please carry the API secret key (1004)`。只有主程序内存态持有解密后的明文
- **修复**：改走宿主公开服务 `ctx["services"]["get_provider_config"](provider, model)`（主程序读内存态已解锁明文并叠加模型默认参数）；旧版主程序无此服务时回退遍历 `main_widget._valid_configs`（同为内存态）。删除磁盘取 key 路径 `_get_provider_config_by_name`
- **语义收紧**：显式指名的服务商不存在时返回空配置（不再静默串到当前会话模型）；判定改为「配置非空」而非「key 非空」，免鉴权服务商（如 OpenCode 免费模型，key 本就为空、由 `build_openai_client` 剥掉 Authorization 头）不再被误拒
- **配套（主仓）**：`app/main_widget.py` 新增 `_resolve_provider_config` 并注入 `services["get_provider_config"]`；`EngineHost` 契约同步该键；输入按钮 context 补 `services`（此前仅浮动卡有），`main_widget._on_plugin_input_button_clicked` / `UIPluginRegistry.invoke_input_button` 两条派发路径均已覆盖
- **验证**：新增 `tests/test_provider_key_channel.py` 8 用例（磁盘放密文 + 内存放明文，断言取到明文、显式服务商失效不串号、空 key 免鉴权服务商可受理）；在修复前代码上 8/8 失败（精确打出 `enc:v2:` 被当 key 的证据），修复后 8/8 通过；主仓 `tests/plugins/test_engine_host_contract.py` 契约守卫 12 用例通过，全量真实服务商探针 9/9 明文

## 2.11.0 (2026-09-13)
### ✨ voice-input 转纯云端双链：硅基流动免费优先 + MiniMax 备用，砍本地引擎（v0.4.0）
- **硅基流动接入（免费）**：实测 `Qwen/Qwen3-ASR-1.7B` 免费且中文识别带标点（官方定价页确认 Qwen3-ASR / XingChenASR 系列 / TeleSpeechASR / SenseVoiceSmall 全部免费）；`FunAudioLLM/SenseVoiceSmall` 免费通道当前限流严重（请求挂起不响应），模型名做成配置项默认 Qwen3-ASR 可随时换
- **worker 通用化**：`ui/minimax_recognizer.py` 重构为 `ui/cloud_recognizer.py` —— 硅基流动（OpenAI 兼容）与 MiniMax 专有接口协议同构（multipart 上传 + Bearer + `{"text"}`），差异仅 URL/模型名/Key，统一 `CloudRecognizeWorker` + `transcribe_wav` 纯函数；仍纯标准库 urllib 零第三方依赖，超时错误细分为「响应超时（可能限流）」
- **识别链架构**：`auto`（默认）按配置生成引擎链，头部失败自动转备用、本次录音不丢；`siliconflow`/`minimax` 单引擎失败即报错；配置 key 全缺时录音入口直接拦截提示
- **删除本地识别**：SAPI5（recognizer.py）与 Whisper（whisper_recognizer.py + tools/install_whisper.py）整体移除，zh 引擎强检逻辑随之删除，插件不再依赖任何本地组件
- **配置卡**：识别引擎三选项（自动/仅硅基流动/仅 MiniMax）+ 双 Key（`SILICONFLOW_API_KEY`/`MINIMAX_API_KEY` 环境变量可覆盖）+ 硅基流动模型名可配 + 两个获取 Key 外链
- **验证**：真实 key 走 `transcribe_wav` 全链路（硅基流动 Qwen3-ASR 返回带标点文本一字不差）；MiniMax 链路协议未变沿用 0.3.0 实测结论；plugin.json 合法、py_compile / ruff 过

## 2.10.0 (2026-09-12)
### ✨ voice-input 接入 MiniMax 云端识别，引擎设置可选（v0.3.0）
- **MiniMax 云端识别后端**：新增 `ui/minimax_recognizer.py`，上传 16kHz WAV 至 `POST https://api.minimaxi.com/v1/speech_to_text`（`asr-1.0`），带标点中文秒级返回；纯标准库 urllib 手写 multipart（宿主 PyInstaller 未收集 requests，插件零第三方依赖）；30s 超时兜底，网络/HTTP/JSON 错误全链路人话化
- **声明式配置卡**：plugin.json 声明 `config_schema`，设置页自动生成「语音听写配置」卡 —— 识别引擎 select（自动/MiniMax 云端/SAPI5）、API Key password（支持 `MINIMAX_API_KEY` 环境变量覆盖）、获取 Key 外链；配置走主程序 PluginConfigStore（`plugin_data/voice-input/config.json`），主程序零改动
- **引擎链重排**：`auto`（默认）配了 Key 即云端优先，失败（网络/401/额度不足）自动回退本地链（Whisper → SAPI5），本次录音不丢；`minimax` 强制云端（Key 缺失提示后回退）；`sapi5` 强制本地；纯云端模式不再强检本地 zh 识别引擎，无 SAPI5 中文引擎的机器也可用
- **验证**：真实代码路径 `transcribe_wav` 识别 TTS 中文音频 39 字全对带标点；无效 key → HTTP 401 → `RuntimeError` → 回退分支确认；plugin.json 合法、py_compile / ruff 全过

## 2.9.1 (2026-09-11)
### 🔧 网关消息分片自包含化 + loguru 日志占位符修正（qq v1.1.2 / wecom v1.0.1 / feishu v1.2.2 / slack v1.0.1 / dingtalk v1.0.1）
- **QQ/WeCom 发送崩于已下线的宿主基类方法**：主程序 `b6136c7a` 死代码剪枝移除了 `BasePlatformAdapter.truncate_message`（主仓库内无引用，调用方在插件仓库故未被识别），`QqAdapter._send_plain_chunks` 与 `WeComAdapter.send` 一调用即抛 `AttributeError`，QQ 群聊消息全量发不出去；现各网关自带 `_split_message`（优先按空行切段、单段超限硬切，与 feishu/slack 同名同风格），不再依赖宿主基类方法
- **日志占位符统一改 `{}`**：loguru 走 `str.format`，`%s` 不会被替换且参数被静默丢弃，真实异常与 HTTP 状态码全部丢失（如 `[QQ] replace flush failed: HTTP %s code=%s`）；本轮修正 qq 17 处、wecom 9 处、feishu 14 处、slack 5 处、dingtalk 2 处；dingtalk 保留的 2 处 `self.logger` 属 dingtalk_stream SDK 自带标准 logging，`%s` 是正确写法
- **验证**：桩 http client 端到端跑通 QQ 群聊长文本（10548 字 → 6 片 `[1772,1781,1774,1774,1774,1663]`，msg_seq 递增）与单聊超长兜底（`[1800,1800,1400]`）；10 组分片边界用例（空串 / 恰好上限 / 纯超长段 / markdown 代码块）满足不超限且不丢字；`ruff check` 通过

## 2.9.0 (2026-09-06)
### ✨ voice-input 识别引擎双后端：Whisper 优先，SAPI5 自动兜底（v0.2.0）
- **准确率瓶颈根治**：旧版全程走 SAPI5 dictation（Vista 时代离线引擎，中文听写字准确率仅 ~60–75%、无标点），属引擎天花板；新增 `ui/whisper_recognizer.py` faster-whisper 后端（CPU int8、固定 zh、VAD 裁剪、`initial_prompt` 引导简体中文与标点、关前文条件依赖防长音频幻觉），中文准确率提升至 ~90%+
- **双引擎自动切换不破会话**：`ui/__init__.py` 停止录音后按可用性探测（轻量 `find_spec`，不卡 UI）选择后端；Whisper 依赖缺失 / 模型下载失败 / 识别异常任一环节自动回退 SAPI5 并 InfoBar 提示，插件永不失效；浮窗新增 `set_status` 实时反馈「下载模型… / 识别中…」阶段
- **自包含依赖安装**：`tools/install_whisper.py` 一键把 faster-whisper 装进插件自带 `deps/`（desktop-automation 同款 `sys.path` 注入），pip 按宿主解释器自动挑选编译轮子 —— ctranslate2 4.8.2（cp314）/ av（abi3）/ tokenizers（abi3）/ numpy 2.5.2 实测解析通过；装完隔离子进程验证 import，卸载删 `deps/` 即可
- **模型首次自动下载 + 档位可配**：默认 small（≈460MB，CPU 实时率良好），缓存 `~/.cache/drifox-voice-input/`；`DRIFOX_VOICE_MODEL` 可切 tiny/base/medium，`DRIFOX_VOICE_WHISPER_DIR` 可改缓存目录；国内网络可设 `HF_ENDPOINT=https://hf-mirror.com`
- README / plugin.json 同步更新（v0.1.0 → v0.2.0）

## 2.8.6 (2026-09-05)
### ✨ quick-screenshot 右键隐藏主窗截图（v0.2.0）
- **右键按钮隐藏截图**：右键点工具栏截图按钮 → DriFox 主窗 `hide()` → 等 280ms DWM 合成刷新后 `grabWindow` 冻结底图 → 选区复制剪贴板 → 主窗自动恢复并抢回前台（`show`+`raise_`+`activateWindow`）→ InfoBar 提示；Esc/右键取消同样恢复，任何失败路径强制恢复主窗不留黑屏
- **主程序接口扩展**：`register_input_button` 新增 `on_right_click` 参数（同款 context），按钮右键走 `CustomContextMenu`+`customContextMenuRequested` 派发，不再弹系统菜单；插件侧 `inspect.signature` 检测降级，旧主程序自动回纯左键模式（tooltip 同步切换）
- **左键行为不变**：快速截图仍含 DriFox 窗口，遮罩内右键仍是取消选区

## 2.8.5 (2026-08-28)
### ✨ 新增 command-code 服务商插件（v0.1.0）
- **Command Code 聚合网关接入**：`providers/command_code.py` 注册 `Command Code` 服务商，走 OpenAI 兼容协议（`https://api.commandcode.ai/provider/v1`），Bearer 鉴权，把 Claude / GPT / Gemini / DeepSeek / Kimi / GLM / MiniMax 等主流与开源模型统一接入 DriFox 模型选择器
- **family 走系统 openai-family**：同 OpenRouter 聚合网关模式，无需自定义 model_adapter；`family="commandcode"`、`auth_type="bearer"`
- **内置精选模型列表**：默认 `deepseek/deepseek-v4-flash`，含 Claude / GPT / Kimi / Gemini / MiniMax / MiMo 等代表性 ID；完整模型以官方 `cmd --list-models` 或 `GET /provider/v1/models` 为准（大小写不敏感，支持 `company/name` 与短名）
- **图标**：命令提示符风格 `icon.svg` / `icon_dark.svg`；`marketplace.json` 经 `generate_marketplace.py` 重新生成收录（零 error/warning）

## 2.8.4 (2026-08-23)
### 🔧 修复 chinese-chess 棋子视觉与 LLM 调用四连击（v0.2.1）
- **棋子周围方框**：PyQt5 QSS 的 `border-radius` 只裁剪 `background`、不裁剪 `border`，`WA_StyledBackground=True` + `setStyleSheet(border: ...)` 让方形外框叠在自绘圆形之上 → 改 paintEvent 全自绘（公共函数 `_draw_piece_circle`，`PieceLabel` 与 `_GhostPieceLabel` 共用），关闭 `WA_StyledBackground`，弃用 QSS
- **棋子上文字过小**：`_refresh_style` 计算了 `font_px=int(cell*0.46)` 但漏 `setFont`，painter 拿到 QPainter 系统默认字号（13-15px），比预期 24-28px 小一半；补 `setFont(bold + pixelSize=font_px)`
- **LLM 始终空响应（reasoning 模型截断）**：`max_tokens=500` 对 reasoning 模型 MiniMax-M3 太小，`reasoning_tokens=499` 占满预算、答案被截为 `finish_reason=length`；提到 `max_tokens=2000` 留余量
- **SYSTEM_PROMPT 未禁止 <think>（对比 prompt-enhancer）**：prompt-enhancer `DEFAULT_ENHANCE_PROMPT` 明确写"不要输出 <think> 等思考过程内容"，chinese-chess 之前没提；新增第 3 条要求（模型未必遵守，靠 `parse_move` 的 `<think>` 剥离逻辑兜底）
- **验证**：`tests/` 133 个全过；用 DriFox `.drifox/app.config` 真实 MiniMax-M3 跑全链路（`start_ai_move` → `_AIMoveTask.run` → 真实 chat.completions.create），两次都返回合法走法（`马2进3 (1,0)→(2,2)`、`炮2平5 (1,2)→(4,2)`）

## 2.8.3 (2026-08-23)
### 🔧 修复 autoloop 配置卡项目路径预填（v1.0.1）
- **打开时默认项目路径未用当前上下文**：`AutoLoopConfigCard.showEvent` 仅在路径为空且 `ctx` 含 `project_root` 时预填，来源单一（缺 `get_workdir`/`cwd` 兜底）且预填值会残留、不随当前上下文刷新；现改为按 `project_root → services.get_workdir → os.getcwd` 三级取当前上下文路径预填，并引入 `_path_user_edited` 标志：未手动编辑时每次打开刷新为当前上下文路径，手动改过则尊重用户选择不再覆盖

## 2.8.2 (2026-08-19)
### 🔧 修复 workbuddy 插件 plan 模式与 UI 产物面板（v1.0.1）
- **plan 阻断失效（大小写根因）**：`ToolExecutor` 注入 hook context 的 `tool_name` 是 Claude Code 风格（PascalCase `Edit`/`Write`/`MultiEdit`/`BgStart`），而 hook 用小写匹配 → 永匹配不上，进入 plan 后仍可编辑；改为归一化（去下划线+小写）后比较阻断清单，单测通过（MultiEdit/BgStart→block，Read/无标记→放行）
- **`wb_plan` 报 `setdefault` 不存在**：`_state.py` 补 `plan_set/plan_get/plan_clear`（模块属性持久化），替换误用 setdefault
- **UI 产物面板未加载（导入崩溃被吞）**：`artifact_panel.py` 顶层 `_TYPE_ICON` 用到 `PRESENTATION`/`SHEET`（旧图标库无此枚举）→ 导入抛 AttributeError 被 `register_ui` 吞掉 → 静默未注册；改用 `PROJECTOR`/`ZIP_FOLDER`，注册验证通过

## 2.8.1 (2026-08-18)
### 🔧 修复 browser 插件弹窗与拦截五项问题（v1.4.0）
- **历史弹窗透明**：`panel_base.apply_panel_theme` 修复 —— `dialog_style` 只给 `QDialog` 设背景，卡片内嵌 QFrame 面板无背景变透明；现按 objectName 追加 `QFrame#xxx` 容器背景（surface + border + 圆角），并统一 QLineEdit 样式（历史搜索框）
- **弹窗格式统一**：收藏/下载面板由 QDialog 独立窗口改为与历史面板同款「卡片内悬浮 QFrame 弹窗」（460×320，菜单按钮下方定位，三面板互斥显示、resize 同步重定位）
- **拦截开关失效（热重载根因）**：旧代理函数顶层 import 冻结旧模块的 ConfigStore 单例（永不读盘）→ 设置弹窗改开关无效；修复为 ① 代理调用时按 sys.modules 动态解析当前 `redirect_config`，② `install_redirect` 热重载时**接管**旧模块遗留代理（webbrowser.open / QDesktopServices / os.startfile / TerminalTools.execute_bash 四入口，从旧代理 stash 属性/`__globals__`/闭包取回原始函数后重绑），开关保存即生效
- **拦截配置收敛**：`intercept_system` + `intercept_shell` 合并为 `intercept_web`（拦截打开网页，全入口统一），与 `intercept_html`（拦截打开本地 HTML）构成两类语义开关，旧配置文件自动迁移；设置弹窗同步改为 3 开关
- **拦截设置卡片配色**：原硬编码深色背景/浅字（浅色主题下全黑），改为 `theme_colors` 深浅主题自适应
- **「在外部浏览器打开」回环修复**：该按钮原来走 `os.startfile`（已被拦截 patch）→ 又被拦回内置浏览器；新增 `external_open.open_url_external` 通过代理 stash 取回原始入口绕过拦截
- **验证**：拦截决策/配置迁移逻辑自测 + 热重载接管仿真测试（四入口接管、关掉拦截直达原始函数、幂等安装、防回环）全部通过；ruff 零告警

## 2.8.0 (2026-08-16)
### ✨ 新增 dsh-router + dsh-super-injector 插件（dsh-routing-suite 迁移）
- **`dsh-router`** — 任务感知思维模式路由（源自 dsh-router-standard，MIT）：build/fix 行为带划分（spec/react/mixed/weak + 关键词正则分类）、persona 选择、引导注入；components = commands + agents + skills
- **`dsh-super-injector`** — 运行时注入观测（源自 dsh-super-injector，MIT）：会话审计记录 + 插件状态/自检工具；components = hooks + tools
- **机制**：`marketplace.json` 重新生成（收录 dsh-router 与 dsh-super-injector），两插件均通过 `validate_plugins.py` 校验（零 error/warning）

## 2.7.0 (2026-08-15)
### ✨ 新增 codegraph-tools 工具插件 + tools 组件支持
- **`codegraph-tools`** — CodeGraph 语义级代码智能工具（`codegraph_explore`）：搜索 / 调用链 / 影响分析 / 索引管理，从 DriFox 主程序迁出（工具插件化），依赖 `codegraph-py` 库
- **组件体系扩展**：官方插件组件由 8 类增至 9 类，新增 **`tools`** 组件（`tools/*.py` 暴露 `register(registry)` 注册内置工具，由 `PluginToolLoader` 加载）
- **配套更新**：`schemas/plugin.schema.json` 支持 `tools` 组件；`tools/validate_plugins.py` 新增 `check_tools_dir` 校验（register 入口 + 语法）；`tools/generate_marketplace.py` 推断 `tool` 分类；`example-plugin` 补齐 tools/ui 组件成为 9 类完整参考；README / docs 组件清单同步更新
- **机制**：`marketplace.json` 重新生成（64→65 个插件），`codegraph-tools` 通过 `validate_plugins.py` 校验（零 error/warning）

## 2.6.0 (2026-08-13)

### ✨ 新增 laputa-fog 主题插件（DriFox 原生）

- **`laputa-fog`** — 浮岛·雾青主题：宫崎骏《天空之城》灵感浅色主题，灰蓝主调（`#5B7E8E`）+ 琥珀暖金点缀（`#C49A5C`），呼吸感光晕（`input_glow_preset: breath`），96 个颜色 token，显式声明 `mode: light`
- **专属背景**：聊天列表背景图 `laputa-fog_bg.jpg`（13% 透明度），随插件分发
- **机制**：`marketplace.json` 重新生成（63→64 个插件），`laputa-fog` 通过 `validate_plugins.py` 校验（零 error/warning），`/theme laputa-fog` 切换

## 2.5.1 (2026-08-13)

### 🔧 改进 context-stats 用量图表

- **`context-stats`** — 用量趋势图由「上下双面板」改为**单坐标系双 Y 轴**合并图：token 面积图（左轴）+ 消息柱状图（右轴）共享一条时间轴，一眼对比两组数据
- **数字缩写**：y 轴刻度与 tooltip 支持 `8M` / `1.2k` 形式（8000000 → 8M，去尾 `.0`）；因 echarts JSON 无法携带 JS 函数，采用 Python 侧按数据量级缩放 + 字符串模板 formatter 实现
- **测试**：`tests/test_context_stats.py` 增加缩写（`_fmt_k` / `_scale_unit`）与双轴结构断言，10 项全过

## 2.5.0 (2026-08-12)

### ✨ 新增 calendar 插件（DriFox 原生）

- **`calendar`** — 欢迎卡片日历 tab：Python 预渲染当月网格（周一起始 + 前后月补位 + 今天高亮），上/下月切换走 onclick 内联 JS（`innerHTML` 注入不执行 `<script>` 的约束），明暗配色 `prefers-color-scheme` 自适应
- **机制**：`marketplace.json` 重新生成（59→60 个插件），`calendar` 通过 `validate_plugins.py` 校验（零 error/warning）

## 2.4.0 (2026-08-12)

### ✨ 新增 ui-motion-skills 插件（社区生态）

- **`ui-motion-skills`** — UI 动效设计技能集，打包 [emilkowalski/skills](https://github.com/emilkowalski/skills)（MIT，28k★）全部 10 个技能，内容与上游保持一致：
  - 自动触发：`emil-design-eng`（核心哲学）、`animate`（从零构建动画）、`animation-vocabulary`（动效术语反查）、`apple-design`（Apple 设计原则）、`ask-sonner`（Sonner toast 指南）
  - 显式调用：`review-animations`（严格评审）、`improve-animations`（全库审计）、`find-animation-opportunities`（寻找动效机会）、`pick-ui-library`（UI 库选型）、`prototype`（多版本原型对比）
  - 含辅助文档：RECIPES.md / API.md / AUDIT.md / STANDARDS.md / PLAN-TEMPLATE.md / PICKER.md
- **机制**：`marketplace.json` 重新生成（56→57 个插件），`ui-motion-skills` 通过 `validate_plugins.py` 校验（零 error/warning）

## 2.3.0 (2026-08-11)

### ✨ 新增 minimax-h3 插件（DriFox 原生）

- **`minimax-h3`** — MiniMax H3 全模态音视频生成：文本/图片/视频/音频 → 带原生立体声音频的视频（768P/2K，4-15s）
  - `/minimax-h3` 命令引导完整流程（技能写提示词 → 提交任务 → 轮询 → 下载）
  - `scripts/h3_video.py` 三个子命令：create / query / download，支持 t2va / i2va / fl2va / ref2va 全部输入模式
  - `skills/h3-prompt-writing/` 搬运自 MiniMax-AI/MiniMax-H3（SKILL.md + base-en.txt + ref-en.txt），原样保留
  - API Key 从环境变量 `MINIMAX_API_KEY` 或 `~/.minimax/api_key` 读取（与 voice-clone 约定一致）
  - 合规声明：H3 技能内容遵循 MiniMax H3 Community License，生成内容受平台审核约束

## 2.2.0 (2026-08-08)

### ✨ 新增 voice-clone 插件（DriFox 原生）

- **`voice-clone`** — MiniMax 语音克隆：上传 10s+ 音频样本 → 克隆为永久 voice_id → 用克隆音色合成 TTS
  - `/voice-clone` 命令引导完整流程（采集样本 → 克隆 → 合成）
  - `scripts/voice_clone.py` 三个子命令：clone / tts / upload
  - API Key 从环境变量 `MINIMAX_API_KEY` 或 `~/.minimax/api_key` 读取（与 guizang-ppt-skill 约定一致）
  - 实测验证：上传 ✓、TTS 合成 ✓（克隆接口受账号权限限制，需开通 voice clone 权限的 key）
  - 授权提醒：仅克隆用户有权使用的声音，不得用于冒充或欺诈

## 2.1.0 (2026-08-08)

### ✨ 新增创意趣味插件（7 个，Claude 生态）

- **`algorithmic-art`**（Anthropic 官方）— p5.js 程序化艺术生成（流动场/粒子系统/种子随机）
- **`canvas-design`**（Anthropic 官方）— 设计哲学产出 PNG/PDF 海报视觉作品，内置设计字体库
- **`slack-gif-creator`**（Anthropic 官方）— 动画 GIF 生成（Slack 尺寸约束 + 校验工具，依赖 pillow/imageio）
- **`theme-factory`**（Anthropic 官方）— 10 套预设主题 + 即时生成新主题，给 HTML artifact 换肤
- **`web-artifacts-builder`**（Anthropic 官方）— 复杂交互式 HTML 构建（React + Tailwind + shadcn/ui）
- **`playground`**（Anthropic 官方插件）— 交互式 HTML 练习场（控件 + 实时预览 + 提示词复制）
- **`excalidraw-diagram`**（github/awesome-copilot）— 手绘风格图表生成（流程图/时序图/ER 图/思维导图 + 模板库 + Python 工具）

- **机制**：`marketplace.json` 重新生成（34→41 个插件），全部通过 `validate_plugins.py`（新增插件零 error/warning）

## 2.0.0 (2026-08-08)

### ✨ 新增 Claude Code 市场适配插件（6 个）

从 Claude Code 官方/社区市场适配高星插件，新增 DriFox manifest（保留上游 `.claude-plugin/plugin.json` 溯源）：

- **`superpowers`**（obra/superpowers，123k★）— 14 个工程工作流技能（TDD/调试/头脑风暴/写计划/代码审查/子智能体驱动开发），SessionStart 注入技能指引（DriFox 原生 Python hook）
- **`ecc`**（affaan-m/everything-claude-code，25k★）— 67 智能体 + 284 技能 + 94 命令的工程工作流全集
  - 所有命令补齐 DriFox 必需的 `type: prompt` frontmatter
  - 5 个 skill 目录名与 `name` 字段对齐；16 个多行 `>-` description 折叠为单行
  - hooks 未移植（上游为 node 内联脚本，强依赖 Claude 特有运行时）
- **`skill-creator`**（Anthropic 官方）— 技能创作/优化/评测完整流程（含评测脚本与基准测试）
- **`code-simplifier`**（Anthropic 官方）— 代码简化重构智能体（@code-simplifier）
- **`security-guidance`**（Anthropic 官方）— AI 生成代码安全审查；移植静态模式检查层（25 条规则），改写为 DriFox 原生 Python hook（PostToolUse 触发）；LLM diff 审查层未移植
- **`feature-dev`**（Anthropic 官方）— 功能开发工作流（/feature-dev + code-explorer/code-architect/code-reviewer 三智能体）

- **机制**：`marketplace.json` 由 `generate_marketplace.py` 重新生成（34 个插件），`validate_plugins.py` 全部通过（新增插件零 error/warning）

## 0.1.0 (2026-08-04)
### Added
- ip-switcher 插件：免费模型限流自动换 IP（429 检测 + 代理池轮换 + 仪表盘）
  - monkey patch openai SDK：白名单模型请求走本地代理池
  - 429 自动换 IP + 自动重试（默认 3 次，2s 退避）
  - 仪表盘浮动卡片：当前出口 IP、换绑历史、统计、手动换 IP
  - 代理池内置管理（shadow1ng/ProxyPool vendor 打包，sticky 模式）
  - 配置存 user-custom 插件（随云端备份恢复）

## 1.3.0 (2026-08-03)

### 🗑️ 移除 DriFox 运行时内置插件

- **背景**：`plugin-manager`、`plugin-marketplace`、`context-usage-stats`、`file-tree` 等插件已随 DriFox 运行时内置分发（`D:/work/DriFox/plugins/`），继续出现在插件市场中会让用户困惑（误以为需要额外安装 / 重复安装）。
- **移除内容**：
  - 删除 `plugins/plugin-marketplace/`、`plugins/plugin-manager/`、`plugins/context-usage-stats/`、`plugins/file-tree/` 四个插件目录
  - `marketplace.json` 同步重新生成，市场不再收录 DriFox 内置插件
- **机制保护**：
  - `tools/generate_marketplace.py` 新增 `DRIFOX_BUILTIN_PLUGINS` 名单，生成时跳过 DriFox 运行时内置插件
  - `tools/validate_plugins.py` 的 marketplace 一致性检查同步跳过内置插件
- **文档同步**：`README.md`、`plugins/README.md`、`docs/architecture.md`、`docs/plugin-development.md`、`plugins/git-dashboard/README.md` 更新插件索引与 ui 参考实现指引

## 1.2.0 (2026-07-01)

### ✨ 新增 ui 组件类型（第 8 类）

- **3 个 ui 插件**（官方 UI 三件套）：
  - **`plugin-marketplace`** — 官方插件市场浮动卡片 + 2 个内容块渲染器（`plugin_marketplace_grid` / `plugin_marketplace_card`），覆盖浏览 / 搜索 / 安装
  - **`plugin-manager`** — 插件管理浮动卡片，列出已安装插件并支持启用 / 禁用 / 卸载
  - **`context-usage-stats`** — 对话上下文用量统计浮动卡片，token / 消息量趋势 + 会话活跃度图表
- **Schema**：`schemas/plugin.schema.json` 新增 `components.ui` 字段
- **校验**：`tools/validate_plugins.py` 新增 `check_ui_dir()` — 校验 `ui/__init__.py` 存在 + `register_ui(registry)` 顶层函数
- **marketplace 生成**：`tools/generate_marketplace.py` 新增 `ui` 分类识别 + 统计类关键词（`stats` / `analytics` / `token` / `context` / `dashboard`）
- **文档同步**：
  - 根 `README.md` 与 `plugins/README.md` 7→8 类能力，组件覆盖矩阵新增 `ui` 列
  - `docs/architecture.md` 目录约定新增 `ui/` 段，加入「ui 组件」章节介绍 3 个扩展点 + 3 个官方 UI 插件参考实现
  - `docs/plugin-manifest.md` / `docs/plugin-development.md` / `CONTRIBUTING.md` 同步 7→8
- **CI**：
  - `.github/workflows/validate.yml` 新增 `auto-fix-marketplace` job：当 `generate_marketplace.py --check` 失败时自动修复
  - 触发场景：PR 推送 → push 回 PR head 分支；push main → push 回 main，保证 main 始终 green
  - commit 携带 `[skip ci]` 防止无限循环
  - 非 marketplace 漂移的失败：PR 留 comment，main push 让 job 失败（不污染 main 历史）
  - 加 `concurrency` 防止并发 PR 互相干扰

## 1.1.0 (2026-06-26)

### 🏗️ 基础设施完善

- **marketplace.json 迁移**：从 `.claude-plugin/marketplace.json` 移至仓库根目录 `marketplace.json`
- **自动生成**：新增 `tools/generate_marketplace.py`，从 `plugin.json` 自动汇总生成 `marketplace.json`，支持 `--check` 一致性检查
- **校验增强**：`tools/validate_plugins.py` 新增 `dependencies` 依赖校验 + `marketplace.json` 一致性校验
- **CI**：新增 `.github/workflows/validate.yml`，PR 自动校验（manifest + marketplace 一致性 + ruff lint + 文档链接检查）
- **社区文件**：新增 PR 模板 + Issue 模板（bug 报告 / 插件请求）
- **兼容性声明**：`evolver` 和 `example-plugin` 补充 `drifox.min_version` 声明
- **文档**：新增 `docs/marketplace-improvement-plan.md` 完善方案

## 1.0.0 (2026-06-26)

### ✨ 新增插件

- **git-workflow**：Git 工作流增强插件 — `/commit` 生成 Conventional Commits 消息、`/branch` 分支命名检查、`/pr` PR 模板生成、PreToolUse Hook 提交前自动校验

### ✨ 初始版本

- **插件**：收录 `evolver`（自进化引擎）和 `example-plugin`（最小参考实现）两个官方插件
- **marketplace.json**：插件市场清单，支持 `/plugin --install` 流程
- **JSON Schema**：`schemas/plugin.schema.json` 覆盖全部 7 类组件（commands/agents/skills/themes/hooks/mcp/lsp）
- **校验脚本**：`tools/validate_plugins.py` 自动校验 manifest + 组件完整性
- **文档**：`docs/` 目录包含 11 份组件规范文档
