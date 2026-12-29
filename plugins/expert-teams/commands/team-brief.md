---
description: "把目标整理成可直接发给对应专家团的首条消息"
type: prompt
parameters:
  - name: "--team="
    param_type: value
    description: "选择处理方式，留空时按任务判断"
    required: false
    value_options: ["修复", "调研", "重构", "发布", "文档"]
  - name: "<task>"
    description: "目标、范围或材料"
    param_type: positional
    required: false
prompt_sections:
  --team=:
    修复: choice-0
    调研: choice-1
    重构: choice-2
    发布: choice-3
    文档: choice-4
---

只准备交接内容，不自动启动团队。根据任务推荐一个模板。第一行给可复制的 /team --load 命令，下一段给团队首条消息，写明目标、已有材料、成员分工和验收标准。不填写虚构事实。缺失信息标待确认。

可选项为 修复、调研、重构、发布、文档。未提供任务且无法从上下文确定目标时，给出一条可复制示例。选项无法识别时请用户从列表中选择。

<!-- section:choice-0 -->
选择「修复」时，使用 /team --load=bug-hunter。交接现象、最短复现、实际和期望、回归用例，要求先验证根因再修复。
<!-- end -->

<!-- section:choice-1 -->
选择「调研」时，使用 /team --load=deep-research。交接决策问题、时点、证据来源和比较维度，列明无法验证的资料。
<!-- end -->

<!-- section:choice-2 -->
选择「重构」时，使用 /team --load=refactor-squad。交接模块边界、不变量、受影响调用方和等价性验收。
<!-- end -->

<!-- section:choice-3 -->
选择「发布」时，使用 /team --load=release-captain。交接版本、平台、构建检查和回滚条件，未获授权不对外发布。
<!-- end -->

<!-- section:choice-4 -->
选择「文档」时，使用 /team --load=doc-smith。交接受众、真源文件、输出位置和必须跑通的示例。
<!-- end -->
