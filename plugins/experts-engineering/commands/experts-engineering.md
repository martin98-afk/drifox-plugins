---
description: 技术工程 · 按任务选专家，也可直接写需求自动匹配
type: prompt
parameters:
  - name: "--role="
    description: "按职责查找专家，可输入中文筛选"
    param_type: value
    required: false
    value_options: ["后端架构", "网络质量", "代码审查", "自动运维", "Dockerfile", "嵌入式", "工程管理", "开发流程", "前端开发", "Git协作", "软件工坊", "故障响应", "基础设施", "语言服务", "MCP开发", "移动开发", "现代Web", "原型验证", "前端监控", "安全工程", "全栈开发", "可靠性", "系统架构", "研发团队", "智能合约", "终端集成", "威胁检测", "微信小程序"]
  - name: "--brief"
    description: "只生成可交接的任务单，不启动专家"
    param_type: flag
    required: false
  - name: "<task>"
    description: "问题、材料和预期交付物"
    param_type: positional
    required: false
prompt_sections:
  --role=:
    后端架构: backend-architect
    网络质量: cat-network-quality-analyst
    代码审查: code-review-expert
    自动运维: dev-ops-automation-engineer
    Dockerfile: dockerfile-gen-expert
    嵌入式: embedded-firmware-engineer
    工程管理: engineering-director
    开发流程: engineering-workflow-coach
    前端开发: frontend-developer
    Git协作: git-workflow-expert
    软件工坊: gstack-lead
    故障响应: incident-response-commander
    基础设施: infrastructure-operations-expert
    语言服务: lsp-index-engineer
    MCP开发: mcp-build-expert
    移动开发: mobile-application-developer
    现代Web: modern-webapp-expert
    原型验证: rapid-prototyping-engineer
    前端监控: rum-team-lead
    安全工程: security-engineer
    全栈开发: senior-developer
    可靠性: site-reliability-engineer
    系统架构: software-architect
    研发团队: software-team-lead
    智能合约: solidity-smart-contract-engineer
    终端集成: terminal-integration-expert
    威胁检测: threat-detection-engineer
    微信小程序: we-chat-mini-program-developer
  --brief: brief
---

# 技术工程

从用户本次需求和明确提供的材料开始。没有任务时展示三个相关职责和示例 `/experts-engineering --role=代码审查 检查当前改动是否破坏向后兼容`，不要执行示例。
未指定职责时，在当前可用的 experts-engineering 智能体中按交付物选一位。若指定的职责没有对应段或有歧义，列出最接近的两个选项让用户选择。
将目标、输入范围、限制和下列验收条件整理成任务单。指定 --brief 时仅输出任务单。否则使用宿主可用的子智能体工具交给选定的专家，避免重复派发。若工具或专家不可用，说明缺口，给可复制的 @名称 和任务单，不能声称已派发。只传入完成任务必要的材料。
收到结果后按以下条件核实，再向用户给出可直接使用的成果和未核实项。

优先复现用户现象，定位到具体文件和函数。区分观察与假设，给最小修改和验证方式。标明实测结果与未覆盖环境。

<!-- section:brief -->
只交付可复制的任务单，开头写明 @专家名，附缺少的必要材料。不要调用子智能体。
<!-- end -->

<!-- section:backend-architect -->
指定职责「后端架构」对应 @backend-architect，只按这个名称匹配。
<!-- end -->

<!-- section:cat-network-quality-analyst -->
指定职责「网络质量」对应 @cat-network-quality-analyst，只按这个名称匹配。
<!-- end -->

<!-- section:code-review-expert -->
指定职责「代码审查」对应 @code-review-expert，只按这个名称匹配。
<!-- end -->

<!-- section:dev-ops-automation-engineer -->
指定职责「自动运维」对应 @dev-ops-automation-engineer，只按这个名称匹配。
<!-- end -->

<!-- section:dockerfile-gen-expert -->
指定职责「Dockerfile」对应 @dockerfile-gen-expert，只按这个名称匹配。
<!-- end -->

<!-- section:embedded-firmware-engineer -->
指定职责「嵌入式」对应 @embedded-firmware-engineer，只按这个名称匹配。
<!-- end -->

<!-- section:engineering-director -->
指定职责「工程管理」对应 @engineering-director，只按这个名称匹配。
<!-- end -->

<!-- section:engineering-workflow-coach -->
指定职责「开发流程」对应 @engineering-workflow-coach，只按这个名称匹配。
<!-- end -->

<!-- section:frontend-developer -->
指定职责「前端开发」对应 @frontend-developer，只按这个名称匹配。
<!-- end -->

<!-- section:git-workflow-expert -->
指定职责「Git协作」对应 @git-workflow-expert，只按这个名称匹配。
<!-- end -->

<!-- section:gstack-lead -->
指定职责「软件工坊」对应 @gstack-lead，只按这个名称匹配。
<!-- end -->

<!-- section:incident-response-commander -->
指定职责「故障响应」对应 @incident-response-commander，只按这个名称匹配。
<!-- end -->

<!-- section:infrastructure-operations-expert -->
指定职责「基础设施」对应 @infrastructure-operations-expert，只按这个名称匹配。
<!-- end -->

<!-- section:lsp-index-engineer -->
指定职责「语言服务」对应 @lsp-index-engineer，只按这个名称匹配。
<!-- end -->

<!-- section:mcp-build-expert -->
指定职责「MCP开发」对应 @mcp-build-expert，只按这个名称匹配。
<!-- end -->

<!-- section:mobile-application-developer -->
指定职责「移动开发」对应 @mobile-application-developer，只按这个名称匹配。
<!-- end -->

<!-- section:modern-webapp-expert -->
指定职责「现代Web」对应 @modern-webapp-expert，只按这个名称匹配。
<!-- end -->

<!-- section:rapid-prototyping-engineer -->
指定职责「原型验证」对应 @rapid-prototyping-engineer，只按这个名称匹配。
<!-- end -->

<!-- section:rum-team-lead -->
指定职责「前端监控」对应 @rum-team-lead，只按这个名称匹配。
<!-- end -->

<!-- section:security-engineer -->
指定职责「安全工程」对应 @security-engineer，只按这个名称匹配。
<!-- end -->

<!-- section:senior-developer -->
指定职责「全栈开发」对应 @senior-developer，只按这个名称匹配。
<!-- end -->

<!-- section:site-reliability-engineer -->
指定职责「可靠性」对应 @site-reliability-engineer，只按这个名称匹配。
<!-- end -->

<!-- section:software-architect -->
指定职责「系统架构」对应 @software-architect，只按这个名称匹配。
<!-- end -->

<!-- section:software-team-lead -->
指定职责「研发团队」对应 @software-team-lead，只按这个名称匹配。
<!-- end -->

<!-- section:solidity-smart-contract-engineer -->
指定职责「智能合约」对应 @solidity-smart-contract-engineer，只按这个名称匹配。
<!-- end -->

<!-- section:terminal-integration-expert -->
指定职责「终端集成」对应 @terminal-integration-expert，只按这个名称匹配。
<!-- end -->

<!-- section:threat-detection-engineer -->
指定职责「威胁检测」对应 @threat-detection-engineer，只按这个名称匹配。
<!-- end -->

<!-- section:we-chat-mini-program-developer -->
指定职责「微信小程序」对应 @we-chat-mini-program-developer，只按这个名称匹配。
<!-- end -->
