# 官方插件索引

共 296 个插件。点击插件名查看使用说明、依赖和设置方法。

[安装插件](../README.md#安装一个插件到-drifox) · [贡献插件](../CONTRIBUTING.md)

## 模型服务商

| 插件 | 用途 | 组件 |
|---|---|---|
| [codebuddy-intl](codebuddy-intl/) | 腾讯 CodeBuddy 国际版服务商（OAuth 登录制）— 浏览器授权登录，以订阅额度直连 www.codebuddy.ai 网关（craft 路由槽位 + 全表真实模型 ID 同选，槽位由网关按账号档位分配实际模型），无需 API Key | providers |
| [codex-proxy-provider](codex-proxy-provider/) | 朗坤 Codex Proxy RS 中转站（cpr.朗坤.中国）服务商：7 个 GPT-6 系对话模型接入 Responses 通道，动态拉取可用模型，支持 API Key 直查今日剩余额度 | providers, model_adapters |
| [command-code](command-code/) | Command Code 服务商接入插件：聚合 Claude / GPT / Gemini / DeepSeek / Kimi / GLM / MiniMax 等主流模型，走 OpenAI 兼容协议（/provider/v1），Bearer 鉴权，按量付费无加价；内置官方用量查询（5小时/每周/每月三层 + 余额） | providers |
| [grok-oauth](grok-oauth/) | xAI Grok 服务商（OAuth 登录制）— 用 SuperGrok / X Premium+ 订阅账号浏览器授权登录，直连 Grok 系列模型，无需 API Key | providers |
| [linksapi](linksapi/) | LinksAPI 服务商 — 国内直连的 OpenAI 兼容中转网关，聚合 GPT 全系模型，微信/支付宝充值，按量计费 | providers |
| [magpie](magpie/) | 内嵌 Magpie 管理账号、路由和用量，自动准备本机网关并同步模型。按 DriFox 会话查看调用，搜索本机历史并继续对话。 | providers, ui |
| [multimodal-providers](multimodal-providers/) | 多模态能力服务商：豆包 / 海螺 / MiniMax / 硅基流动 / OpenAI / 智谱的图像、视频、语音合成与语音识别定义 | providers |
| [oaipro-provider](oaipro-provider/) | OAIPro（api.oaipro.com）中转站服务商：单条配置承载 GPT/Claude 全模型，按模型自动路由 chat/completions、responses 与 anthropic-messages 三通道；支持填网页 Cookie 查余额 | providers, model_adapters |
| [ollama](ollama/) | Ollama 服务商插件 — 提供本地推理模型接入（llama3 / qwen2.5 / mistral 等）。 | providers |
| [openai](openai/) | OpenAI 服务商插件 — 提供 GPT / ChatGPT 系列模型接入，含 API 用量查询。 | providers |
| [rjfw-provider](rjfw-provider/) | 软件服务AI API中转站（s.rjfw.com）服务商：一条配置聚合 GPT / Claude / Gemini / Grok / DeepSeek / Kimi / 智谱全系模型，OpenAI 兼容协议，支持用 API Key 直接查钱包余额与今日/累计用量 | providers |
| [tencent-hunyuan](tencent-hunyuan/) | 腾讯混元 Hy 系列服务商接入插件：经腾讯云 TokenHub 开放，OpenAI 兼容协议（/v1/chat/completions），Bearer 鉴权，按量付费。Hy4 preview 当前在 WorkBuddy/CodeBuddy 限免两周（约 2026-09-11 止），Hy3 免费延至 2026-09-30。 | providers |

## 界面与交互

| 插件 | 用途 | 组件 |
|---|---|---|
| [agent-trace](agent-trace/) | 查看会话中的系统提示、思考、工具调用和最近模型输入，按耗时或 Token 分析各步骤，在消息页脚显示平均吞吐量。 | ui |
| [ai-town](ai-town/) | 在原版 AI Town 观察居民、加入对话、暂停世界。可用 DriFox 当前模型驱动本机居民，查看小镇近况并带回主窗。 | ui |
| [autoloop](autoloop/) | AutoLoop 自动循环模式 — 规划→执行→归档三阶段长任务自动执行（对话引擎插件化首例，经 UI 服务门面驱动自建 ConversationCore） | ui, agents |
| [bili-scroll](bili-scroll/) | 每天替你刷一轮 B站：按关键词或推荐流搜视频、逐条读字幕判断、挑出值得的写成日报，特别值得的经你授权后自动评论 @你。扫码登录、峰谷时段自动跑、判重防打扰。 | tools, commands, skills, ui, mcp |
| [breakout](breakout/) | 经典打砖块游戏——在 DriFox 中直接玩的浮动卡片 | ui |
| [calendar](calendar/) | 日历插件：在欢迎卡片注入日历 tab，支持上/下月切换、今天高亮与圆形时钟 | ui |
| [chat-companion](chat-companion/) | 桌面聊天伙伴，支持跨会话通知、就地审批、提问和带附件的快捷追问。 | ui, skills |
| [chinese-chess](chinese-chess/) | 中国象棋 — 与大模型对弈的浮动卡片游戏 | ui |
| [codex-acp](codex-acp/) | 直接在对话中使用已登录的 Codex、Claude Code、Gemini 等本地助手，自动查找，支持指定助手。 | ui, agents |
| [codex-review](codex-review/) | 在侧栏浏览 GitHub PR 和 GitLab MR，查看差异、逐行评论、提交审查，用 DriFox 当前会话模型私下复核。 | ui |
| [comfyui](comfyui/) | 在 DriFox 打开原版 ComfyUI 节点工作台，导入工作流，查看任务队列与多图结果，保存选图并将路径带回主窗。 | ui |
| [computer-use](computer-use/) | 默认仅后台操作。通过 CUA Driver 定位窗口与网页元素，支持可拖动的操作画面预览、局部放大、批量操作、条件等待与结果校验。 | tools, ui |
| [context-insight](context-insight/) | 上下文洞察 — 透视会话上下文组成、逐请求演进、压缩事件、工具/技能/命令台账与多 Agent 编队；全页洞察面板内含会话上下文与 /context 命令 | ui, hooks |
| [context-stats](context-stats/) | 欢迎卡片会话统计 — 在欢迎卡片新增「📊 会话统计」tab，展示近 14 天的会话、项目、压缩比例及上下文 Token 和消息量趋势 | ui |
| [cron-tasks](cron-tasks/) | 定时任务中心 — 可视化配置 UI 定时任务（单次/间隔/Cron），到期自动驱动对话执行 prompt，带运行历史与可配置 hook 参与面（参考 openhanako desk cron 设计） | ui, tools, hook_policies |
| [diagnostics-pack](diagnostics-pack/) | 一键打包 DriFox 诊断信息：最近日志、崩溃现场（dump/堆栈）、系统与插件清单、脱敏后的配置，输出 zip 便于排查与回传。含 /diag 命令、AI 工具与设置卡。 | commands, tools, ui |
| [downloader](downloader/) | 任意 URL 下载与命令型下载（git clone / winget / pip / npm）统一管理，带跨会话任务表与实时进度卡片。 | tools, ui |
| [drawio](drawio/) | 整页编辑 draw.io 图表，打开本地文件或 AI 草图，保存可编辑源图，导出 PNG、SVG，把图表和修改摘要带回主窗。 | ui, tools |
| [event-deck](event-deck/) | 会接词变色、放流星雨、开偏导护盾、叫飞碟、打星际舰队，还会自动巡航与记忆星图的驾驶舱视图 | ui |
| [file-designer](file-designer/) | 多格式文件设计模式 — 独立窗口预览 Word/PPT/Excel/CSV/XMind/Mermaid 流程图，页内拾取元素并标注，锚点+文本+截图回填输入框，让模型精确修改。 | ui, tools |
| [game2048](game2048/) | 经典 2048 益智游戏——在 DriFox 中直接玩的浮動卡片 | ui |
| [git-dashboard](git-dashboard/) | Git 仪表盘 — 提交日历热力图、最近提交、分支图可视化 | ui |
| [git-panel](git-panel/) | Git 控制面板 — 变更列表与文件树切换、暂存/提交、Stash、分支、提交历史、Diff 预览、AI 生成提交描述 | ui |
| [gradio-spaces](gradio-spaces/) | 搜索与收藏 Hugging Face 上的 Gradio 应用，内嵌原版网页，按接口生成表单，上传文件、运行任务，将结果带回主窗。 | ui, tools |
| [group-channel](group-channel/) | 与多个助手在本地群聊。成员可主动发言、接话、互相 @、发送图片表情，并按频道权限调用项目工具。 | ui |
| [ip-switcher](ip-switcher/) | IP 切换监控 — 免费模型限流自动换 IP（429 检测 + 代理池轮换 + 仪表盘）。 | ui |
| [live2d-mascot](live2d-mascot/) | 桌面看板：Qt 原生渲染 Live2D 模型（无边框透明悬浮窗），呼吸、眨眼、视线跟随、点击换表情全部实时。内置一个示例模型，放入任意 Cubism 3/4 模型目录即可替换。 | ui |
| [local-web-runtime](local-web-runtime/) | 为 AI 小镇、ComfyUI 和虚拟伙伴提供本机服务探测、安装引导、原版网页容器及按需的模型转接。随依赖启用，不添加侧栏按钮。 | ui |
| [meeting-notes](meeting-notes/) | 语音会议纪要：连续分片录音转写，硅基流动 Diarize 模型区分说话人，会后整段复转提升准确度，再由系统大模型生成结构化纪要与待办；本地会议管理，支持重命名说话人与导出 Markdown | ui |
| [memory-match](memory-match/) | 经典记忆翻牌游戏——在 DriFox 中直接玩的浮動卡片 | ui |
| [minesweeper](minesweeper/) | 经典扫雷游戏——在 DriFox 中直接玩的浮動卡片 | ui |
| [mobile-remote](mobile-remote/) | 手机扫码或用固定安全码连接 DriFox，实时查看回复、补充任务、处理授权和提问、查阅工具输出与差异片段 | ui |
| [music-studio](music-studio/) | 工作台内的现代音乐播放器：在线搜索、歌词定位、歌单与喜欢、热门榜单与播客，编码时可听 | ui |
| [notch-chat](notch-chat/) | macOS 顶边状态胶囊，一键展开独立多轮对话，支持流式回复和随时收起。 | ui |
| [notes](notes/) | 项目隔离的 Markdown 笔记面板：项目/收件箱/全部、搜索、置顶、预览、自动保存、快照与项目记忆。基于 CodeFox 原版 sidebar-note（MIT）适配，需系统 Node.js。 | ui |
| [open-llm-vtuber](open-llm-vtuber/) | 打开 Open-LLM-VTuber 原版 Live2D 互动页。支持本机服务、DriFox 当前模型、角色设置和对话引用。 | ui |
| [pixel-team-studio](pixel-team-studio/) | 像素智能体团队工作室 — 实时可视化智能体团队与成员状态，拖拽像素小人组建团队，双击切会话/右键直接给成员发消息 | ui |
| [project-dashboard](project-dashboard/) | 项目信息看板 — 生成 commit 趋势/语言分布/贡献者/文件统计图表，欢迎卡片展示 | ui |
| [prompt-enhancer](prompt-enhancer/) | 在输入框上方编辑提示词草稿，选择通用优化、精简表达、梳理结构或补充细节。支持组合 26 个专业角度、借用原题、对照多版结果，确认后再写回。 | ui |
| [quick-screenshot](quick-screenshot/) | 输入框工具栏一键选区截图：左键点按钮拖框选取屏幕区域，松手自动复制到系统剪贴板，Ctrl+V 进输入框即可作为附件发送；右键按钮先隐藏 DriFox 主窗再截图，可截身后的画面 | commands, ui |
| [sillytavern](sillytavern/) | 在 DriFox 内打开 SillyTavern 原版酒馆，管理角色卡、世界书和聊天。使用 DriFox 模型流式对话，双向导入会话，选中文字带回主窗，按需同步模型。支持复用已有酒馆或独立安装。 | ui |
| [sky-glide](sky-glide/) | 欢迎卡片里的小游戏：按空格扇翅膀，从管道缝里挤过去，无限刷分。跟随深浅主题配色。 | ui |
| [snake](snake/) | 经典贪吃蛇游戏——在 DriFox 中直接玩的浮動卡片 | ui |
| [solitaire](solitaire/) | 经典接龙纸牌游戏（Klondike）——拖拽移动、双击自动收牌，在 DriFox 中直接玩 | ui |
| [spaces](spaces/) | 在 DriFox 本机整理资料、页面和聊天附件。支持模板、页面对话、自动更新、评论、版本恢复、表格、幻灯片和画布，无需登录。 | ui, tools |
| [speak-up](speak-up/) | 主动搭话 — 没人跟 AI 说话时，它自己按命中线掷骰决定要不要先开口。峰谷分时、安静时段、攒加成、冷却全套可调；默认演练模式只记账不真发。移植自 DSH dsh-speak-up | tools, hooks, ui |
| [ssh-toolkit](ssh-toolkit/) | SSH 远程工具包：连接管理（AI 工具 + 系统设置页）、命令执行、文件传输(SFTP)、端口转发、目录浏览，基于 paramiko 实现，AI 自动调用。 | tools, ui |
| [stellarium](stellarium/) | 在 DriFox 内直接操作原版 Stellarium Web。拖动星空、缩放选星，按地点和时间观测，AI 可导览同一片星空并读回选中天体。支持独立桌面版。 | ui, tools |
| [taskboard](taskboard/) | 任务看板对话引擎 — todo/inprogress/review/done 四列流水线，每列绑定专属智能体并行处理任务，智能体自主决定任务去留 | ui, agents |
| [tetris](tetris/) | 经典俄罗斯方块——在 DriFox 中直接玩的浮動卡片 | ui |
| [token-usage](token-usage/) | 欢迎卡片 Token 用量 — 30 天四指标 + GitHub 风格年度活动热力图，数据取自会话里的真实 API usage | ui |
| [vision-proxy](vision-proxy/) | 图片代理 — 当前模型不支持视觉时，把图片转发给配置的多模态模型，取回文字描述交给当前模型继续推理 | tools, ui |
| [voice-input](voice-input/) | 点击麦克风听写，文字插入原对话光标处。支持 Mac 本机普通话识别、主程序语音实例及硅基流动、MiniMax。可取消识别、免重录重试，草稿变动后确认插入。 | ui |
| [voice-reply](voice-reply/) | 消息卡片页脚「朗读」按钮：点击播报本条 AI 回复。双引擎：本地系统语音（Windows SAPI5 / macOS say，免费零配置，默认）+ OpenAI 兼容在线 TTS API（默认预填硅基流动 CosyVoice2，可指向任意兼容服务） | ui |
| [webdav-backup](webdav-backup/) | WebDAV 备份 — 将 DriFox 数据（会话/配置/插件数据）全量备份到坚果云、Nextcloud 等 WebDAV 网盘，支持定时自动备份、可选 AES-256 加密、历史版本管理与一键恢复 | ui |
| [workbuddy](workbuddy/) | 把 WorkBuddy「专家全能模式」的问答体验完整搬进 DriFox：BuildSystemPrompt 钩子注入专家提示词；present_files 产物呈现 + Tab 式产物面板；Stop 钩子记忆更新提醒 + wb_memory 记忆读写工具，还原 WorkBuddy 的记忆与产物体验。 | tools, hooks, ui, skills |
| [yimoyiyang](yimoyiyang/) | 右侧工作台里的亿模亿样（ArenaGalleri）：浏览各题目的模型作品与截图，一键把提示词写入输入框或复制，支持榜单与在线预览 | ui |

## 主题

| 插件 | 用途 | 组件 |
|---|---|---|
| [baldurs-gate-3](baldurs-gate-3/) | 博德之门 3 — 浅动画主题，Wallpaper Engine 创意工坊 3005498072 完整一轮转制动画 WebP 整窗铺底，附 1 首原壁纸音乐。 | themes |
| [baldurs-gate-3-alt](baldurs-gate-3-alt/) | 博德之门 3 · 暗夜 — 深浅双模式动画主题，Wallpaper Engine 创意工坊 3005864018 完整一轮转制动画 WebP 整窗铺底，附 5 首原壁纸音乐。 | themes |
| [catppuccin-themes](catppuccin-themes/) | Catppuccin 四套主题 — Latte / Frappé / Macchiato / Mocha，102 个颜色 token 全量映射，含窗口渐变与侧栏背景。 | themes |
| [chrome-classics](chrome-classics/) | Chrome 主题商店经典移植 — Slinky 中性灰 / AMOLED 纯黑 / Shaded Purple 紫雾 / Forest Sunset 森林日落，四套含背景图的 DriFox 主题。 | themes |
| [cozy-campfire](cozy-campfire/) | 温暖营火 — 深动画主题，Wallpaper Engine 创意工坊 3582809467 完整一轮转制动画 WebP 整窗铺底，附 1 首原壁纸音乐。 | themes |
| [crema-leaves](crema-leaves/) | 奶油树影主题 — 奶油黄浅色与暖褐深色两套主题，共享 HanaAgent 树影动态背景（LeavesOverlay），叶隙光影在对话区缓慢流动。v1.1 起动态层改用动画 WebP（Qt 内置解码），不再依赖系统视频解码器。 | themes |
| [cyberpunk-2077-somi](cyberpunk-2077-somi/) | 赛博朋克 2077 · Somi — 深色动画主题，Wallpaper Engine 3244942566 全保真渲染转制动画 WebP 整窗铺底（雨丝/霓虹/人物层全保留），附三首官方 OST 背景音乐。切主题自动放歌，失焦暂停。 | themes |
| [dancing-frogs](dancing-frogs/) | 跳舞青蛙 — 深浅双模式动画主题，Wallpaper Engine 创意工坊 3317551372 完整一轮转制动画 WebP 整窗铺底，附 1 首原壁纸音乐。 | themes |
| [darth-vader](darth-vader/) | 达斯·维达 — 深动画主题，Wallpaper Engine 创意工坊 3726523866 完整一轮转制动画 WebP 整窗铺底。 | themes |
| [deepseek-honeypot](deepseek-honeypot/) | DeepSeek 蜜罐 — 浅动画主题，Wallpaper Engine 创意工坊 3814696456 完整一轮转制动画 WebP 整窗铺底，附 1 首原壁纸音乐。 | themes |
| [dream-view](dream-view/) | 梦境 — 深浅双模式动画主题，Wallpaper Engine 创意工坊 3379798119 完整一轮转制动画 WebP 整窗铺底，附 1 首原壁纸音乐。 | themes |
| [farming-frogs](farming-frogs/) | 农场青蛙 — 深动画主题，Wallpaper Engine 创意工坊 3352342968 完整一轮转制动画 WebP 整窗铺底，附 1 首原壁纸音乐。 | themes |
| [fe-fw](fe-fw/) | 银翼圣焰主题 — 火焰纹章 万缕千丝 灵感深色主题，火焰橙红 + 命运女神紫双色组合，银白救世主文字色。 | themes |
| [frog-picnic](frog-picnic/) | 青蛙野餐 — 浅动画主题，Wallpaper Engine 创意工坊 3219522309 完整一轮转制动画 WebP 整窗铺底，附 1 首原壁纸音乐。 | themes |
| [guts-berserk](guts-berserk/) | 格斯 · 剑风传奇 — 深动画主题，Wallpaper Engine 创意工坊 3615895073 完整一轮转制动画 WebP 整窗铺底，附 7 首原壁纸音乐。 | themes |
| [hanabi-futari](hanabi-futari/) | 二人花火 — 深浅双模式动画主题，Wallpaper Engine 创意工坊 1143394477 完整一轮转制动画 WebP 整窗铺底，附 1 首原壁纸音乐。 | themes |
| [healing-forest](healing-forest/) | 治愈森林 — 浅动画主题，Wallpaper Engine 创意工坊 3648098553 完整一轮转制动画 WebP 整窗铺底，附 1 首原壁纸音乐。 | themes |
| [laputa-fog](laputa-fog/) | 浮岛·雾青主题 — 宫崎骏《天空之城》灵感浅色主题，灰蓝主调、琥珀暖金点缀、呼吸感光晕。 | themes |
| [lucy-edgerunner](lucy-edgerunner/) | 露西 · 夜之城 — 深浅双模式动画主题，Wallpaper Engine 创意工坊 2963605825 完整一轮转制动画 WebP 整窗铺底，附 1 首原壁纸音乐。 | themes |
| [meteors-dawn](meteors-dawn/) | 黎明流星 — 深浅双模式动画主题，Wallpaper Engine 创意工坊 3413921910 完整一轮转制动画 WebP 整窗铺底，附 1 首原壁纸音乐。 | themes |
| [midnight-aurora](midnight-aurora/) | 午夜极光主题 — 深紫底色 + 青绿/粉橙双色 accent + 极光侧栏与场景图，给 DriFox 主窗口换上极地夜空氛围。 | themes |
| [mystical-landscape](mystical-landscape/) | 秘境 — 深动画主题，Wallpaper Engine 创意工坊 3483582101 完整一轮转制动画 WebP 整窗铺底。 | themes |
| [ocean-full-moon](ocean-full-moon/) | 海上明月 — 深动画主题，Wallpaper Engine 创意工坊 2956215523 完整一轮转制动画 WebP 整窗铺底，附 1 首原壁纸音乐。 | themes |
| [ori-de-silent](ori-de-silent/) | 奥日 黑暗森林 — 深浅双模式动画主题，Wallpaper Engine 创意工坊 837761056 完整一轮转制动画 WebP 整窗铺底，附 1 首原壁纸音乐。 | themes |
| [post-apocalyptic](post-apocalyptic/) | 末日自然 — 深动画主题，Wallpaper Engine 创意工坊 917043694 完整一轮转制动画 WebP 整窗铺底，附 1 首原壁纸音乐。 | themes |
| [rdr2](rdr2/) | 荒野大镖客主题 — Red Dead Redemption 2 灵感深色主题，血红主调、荒漠暖金点缀。 | themes |
| [relaxing-robot](relaxing-robot/) | 放松机器人 — 浅动画主题，Wallpaper Engine 创意工坊 3715230438 完整一轮转制动画 WebP 整窗铺底，附 1 首原壁纸音乐。 | themes |
| [shadowheart](shadowheart/) | 影心 — 深浅双模式动画主题，Wallpaper Engine 创意工坊 2876343399 完整一轮转制动画 WebP 整窗铺底，附 2 首原壁纸音乐。 | themes |
| [silk-song](silk-song/) | 丝之歌 — 深浅双模式动画主题，Wallpaper Engine 创意工坊 3599761711 完整一轮转制动画 WebP 整窗铺底。 | themes |
| [sledding-game](sledding-game/) | Sledding Game · 初雪坡 — 浅色动画主题，仓鼠与青蛙坐雪橇滑下雪坡的 4K 手绘动画整窗铺底（Wallpaper Engine 创意工坊 3531878415 转制动画 WebP），配色取自河蓝滑痕、杉林墨绿与主角橙。 | themes |
| [sometimes-happy](sometimes-happy/) | 有时我很快乐 — 浅动画主题，Wallpaper Engine 创意工坊 3824642124 完整一轮转制动画 WebP 整窗铺底。 | themes |
| [sunny-shores](sunny-shores/) | 阳光海岸 — 浅动画主题，Wallpaper Engine 创意工坊 3276955573 完整一轮转制动画 WebP 整窗铺底。 | themes |
| [sunset-glow](sunset-glow/) | 余霞成绮 — 浅动画主题，Wallpaper Engine 创意工坊 3035352006 完整一轮转制动画 WebP 整窗铺底，附 3 首原壁纸音乐。 | themes |
| [the-last-of-us](the-last-of-us/) | 最后生还者 — 深浅双模式主题，Ellie 林间弹吉他场景整窗铺底（ Wallpaper Engine 创意工坊 1998201410 原图），附四首 Gustavo Santaolalla OST 背景音乐循环播放。深色林间暮色 / 浅色林间晨光，配色取自画面枯木与透光。 | themes |
| [tlou-hdr](tlou-hdr/) | 最后生还者 HDR — 深动画主题，Wallpaper Engine 创意工坊 824558660 完整一轮转制动画 WebP 整窗铺底，附 1 首原壁纸音乐。 | themes |
| [waterfall-frog](waterfall-frog/) | 瀑布青蛙 — 深浅双模式动画主题，Wallpaper Engine 创意工坊 3238117266 完整一轮转制动画 WebP 整窗铺底，附 1 首原壁纸音乐。 | themes |
| [wicked-grace](wicked-grace/) | 邪恶恩典 — 深动画主题，Wallpaper Engine 创意工坊 3465281285 完整一轮转制动画 WebP 整窗铺底，附 1 首原壁纸音乐。 | themes |
| [witcher3-menu](witcher3-menu/) | 巫师3 主菜单 — 深动画主题，Wallpaper Engine 创意工坊 818603284 完整一轮转制动画 WebP 整窗铺底，附 1 首原壁纸音乐。 | themes |
| [world-of-warships](world-of-warships/) | 战舰世界 — 深动画主题，Wallpaper Engine 创意工坊 3614997336 完整一轮转制动画 WebP 整窗铺底。 | themes |

## MCP 连接器

| 插件 | 用途 | 组件 |
|---|---|---|
| [amap](amap/) | 高德地图 — 地点搜索、路线规划、天气与周边查询。 | commands, mcp |
| [apify](apify/) | Apify — 运行 Apify 上的爬虫与自动化 Actor，获取网页数据。 | commands, mcp |
| [aws-knowledge](aws-knowledge/) | AWS Knowledge — 检索 AWS 官方文档、最佳实践与区域可用性信息。 | commands, mcp |
| [baidu-ai-search](baidu-ai-search/) | 百度 AI 搜索 — 用百度搜索全网实时信息。 | commands, mcp |
| [baidu-map](baidu-map/) | 百度地图 — 地点检索、路线规划、实时路况与天气查询。 | commands, mcp |
| [bailian-amap](bailian-amap/) | 高德地图（百炼） — 地点搜索、路线规划、天气与周边查询，经阿里云百炼接入。安装后填入百炼 API Key。 | commands, mcp |
| [bailian-websearch](bailian-websearch/) | 阿里云百炼 联网搜索 — 通过阿里云百炼进行实时联网搜索。安装后填入百炼 API Key。 | commands, mcp |
| [blender](blender/) | 用当前对话模型建模、预览、改版并导出 GLB、STL、OBJ、FBX。优先复用已有 Blender，缺少程序时先询问。操作打开的窗口时按需连接本地 MCP。 | hooks, commands, mcp, tools, skills |
| [canva](canva/) | 无缝调用Canva可画的设计能力。一句话生成海报、演示文稿、小红书封面等设计，通过文字描述调整尺寸、填充品牌模板及检索已有内容 | commands, mcp, skills |
| [clickup](clickup/) | ClickUp — 查看和管理 ClickUp 的任务、文档与空间。 | commands, mcp |
| [cloudflare-bindings](cloudflare-bindings/) | Cloudflare Workers — 管理 Cloudflare Workers 与 KV、R2、D1 等存储资源。 | commands, mcp |
| [cloudflare-docs](cloudflare-docs/) | Cloudflare Docs — 检索 Cloudflare 开发者文档。 | commands, mcp |
| [cloudflare-observability](cloudflare-observability/) | Cloudflare Observability — 查询 Cloudflare Workers 的日志与分析数据。 | commands, mcp |
| [context7](context7/) | Context7 — 实时拉取任意库的最新 API 文档与代码示例，省去贴文档链接。 | commands, skills, mcp |
| [context7-remote](context7-remote/) | Context7 — 查询各类开源库与框架的最新文档和代码示例。 | commands, mcp |
| [dingtalk-ai-table](dingtalk-ai-table/) | 钉钉 AI 表格 — 读写钉钉 AI 表格中的数据。 | commands, mcp |
| [dingtalk-calendar](dingtalk-calendar/) | 钉钉日历 — 查看和创建钉钉日程。 | commands, mcp |
| [dingtalk-contacts](dingtalk-contacts/) | 钉钉通讯录 — 查询组织成员与部门。 | commands, mcp |
| [dingtalk-docs](dingtalk-docs/) | 钉钉文档 — 搜索、阅读和编辑钉钉文档。 | commands, mcp |
| [dingtalk-todo](dingtalk-todo/) | 钉钉待办 — 查看、创建和完成钉钉待办。 | commands, mcp |
| [dropbox](dropbox/) | Dropbox — 搜索和读取你 Dropbox 里的文件。 | commands, mcp |
| [edgeone-pages](edgeone-pages/) | 腾讯云 EdgeOne Pages — 把网页一键部署到 EdgeOne Pages，生成可公开访问的链接。 | commands, mcp |
| [exa](exa/) | Exa — 面向 AI 的网页搜索与网页内容抓取。 | commands, mcp |
| [figma](figma/) | Figma — 读取 Figma 设计稿的结构、样式与变量。 | commands, mcp |
| [fosunwealth](fosunwealth/) | 查询公司动态、比较财报指标，按证券主体、报告期和币种整理公开资料。 | commands, mcp, skills |
| [futu-mcp](futu-mcp/) | 富途牛牛是股票交易与行情数据连接器。支持港股、美股、A股、新加坡、日本、加拿大等多市场行情查询与交易下单，提供K线、资金流向、期权链、财报、研报、机构持仓、经济日历等全方位金融数据服务。 | commands, mcp, skills |
| [gitee](gitee/) | Gitee — 管理 Gitee 仓库、文件、Issue 与 PR。安装后填入私人令牌。 | commands, mcp |
| [github](github/) | GitHub — 管理 GitHub 仓库、Issue、PR 与 Actions。安装后填入个人访问令牌。 | commands, mcp |
| [gitlab](gitlab/) | GitLab — 查看 GitLab.com 的项目、Issue、合并请求与流水线。 | commands, mcp |
| [huggingface](huggingface/) | Hugging Face — 搜索 Hugging Face 上的模型、数据集、Space 与论文。 | commands, mcp |
| [intercom](intercom/) | Intercom — 查询 Intercom 的会话、联系人与客服数据。 | commands, mcp |
| [jam](jam/) | Jam — 读取 Jam 缺陷报告里的录屏、日志与网络请求。 | commands, mcp |
| [jina](jina/) | Jina AI — 读取网页正文、网页搜索与学术检索。 | commands, mcp |
| [kdocs](kdocs/) | 金山文档官方 Skill。对话即操作——知识一键存入、碎片内容整理、接龙转表格、文档转 Markdown、表格美化、收发表生成，全在一句话内完成。 | commands, mcp, skills |
| [kling-ai-plugin](kling-ai-plugin/) | 使用可灵创作图片和视频，查询剩余额度、跟踪任务进度与管理主体。需 OAuth 授权，生成可能计费。 | commands, mcp, skills |
| [linear](linear/) | Linear — 查看和管理 Linear 里的 Issue、项目与周期。 | commands, mcp |
| [mapbox](mapbox/) | Mapbox — 地点搜索、路线规划、等时圈与静态地图。 | commands, mcp |
| [microsoft-learn](microsoft-learn/) | Microsoft Learn — 检索微软官方技术文档与代码示例。 | commands, mcp |
| [miro](miro/) | Miro — 读取和创建 Miro 白板上的内容。 | commands, mcp |
| [modelscope](modelscope/) | 魔搭 MCP — 接入魔搭 MCP 广场上的托管服务。 | commands, mcp |
| [monday](monday/) | monday.com — 查看和更新 monday.com 的看板、条目与更新。 | commands, mcp |
| [moomoo-mcp](moomoo-mcp/) | 通过 Moomoo 查多市场行情、财报和资金流向，也支持证券交易。快捷命令仅用于查询。 | commands, mcp, skills |
| [neon](neon/) | Neon — 管理 Neon Postgres 项目、分支与数据库查询。 | commands, mcp |
| [netlify](netlify/) | Netlify — 创建、部署和管理 Netlify 站点。 | commands, mcp |
| [notion](notion/) | Notion — 搜索、阅读和编辑你的 Notion 页面与数据库。 | commands, mcp |
| [paypal](paypal/) | PayPal — 管理 PayPal 的发票、订单、交易与订阅。 | commands, mcp |
| [postman](postman/) | Postman — 管理 Postman 的工作区、集合、环境与 API。 | commands, mcp |
| [prism](prism/) | 在现有 DriFox 窗口启用极光视频、折射玻璃、像素伙伴与任务流光。Alt + Shift + P 调节。 | ui |
| [prisma](prisma/) | Prisma — 管理 Prisma Postgres 数据库、备份与连接。 | commands, mcp |
| [semgrep](semgrep/) | Semgrep — 扫描代码中的安全漏洞与问题。 | commands, mcp |
| [sentry](sentry/) | Sentry — 查看 Sentry 里的错误、性能问题与发布信息。 | commands, mcp |
| [slack-mcp](slack-mcp/) | 跨频道和私信读写搜索 Slack 消息。用自然语言创建管理 Canvas 文档、定时发送消息、添加表情回应、查找用户信息。 | commands, mcp |
| [square](square/) | Square — 管理 Square 的商品、订单、付款与客户。 | commands, mcp |
| [stripe](stripe/) | Stripe — 查询和管理 Stripe 的客户、付款、订阅与发票。 | commands, mcp |
| [supabase](supabase/) | Supabase — 管理 Supabase 项目、数据库、边缘函数与日志。 | commands, mcp |
| [superclaude](superclaude/) | AI 增强开发框架 — 30 个命令、20 个智能体、7 种模式、置信度检查、并行执行与反思式学习（SuperClaude_Framework 适配 DriFox）。 | commands, agents, skills, mcp |
| [tencent-docs](tencent-docs/) | 腾讯文档 — 创建、搜索、阅读和编辑腾讯文档，支持文档、表格、幻灯片与思维导图。 | commands, mcp |
| [tencent-map](tencent-map/) | 腾讯位置服务 — 地点搜索、路线规划、周边与天气查询。 | commands, mcp |
| [tiktok](tiktok/) | 连接 TikTok for Business，查广告报表、比较投放周期，也可管理广告活动和创意。需要广告账户授权。 | commands, mcp |
| [todoist](todoist/) | Todoist — 查看、添加和整理 Todoist 里的任务与项目。 | commands, mcp |
| [tripo-3d](tripo-3d/) | 从文字或图片生成 3D 模型，查询任务进度并导出 GLB、FBX 等格式。需要 OAuth 授权，生成可能计费。 | commands, mcp, skills |
| [vercel](vercel/) | Vercel — 查看 Vercel 项目、部署与日志，并检索 Vercel 文档。 | commands, mcp |
| [webflow](webflow/) | Webflow — 管理 Webflow 站点、页面与 CMS 内容。 | commands, mcp |
| [wix](wix/) | Wix — 管理 Wix 站点、商品、预约与内容。 | commands, mcp |
| [zhipu-webreader](zhipu-webreader/) | 智谱 网页读取 — 抓取网页正文与结构化内容。安装后填入智谱 API Key。 | commands, mcp |
| [zhipu-websearch](zhipu-websearch/) | 智谱 联网搜索 — 通过智谱开放平台进行实时联网搜索。安装后填入智谱 API Key。 | commands, mcp |
| [zhipu-zread](zhipu-zread/) | 智谱 开源仓库阅读 — 阅读 GitHub 开源仓库的文档、结构与代码。安装后填入智谱 API Key。 | commands, mcp |

## 消息网关

| 插件 | 用途 | 组件 |
|---|---|---|
| [gateway-dingtalk](gateway-dingtalk/) | 钉钉 (DingTalk) Stream 模式适配器（社区插件，万物即插件 Phase E）：实时消息收发，支持群/单聊/媒体；基于 dingtalk-stream SDK。设置卡支持扫码登录（官方设备注册接口，免开放平台配置）。 | services, ui |
| [gateway-discord](gateway-discord/) | Discord 机器人平台适配器（社区插件，万物即插件 Phase E）：频道/私聊/线程/Slash Command/媒体，基于 discord.py。 | services |
| [gateway-feishu](gateway-feishu/) | 飞书 (Feishu/Lark) WebSocket 模式适配器（社区插件，万物即插件 Phase E）：实时消息收发，基于 lark-oapi SDK。设置卡支持扫码创建/更新应用并自动申请消息权限（官方设备授权端点）。 | services, ui |
| [gateway-qq](gateway-qq/) | QQ 机器人适配器（QQ 开放平台）：WebSocket 长连接收发群聊/单聊消息；不依赖第三方 SDK，复用宿主 aiohttp/httpx。设置卡支持扫码绑定机器人（官方绑定任务接口，凭据本地解密）。 | services, ui |
| [gateway-slack](gateway-slack/) | Slack 平台适配器（社区插件，万物即插件 Phase E）：使用 Slack Web API 收发消息，支持 Block Kit 格式、长消息分片；基于 slack-sdk。 | services |
| [gateway-telegram](gateway-telegram/) | Telegram 机器人平台适配器（社区插件，万物即插件 Phase E）：私聊/群组/论坛主题/媒体/命令，基于 python-telegram-bot 长轮询。 | services |
| [gateway-wechat](gateway-wechat/) | 微信机器人适配器（iLink 官方接口）：设置卡扫码登录、长轮询收发单聊消息；无需公众号配置，复用宿主 httpx。 | services, ui |
| [gateway-wecom](gateway-wecom/) | 企业微信 (WeCom) AI Bot 适配器（社区插件，万物即插件 Phase E）：通过 WebSocket 长连接与 AI Bot Gateway 通信；不依赖第三方 SDK，复用宿主 aiohttp/httpx。 | services |

## 工具

| 插件 | 用途 | 组件 |
|---|---|---|
| [biaoqingbao](biaoqingbao/) | 养成系表情包插件 — 助手按自己的情绪挑图发表情，带频率门控、偏好学习与图库养成。移植自 DSH 社区插件（MIT）。 | tools |
| [codegraph-tools](codegraph-tools/) | CodeGraph 语义级代码智能工具（codegraph_explore）：搜索/调用链/影响分析/索引管理，依赖 codegraph-py 库 | tools |
| [dsh-super-injector](dsh-super-injector/) | 会话审计与插件状态管理（源自 dsh-super-injector 的 DriFox 重写版）— SessionStart/PostToolUse/PostAssistantMessage/Stop 审计落盘 memory/ + 插件状态查询/自检工具。 | hooks, tools |
| [ffmpeg-runtime](ffmpeg-runtime/) | 为没有安装 FFmpeg 的机器提供随包的 ffmpeg 与 ffprobe 静态二进制。插件加载时把它们注入进程 PATH，视频转码、抽帧、提取音频、剪辑拼接、字幕烧录等依赖 FFmpeg 的功能立即可用。系统已有 FFmpeg 时不覆盖。 | tools |
| [git-runtime](git-runtime/) | 为没有安装 Git 的机器提供随包的 Git 运行时。插件加载时把自带 git 注入进程 PATH，工作树管理、回合改动、项目自动初始化等依赖 git 的功能立即可用，无需重启宿主。系统已有 git 时不覆盖。 | tools |
| [goal](goal/) | 目标模式：主会话空闲时自动续跑，按服务商用量计入主任务和子代理消耗。需要会话事件扩展。 | tools, commands |
| [gongwen](gongwen/) | 中文公文全流程处理 — 按 GB/T 9704 国家标准做格式检查与自动修复、Word 原生修订式内容优化、模板生成与样式学习、Markdown 转公文，覆盖 25 类公文。 | skills, tools |
| [jimeng](jimeng/) | 即梦（Dreamina）生图/生视频 — 封装官方 dreamina CLI，8 个生成命令 + 会话/额度/登录管理，成品落盘并回传成果栏 | skills, tools |
| [live-data](live-data/) | 实时数据查询 — 汇率、A股、大盘指数、金价、npm/PyPI/GitHub 包信息、天气、B站视频数据、IP 归属地，8 个免密钥公开接口聚合为 4 个工具。 | tools |
| [node-runtime](node-runtime/) | 为没有安装 Node.js 的机器提供随包的 Node.js、npm 与 npx。插件加载时把它们注入进程 PATH，MCP 服务的 npx 启动、前端工具链、插件脚本调用等依赖 Node 的功能立即可用。系统已有 Node 时不覆盖。 | tools |
| [openhanako-adapter](openhanako-adapter/) | openhanako（HanaAgent）能力适配插件：内置技能、智能体人格、beautify HTML 美学、日记（/diary）、会话检索（/recall + sessions 工具）、会话转技能（/xing）、即梦 CLI 生图 | tools, commands, agents, skills |
| [ppt-deck](ppt-deck/) | 演示文稿生成 — 一句话或一篇文档变成独立 HTML 网页放映加可编辑 PPTX，5 套视觉主题 + 16 套版式参考库（192 页预览），中英双语，支持数据溯源与逐页 PNG/PDF 渲染。 | skills, tools |
| [python-runtime](python-runtime/) | 为没有安装 Python 的机器提供随包的 Python 解释器、uv 与 uvx。插件加载时把它们注入进程 PATH，MCP 服务的 uvx/python 启动、插件脚本调用等依赖 Python 的功能立即可用。系统已有 Python 时不覆盖。 | tools |
| [sag-wiki](sag-wiki/) | 随包内置 SAG2 检索运行时，把本地文档变成可检索知识库 — 免 Embedding、免向量库、免额外安装，直接在你的文件里定位原文并给出可核对引用。 | tools, skills |
| [see-now](see-now/) | 看屏幕 — 按画面变化量给模型看屏幕：只把真正变了的几帧拼成一张宫格图，静止画面几乎不出图。动手自检、看用户在做什么都靠它。移植自 DSH dsh-see-now | tools |
| [self-evolver](self-evolver/) | DriFox 自进化工具集 — AI 可调用的 7 个工具：生成插件骨架、校验插件结构、扫描分析插件、管理 MCP 服务器配置（含 credential 凭据声明）、记录进化审计日志、查询系统日志诊断、发布到市场，配合技能引导实现自我开发/优化/修复插件。 | tools, skills |
| [showcase](showcase/) | 递归收集目录中的图片、视频、网页和文本，合并显式指定的文件，去重后批量展示到成果栏。 | tools |
| [tool-locator](tool-locator/) | 开发期工具：查找可热重载工具插件的实现文件路径（tools/*.py），方便直接修改并热重载生效；工具不足时可加载 plugin-creator 技能自行开发新工具。 | tools |
| [web-preview](web-preview/) | 为本地静态 HTML 网页生成截图与约 6 秒的动效录屏，直接登记到成果栏。依赖 Node.js 运行时插件，优先使用已有 Chrome、Edge 或 Chromium，无需 Python Playwright。 | tools, hooks |
| [win-powershell](win-powershell/) | 专用 Windows PowerShell 执行工具——强制走 PowerShell 原生入口运行 PS 脚本/命令（cmdlet、管道对象、ConvertTo-Json），自动处理 UTF-8 编码与超时，区别于通用 bash 工具。 | tools |
| [workflow](workflow/) | 受限 Python 脚本编排子智能体：条件/循环/并行扇出，默认后台立即返回 run_id，对话流实时卡片可见进度；支持 save/list/load/resume | tools |

## 智能体

| 插件 | 用途 | 组件 |
|---|---|---|
| [caveman](caveman/) | Ultra-compressed communication mode for AI agents. Cuts output tokens ~65% (measured) while keeping full technical accuracy. 含 caveman-compress 记忆文件压缩工具与 cavecrew 子智能体预设。 | commands, skills, agents |
| [code-reviewer](code-reviewer/) | 自动化代码审查 — 基于 checklist 的 PR 审查、代码质量评分、审查报告生成，提升代码质量保障效率。 | commands, agents, skills |
| [code-simplifier](code-simplifier/) | 代码简化重构智能体 — 在不改变功能的前提下简化、精炼代码，提升清晰度、一致性、可维护性。 | commands, agents |
| [dsh-presets](dsh-presets/) | DeepSeek Harness 三种 agent preset（standard/code/cordis）的 DriFox 适配 — 三个 Agent + 模式路由 hook + 切换/状态命令。 | agents, hooks, skills, commands |
| [dsh-router](dsh-router/) | dsh-routing-suite 路由预设的 DriFox 翻译版 — 确定性自动路由：关键词分类（build→react / fix→spec / 模糊→weak）+ persona 注入 + 每轮近场引导（实测 P1-P23 收敛提升）。 | commands, agents, skills, hooks |
| [ecc](ecc/) | Everything Claude Code (ECC) — 社区 25k★ 工程工作流全集：67 个专业智能体、284 个领域技能、94 个开发命令（TDD/代码审查/安全/架构等），适配 DriFox 提示词层。 | agents, skills, commands, hooks |
| [expert-teams](expert-teams/) | 场景化专家团模板包：缺陷狩猎、深度调研、重构小队、发布指挥、文档工坊五个预设团队，12 个专属职业智能体（追因师、修复匠、谋篇师、测绘师等），提示词设计借鉴 WorkBuddy 专家团规范（人格化职业、误派预检、快速失败、邮箱回传），/team --load 一键拉起。 | commands, agents, team_templates |
| [experts-consulting](experts-consulting/) | 行业顾问专家智能体包 — 6 个 @智能体（源自 WorkBuddy 专家市场） | commands, agents |
| [experts-content](experts-content/) | 内容创作专家智能体包 — 27 个 @智能体（源自 WorkBuddy 专家市场） | commands, agents, skills |
| [experts-data](experts-data/) | 数据智能专家智能体包 — 20 个 @智能体（源自 WorkBuddy 专家市场） | commands, agents |
| [experts-engineering](experts-engineering/) | 技术工程专家智能体包 — 28 个 @智能体（源自 WorkBuddy 专家市场） | commands, agents |
| [experts-finance](experts-finance/) | 金融投资专家智能体包 — 23 个 @智能体（源自 WorkBuddy 专家市场） | commands, agents |
| [experts-game](experts-game/) | 游戏空间专家智能体包 — 24 个 @智能体（源自 WorkBuddy 专家市场） | commands, agents |
| [experts-legal](experts-legal/) | 法务安全专家智能体包 — 14 个 @智能体（源自 WorkBuddy 专家市场） | commands, agents |
| [experts-marketing](experts-marketing/) | 营销增长专家智能体包 — 29 个 @智能体（源自 WorkBuddy 专家市场） | commands, agents |
| [experts-ops](experts-ops/) | 运营人力专家智能体包 — 6 个 @智能体（源自 WorkBuddy 专家市场） | commands, agents |
| [experts-product](experts-product/) | 产品设计专家智能体包 — 17 个 @智能体（源自 WorkBuddy 专家市场） | commands, agents |
| [experts-quality](experts-quality/) | 项目质量专家智能体包 — 22 个 @智能体（源自 WorkBuddy 专家市场） | commands, agents |
| [experts-sales](experts-sales/) | 销售商务专家智能体包 — 10 个 @智能体（源自 WorkBuddy 专家市场） | commands, agents |
| [experts-tencent](experts-tencent/) | 腾讯专区专家智能体包 — 17 个 @智能体（源自 WorkBuddy 专家市场） | commands, agents |
| [feature-dev](feature-dev/) | 功能开发工作流 — 理解代码库、澄清需求、设计架构、实现与审查的完整流程，内置 code-explorer/code-architect/code-reviewer 三个专业智能体。 | commands, agents |
| [hookify](hookify/) | Easily create hooks to prevent unwanted behaviors by analyzing conversation patterns | commands, agents, skills, hooks |

## 技能

| 插件 | 用途 | 组件 |
|---|---|---|
| [algorithmic-art](algorithmic-art/) | 程序化艺术生成 — p5.js 创意编码，种子随机 + 交互参数探索（流动场/粒子系统）。 | commands, skills |
| [anything2explainer](anything2explainer/) | 把任意主题做成一条黑底 MG 风格、有配音字幕与章节进度条的科普讲解视频（中文/英文，Remotion 代码动画）。含可编译模板、图元库、TTS/分镜/渲染工具、风格与动效规范、多 agent 分工协议与 QC 判据，以及《RAG 与知识库》完整样片作为质量标尺。 | commands, skills |
| [archify](archify/) | 把代码库/系统描述/纯语言需求/Mermaid 转成自包含交互式架构图 HTML（architecture/workflow/sequence/dataflow/lifecycle），内置 tt-a1i/archify 运行时，开箱即用。 | commands, skills |
| [beautiful-article-skills](beautiful-article-skills/) | 精美文章技能——将任意素材（URL/PDF/DOCX/Markdown/文本/截图）编辑设计成美丽的单文件 HTML 网页文章。 | commands, skills |
| [bili-summary](bili-summary/) | B 站视频总结 — 通过弹幕、评论、官方 AI 总结与抽帧识别，概括一个视频到底讲了什么。 | commands, skills |
| [canvas-design](canvas-design/) | 设计感海报生成 — 用设计哲学将需求变成 PNG/PDF 视觉作品（构图/字体/色彩体系）。 | commands, skills |
| [claude-api](claude-api/) | Claude API 最佳实践 — SDK 用法、prompt caching、streaming、tool use、batch API、prompt 工程、token 优化。 | commands, skills |
| [cn-academic-paper](cn-academic-paper/) | 中文论文从写到成稿：写作方法（摘要/引言/相关工作/方法/实验/结论七段式、润色规则、审稿回复）+ Word 排版（Markdown 转 docx、LaTeX 公式转 Word 原生公式、三线表、标题图表自动编号、GB/T 7714 参考文献）。适配课程论文、毕业设计、数模论文。 | commands, skills |
| [code-animation-styles](code-animation-styles/) | 代码动画风格提示词库：341 种风格（代码样片、动态风格、卡通画风、中国风、版式、奥斯卡 98 部等十大类，193 种带静帧），附离线挑选页与 AI 检索工具，Opus / DeepSeek 通用，用于把内容做成代码动画。 | commands, skills |
| [code-video-showcase](code-video-showcase/) | 纯代码卡点视频制作技能：HTML/Canvas/SVG/Three.js 逐帧渲染画面 + numpy/scipy 合成 120BPM 配乐 + FFmpeg 合成 30-90 秒多风格展示短片，含 8 套主题配色、11 种风格配方、大字卡系统与质检模板，零视频/图像/音乐生成模型。做卡点/风格展示/程序化视频时使用。 | commands, skills |
| [darktide-skills](darktide-skills/) | 战锤 40K：暗潮（Darktide）模组开发技能集——11 个技能覆盖模组脚手架、DML/DMF 框架、原生 UI、联机与后端、资源提取、日志诊断、本地化检索、Lua 源码检索与 dt-cli 实时调试。 | commands, skills |
| [doc-coauthoring](doc-coauthoring/) | 文档协作写作助手 — 起草、迭代、定稿三阶段流程，结构化访谈、风格统一、决策追踪。 | commands, skills |
| [dsh-plugin-migrator](dsh-plugin-migrator/) | 把 DeepSeek Harness（dsh）插件迁移成 DriFox 插件 — 解析 package.json 的 dsh 声明与 cordis patch，产出能力清单，按七条通道落盘（skills/agents/commands/tools/hooks/mcp/ui），不可映射的部分标 MIGRATION_TODO 并列入报告。 | commands, skills |
| [evolver](evolver/) | Evolver 自进化引擎集成插件 — 基于 GEP 协议的 AI Agent 进化能力。捕获会话经验，通过 Hook 自动触发进化循环，让 DriFox 越用越强。 | commands, hooks, skills |
| [excalidraw-diagram](excalidraw-diagram/) | Excalidraw 手绘风格图表生成 — 流程图/时序图/ER 图/类图/思维导图，含视觉论证方法论与模板库。 | commands, skills |
| [frontend-design](frontend-design/) | Anthropic 官方前端设计 — 创作有辨识度的网页 UI：大胆配色、刻意字体、意图动效、风格统一。helloianneo 必装 Top 10 第 1 名。 | commands, skills |
| [frontend-pro](frontend-pro/) | 前端开发增强 — 组件设计规范、无障碍(a11y)检查、性能最佳实践注入，让前端代码兼顾质量与体验。 | commands, skills |
| [git-workflow](git-workflow/) | Git 工作流增强 — 分支命名检查、提交规范验证、PR 模板生成，让团队 Git 实践自动化。 | commands, hooks, skills |
| [gpt-image-2](gpt-image-2/) | GPT Image 2 图像生成/编辑技能——18 大类 80+ 结构化模板，支持 Garden 本地生图/宿主委托/提示词顾问三种模式。 | commands, skills |
| [graphflow](graphflow/) | 省 Token 的代码手术引擎技能。用 gf_read/gf_edit/gf_exec/gf_macro 四个 MCP 工具替代整文件读取与全量测试，六语言真 AST、爆炸半径守卫。 | commands, skills |
| [guizang-ppt-skill](guizang-ppt-skill/) | 生成横向翻页网页 PPT（单 HTML 文件），含 WebGL 背景、章节幕封、数据大字报、图片网格等模板 + MiniMax TTS 逐页语音配音。两种风格可选：① 电子杂志 × 电子墨水 ② 瑞士国际主义。当用户需要制作分享/演讲/发布会风格的网页 PPT 时使用。 | commands, skills |
| [hallmark](hallmark/) | 让生成的网页看起来是设计过的，不是 AI 吐的：16 条不可协商底线、发牌式主题抽取、21 种页面形态与 20 套主题，附 sloplint 自动检查。源自 Nutlope/hallmark（61k★，MIT）。 | commands, skills |
| [huashu-art-motion](huashu-art-motion/) | 艺术与视频动画：36 种实做风格 + 16 种研究配方、9 种解说动画语法、镜头表模板、分镜 lint、逐帧质检、红灯不交付。用代码画画，导演方法论 + 三道门禁，uv + playwright + ffmpeg 出片，不需要 node。 | commands, skills |
| [humanizer](humanizer/) | 把读起来像 AI 写的文字改回人写的，内容不变：6 大类 26 种痕迹，从「不是 X 而是 Y」、一句话收尾、硬凑三连，到夸大意义、借用权威、装饰性加粗与聊天机器人残留，每条给判据与改前改后。源自 blader/humanizer（73k★，MIT）。 | commands, skills |
| [hyperframes](hyperframes/) | HTML 代码渲染视频 — HeyGen HyperFrames 官方技能全量移植，9 个技能覆盖渲染契约、剪辑时间线、450+ 预制组件库、媒体与配音、字幕、风格复刻、视频反解、Remotion 迁移与放映模式。 | commands, skills |
| [i-have-adhd](i-have-adhd/) | 把输出塑造成 ADHD 读者能立刻行动的样子：第一行给下一步动作、多步任务编号、每轮复述进度、压掉跑题、给具体时间估计、让进展看得见。用 /adhd 开启，/adhd --off 关闭。源自 ayghri/i-have-adhd（62k★，MIT）。 | commands, skills |
| [impeccable](impeccable/) | 前端设计手艺全套：四种界面模式 + 24 个设计动作（critique/audit/polish/bolder/quieter/distill/harden/animate/typeset/layout/clarify 等）+ 50 个参考文件，含质量底线与绝对禁令。源自 pbakaus/impeccable（117k★，Apache-2.0）。 | commands, skills |
| [interactive-fiction](interactive-fiction/) | 可选项驱动的互动小说：穿越/自创/创世/随机四种开局，内置视角一致性、字数区间、选项机制、存档系统与角色卡体系。用户想玩或想写互动小说、说「加载小说包」「开个互动小说」时使用。三种叙事模式：爽文、主线、沉浸。 | commands, skills |
| [internal-comms](internal-comms/) | 内部沟通模板 — 3P 沟通（进度/计划/问题）、状态报告、事件复盘、决策通知、产品更新、客户邮件。 | commands, skills |
| [j-space](j-space/) | J-Space 认知推理控制套件 — 将语言模型可访问的工作表征组织为可主动管理的工作空间，提供选择性工作集加载、广播枢纽、稠密轨、结论前桥接推理、元认知控制、经验逃逸与验证等推理时认知控制协议。模型不可知，不修改权重、不微调、无隐藏服务。 | commands, skills |
| [kim-service](kim-service/) | Kim Service — AI Hook 与 Agent Skills 合集：HookPrompt 提示词自动优化 + 8 个 Skill（Agent Teams / Memory 3-Layer / Find Skill / GoalPro / Kim Decision / Meta Skill Creator / Semgrep / Xiaohongshu）。 | hooks, skills |
| [knowledge-base-skills](knowledge-base-skills/) | 本地知识库检索技能——面向本地知识库目录的分层检索和问答助手，支持 Markdown/PDF/Excel 渐进式检索。 | commands, skills |
| [lit-interactive-fiction](lit-interactive-fiction/) | 把任何一本书、剧本或故事（含有版权的作品，走内置的原创化路径）变成可玩的单文件 HTML 互动小说：有意义的选择、隐藏价值观轴、蝴蝶效应，结局读作性格判定而不是输赢。 | commands, skills |
| [lunheng-article-pipeline](lunheng-article-pipeline/) | 论衡深度长文流水线。9 个独立角色 T1-T9 加主控，三角验证、M 门、G 审计、修订回环，适用 2000 字以上证据可追溯的论文与行业分析。 | commands, skills |
| [mattpocock-skills](mattpocock-skills/) | mattpocock 工程技能中文版精选 11 个：TDD、代码审查、领域建模、缺陷诊断、原型、研究、写作等可直接调用的开发方法。 | commands, skills |
| [mcp-builder](mcp-builder/) | MCP 服务器构建助手 — 教用户从零创建 MCP（Model Context Protocol）服务器，连接任意工具/数据源到 DriFox / Claude Code / Cursor。 | commands, skills |
| [minimax-h3](minimax-h3/) | MiniMax H3 全模态视频生成 — 文本/图片/视频/音频转带立体声音频的视频（768P/2K，4-15s），含 H3 提示词编写技能。 | commands, skills |
| [modlens](modlens/) | 文本模型的视觉桥。把图片路径/URL 交给 modlens CLI，返回结构化 JSON 证据：逐字转写、版面区块、语义与视觉线索。 | commands, skills |
| [modsearch](modsearch/) | 文本模型的联网搜索桥。返回结构化 JSON 证据：网页搜索、X(Twitter) 搜索、指定 URL 抓取，带来源链接。 | commands, skills |
| [novel-to-game](novel-to-game/) | 把任意语言的小说做成忠于原著的可玩游戏：通读拆书、玩法与美术策划、用本机工具构建、新玩家盲玩验收。支持网页、桌面与移动端、微信/抖音小游戏、TapTap 制造。5 个技能分级协作，quick/director/resume 三种模式。 | commands, skills |
| [nuwa-skill](nuwa-skill/) | 女娲·Skill造人术——输入人名自动深度调研并提炼出可运行的人物思维Skill，附14个已蒸馏人物视角。 | commands, skills |
| [office-docs](office-docs/) | Office 文档处理 — docx / pdf / pptx / xlsx 4 类文档读、写、转换、生成，Python 脚本 + LibreOffice 模板。 | commands, skills |
| [omml-docx](omml-docx/) | OMML 公式 docx 生成——用 Python 脚本生成规范 Word 数学公式并嵌入 .docx，附辅助函数库与结构验证，纯标准库零依赖。当用户需要在 Word 文档（专利交底书/论文/报告）插入数学公式或询问如何用 Python 写 Word 公式时使用。 | commands, skills |
| [onetake](onetake/) | 一镜到底的连贯动效短片：单个 HTML 合成 + 逐帧渲染带真实运动模糊，44 个镜头动作库、7 套 look、参考片数字拆解、节奏与承接验收 oracle。做产品发布片/预告/功能演示/UI reel，或诊断动效为什么像 PPT 时使用。 | commands, skills |
| [playground](playground/) | 交互式 HTML 练习场 — 单文件探索器：可视化控件 + 实时预览 + 提示词复制。 | commands, skills |
| [ponytail](ponytail/) | Lazy senior dev 模式 — YAGNI/stdlib/原生优先的最简实现哲学，6 个命令 + 6 个技能（适配 DriFox 提示词层）。 | commands, skills, hooks |
| [python-pro](python-pro/) | Python 开发增强 — 注入 PEP 8 / 类型标注 / 异步最佳实践，PostToolUse 自动 lint 检查，让 Python 代码质量持续达标。 | skills, hooks |
| [react-pro](react-pro/) | React / Next.js 性能优化与最佳实践 — 45 条 RSC 边界、Server Components、App Router、缓存策略、Streaming、Bundle 优化。 | commands, skills |
| [seo-audit](seo-audit/) | SEO 审计 + 落地页文案 — 五优先级 SEO 审查框架与高转化文案撰写方法论，覆盖主页/落地页/定价页。 | commands, skills |
| [shidi](shidi/) | 科研「师弟」— 把一句话想法拆成可交付成果：文献调研与评分、实验方案设计、科研作图、论文精读、数据整理，Pro 深度与 Flash 快速双流程。 | commands, skills |
| [skill-creator](skill-creator/) | 技能创作专家 — 从零创建技能、修改优化既有技能、评测技能性能。含基准测试、描述优化、性能方差分析完整方法论。 | commands, skills |
| [skillhub](skillhub/) | SkillHub 技能工作流 — 内网技能注册中心（registry）的批量发布、搜索与安装。内置限流重试、断点续传与发布失败分类处理。 | commands, skills |
| [slack-gif-creator](slack-gif-creator/) | 动画 GIF 生成 — 面向 Slack 尺寸的动图制作，含约束校验与动画概念工具。 | commands, skills |
| [superpowers](superpowers/) | Superpowers 核心技能库 — TDD、调试、头脑风暴、写计划、代码审查、子智能体驱动开发等 14 个工程工作流技能，让 AI 遵循资深工程师流程。 | skills, hooks |
| [tailwind-pro](tailwind-pro/) | Tailwind CSS v4 完整支持 — 类型/类名/任意值/设计系统/主题映射，配合 Tailwind LSP 实时校验。 | commands, skills, lsp |
| [teach](teach/) | AI 私人教师技能——基于学习目标进行多轮交互式教学，跟踪学习进度，持续教会你任何知识。 | commands, skills |
| [test-scaffold](test-scaffold/) | 测试脚手架生成 — 自动生成测试用例骨架、分析覆盖率缺口、推荐边界测试场景，加速测试编写。 | commands, skills |
| [theme-factory](theme-factory/) | 主题换肤工厂 — 10 套预设主题 + 即时生成新主题，给任何 HTML artifact 换肤。 | commands, skills |
| [ui-motion-skills](ui-motion-skills/) | UI 动效设计技能集——源自 emilkowalski/skills（Emil Kowalski，前 Vercel/Linear），覆盖动画从零构建、严格评审、全库审计、动画词汇、Apple 设计原则、UI 库选型、原型对比与 Sonner 指南，让 AI 的动效品味达到一线水准。 | commands, skills |
| [ui-ux-pro-max](ui-ux-pro-max/) | 本地可搜索的 UI/UX 设计智能：80 种风格、194 套产品配色、74 组字体搭配、141 条 UX 准则、25 类图表、23 个技术栈，7 个子技能一条命令出整套设计体系。源自 nextlevelbuilder/ui-ux-pro-max-skill（154k★，MIT）。 | commands, skills |
| [video-pipeline](video-pipeline/) | 短视频生产与多平台发布流水线 — 火山方舟生图生视频、中文 TTS 读音校正、素材合成与封面、抖音/B站/小红书/视频号自动化投稿，19 个原子技能可组合。 | commands, skills |
| [video-shotcraft](video-shotcraft/) | 电影感产品宣传片：124 张镜头配方卡（附 demo 源码与动态样片）、Ink Press 完整可渲染模板、Freesound 音效选材与节拍同步、六阶段工作流、三种创作模式（套模板/自由创作/共同创作）。基于 Remotion，需 node 与 npm install。 | commands, skills |
| [voice-clone](voice-clone/) | MiniMax 语音克隆 — 上传 10s+ 音频样本，克隆指定音色 voice_id，用克隆音色朗读任意文本（含试听与 TTS 合成）。 | commands, skills |
| [web-artifacts-builder](web-artifacts-builder/) | 复杂交互式 HTML 页面构建 — React + Tailwind + shadcn/ui，含状态管理/路由。 | commands, skills |
| [web-design-skills](web-design-skills/) | 网页设计技能——使用 HTML/CSS/JavaScript/React 构建和重新设计高质量的视觉网页作品。 | commands, skills |
| [webapp-testing](webapp-testing/) | Web 应用 E2E 测试 — 浏览器自动化 + Playwright/Chrome DevTools MCP + 测试策略 + 截图验证 + 调试技巧。 | commands, skills |

## 事件钩子

| 插件 | 用途 | 组件 |
|---|---|---|
| [git-status](git-status/) | 在每轮用户消息前注入当前 Git 仓库状态（分支/暂存/工作区/最近 commits），让 LLM 无需询问即可知道当前代码改动了什么 | hooks |
| [security-guidance](security-guidance/) | AI 生成代码安全审查 — PostToolUse 静态模式检查，识别注入攻击、XSS、SQL 注入、硬编码密钥、不安全反序列化等 25+ 类漏洞风险。 | hooks |

## 其他组件

| 插件 | 用途 | 组件 |
|---|---|---|
| [jsonl-storage](jsonl-storage/) | JSONL 存储引擎 — 会话以 jsonl 格式持久化（per-session 文件 + 辅助索引文件），行为对齐 system 的 sqlite 引擎，可作为并存可选引擎注册。 | storages |
