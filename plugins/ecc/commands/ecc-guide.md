---
description: "按任务找 ECC 命令，检查当前安装实际能用的入口"
type: prompt
parameters:
  - name: "--task="
    param_type: value
    description: "选择处理方式，留空时按任务判断"
    required: false
    value_options: ["规划", "构建失败", "审查", "测试", "续做", "检索"]
  - name: "<task>"
    description: "目标、范围或材料"
    param_type: positional
    required: false
prompt_sections:
  --task=:
    规划: choice-0
    构建失败: choice-1
    审查: choice-2
    测试: choice-3
    续做: choice-4
    检索: choice-5
---

在已启用的 ECC 命令、技能和智能体中按需求找入口。优先检查实际可用列表。先给最合适的一条完整命令，再给所需输入、预期产物和一个备选。保留原有 find: 和话题查询语义，不批量执行命令。

可选项为 规划、构建失败、审查、测试、续做、检索。未提供任务且无法从上下文确定目标时，给出一条可复制示例。选项无法识别时请用户从列表中选择。

<!-- section:choice-0 -->
选择「规划」时，优先推荐 /plan，给出目标、约束、验收样例和首个可交付切片。
<!-- end -->

<!-- section:choice-1 -->
选择「构建失败」时，推荐 /build-fix，附失败命令、首个错误和可复跑的检查。按语言优先匹配对应的修复命令。
<!-- end -->

<!-- section:choice-2 -->
选择「审查」时，按当前语言在 /python-review、/go-review、/react-review、/code-review 中选一项，明确文件边界。
<!-- end -->

<!-- section:choice-3 -->
选择「测试」时，从 /test-coverage 或语言专属测试命令开始，给出需要覆盖的行为和可重复输入。
<!-- end -->

<!-- section:choice-4 -->
选择「续做」时，从 /checkpoint 开始，先列明已有成果和待验证项，不覆盖或暂存当前工作。
<!-- end -->

<!-- section:choice-5 -->
选择「检索」时，使用下列原始导航流程检索已安装项目，未随包分发的路径必须标注。

# /ecc-guide

Use this command as a conversational map of Everything Claude Code. It should help the user discover the right ECC surface for their task without dumping the entire README or stale catalog counts.

## Usage

```text
/ecc-guide
/ecc-guide setup
/ecc-guide skills
/ecc-guide commands
/ecc-guide hooks
/ecc-guide install
/ecc-guide find: <query>
/ecc-guide <feature-or-file-name>
```

## Operating Rules

1. Read current repository files before answering when the checkout is available.
2. Prefer current filesystem/catalog data over hard-coded counts.
3. Keep the first answer short, then offer specific drill-down paths.
4. Link users to canonical files instead of copying long sections.
5. Do not invent commands, skills, agents, or install profiles that are not present.

## What To Inspect

Use these files as the canonical map:

- `README.md` for install paths, reset/uninstall guidance, and high-level positioning
- `AGENTS.md` for contributor and project-structure guidance
- `agent.yaml` for exported agent and command surface
- `commands/` for maintained slash-command shims
- `skills/*/SKILL.md` for reusable skill workflows
- `agents/*.md` for delegated agent roles
- `hooks/README.md` and `hooks/hooks.json` for hook behavior
- `manifests/install-*.json` for selective install modules, components, and profiles
- `scripts/ci/catalog.js --json` for live catalog counts when running inside ECC

## Response Patterns

### No Arguments

Give a compact menu:

- setup and install
- choosing skills
- command compatibility shims
- agents and delegation
- hooks and safety
- troubleshooting an install
- finding a specific feature

Then ask what they want to do next.

### Topic Lookup

For topics like `skills`, `commands`, `hooks`, `install`, or `agents`:

1. Summarize the current surface in 3-6 bullets.
2. Point to the canonical directories/files.
3. Suggest one or two commands that can verify the state.
4. Avoid exhaustive lists unless the user asks for one.

### Search Mode

For `find: <query>`:

1. Search the relevant files with `rg`.
2. Group results by surface: skills, commands, agents, rules, docs, hooks.
3. Return the strongest matches first with file paths.
4. Recommend the next action for each match.

### Feature Lookup

For a specific feature name:

1. Check exact paths first, such as `skills/<name>/SKILL.md`, `commands/<name>.md`, and `agents/<name>.md`.
2. If exact lookup fails, search with `rg`.
3. Explain what the feature does, when to use it, and what file is canonical.
4. Mention adjacent features only when they reduce confusion.

## Related Commands

- `/project-init` for stack-aware ECC onboarding of a target project
- `/harness-audit` for deterministic repo readiness scoring
- `/skill-health` for skill quality checks
- `/skill-create` for extracting a new skill from local git history
- `/security-scan` for Claude/OpenCode configuration security review
<!-- end -->
