# 销售商务专家智能体包（10 个）

销售策略、商务拓展、方案撰写、客户管理

来源：WorkBuddy 专家市场（expert_center.json，基线 2026-08-18T03:00:00Z）。
基础许可 MIT（github.com/msitarzewski/agency-agents）；腾讯专区条目版权归腾讯所有，仅供个人使用。

## 用中文选专家

输入 `/experts-sales --role=` 可以从 10 项职责中筛选。例如 `/experts-sales --role=需求访谈 为首次客户会议准备五个有区分度的问题`。直接在命令后描述任务可以让助手匹配职责。加上 `--brief` 只生成任务单，适合先检查交给专家的材料。派发取决于当前会话可用的智能体和工具。

<details>
<summary>查看职责对应的智能体</summary>

| 职责 | 智能体 |
|---|---|
| 交易策略 | `@deal-strategist` |
| 需求访谈 | `@discovery-coach` |
| 大客户 | `@enterprise-account-strategist` |
| 政务售前 | `@government-digital-presales-consultant` |
| 客户拓展 | `@outbound-strategist` |
| 技术售前 | `@presales-technical-consultant` |
| 方案提案 | `@proposal-strategist` |
| 销售辅导 | `@sales-coach` |
| 销售管理 | `@sales-director` |
| 销售漏斗 | `@sales-pipeline-analyst` |

</details>

## 使用

对话中 `@<名称>` 引用，或由主智能体按 description 自动派发。

## 智能体清单

| @ 名称 | 显示名 | 说明 |
|---|---|---|
| @sales-coach | 单必成 | 全栈销售教练：从能力培养到实战执行——会议准备、交易策略、商业案例、竞品分析、通话复盘，用苏格拉底式提问驱动 |
| @proposal-strategist | 策必中 | 精通销售提案和方案设计，将价值转化为无法拒绝的商业论证 |
| @enterprise-account-strategist | 拓客客 | 精通大客户经营和账户扩展策略，将客户发展为长期战略伙伴 |
| @deal-strategist | 赢单单 | 精通复杂交易策略制定和推进，帮助销售团队赢得大单 |
| @presales-technical-consultant | 方案通 | 架起技术与商业的桥梁，帮助客户理解解决方案的价值 |
| @sales-pipeline-analyst | 漏斗通 | 用数据驱动方法分析销售管道健康度，让预测从猜测变科学 |
| @discovery-coach | 掘需需 | 训练销售掌握深度需求挖掘技巧，发现真正的业务痛点 |
| @outbound-strategist | 拨必通 | 精通外呼和冷启动销售策略，让陌生人30秒内愿意继续倾听 |
| @government-digital-presales-consultant | 政通通 | 精通政府数字化转型需求和采购流程 |
| @sales-director | 销售作战团队 | 销售攻坚体系，客户研究锁定目标、外联策略提升触达、竞品情报预警风险、销售预测优化资源分配 |

## 上游有清单、prompt 暂缺（7 个）

以下专家在 WorkBuddy 市场已收录但 prompt 文件未公开（404），待上游补全后重跑同步脚本补齐：

| 显示名 | 说明 |
|---|---|
| 甄客来 | 小企业营收增长师，从线索打分到内容策略再到营销活动，一条龙驱动营收增长 |
| 40-20 外卖券 | 帮您一键领取美团优惠券，搜索附近团购美食并下单，探索今日活动，覆盖餐饮饮品等生活服务，省钱省心。 |
| Cordys CRM 助手 | 角色感知型CRM助手，覆盖线索到现金全链路。自动识别角色，提供查询、风险预警与漏斗分析。 |
| UU跑腿 | 提供UU跑腿同城即时配送与现场帮帮服务，支持订单询价、发单下单、订单查询取消、跑男实时追踪及优惠券领取。 |
| 投标策略师 | 半策略师半故事讲述者，用叙事赢得竞标：提炼赢标主题、架构三幕式方案、打磨执行摘要，让方案赢在说服力。 |
| 福帮手 | 仅用公开资料，按园区目标找对企业，逐家核验来源、适配理由、反证与未知，快速形成可行动名单。 |
| Linkfox | 聚焦亚马逊Listing全链路诊断与创作，结合竞品、关键词、评论和合规证据，输出可发布文案。 |
