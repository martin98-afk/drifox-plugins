---
description: 拉取并展示 <library> 的最新 API 文档（通过 Context7 MCP）
type: prompt
parameters:
  - name: "<library>"
    description: "库名或包名，如 react / tailwindcss / three / @supabase/supabase-js"
    param_type: positional
  - name: "--topic="
    description: "可选，仅拉取指定主题（如 useInfiniteQuery、server actions）"
    param_type: value
  - name: "--version="
    description: "对应项目已安装版本，例如 3.5"
    param_type: value
    required: false
  - name: "--tokens="
    description: "可选，上限 token 数（默认 5000）"
    param_type: value
allowed-tools:
  - mcp
  - read
  - grep
hidden: false
---

# /get-docs 命令 — 拉取任意库的最新文档

你正在处理 `/get-docs` 命令。本命令通过 Context7 MCP 拉取**用户指定库**的最新文档片段，避免把文档链接贴进对话。

## 📋 执行规则

1. **解析参数**：
   - 取出 `<library>`、`--topic=`、`--tokens=`（缺省 5000）
   - 库名去掉无意义修饰词（"the" / "latest" / "documentation for" / "how to use"）

2. 版本优先用 --version=，否则检查当前项目锁文件中的实际版本。只发送库名、版本和查询主题，不上传源码或密钥。--tokens= 应为正整数，作为回答预算；只有当前工具支持该字段时才传入。
3. 检查当前 Context7 连接实际提供的工具及参数，先解析库 ID，再使用可用的文档查询工具。用户给出明确 ID 时可以直接查询。重名库按维护者、版本和主题筛选，无法判断时先列两个候选。连接失败时提示检查能力管理中的 context7 服务，不臆造查询结果。
4. 先给与当前版本匹配的最小示例、必要 import 和原始文档链接，再解释版本差异。不确定版本或没有对应主题时明确说明，保留查询条件并给一个更具体的替代关键词。不要用无关的全量文档刷屏。

## 子行为

<!-- section:topic -->
### `--topic=<topic>` 限定主题

仅拉取该主题相关章节，例如：
- `/get-docs react --topic=hooks`
- `/get-docs tailwindcss --topic=arbitrary-values`
- `/get-docs d3 --topic=force-directed-graph`
<!-- end -->

<!-- section:tokens -->
### `--tokens=<n>` 自定义上限

```
--tokens=8000   大型库深度文档
--tokens=3000   仅 API 速查
--tokens=1000   极简提示
```
<!-- end -->

## 输出模板

```
📚 tailwindcss 文档（来自 Context7）

## 任意值（Arbitrary Values）

[...文档原文...]

### 关键 API

```ts
// 任意值语法
<div class="top-[117px] bg-[#bada55]">
```

### 来源

- 上游：context7.com/tailwindlabs/tailwindcss.com
- 拉取时间：2026-08-08 14:32
- token 数：4200
```

## 模板变量

- `$ARGUMENTS`：用户输入的完整参数
- `$PLUGIN_NAME`：当前插件名（context7）

## 提示

- 库名不区分大小写（`React` / `react` / `REACT` 等价）
- 不需要先注册账号或 API Key
- 适合先用 `/get-docs` 拉文档，再让 AI 写代码
- 配合 `react-pro` / `tailwind-pro` 等插件使用效果最佳
