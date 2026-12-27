# archify

把代码库/系统描述/纯语言需求/Mermaid 转成自包含交互式架构图 HTML（architecture/workflow/sequence/dataflow/lifecycle），内置 tt-a1i/archify 运行时，开箱即用。

## 使用

启用后可要求智能体根据当前项目绘制架构图，或将一段 Mermaid 转成交互式 HTML。插件提供 [技能说明](skills/archify/SKILL.md)、[图形规范](skills/archify/schemas/)和[示例](skills/archify/examples/)。

生成与校验使用随技能提供的 Node.js 脚本。图形文件生成后可在浏览器里查看。
