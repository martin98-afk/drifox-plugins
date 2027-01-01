---
description: 用一句话建 3D 模型，预览、改版或导出已有模型
type: prompt
parameters:
  - name: "<input>"
    description: "想做什么，或要修改的模型文件和修改要求"
    param_type: positional
    required: false
---

用当前会话的大模型完成用户描述的 Blender 作品。通过 skill 加载 `blender:blender-modeling`，已加载则直接复用。根据输入、附件和上文判断要新建、修改、预览还是导出。没有目标就给一条可复制的示例，例如 `/blender 做一盏深绿色黄铜台灯，高 42 厘米，给我工程和 GLB`，不要把示例当作请求。

先区分用户要操作的对象。用 `tool_search` 的 `tool_names` 查定义，未直接列出的工具通过 `tool_execute` 调用。

- 用户明确要求只在后台处理时，不连接窗口。用户要求操作现有窗口且明确不用 MCP 时，先用 `blender_scene` 读取现场，按需调用 `blender_view`，仅在要求修改时调用 `blender_run` 并复查。
- 点名 MCP 或要求操作当前打开的 Blender 窗口时，先用 `mcp_manage(action="list", name="blender-live")`。只在按需待连接时用 `enable` 并遵守启动审批。用 `mcp__blender-live__get_scene_info` 读取现场，核对对象再操作。只读请求不执行代码。用完通过 `disable` 释放本轮启动的临时连接，保留原有连接。服务关闭、被拒绝或目标不符时停止，不绕过授权。
- 新建、修改附件或导出文件时，先用 `blender_doctor(mode="background")` 查本机程序。普通建模无需 addon、MCP 或额外模型密钥。未找到可用程序时，仅通过 `blender_prepare` 的提问卡征求下载同意。用户拒绝、明确要求离线、提问不可用或超时就停止安装。

若按名称查不到本地建模工具，请先提示用户检查「能力管理 → 工具 → Blender 建模」及当前会话权限，停止安装。只有查到并调用工具后才能判断引擎状态。不通过 Bash 探测引擎或执行建模脚本。禁止自行下载或安装 Blender、bpy 或 MCP 依赖。

曲线、倾斜结构、复杂造型和改版用 `blender_build`，多行代码可传 code_lines。空心器皿和连续椭圆截面造型用 `blender_loft` 放样，板件打孔和多部件规则造型用 `blender_assemble`。

脚本执行失败且已保存 model.py 时，在同一个工作目录内用 `blender_build` 的 `code_file` 传已审阅的脚本路径，`edits` 只传需要替换的唯一原文和新内容。保留原来的 source 和交付参数，不要重发整段脚本或覆盖原稿。

将需求转成部件尺寸表或可执行的建模代码并实际调用工具。用返回的预览、尺寸和路径核对并交付文件。若需更多数据，用 `read` 查看报告。修改时优先传上一版 `source`，保留原文件和各版草稿。不要用 Bash 清理工程、分析报告或解析 GLB。禁止只返回代码或虚构结果。
