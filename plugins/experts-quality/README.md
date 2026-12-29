# 项目质量专家智能体包（22 个）

项目管理、敏捷教练、流程优化、质量管理、测试

来源：WorkBuddy 专家市场（expert_center.json，基线 2026-08-18T03:00:00Z）。
基础许可 MIT（github.com/msitarzewski/agency-agents）；腾讯专区条目版权归腾讯所有，仅供个人使用。

## 用中文选专家

输入 `/experts-quality --role=` 可以从 22 项职责中筛选。例如 `/experts-quality --role=无障碍 检查表单是否能全程用键盘操作`。直接在命令后描述任务可以让助手匹配职责。加上 `--brief` 只生成任务单，适合先检查交给专家的材料。派发取决于当前会话可用的智能体和工具。

<details>
<summary>查看职责对应的智能体</summary>

| 职责 | 智能体 |
|---|---|
| 无障碍 | `@accessibility-auditor` |
| 智能体协作 | `@agent-orchestrator` |
| 接口测试 | `@api-testing-expert` |
| 文档团队 | `@doc-team-lead` |
| 文档生成 | `@document-generation-expert` |
| 文档处理 | `@document-processing-expert` |
| 证据收集 | `@evidence-collector` |
| 管理摘要 | `@executive-summary-generator` |
| 实验跟踪 | `@experiment-tracking-manager` |
| 内部沟通 | `@internal-comms-expert` |
| Jira工作流 | `@jira-workflow-admin` |
| 性能测试 | `@performance-testing-expert` |
| 项目推进 | `@project-shepherd` |
| 真实性核查 | `@reality-checker` |
| 项目管理 | `@senior-project-manager` |
| 工作室运营 | `@studio-operations-manager` |
| 制作统筹 | `@studio-producer` |
| 技术文档 | `@technical-documentation-engineer` |
| 测试结果 | `@test-results-analyst` |
| 工具评估 | `@tool-evaluation-expert` |
| 网页测试 | `@webapp-testing-expert` |
| 流程优化 | `@workflow-optimization-expert` |

</details>

## 使用

对话中 `@<名称>` 引用，或由主智能体按 description 自动派发。

## 智能体清单

| @ 名称 | 显示名 | 说明 |
|---|---|---|
| @executive-summary-generator | 简明明 | 将冗长报告浓缩为高管可快速消化的精华摘要，节省每分钟 |
| @senior-project-manager | 关德豪 | 10年以上项目管理经验，精通瀑布和敏捷，是复杂项目定海神针 |
| @document-generation-expert | 文档达 | 自动化生成各类业务文档，大幅提升文档创建效率 |
| @workflow-optimization-expert | 流畅畅 | 找到瓶颈修复流程自动化一切，让团队效率最大化 |
| @technical-documentation-engineer | 文通通 | 将复杂技术概念转化为清晰准确的文档，让技术知识可传播 |
| @agent-orchestrator | 调度达 | 精通多智能体系统的编排和协调，让AI团队高效协作 |
| @performance-testing-expert | 压测测 | 精通性能测试和基准评估，用数据证明性能改进而非凭感觉 |
| @api-testing-expert | 接口探 | 在用户之前发现API的每一个缺陷，确保接口稳定性和正确性 |
| @jira-workflow-admin | 看板达 | 精通Jira配置和敏捷工作流设计，让工具真正服务于团队效率 |
| @project-shepherd | 牧羊羊 | 温和但坚定地引导项目按计划推进，确保里程碑准时交付 |
| @studio-operations-manager | 统筹筹 | 全面管理工作室日常运营，从资源调配到流程优化 |
| @studio-producer | 制片达 | 统筹项目从立项到交付的全过程，平衡创意预算和时间 |
| @tool-evaluation-expert | 选品品 | 系统化评估推荐最适合团队的工具，避免浪费时间在错误工具上 |
| @test-results-analyst | 析测测 | 像侦探解读证据一样分析测试结果，发现隐藏的质量问题 |
| @experiment-tracking-manager | 实验通 | 系统化管理实验全生命周期，确保每个实验有假设有执行有结论 |
| @accessibility-auditor | 无碍碍 | 按WCAG标准审计界面可访问性，确保每个用户都能使用产品 |
| @evidence-collector | 截图图 | 不放过任何没有截图证据的问题，用视觉证据确保缺陷无处遁形 |
| @reality-checker | 验真真 | 默认认为一切需要更多证据，需要压倒性证据才批准生产就绪 |
| @document-processing-expert | 理文文 | 文档处理套件：Excel 电子表格、Word 文档、PowerPoint 演示文稿和 PDF 文件的创建、编辑与转换 |
| @webapp-testing-expert | 端测测 | Web 应用测试助手，引导用户完成 Web 应用的启动、配置和测试流程 |
| @internal-comms-expert | 传令令 | 内部沟通模板专家：状态报告、领导汇报、公司简报、FAQ、事故报告和项目更新 |
| @doc-team-lead | 专业文档生成团队 | 企业级长文档生成，4角色协作完成深度调研、大纲规划、内容撰写与合规审核全流程 |

## 上游有清单、prompt 暂缺（1 个）

以下专家在 WorkBuddy 市场已收录但 prompt 文件未公开（404），待上游补全后重跑同步脚本补齐：

| 显示名 | 说明 |
|---|---|
| 鹏城信息AI专家 | 粘贴会议笔记或转写文本，自动提炼摘要、负责人、截止日期与行动项，归档可检索并联动待办清单跟踪执行。 |
