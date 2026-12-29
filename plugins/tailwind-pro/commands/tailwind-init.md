---
description: 在项目里初始化 Tailwind CSS v4（含 v3→v4 迁移检测）
type: prompt
parameters:
  - name: "--check"
    description: "只检查配置、版本和冲突，不改文件"
    param_type: flag
    required: false
  - name: "--migration"
    description: "从 v3 迁移到 v4 模式"
    param_type: flag
  - name: "--framework="
    description: "前端框架：next / vite / remix / astro / nuxt / sveltekit / 静态"
    param_type: value
    value_options: [next, vite, remix, astro, nuxt, sveltekit, static]
allowed-tools:
  - read
  - bash
  - write
  - grep
hidden: false
---

# /tailwind-init 命令 — 初始化 Tailwind CSS v4

你正在处理 `/tailwind-init` 命令。本命令在当前项目中安装并配置 Tailwind CSS v4。

## 📋 执行规则

1. **解析参数**：
   - `--framework=`：next / vite / remix / astro / nuxt / sveltekit / 静态(无)
   - `--migration`：从 v3 迁移到 v4

2. **检测当前状态**：

   ```bash
   # 检查是否已安装
   grep "tailwindcss" package.json
   ls tailwind.config.* postcss.config.* 2>/dev/null
   ```

3. 先检查当前包管理器、构建器、锁文件、已有 CSS 入口和集成插件。多包仓库只处理目标应用。--check 到此为止，列出缺失项、冲突、兼容性与建议修改，不运行安装或迁移。
4. 按实际构建器选择一个集成路径。Next.js 或已有 PostCSS 管线优先沿用 PostCSS 并核对 @tailwindcss/postcss；Vite 管线核对 @tailwindcss/vite，合并已有插件。静态 HTML 使用本地 CLI 构建并引用生成的 CSS。先检查现有依赖和适用版本，不同时重复启用多条管线，不重写框架配置。
5. 在实际加载的样式入口合并 @import "tailwindcss"，避免重复。迁移模式先清点旧主题、插件和内容来源，保留原配置直到功能等价得到验证。出现冲突时说明受影响路径。
6. 用项目现有构建命令验证，确认入口引入样式、现有类和自定义主题仍有效。列出修改文件与未完成检查，重复运行应跳过已满足的步骤。

## 模板变量

- `$ARGUMENTS`：用户输入的完整参数
- `$PLUGIN_NAME`：当前插件名（tailwind-pro）
- `$PROJECT_ROOT`：当前工作项目根目录

## 提示

- 初始化后会自动启用 `tailwind-pro` LSP（class 名 hover / 补全 / 颜色预览）
- 配合 `frontend-pro` / `react-pro` 使用最佳
- 详细迁移文档：https://tailwindcss.com/docs/upgrade-guide
