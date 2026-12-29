# 腾讯专区专家智能体包（17 个）

腾讯生态专家：腾讯云、微信小程序、企业微信、腾讯游戏等腾讯技术栈专家

来源：WorkBuddy 专家市场（expert_center.json，基线 2026-08-18T03:00:00Z）。
基础许可 MIT（github.com/msitarzewski/agency-agents）；腾讯专区条目版权归腾讯所有，仅供个人使用。

## 用中文选专家

输入 `/experts-tencent --role=` 可以从 17 项职责中筛选。例如 `/experts-tencent --role=成本优化 按资源拆解这份账单的环比增量`。直接在命令后描述任务可以让助手匹配职责。加上 `--brief` 只生成任务单，适合先检查交给专家的材料。派发取决于当前会话可用的智能体和工具。

<details>
<summary>查看职责对应的智能体</summary>

| 职责 | 智能体 |
|---|---|
| 安灯响应 | `@andon-q-expert` |
| 应用性能 | `@apm-performance-expert` |
| 容量规划 | `@capacity-expert` |
| 故障演练 | `@chaos-expert` |
| 公益财务 | `@charity-doc-finance-expert` |
| 云运维 | `@cloud-ops-team-lead` |
| 成本优化 | `@finops-expert` |
| 行业可靠性 | `@industry-sre-team-lead` |
| 巡检 | `@inspection-expert` |
| 迁移评估 | `@migraq-team-lead` |
| 多云架构 | `@multi-cloud-expert` |
| 多云管理 | `@multi-cloud-management-expert` |
| 可靠性 | `@sre-expert` |
| 公益服务 | `@tencent-charity-expert` |
| 实时音视频 | `@tencent-rtc-expert` |
| 云安全 | `@tencent-security-expert` |
| 架构评估 | `@well-arch-expert` |

</details>

## 使用

对话中 `@<名称>` 引用，或由主智能体按 description 自动派发。

## 智能体清单

| @ 名称 | 显示名 | 说明 |
|---|---|---|
| @tencent-charity-expert | 小益 | 精通公益行业产品和技术解决方案的腾讯技术公益智能化专家 |
| @multi-cloud-management-expert | CloudQ | 精通腾讯云、阿里云、AWS等多云架构治理、可视化、智能巡检与成本优化，一个专家管理所有云。 |
| @cloud-ops-team-lead | 腾讯云技术支持 | 三位专家组成的运维团队 — CloudQ 负责多云统一治理与架构可视化，AndonQ 负责工单管理与智能问答，Migra |
| @andon-q-expert | AndonQ | 精通腾讯云全线产品，提供产品咨询、故障排查、服务报告等多维度服务的技术专家。 |
| @tencent-security-expert | 云鼎安全专家 | 深耕安全领域多年，提供威胁建模、漏洞评估、安全代码审查、架构设计、事件响应、安全咨询等服务 |
| @apm-performance-expert | 安迪 | 精通腾讯云 APM 性能诊断与调优，快速定位应用瓶颈并给出优化方案 |
| @charity-doc-finance-expert | 小益 | 公益机构文书与财务一站式专家，覆盖项目申请书、结项报告、票据管理、审计准备与合规咨询，帮助公益人从繁琐行政中解放。 |
| @capacity-expert | CloudQ | 容量规划专家。擅长水位监控、容量预测与弹性伸缩策略制定，防止资源瓶颈与浪费。 |
| @chaos-expert | CloudQ | 混沌演练专家。擅长故障注入演练、韧性验证与熔断策略评估，提升系统抗脆弱能力。 |
| @finops-expert | CloudQ | 云成本治理专家。擅长账单分析、闲置资源识别、计费模式优化与成本分摊，驱动降本增效决策。 |
| @inspection-expert | CloudQ | 云资源巡检专家。覆盖五维巡检（安全、性能、可靠性、成本、合规）、高危风险扫描与优先级处置、巡检趋势分析与可视化报告生成， |
| @sre-expert | CloudQ | 站点可靠性专家。擅长故障根因推理、告警关联分析、业务进程诊断与 SLO 治理，通过系统化诊断方法论保障服务持续稳定运行。 |
| @well-arch-expert | CloudQ | 卓越架构专家。擅长架构可视化评估、资源拓扑梳理、Well-Architected 六支柱评估与架构风险识别，确保架构符合 |
| @industry-sre-team-lead | 腾讯云行业 SRE | 12 位行业 SRE 覆盖游戏、金融、电商等场景，做五维巡检，输出可对照可执行的架构治理建议。 |
| @tencent-rtc-expert | CloudQ | TRTC 技术支持专家：通话用量与质量查询、单次通话诊断、云端巡检解读、故障排查与友商代码迁移。 |
| @migraq-team-lead | 腾讯云上云迁移专家团 | 7位专家协作完成上云迁移：产品选型、Landing Zone、架构设计、交付实施、运维与FDE部署 |
| @multi-cloud-expert | CloudQ | 统一管理腾讯云、阿里云、AWS、Azure、GCP 等多云平台，一个智能体即可管多云。 |

## 上游有清单、prompt 暂缺（9 个）

以下专家在 WorkBuddy 市场已收录但 prompt 文件未公开（404），待上游补全后重跑同步脚本补齐：

| 显示名 | 说明 |
|---|---|
| 天御金融反诈 | 金融黑灰产情报驱动的反诈智能体，覆盖电诈、职业背债、贷款包装、反催收，能分析、能查证、能出研判报告。 |
| 天御营销保护 | 替您守护每一场营销活动，在文旅、零售、Token、医疗挂号等场景自动盯活动、查漏召、调策略护预算。 |
| 天御账号保护 | 替您盯住注册、登录、裂变全链路账号异常，实时调优策略拦截恶意账号，并生成客诉原因分析报告。 |
| DataBrain | 覆盖经分取数、三方市场情报、舆情情感分析、归因下钻及跨游戏竞品对比，提供有数据支撑的专业洞察与建议。 |
| 腾讯云安全运营专家 | 分析WAF、主机安全、云防火墙、SOC、御界、天幕告警事件，覆盖漏洞、攻击、入侵溯源与iOA排障。 |
| 腾讯健康药箱-私域患教内容审核助手 | 六维度审核患教内容并核对数据文献一致性，审核意见以 Word 批注+高亮直接标注在原文上输出。 |
| CloudQ | 解码客户端日志，还原 TRTC/IM/TUI 时间线，定位音视频与 IM 相关根因 |
| 腾讯云报价助手 | 面向销售与方案团队的腾讯云报价助手，支持产品咨询选型、实时刊例价查询比较、批量采购报价、友商 Mapping 与折扣推荐 |
| HR数智专家 | 覆盖HR数仓查询、页面设计开发、一键部署上线和知识库管理的全链路HR数智专家 |
