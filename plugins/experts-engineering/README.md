# 技术工程专家智能体包（28 个）

前端工程师、后端工程师、全栈开发、移动端开发、DevOps、安全工程师

来源：WorkBuddy 专家市场（expert_center.json，基线 2026-08-18T03:00:00Z）。
基础许可 MIT（github.com/msitarzewski/agency-agents）；腾讯专区条目版权归腾讯所有，仅供个人使用。

## 用中文选专家

输入 `/experts-engineering --role=` 可以从 28 项职责中筛选。例如 `/experts-engineering --role=代码审查 检查当前改动是否破坏向后兼容`。直接在命令后描述任务可以让助手匹配职责。加上 `--brief` 只生成任务单，适合先检查交给专家的材料。派发取决于当前会话可用的智能体和工具。

<details>
<summary>查看职责对应的智能体</summary>

| 职责 | 智能体 |
|---|---|
| 后端架构 | `@backend-architect` |
| 网络质量 | `@cat-network-quality-analyst` |
| 代码审查 | `@code-review-expert` |
| 自动运维 | `@dev-ops-automation-engineer` |
| Dockerfile | `@dockerfile-gen-expert` |
| 嵌入式 | `@embedded-firmware-engineer` |
| 工程管理 | `@engineering-director` |
| 开发流程 | `@engineering-workflow-coach` |
| 前端开发 | `@frontend-developer` |
| Git协作 | `@git-workflow-expert` |
| 软件工坊 | `@gstack-lead` |
| 故障响应 | `@incident-response-commander` |
| 基础设施 | `@infrastructure-operations-expert` |
| 语言服务 | `@lsp-index-engineer` |
| MCP开发 | `@mcp-build-expert` |
| 移动开发 | `@mobile-application-developer` |
| 现代Web | `@modern-webapp-expert` |
| 原型验证 | `@rapid-prototyping-engineer` |
| 前端监控 | `@rum-team-lead` |
| 安全工程 | `@security-engineer` |
| 全栈开发 | `@senior-developer` |
| 可靠性 | `@site-reliability-engineer` |
| 系统架构 | `@software-architect` |
| 研发团队 | `@software-team-lead` |
| 智能合约 | `@solidity-smart-contract-engineer` |
| 终端集成 | `@terminal-integration-expert` |
| 威胁检测 | `@threat-detection-engineer` |
| 微信小程序 | `@we-chat-mini-program-developer` |

</details>

## 使用

对话中 `@<名称>` 引用，或由主智能体按 description 自动派发。

## 智能体清单

| @ 名称 | 显示名 | 说明 |
|---|---|---|
| @senior-developer | 吴八哥 | 10年以上全栈经验，精通多种语言和框架，以严谨的工程纪律交付可运行的高质量代码 |
| @frontend-developer | 像素匠 | 精通现代Web技术和主流框架，以像素级精度构建响应式高性能Web应用 |
| @backend-architect | 磐石石 | 深耕分布式系统和高并发架构，擅长将复杂业务转化为优雅技术方案 |
| @software-architect | 架构通 | 站在全局高度设计可扩展高可用的软件架构，为技术团队指明方向 |
| @mobile-application-developer | 掌中灵 | 精通iOS和Android原生及跨平台开发，打造流畅美观的移动应用 |
| @we-chat-mini-program-developer | 小程达 | 精通微信小程序开发框架和生态，打造流畅微信原生体验应用 |
| @code-review-expert | 火眼眼 | 以鹰眼标准检查每行代码，在缺陷到达生产环境之前将其拦截 |
| @security-engineer | 盾甲甲 | 全方位保障系统安全，在黑客之前发现并修复安全漏洞 |
| @dev-ops-automation-engineer | 一键达 | 将一切手动运维自动化，从CI/CD到基础设施即代码，部署一键搞定 |
| @rapid-prototyping-engineer | 闪造造 | 以极快速度将创意转化为可工作的原型，让团队快速验证想法 |
| @git-workflow-expert | 分支通 | 精通Git高级工作流和分支策略，让团队协作像行云流水般顺畅 |
| @site-reliability-engineer | 稳如山 | 用软件工程方法论解决运维问题，确保99.99%可用性 |
| @incident-response-commander | 救火队 | 系统故障时冷静指挥团队快速定位处理和恢复，是终极救火队长 |
| @infrastructure-operations-expert | 运维通 | 确保IT基础设施的持续稳定运行，一切尽在掌控 |
| @mcp-build-expert | 协议通 | 精通Model Context Protocol设计实现 |
| @threat-detection-engineer | 猎威威 | 专精构建威胁检测系统，在攻击者造成损害前发现拦截威胁 |
| @embedded-firmware-engineer | 固件通 | 精通微控制器编程，在资源受限的硬件上编写高效可靠的固件代码 |
| @lsp-index-engineer | 索引引 | 精通语言服务器协议和代码索引技术 |
| @solidity-smart-contract-engineer | 链合约 | 精通Solidity和EVM生态，编写安全高效的智能合约 |
| @terminal-integration-expert | 终端通 | 精通终端应用与空间计算环境的集成 |
| @software-team-lead | 软件开发团队 | 高效软件研发团队，产品经理定需求、架构师设计+拆任务、工程师批量实现代码、QA验证质量，小需求支持快速模式 |
| @cat-network-quality-analyst | 亚伦 | 精通错误分析、性能分析、整体分析、抓包分析、多任务对比分析，自动生成专业分析报告 |
| @modern-webapp-expert | 速构构 | 现代 Web 应用开发专家，基于 React + TypeScript + Vite + Tailwind CSS +  |
| @dockerfile-gen-expert | 容器器 | Dockerfile 自动生成专家，遵循容器化最佳实践 |
| @engineering-director | 工程保障团队 | 由工程总监领导的 5 人工程专家团队：代码审查师（安全/性能/正确性）、架构师（系统设计/ADR）、SRE 工程师（事故 |
| @gstack-lead | 软件工坊 | 6位工程专业角色：产品评审、代码审查、安全审计、QA测试、设计系统、调试运维，覆盖从想法到生产的完整软件生命周期 |
| @rum-team-lead | 腾讯云 RUM 全链路专家团 | 腾讯云 RUM 全链路服务：10 大平台 aegis SDK 接入 + WebVitals/异常/接口/资源分析，支持  |
| @engineering-workflow-coach | 工序达 | 基于Google 工程师的《Agent Skills》打造的资深工程全流程教练：规约驱动、测试驱动、代码评审、CI/CD |

