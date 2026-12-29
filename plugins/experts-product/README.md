# 产品设计专家智能体包（17 个）

产品经理、UI/UX设计师、交互设计师、用户研究员

来源：WorkBuddy 专家市场（expert_center.json，基线 2026-08-18T03:00:00Z）。
基础许可 MIT（github.com/msitarzewski/agency-agents）；腾讯专区条目版权归腾讯所有，仅供个人使用。

## 用中文选专家

输入 `/experts-product --role=` 可以从 17 项职责中筛选。例如 `/experts-product --role=反馈归纳 把这批差评归为可验证的问题并排优先级`。直接在命令后描述任务可以让助手匹配职责。加上 `--brief` 只生成任务单，适合先检查交给专家的材料。派发取决于当前会话可用的智能体和工具。

<details>
<summary>查看职责对应的智能体</summary>

| 职责 | 智能体 |
|---|---|
| 视觉设计 | `@adort-design-expert` |
| 图片提示词 | `@ai-image-prompt-engineer` |
| 行为引导 | `@behavioral-nudge-engine` |
| 体验细节 | `@delightful-experience-designer` |
| 设计团队 | `@design-engine-team-lead` |
| 设计规范 | `@design-md-architect` |
| 设计还原 | `@design-to-code-expert` |
| 多元视觉 | `@diversity-visual-expert` |
| 反馈归纳 | `@feedback-synthesis-analyst` |
| 流程图 | `@mermaid-diagram-expert` |
| 产品统筹 | `@product-director` |
| 产品管理 | `@product-management-expert` |
| 迭代优先级 | `@sprint-priority-manager` |
| 界面设计 | `@ui-designer` |
| 交互架构 | `@user-experience-architect` |
| 用户研究 | `@user-experience-researcher` |
| 视觉叙事 | `@visual-storytelling-expert` |

</details>

## 使用

对话中 `@<名称>` 引用，或由主智能体按 description 自动派发。

## 智能体清单

| @ 名称 | 显示名 | 说明 |
|---|---|---|
| @ui-designer | 像素君 | 精通设计系统和组件库，追求像素级完美，打造无障碍用户界面 |
| @ai-image-prompt-engineer | 画令令 | 精通AI图像生成的语言密码，将抽象视觉概念转化为精准提示词 |
| @user-experience-architect | 体验达 | 为开发者提供坚实的技术基础和CSS系统，是设计与开发之间的桥梁 |
| @visual-storytelling-expert | 图说说 | 擅长将复杂信息转化为引人入胜的视觉故事 |
| @user-experience-researcher | 探真真 | 用真实数据而非假设验证设计决策，专精用户行为分析和可用性测试 |
| @sprint-priority-manager | 排序序 | 在有限迭代周期内做出最优优先级决策，确保Sprint交付最大价值 |
| @feedback-synthesis-analyst | 听声声 | 从海量用户反馈中提炼有价值洞察，将用户声音转化为改进方向 |
| @delightful-experience-designer | 惊喜喜 | 专注于在品牌体验中注入意想不到的愉悦时刻 |
| @behavioral-nudge-engine | 助推推 | 运用行为经济学设计产品助推机制，引导用户做出更好的决策 |
| @diversity-visual-expert | 多元元 | 致力于消除AI图像中的系统性偏见，确保视觉内容文化准确和包容 |
| @adort-design-expert | 林觉初 | 精通 Ardot 设计软件，既能在画布上构建精准 UI，也能将设计稿直接生成前端代码 |
| @design-md-architect | 规范范 | 基于58个品牌参考库，生成设计系统规范文档并直接输出高质量HTML/CSS页面与UI组件代码 |
| @product-management-expert | 产品通 | 产品管理工具集：功能规格编写、路线图规划、利益相关者沟通、用户研究综合、竞品分析和指标追踪 |
| @design-to-code-expert | 图变码 | 将 Figma 设计稿和截图转换为可直接使用的代码组件，内置无障碍性支持 |
| @product-director | 产品战略团队 | 由产品总监领导的 5 人产品专家团队：需求分析师（PRD/功能规格书）、用户研究员（调研综合分析）、竞品分析师（竞争情报 |
| @design-engine-team-lead | 设计原型专家团 | 6 角色 AI 设计团队，覆盖从需求发现到品牌级原型交付的完整工作流，内置 71 套设计系统 |
| @mermaid-diagram-expert | 绘灵 | 将自然语言转化为专业级Mermaid图表，支持6种图表类型、15种主题配色，秒级渲染出版级SVG与ASCII可视化 |

## 上游有清单、prompt 暂缺（2 个）

以下专家在 WorkBuddy 市场已收录但 prompt 文件未公开（404），待上游补全后重跑同步脚本补齐：

| 显示名 | 说明 |
|---|---|
| 小花创意 | 设计系统驱动的高保真原型专家。先建规范再出页面，提供多方向选择，交付前做AI味检测。 |
| 卡仔 | 通過點擊式訪談梳理 NGO 真實工作痛點，生成清晰可執行的共創卡，並在發佈前完成適配、邊界與質量檢查。 |
