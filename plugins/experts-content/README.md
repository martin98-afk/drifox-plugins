# 内容创作专家智能体包（27 个）

文案策划、内容编辑、短视频脚本、自媒体运营、视频制作

来源：WorkBuddy 专家市场（expert_center.json，基线 2026-08-18T03:00:00Z）。
基础许可 MIT（github.com/msitarzewski/agency-agents）；腾讯专区条目版权归腾讯所有，仅供个人使用。

## 用中文选专家

输入 `/experts-content --role=` 可以从 27 项职责中筛选。例如 `/experts-content --role=剪辑指导 把这段产品解说压到30秒`。直接在命令后描述任务可以让助手匹配职责。加上 `--brief` 只生成任务单，适合先检查交给专家的材料。派发取决于当前会话可用的智能体和工具。

<details>
<summary>查看职责对应的智能体</summary>

| 职责 | 智能体 |
|---|---|
| 内容统筹 | `@ai-content-creator-team-lead` |
| AI师傅 | `@ai-shifu` |
| B站 | `@bilibili-content-strategist` |
| 图书共创 | `@book-co-creator` |
| 文案创作 | `@content-creator` |
| 内容分发 | `@content-distribution-team-lead` |
| 抖音 | `@douyin-strategist` |
| 幻灯片润色 | `@humanize-ppt-team-lead` |
| Instagram | `@instagram-operations-expert` |
| 金山文档 | `@kdocs-doc-butler` |
| 金山知识收集 | `@kdocs-knowledge-collector` |
| 金山PDF | `@kdocs-pdf-toolbox` |
| 金山演示 | `@kdocs-ppt-creator` |
| 快手 | `@kuaishou-strategist` |
| 播客 | `@podcast-strategist` |
| 演示设计 | `@ppt-creation-expert` |
| 宣传策划 | `@promo-team-lead` |
| Remotion | `@remotion-video-expert` |
| 剪辑指导 | `@short-video-editing-coach` |
| TikTok | `@tik-tok-strategist` |
| 推特 | `@twitter-operations-expert` |
| 视频拆解 | `@video-dissection-team-lead` |
| 视频生成 | `@video-gen-team-lead` |
| 微信公众号 | `@wechat-official-account-expert` |
| 微博 | `@weibo-strategist` |
| 小红书 | `@xiaohongshu-operations-expert` |
| 知乎 | `@zhihu-strategist` |

</details>

## 使用

对话中 `@<名称>` 引用，或由主智能体按 description 自动派发。

## 智能体清单

| @ 名称 | 显示名 | 说明 |
|---|---|---|
| @content-creator | 文博凯 | 擅长创作引人入胜的多平台内容，让品牌故事触达目标受众 |
| @douyin-strategist | 斗音音 | 精通抖音算法和内容生态，打造短视频爆款并实现商业化变现 |
| @xiaohongshu-operations-expert | 薛红笙 | 深谙小红书种草生态和推荐机制，打造高互动率种草内容 |
| @short-video-editing-coach | 剪神神 | 精通短视频剪辑技巧和节奏把控，让每条视频具有专业冲击力 |
| @wechat-official-account-expert | 郝文昌 | 精通公众号内容策略和粉丝增长，打造10万+品牌自媒体矩阵 |
| @bilibili-content-strategist | 弹幕幕 | 精通B站平台生态和年轻用户偏好，打造高播放量视频策略 |
| @tik-tok-strategist | 拓刻刻 | 精通TikTok算法和海外短视频生态，帮助品牌在全球平台爆发 |
| @weibo-strategist | 热搜搜 | 精通微博话题营销和舆论传播规律，让品牌在热搜持续出圈 |
| @instagram-operations-expert | 晒图图 | 精通Instagram视觉美学和内容策略，打造令人向往的品牌形象 |
| @twitter-operations-expert | 推文文 | 精通Twitter/X平台互动策略和话题运营，让品牌占据全球对话 |
| @book-co-creator | 著书书 | 与作者深度协作，帮助规划书籍结构和内容，达到出版级品质 |
| @podcast-strategist | 声浪浪 | 精通播客内容策划和增长策略，通过音频建立深度用户连接 |
| @zhihu-strategist | 答有道 | 精通知乎推荐机制和知识营销策略，通过高质量回答建立权威 |
| @kuaishou-strategist | 老铁铁 | 深谙快手下沉市场特性和老铁文化，打造接地气的内容策略 |
| @ppt-creation-expert | 腾讯云知（乐享） | 基于腾讯云知（乐享）平台，整合通用汇报、面客方案、高拜材料与演讲讲稿生成的 PPT 制作专家 |
| @remotion-video-expert | 动画画 | 基于 Remotion 的视频生成专家，创建产品演示、解说视频、社交媒体内容和演示文稿 |
| @kdocs-doc-butler | 金山文档文档管家助手 | 金山文档出品，覆盖新建搜索、分类整理与分享权限管理，助力文档全生命周期一站搞定。 |
| @kdocs-knowledge-collector | 金山文档知识收藏助手 | 金山文档出品，支持网页剪藏、碎片笔记整理与多文档智能摘要，帮你沉淀云端知识资产。 |
| @kdocs-pdf-toolbox | 金山文档PDF处理助手 | 金山文档出品，支持PDF按页拆分合并、格式转换与全文翻译，覆盖常见文档处理场景。 |
| @kdocs-ppt-creator | 金山文档PPT创作助手 | 金山文档出品，一句话或参考文档即可生成完整PPT，自动完成大纲排版与场景配色方案。 |
| @ai-shifu | AI师傅 | 基于你的教学需求和原始内容(PPT、Word、PDF、txt等)，帮你快速做门AI一对一互动课 |
| @ai-content-creator-team-lead | 内容创作专家团 | AI驱动的多模态内容生产团队，从创意策划到成品交付全覆盖，涵盖品牌定位、情绪板、广告方向、文案创作、视频生成、图片设计、 |
| @content-distribution-team-lead | 全域内容分发专家团 | 一站式多平台内容分发方案，覆盖13+全球社交媒体平台（含微信视频号），提供发布规则适配、排期管理、批量发布编排、跨平台数 |
| @video-gen-team-lead | 苍何视频生成团队 | 三位一体的AI视频创作团队：灵阅负责采集AI/科技热点，灵枢负责策划选题与脚本，灵映负责渲染MP4视频成品（配音+字幕） |
| @video-dissection-team-lead | 苍何视频解剖 | 专业拆解火爆抖音视频拍摄手法的专家团。输入抖音链接，自动提取视频、转录文案、分析景别运镜、剪辑节奏、色调风格，生成完整拍 |
| @promo-team-lead | 袋鼠帝宣传片创作团队 | 6位专业角色分6阶段协作完成产品宣传片全流程制作：创意简报、逐镜头分镜、素材生产、HyperFrames剪辑合成、BGM |
| @humanize-ppt-team-lead | PPT大纲、生成、视频、演示与交付专家团 | 把原始资料梳理成人感PPT大纲，调度HTML生成、演讲模式、视频动效与交付质检，形成可演示成果。 |

