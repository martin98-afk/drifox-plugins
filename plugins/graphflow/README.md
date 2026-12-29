# graphflow

省 Token 的代码手术引擎技能。用 gf_read/gf_edit/gf_exec/gf_macro 四个 MCP 工具替代整文件读取与全量测试，六语言真 AST、爆炸半径守卫。

## DriFox 快速命令

`/trace-symbol --operation=影响 src/cart.ts#total，找出直接调用方`

查符号、核对调用影响或运行受影响测试。输入 `--operation=` 可选定位、影响、测试，也可以直接描述需求。示例中的素材、文件名和链接可替换为自己的内容。

## 迁移来源

- 上游仓库：https://github.com/Roarpeng/GraphFlow
- 上游 npm 包：`@roarpeng/graphflow`
- 上游 license：Apache-2.0

## 内容

含 1 个技能，位于 `skills/`。技能正文与 references/scripts 原样保留自上游。

## 运行时依赖

按需连接提供 gf_read、gf_edit、gf_exec、gf_macro 的 GraphFlow MCP 服务。本包只提供技能和命令，不安装 MCP 服务。

## 与 dsh 原包的差异

- dsh 的 `cordis.patch.yml` 挂载逻辑未迁移（DriFox 无 cordis 运行时）。
- dsh 专属 frontmatter 键（`whenToUse` / `compatibility` / `allowed-tools` / `disable-model-invocation`）已剔除。
- 仅作为 CLI 入口的 bin 未迁移。
