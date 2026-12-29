# archify

新生成的架构图把复制与导出错误显示在图内，窄屏自动换行。差异视图在工具栏下方显示分享失败原因，可直接重试。


把代码库/系统描述/纯语言需求/Mermaid 转成自包含交互式架构图 HTML（architecture/workflow/sequence/dataflow/lifecycle），内置 tt-a1i/archify 运行时，开箱即用。

## DriFox 快速命令

`/draw-system --view=architecture 当前项目里插件从发现到加载的路径`

把仓库或 Mermaid 转成交互式架构图。输入 `--view=` 可选architecture、workflow、sequence、dataflow、lifecycle，也可以直接描述需求。示例中的素材、文件名和链接可替换为自己的内容。

## 使用

启用后可要求智能体根据当前项目绘制架构图，或将一段 Mermaid 转成交互式 HTML。插件提供 [技能说明](skills/archify/SKILL.md)、[图形规范](skills/archify/schemas/)和[示例](skills/archify/examples/)。

生成与校验使用随技能提供的 Node.js 脚本。图形文件生成后可在浏览器里查看。

在图内打开导出菜单，可下载 1200×630 的分享卡片（Share Card PNG），浏览器允许写入图片时也可以直接复制。差异视图导出失败会保留当前对比位置，修复后再次点击分享按钮即可。

在 `skills/archify` 下执行 `node --test test/architecture-delta.test.mjs test/share-card-export.test.mjs` 可检查对比视图与分享卡片。插件版使用随包示例的输出摘要代替上游演示站文件。修改模板后需重新核对示例视图与回执，再同步测试里的摘要。