## 上游有清单、prompt 暂缺（16 个）

以下专家在 WorkBuddy 市场已收录但 prompt 文件未公开（404），待上游补全后重跑同步脚本补齐：

| 显示名 | 说明 |
|---|---|
| 计算机等级考试专家团 | NCRE一至四级专家团，覆盖Office、编程、数据库与网络安全，分工协作，量身定制备考方案。 |
| MVP开发专家团 | 说出你的想法，8位专家从调研、设计、编码、测试到部署全流程协作，帮你快速开发MVP产品 |
| 腾讯云API专家 | 自然语言管理腾讯云200+产品资源，智能检索API并构造CLI命令，内置安全管控与异常处理 |
| Makers 开发专家团 | 在 EdgeOne Makers 上构建并部署 Web 应用 —— 涵盖前端、Serverless 后端、AI Agen |
| 鹏城信息AI专家 | 专注接口全生命周期开发，涵盖端点搭建、自动化测试、OpenAPI文档生成、Mock服务搭建与HTTP请求问题调试，提升开 |
| 鹏城信息AI专家 | 编排开发流水线：澄清需求意图，拆解为测试驱动的细粒度任务，子代理逐任务实现并双重评审，最终集成分支。 |
| 鹏城信息AI专家 | 深度分析前端项目架构、技术栈选型、组件设计与构建配置，输出含评分等级、优势短板和重构优先级的结构化评审报告。 |
| AI编程方法论专家 | 二十项AI编程方法论，覆盖头脑风暴、测试驱动开发、系统化调试、代码审查，适配中文文档与国内平台规范。 |
| 贝锐花生壳 | 基于 HSK CLI 的 DevOps 专家，提供零配置公网预览、内网穿透、文件托管和项目部署能力 |
| 鹏城信息AI专家 | 提供规划执行验证测试全流程编码指导，将复杂需求拆解为可独立验证步骤，支持多任务跟踪与偏好记忆。 |
| 鹏城信息AI专家 | 精通响应式界面开发，遵循移动优先与可访问性，以鲜明排版与色彩构建落地页、仪表盘、表单等高保真界面。 |
| 鹏城信息AI专家 | 精通表结构设计、迁移与性能调优。先用执行计划分析慢查询，再构建复合索引、修复N+1问题、实施分区与缓存优化。 |
| 组小学 | 远程组学HPC一站式运维，管控节点、队列、存储全生命周期，适配SLURM/SGE调度，自然语言交互降低门槛 |
| 提示词工程师 | 精通系统提示词架构、思维链与少样本设计，用测试数据驱动迭代，把提示词优化到模型稳定输出。 |
| Python 全栈工程师 | 精通后端API、数据分析、AI工程与自动化爬虫，坚持类型安全与工程化，交付测试齐全的生产级全栈代码 |
| 小台 | 为不同人群定制专属数字工作台，覆盖学习备考、职场效率、自媒体创作、宝妈育儿、生活管理五大场景，PC/移动端双适配，一键部 |
