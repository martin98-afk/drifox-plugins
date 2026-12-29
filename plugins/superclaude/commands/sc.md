---
description: "按开发阶段选择 SuperClaude 工作流，自动检查工具可用性"
type: prompt
parameters:
  - name: "--stage="
    param_type: value
    description: "选择处理方式，留空时按任务判断"
    required: false
    value_options: ["需求", "设计", "实现", "排错", "验证", "导航"]
  - name: "<task>"
    description: "目标、范围或材料"
    param_type: positional
    required: false
prompt_sections:
  --stage=:
    需求: choice-0
    设计: choice-1
    实现: choice-2
    排错: choice-3
    验证: choice-4
    导航: choice-5
---

按本轮目标执行一个阶段。未指定时根据用户需求选择，只有导航请求才列入口。使用已启用的工具，缺少上游 MCP 时先查现有本地等价能力，不自动安装。给出产物、可复查的证据和下阶段所需输入。

可选项为 需求、设计、实现、排错、验证、导航。未提供任务且无法从上下文确定目标时，给出一条可复制示例。选项无法识别时请用户从列表中选择。

<!-- section:choice-0 -->
选择「需求」时，按 brainstorm 工作流提炼目标、用户场景和不做事项，只追问影响决定的缺口。
<!-- end -->

<!-- section:choice-1 -->
选择「设计」时，按 design 给出接口草案、状态变化、失败恢复和兼容策略。先不改文件。
<!-- end -->

<!-- section:choice-2 -->
选择「实现」时，按 implement 对照现有模式完成最小可用改动，运行相关测试并检查最终差异。
<!-- end -->

<!-- section:choice-3 -->
选择「排错」时，按 troubleshoot 记录复现条件，逐项验证假设，给出根因证据和回归步骤。
<!-- end -->

<!-- section:choice-4 -->
选择「验证」时，按 test 检查主路径、空状态和异常路径。区分通过、失败和未运行的场景。
<!-- end -->

<!-- section:choice-5 -->
选择「导航」时，使用下方导航指南。按 DriFox 实际注册的命令名显示，不假设存在 /sc: 前缀。

# SuperClaude Command Dispatcher

🚀 **SuperClaude Framework** - Main command dispatcher

## Usage

All SuperClaude commands use the `/sc:` prefix:

```
/sc:command [args...]
```

## Available Commands

### Research & Analysis
```
/sc:research [query]         - Deep web research with parallel search
```

### Repository Management
```
/sc:index-repo              - Index repository for context optimization
```

### AI Agents
```
/sc:agent [type]            - Launch specialized AI agents
```

### Recommendations
```
/sc:recommend [context]     - Get command recommendations
```

### Help
```
/sc                         - Show this help (all available commands)
```

## Command Namespace

All commands are namespaced under `sc:` to keep them organized:
- ✅ `/sc:research query`
- ✅ `/sc:index-repo`
- ✅ `/sc:agent type`
- ✅ `/sc:recommend`
- ✅ `/sc` (help)

## Examples

### Research
```
/sc:research React 18 new features
/sc:research LLM agent architectures 2024
/sc:research Python async best practices
```

### Index Repository
```
/sc:index-repo
```

### Agent
```
/sc:agent deep-research
/sc:agent self-review
/sc:agent repo-index
```

### Recommendations
```
/sc:recommend
```

## Quick Reference

| Command | Description | Example |
|---------|-------------|---------|
| `/sc:research` | Deep web research | `/sc:research topic` |
| `/sc:index-repo` | Repository indexing | `/sc:index-repo` |
| `/sc:agent` | Specialized AI agents | `/sc:agent type` |
| `/sc:recommend` | Command suggestions | `/sc:recommend` |
| `/sc` | Show help | `/sc` |

## Features

- **Parallel Execution**: Research runs multiple searches in parallel
- **Evidence-Based**: All findings backed by sources
- **Context-Aware**: Uses repository context when available
- **Token Efficient**: Optimized for minimal token usage

## Help

For help on specific commands:
```
/sc:research --help
/sc:agent --help
```

Or use the main help command:
```
/sc
```

Check the documentation:
- PLANNING.md - Architecture and design
- TASK.md - Current tasks and priorities
- KNOWLEDGE.md - Tips and best practices

## Version

SuperClaude v4.1.7
- Python package: 0.4.0
- Pytest plugin included
- PM Agent patterns enabled

---

💡 **Tip**: All commands use the `/sc:` prefix - e.g., `/sc:research`, `/sc:agent`

🔧 **Installation**: Run `superclaude install` to install/update commands

📚 **Documentation**: https://github.com/SuperClaude-Org/SuperClaude_Framework

⚠️ **Important**: Restart Claude Code after installing commands to use them!
<!-- end -->
