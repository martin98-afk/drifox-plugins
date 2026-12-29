---
description: "精简当前改动，保留行为和用户已有修改"
type: prompt
parameters:
  - name: "--mode="
    param_type: value
    description: "选择处理方式，留空时按任务判断"
    required: false
    value_options: ["预览", "实施", "复查"]
  - name: "<task>"
    description: "目标、范围或材料"
    param_type: positional
    required: false
prompt_sections:
  --mode=:
    预览: choice-0
    实施: choice-1
    复查: choice-2
---

默认只做预览。按明确指定的文件或当前 Git 差异划定范围，分开检查已暂存和未暂存。无差异时请用户指定文件。按 @code-simplifier 的职责执行，优先遵循当前项目约定，不套用其他语言风格。给出验证证据，禁止自动暂存、提交或重置。

可选项为 预览、实施、复查。未提供任务且无法从上下文确定目标时，给出一条可复制示例。选项无法识别时请用户从列表中选择。

<!-- section:choice-0 -->
选择「预览」时，只读列出最值得精简的三处，附文件、位置、理由和风险。不要改文件。
<!-- end -->

<!-- section:choice-1 -->
选择「实施」时，先记录当前行为，复用现有实现并缩小改动范围，再检查差异和相关测试。对未能验证的行为明确标注。
<!-- end -->

<!-- section:choice-2 -->
选择「复查」时，只读比较原有行为与当前实现，优先检查错误路径、副作用和公开接口，不再改写代码。
<!-- end -->
