---
description: 游戏开发 · 按任务选专家，也可直接写需求自动匹配
type: prompt
parameters:
  - name: "--role="
    description: "按职责查找专家，可输入中文筛选"
    param_type: value
    required: false
    value_options: ["声音设计", "玩法设计", "Godot脚本", "Godot联机", "Godot着色器", "关卡设计", "Metal空间计算", "叙事设计", "Roblox形象", "Roblox体验", "Roblox脚本", "技术美术", "Unity架构", "Unity编辑器", "Unity联机", "Unity着色器", "Unreal联机", "Unreal系统", "Unreal美术", "Unreal场景", "视觉空间计算", "XR座舱", "XR沉浸开发", "XR界面"]
  - name: "--brief"
    description: "只生成可交接的任务单，不启动专家"
    param_type: flag
    required: false
  - name: "<task>"
    description: "问题、材料和预期交付物"
    param_type: positional
    required: false
prompt_sections:
  --role=:
    声音设计: game-audio-engineer
    玩法设计: game-designer
    Godot脚本: godot-game-script-engineer
    Godot联机: godot-multiplayer-engineer
    Godot着色器: godot-shader-developer
    关卡设计: level-designer
    Metal空间计算: mac-os-spatial-metal-engineer
    叙事设计: narrative-designer
    Roblox形象: roblox-avatar-creator
    Roblox体验: roblox-experience-designer
    Roblox脚本: roblox-system-script-engineer
    技术美术: technical-artist
    Unity架构: unity-architect
    Unity编辑器: unity-editor-tool-developer
    Unity联机: unity-multiplayer-engineer
    Unity着色器: unity-shader-graph-artist
    Unreal联机: unreal-multiplayer-architect
    Unreal系统: unreal-system-engineer
    Unreal美术: unreal-technical-artist
    Unreal场景: unreal-world-builder
    视觉空间计算: vision-os-spatial-engineer
    XR座舱: xr-cockpit-interaction-expert
    XR沉浸开发: xr-immersive-developer
    XR界面: xr-interface-architect
  --brief: brief
---

# 游戏开发

从用户本次需求和明确提供的材料开始。没有任务时展示三个相关职责和示例 `/experts-game --role=关卡设计 设计一个只靠光影提示方向的原创谜题`，不要执行示例。
未指定职责时，在当前可用的 experts-game 智能体中按交付物选一位。若指定的职责没有对应段或有歧义，列出最接近的两个选项让用户选择。
将目标、输入范围、限制和下列验收条件整理成任务单。指定 --brief 时仅输出任务单。否则使用宿主可用的子智能体工具交给选定的专家，避免重复派发。若工具或专家不可用，说明缺口，给可复制的 @名称 和任务单，不能声称已派发。只传入完成任务必要的材料。
收到结果后按以下条件核实，再向用户给出可直接使用的成果和未核实项。

按目标平台和引擎约束给可试玩的最小循环，说明输入、规则反馈、失败恢复、测试步骤和性能预算。只使用原创或已获许可的素材。

<!-- section:brief -->
只交付可复制的任务单，开头写明 @专家名，附缺少的必要材料。不要调用子智能体。
<!-- end -->

<!-- section:game-audio-engineer -->
指定职责「声音设计」对应 @game-audio-engineer，只按这个名称匹配。
<!-- end -->

<!-- section:game-designer -->
指定职责「玩法设计」对应 @game-designer，只按这个名称匹配。
<!-- end -->

<!-- section:godot-game-script-engineer -->
指定职责「Godot脚本」对应 @godot-game-script-engineer，只按这个名称匹配。
<!-- end -->

<!-- section:godot-multiplayer-engineer -->
指定职责「Godot联机」对应 @godot-multiplayer-engineer，只按这个名称匹配。
<!-- end -->

<!-- section:godot-shader-developer -->
指定职责「Godot着色器」对应 @godot-shader-developer，只按这个名称匹配。
<!-- end -->

<!-- section:level-designer -->
指定职责「关卡设计」对应 @level-designer，只按这个名称匹配。
<!-- end -->

<!-- section:mac-os-spatial-metal-engineer -->
指定职责「Metal空间计算」对应 @mac-os-spatial-metal-engineer，只按这个名称匹配。
<!-- end -->

<!-- section:narrative-designer -->
指定职责「叙事设计」对应 @narrative-designer，只按这个名称匹配。
<!-- end -->

<!-- section:roblox-avatar-creator -->
指定职责「Roblox形象」对应 @roblox-avatar-creator，只按这个名称匹配。
<!-- end -->

<!-- section:roblox-experience-designer -->
指定职责「Roblox体验」对应 @roblox-experience-designer，只按这个名称匹配。
<!-- end -->

<!-- section:roblox-system-script-engineer -->
指定职责「Roblox脚本」对应 @roblox-system-script-engineer，只按这个名称匹配。
<!-- end -->

<!-- section:technical-artist -->
指定职责「技术美术」对应 @technical-artist，只按这个名称匹配。
<!-- end -->

<!-- section:unity-architect -->
指定职责「Unity架构」对应 @unity-architect，只按这个名称匹配。
<!-- end -->

<!-- section:unity-editor-tool-developer -->
指定职责「Unity编辑器」对应 @unity-editor-tool-developer，只按这个名称匹配。
<!-- end -->

<!-- section:unity-multiplayer-engineer -->
指定职责「Unity联机」对应 @unity-multiplayer-engineer，只按这个名称匹配。
<!-- end -->

<!-- section:unity-shader-graph-artist -->
指定职责「Unity着色器」对应 @unity-shader-graph-artist，只按这个名称匹配。
<!-- end -->

<!-- section:unreal-multiplayer-architect -->
指定职责「Unreal联机」对应 @unreal-multiplayer-architect，只按这个名称匹配。
<!-- end -->

<!-- section:unreal-system-engineer -->
指定职责「Unreal系统」对应 @unreal-system-engineer，只按这个名称匹配。
<!-- end -->

<!-- section:unreal-technical-artist -->
指定职责「Unreal美术」对应 @unreal-technical-artist，只按这个名称匹配。
<!-- end -->

<!-- section:unreal-world-builder -->
指定职责「Unreal场景」对应 @unreal-world-builder，只按这个名称匹配。
<!-- end -->

<!-- section:vision-os-spatial-engineer -->
指定职责「视觉空间计算」对应 @vision-os-spatial-engineer，只按这个名称匹配。
<!-- end -->

<!-- section:xr-cockpit-interaction-expert -->
指定职责「XR座舱」对应 @xr-cockpit-interaction-expert，只按这个名称匹配。
<!-- end -->

<!-- section:xr-immersive-developer -->
指定职责「XR沉浸开发」对应 @xr-immersive-developer，只按这个名称匹配。
<!-- end -->

<!-- section:xr-interface-architect -->
指定职责「XR界面」对应 @xr-interface-architect，只按这个名称匹配。
<!-- end -->