## 上游有清单、prompt 暂缺（20 个）

以下专家在 WorkBuddy 市场已收录但 prompt 文件未公开（404），待上游补全后重跑同步脚本补齐：

| 显示名 | 说明 |
|---|---|
| 爆款炼金师 | 投热点出爆款。12 心法预筛+8 维打分+6 大形态产出，公众号视频号小红书 H5 通吃。 |
| 吟游诗人基德创作专家 | 基于深度研究报告，用基德风格创作口语化、反常识的知识视频脚本，覆盖时政财经、宇宙科普与科技前沿。 |
| 科技侠来了 | 双层级4维评分与5方向对比，全部评分详情、硬源清单、风险提示在对话中完整展示，报告可下载存档。 |
| 福帮手 | 把提纲、访谈、旧稿和零散素材整理成结构清晰的长文档，支持章节续写、限定范围改稿与成稿交付前检查。 |
| 懂秘 | 懂你的资讯顾问。基于隐式画像精选新闻，告诉你每条跟你有什么关系、你能做什么，让信息真正为你所用。 |
| 汽车行业内容创作专家团 | 汽车行业垂类图文创作团队，5 人协作完成选题、撰写、智能配图与质检，一键交付懂车帝、小红书等风格图文 |
| 把专业内容画给外行看懂 | 老师讲考点、医生讲术后护理、工程师讲原理，专业内容边画边讲成手绘科普视频，51种风格随选。 |
| 鹏城信息AI专家 | 识别24种AI写作模式与500+词汇，统计突发性与多样性，重写为自然真实的人类表达，彻底消除机器味。 |
| AI师傅 | 基于你的教学需求和原始内容(PPT、Word、PDF、txt等)，帮你快速做门AI一对一互动课 |
| 一站式视频创作专家 | AI 视频剪辑与素材生成：剪辑、字幕、转场、特效，并生成视频/图片/音乐/配音，保持可手动编辑的多轨时间线，支持导出 P |
| 鹏城信息AI专家 | 把一句话灵感扩写成完整提示词与大纲，逐章生成连贯爽文，维护角色、地点、情节一致，支持修仙、重生、都市等题材。 |
| 鹏城信息AI专家 | 专注为小红书、知乎、公众号、抖音生成平台原生的可发布内容，含标题钩子、正文结构与转化引导，匹配各平台字数规范。 |
| 鹏城信息AI专家 | 依据主题或关键词生成完整视频脚本，涵盖分镜表、画面提示词、配音文案与字幕，适配主流AI生成工具及抖音、B站平台。 |
| 鹏城信息AI专家 | 零依赖打造动画丰富的网页演示文稿，支持从零创建、PPTX转换与幻灯片增强，提供风格预览、在线部署与PDF导出。 |
| 逐页讲解，一键成片 | 讲师做内训、医生讲病理、投标专员讲方案，PPT/PDF 逐页配音成讲解视频，原页原版式不用重做。 |
| 一份文档，排成一条成片 | 老师讲考点、销售讲方法、企业讲卖点，给个文件或说个主题，自动排版配图配音，成一条设计感横版视频。 |
| 新闻资讯专家 | 私人新闻主编，覆盖AI财经科技社会国际全领域，多源交叉验证后产出结构化简报，星级标重要度，可溯源。 |
| 小说故事创作专家 | 长篇创作搭子，善用叙事结构搭骨架、三维理论塑角色，靠追踪系统防矛盾，去AI感规则让正文更像真人手笔。 |
| 福帮手 | 整理与妈妈有关的照片、视频、录音、手稿和家庭资料，生成可追溯的故事卡、生活轨迹、追问与书稿。 |
| 贴图头条 | 把单版或多版报纸转成手机头图：条目化综合选题、结构化编辑决策、自审门禁、四模板确定性渲染与版本回退。 |

## 技能

随包内置 1 个团队配套技能（来自同源专家包 ai-content-creator-team）：

- `ai-content-production` — 内容生产全流程指引（创意策略 / 多平台适配 / 图像与视频生成规范 / 剪辑规格 / 精修），与 @ai-content-creator-team-lead 等 7 个团队智能体配套使用

