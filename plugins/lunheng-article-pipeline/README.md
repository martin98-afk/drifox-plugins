# lunheng-article-pipeline

论衡深度长文流水线。9 个独立角色 T1-T9 加主控，三角验证、M 门、G 审计、修订回环，适用 2000 字以上证据可追溯的论文与行业分析。

## DriFox 快速命令

`/lunheng --stage=引文 检查 run/report 的证据与引文对应情况`

启动论衡长文、查询进度或继续已有研究。输入 `--stage=` 可选立项、进度、引文、续写，也可以直接描述需求。示例中的素材、文件名和链接可替换为自己的内容。

## 迁移来源

- 上游仓库：https://github.com/zuoyunlai/lunheng-article-pipeline-dsh
- 上游 npm 包：`lunheng-article-pipeline`
- 上游 license：MIT

## 内容

含 2 个技能，位于 `skills/`。技能正文与 references/scripts 原样保留自上游。

## 运行时依赖

运行随包的 .mjs 检查脚本需要 Node.js。部分上游子命令依赖此移植包未附带的 lib/run-path-fence.mjs。脚本无法执行时只能只读核对现有项目记录。

## 与 dsh 原包的差异

- dsh 的 `cordis.patch.yml` 挂载逻辑未迁移（DriFox 无 cordis 运行时）。
- dsh 专属 frontmatter 键（`whenToUse` / `compatibility` / `allowed-tools` / `disable-model-invocation`）已剔除。
- 仅作为 CLI 入口的 bin 未迁移。
