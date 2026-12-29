# Playground Plugin

Creates interactive HTML playgrounds — self-contained single-file explorers that let users configure something visually through controls, see a live preview, and copy out a prompt.

## DriFox 快速命令

`/build-playground --template=视觉设计 比较卡片间距、宽度与标题字号`

生成带实时预览、可复制结果的单文件实验台。输入 `--template=` 可选视觉设计、数据探索、概念图、文稿评审，也可以直接描述需求。示例中的素材、文件名和链接可替换为自己的内容。

## What is a Playground?

A playground is a self-contained HTML file with:
- Interactive controls on one side
- A live preview on the other
- A prompt output at the bottom with a copy button

The user adjusts controls, explores visually, then copies the generated prompt back into Claude.

## When to Use

Use this plugin when the user asks for an interactive playground, explorer, or visual tool for a topic — especially when the input space is large, visual, or structural and hard to express as plain text.

## Templates

The skill includes templates for common playground types:
- **design-playground** — Visual design decisions (components, layouts, spacing, color, typography)
- **data-explorer** — Data and query building (SQL, APIs, pipelines, regex)
- **concept-map** — Learning and exploration (concept maps, knowledge gaps, scope mapping)
- **document-critique** — Document review (suggestions with approve/reject/comment workflow)

## Installation

在 DriFox 插件市场安装并启用本插件，使用上方命令或直接描述要探索的内容。
