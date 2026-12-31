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

曲线、倾斜结构、复杂造型和改版用 `blender_build`，多行代码可传 code_lines。空心器皿和连续椭圆截面造型用 `blender_loft` 放样，板件打孔和多部件规则造型用 `blender_assemble`。均在后台完成，必要时通过 tool_search 精确查找。首次可用 `blender_doctor(mode="background")` 看程序路径。未安装或自动找到的版本低于 4.2 时说明下载体积和位置，调用需授权的 `blender_prepare` 后继续。普通建模无需 addon、MCP 或额外模型密钥。只有明确要操作打开的窗口时才检查实时连接。

将需求转成部件尺寸表或可执行的建模代码并实际调用工具。读取预览、尺寸和报告，修正偏差后再交付文件。修改时优先传上一版 `source`，保留原文件。禁止只返回代码或虚构结果。
