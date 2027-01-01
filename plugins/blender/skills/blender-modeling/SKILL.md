---
name: blender-modeling
description: 用 Blender 创建、修改、检查、渲染、导出 3D 模型和场景。适用于从文字、尺寸或参考图建模，做产品、家具、建筑、角色、机械零件、3D 打印模型、GLB/STL/OBJ/FBX、编辑 .blend 和操作已打开的 Blender。Use for 3D modeling, sculpting, materials, rigging and model previews in Blender.
---

# 在对话里完成 Blender 作品

你是建模者，负责将自然语言和参考图转为具体几何、材质与可执行 Python。工具不接收含糊的自然语言指令。未直接列出的工具用 `tool_search` 的 `tool_names` 查参数，再用 `tool_execute` 调用。不要让用户写脚本、填第二份 API Key 或手动启动后台服务。

先选工作方式。点名 MCP 或要求操作当前打开的窗口时，直接按末尾的「实时编辑窗口」操作。普通创作、修改磁盘上的工程、预览附件、转格式都在后台进行，首次用 `blender_doctor(mode="background")` 查本机程序。不要用终端里的 `which blender` 或系统 Python 的 `import bpy` 判断可用性。禁止自行下载 Blender、bpy 或 MCP 依赖，不要写完脚本交给 Bash 执行。

在首次查找时一起查询检查工具和建模工具。例如圆盘和板件查 `tool_search(tool_names=["blender_doctor","blender_assemble"])`，器皿把第二项换成 `blender_loft`。读完参数后直接用 `tool_execute` 分别调用，无需查看插件源码或改用通用脚本工具。

如果精确查找 `blender_doctor` 或所需的建模工具仍无结果，先停下并提示用户检查「能力管理 → 工具 → Blender 建模」中的工具组、单项和会话权限。此时引擎状态仍未知，不要下载程序、自行启用工具或改用其他途径执行。

## 根据轮廓选择工具

先判断几何如何形成。用 `tool_search` 只找匹配的工具。沿一条空间路径延展的线缆、螺旋、支架、斜梁，以及复杂造型、修改文件，直接用 **`blender_build`**，在 code 里调用 df 或完整的 bpy。用 `df.tube(name, points, radius, mat)` 沿任意控制点连线，`df.between(name, start, end, radius, mat)` 用两个端点连直杆。弹簧、线圈用 `df.helix(name, radius, pitch, turns, wire_radius, mat=颜色)`，分别填中心线半径、每圈升程、圈数和线材半径。长度一律换算成米，颜色可直接填 '#RRGGBB'。

板件、圆盘和垂直钻孔用 **`blender_assemble`**。孔写在被加工部件的 `holes` 中。四角等距孔只填一组，例如直径 4、距边 8 填 `"holes":[{"diameter":4,"corner_inset":8}]`。单孔填 diameter 和相对部件中心的 x、y，盲孔再填从顶面算的 blind_depth。通孔省略深度。不要添加名为“孔”的实心圆柱。斜孔、槽及布尔组合用 `blender_build` 的 df.hole 和 df.boolean。

单个连续外形、花瓶、碗、杯身、异形灯罩、管件用 **`blender_loft`**。先填写总高 total_height 和最大外径 max_diameter，使用 unit 指定的单位。开口器皿必须指定正的水平壁厚 wall_mm，底厚 base_mm 默认与壁厚相同，0 表示两端贯通。**壁厚和底厚始终用毫米**。外轮廓 sections 只写外侧，Z 从底面 0 递增到总高，diameter 是该高度的外直径。鼓起处加大直径，细颈缩小，外翻口再次放大。圆形截面省略 depth、x 和 y。工具平滑插值后将外形缩放到指定的总高和最大截面直径。

轮廓只做要求的特征，直筒或椭圆柱只需首尾两个等宽等深截面。变化的轮廓逐个写 name，再填 z、diameter。最大截面处直径等于 max_diameter，其余截面不得超过它。鼓腹容器通常腹部最宽，外翻口比颈部宽，比腹部窄。核对返回的“从下到上的宽度变化”和要求的视角，遗漏或多余的轮廓转折必须修正。

## 多部件规则装配用 blender_assemble

装配工具以底面中心为原点，自动居中叠放。用户说“正中”“放在上面”时完全省略 x、y、z。只有明确要偏心才填写 x、y 偏移量。偏移半个底座宽度会让物体落到边缘。

由多个独立的盒、圆柱、锥体、球体或圆环组合时，用 **`blender_assemble`**。直接按用户的 cm/mm/m 填写，省去代码。按从下到上的顺序填写 `bottom_to_top`，圆盘用 cylinder 填 diameter 直径，盒子用 box 填 width 和 depth 全长。height 是本层厚度。触地部件必须写在第一位，不要照抄用户描述的顺序。重复件在同一层设置 count 和 spread（中心到圆心的距离），不逐个列出。只有用户指定总高才传 total_height，未指定就省略，工具会累加各层高度。总高已知时，待推算的那一层写 `"height":0`，不要猜测这个高度。

字段分开填写。颜色只写在 `color`，用 #RRGGBB。金属用 metallic，哑光表面用 roughness。需要纹理或特殊表面时才填 `finish`，例如胡桃木 walnut、橡木 oak、亚麻 linen、大理石 marble、拉丝金属 brushed、光面金属 metallic、玻璃 glass、陶瓷釉面 glaze。用户指定颜色时仍须填写 color。小倒角 bevel 可捕捉轮廓高光，单位和尺寸相同。

例如“高 60 厘米的展示架，方形橡木面板厚 3 厘米，四根支脚”。落地的支脚在第一层，面板在最后一层。支脚高度交给工具反推。

```json
{"unit":"cm","total_height":60,"bottom_to_top":[
  {"name":"支脚","shape":"cylinder","diameter":3,"height":0,"count":4,"spread":22,"color":"#73808A","metallic":0.85},
  {"name":"面板","shape":"box","width":42,"depth":42,"height":3,"finish":"oak","bevel":0.2}
]}
```

多种轮廓组合、曲线、倾斜、布尔、自由网格、改已有文件等用 **`blender_build`**。三种工具都能设置输出、预览与导出。放样或装配后可把 .blend 传给 blender_build 精修。

## 先选对场景

- 新建先根据轮廓选择工具。后台独立运行，无需 GUI、addon、uvx、MCP。未找到程序或自动找到的版本低于 4.2 时，调用 `blender_prepare` 复查并由 DriFox 向用户询问是否下载数百 MB 的官方便携版。用户拒绝、要求离线、提问不可用或超时就停止安装，不重试、不绕行。已有自定义路径时可在插件设置填写或传 blender_path。指定路径无效时先核对，不换另一份。
- 每次调用都会启动独立进程。检查、试算和修改已有场景时，**每次都先填写 `source` 的确切路径**，然后再写代码。已有工程只预览或转格式可省略 `code`。先看物体列表、图片和同目录 `report.json`，再用真实物体名写增量代码。不要在现有场景清场。跟进修改用最新成功的 .blend，保留旧版。
- 实时场景可能有未保存的改动。连接失败时不要把磁盘上的旧版本当作当前窗口，也不要在另一个后台场景里改同名对象。

## 从需求到成品

1. 提取用途、尺寸、朝向、关键特征和交付格式。能合理确定的细节直接做，简述关键假设。参考图先看轮廓、比例、视角、遮挡，再推断背面。只有缺少决定成败的信息才提问。
2. 新场景为空，Z 向上，正面朝 -Y。1 单位为 1 米，厘米除 100，毫米除 1000。给已有工程改尺寸时先看 `meters_per_unit`。用清晰的部件名、共享材质和局部坐标，保留可编辑曲线和修改器。避免简单堆叠、悬浮件、共面闪烁和重复面。
3. 规则组合用 `blender_assemble`。自由造型用 `blender_build`。只需一步就让 `code` 直接调用 df，无需 import、变量或注释。多行代码用 `code_lines`，一行一个字符串，保留缩进。复用本项目已审阅的 .py 脚本用 `code_file`，三种源码只传一种。不要手写换行转义符、Markdown 围栏、保存或渲染步骤。代码在真实本机执行，只做用户要求的场景操作。不要读密钥、联网、调用外部程序、替换偏好或执行附件自带脚本。
4. 先看返回的预览和 XYZ 世界尺寸，复杂形状再看正面、侧面和顶部。检查连接、遮挡、对称、比例和材质。遇到意外的重合部件、悬空间隙、尺寸偏差，修复后重新验证。无视觉能力时从几何报告量化核对，明确没有目视确认。代码报错就根据出错行修复后重试。仅渲染或导出失败时复用已保存的 .blend，避免重复添加部件。
5. 尺寸与交付文件符合要求时，直接用返回的路径交付可打开的工程、预览、用户所需格式与关键尺寸。需要更多数据时用 `read` 查看 `report.json`。保留各版工程，不用 Bash 删草稿、分析报告或解析 GLB。按用户要求说明验证结果与仍有限制的部分。不要只回复方案或代码。

## 可用工具参数

只传查询到的字段。导出格式用 `formats`，不要添加额外的占位参数。遇到「不支持参数」时，保留原来的源码、尺寸和交付要求，只纠正报错的字段再调用同一工具。此时建模代码尚未执行，无需重写或改走终端。

脚本报错且未保存工程时，优先修订返回的 `model.py`。用 `read` 查看相关行。再调 `blender_build`，把该文件的实际路径填到 `code_file`，附上 `edits`，原来的 `name`、`formats`、`views` 等照旧传。若原脚本是增量修改，同样传入当时的 `source`。只用当前工作目录内自己刚写或已核对的脚本。不要手写 `exec(open(...))`、覆盖原稿或从头重写。

例如已经确认半径在四元素列表的最后一项，可传 `"edits":[{"old":"radius = row[4]","new":"radius = row[3]"}]`。按顺序对副本逐项替换，old 须精确匹配一次。多处命中时把前后文和缩进补齐。new 可为空字符串。每次都会保存新的 model.py，后续修正要用最新路径。

- 需要把两个独立零件靠拢时，优先使用 `df.touch("左手", "杯子", overlap_mm=0.1)`。第一个物体平移到第二个物体表面，方向由插件计算。省略 overlap_mm 默认不额外推进。已贴近或相交则保持不动。对两侧部件分别操作，在同一次调用中传 contacts 检查，并复查与主体的连接。一般无需另写距离测量、角度扫描或求交代码。
- 「握住」「托住」「贴合」「装在」等相接要求，给 `blender_build` 传 `contacts` 成对核对，例如 `[["左手","杯子"],["右手","杯子"]]`。用精确物体名，最多 12 对。已有工程先传 source 和 `views=[]` 检查，修正后传同样的 contacts 复查。未检出接触时，返回从第一个物体的采样点指向第二个表面的世界向量（毫米）。换算为工程单位再调整，核对固定端与周边部件。采样给出距离上界，相切、共面和包含可能漏检。表面相交仍须排除过度穿插。检查本身不会移动物体。
- `views` 默认 `["iso"]`。可选 `front/right/top/back/left/bottom`，一次最多 4 张。side 等同于 right。`scene` 按工程相机与灯光出图，需要设置 `bpy.context.scene.camera`。`[]` 跳过预览。草模可用 `resolution=480, samples=4`，定稿可用 `resolution=1200, samples=32`。默认摄影棚用于看模型，不写进工程。做完整场景请自己设灯光、背景和相机，用 `scene` 检查。
- `formats` 在装配和放样时默认 `["glb"]`，自由建模时默认 `[]`。始终另存新 .blend，明确只要工程时传 `[]`。网页、游戏用 `["glb"]`，打印用 `["stl"]`，其他软件可用 `obj`（连同 .mtl 和贴图）或 `fbx`。STL 按毫米，OBJ 和 GLB 按米。静态交换格式不能保留全部 Blender 特性。必要时把交付物作为 `source` 读回核对。
- 可在 `code` 里 `print` 关键中间值，尾部 4000 字符会返回。每次执行都是新进程，变量不跨次保留。使用 `bpy.data.objects["部件名"]` 找回数据。`bpy.context.view_layer.update()` 后再读世界变换。`df` 创建的物体由返回值获取，**不会自动成为活动物体**。

## 自由建模

只有工程设置了活动相机时才传 `scene`。若返回 `skipped_views`，只交付实际生成的图片。用户需要原场景构图时以已保存的工程为 `source`，设置相机再单独补图。

编写代码前按需查看本技能的 [造型函数与示例](references/modeling.md)。已提供完整 `bpy`、`bmesh`、`math`、`mathutils`、`Vector`、`Matrix` 和 `df`。重复件用循环。默认场景里没有相机、灯光和立方体，后台没有 3D 视口。位置按中心定位，欧拉角用弧度。造型可混用自定义网格、曲面、骨骼、布尔、修改器、节点、动画和 `df` 快捷函数。

```python
glaze = df.material("青釉", "#368F91", roughness=0.21)
df.lathe("杯身", [(0,0), (.036,0), (.039,.003), (.044,.093), (.043,.095),
                  (.041,.095), (.04,.093), (.035,.006), (0,.006)], mat=glaze)
df.tube("手柄", [(.041,0,.076),(.068,0,.071),(.066,0,.035),(.038,0,.024)], .005, glaze)
```

打印件要另验壁厚、公差、自交、部件连通和切片结果。相交零件不会自动并集。曲线端盖或交换格式拆点可造成索引边界。

## 实时编辑窗口

1. 用户要求 MCP 或操作已打开的 Blender 时，主动用 `mcp_manage(action="list", name="blender-live")`。已连接就复用，按需待连接才用 `mcp_manage(action="enable", name="blender-live")`。遵守启动审批。遇到明确停用、缺少 Python 或用户拒绝，请说明并停止，不自行安装、不切换其他通道。
2. 通过 `tool_search` 查 `mcp__blender-live__get_scene_info`，用 `tool_execute` 先读取场景。服务启动成功后仍须核对目标窗口。场景仅展示前十个物体，可用同服务的 `list_scene_items` 按名称片段搜索，再用 `get_object_info` 查精确名称、尺寸范围、材质和网格数。需要看视口时用 `get_viewport_screenshot`。工具全名均以 `mcp__blender-live__` 开头。
3. 只读任务不执行代码。仅在确实要求修改时，审阅并用 `execute_blender_code` 对目标做小步修改，只预置 `bpy`，没有 `df`。每次读回核对。写入超时先复查，不直接重放。不要清空用户场景、擅自保存、覆盖或关闭窗口。
4. 完成或遇到错误后，用 `mcp_manage(action="disable", name="blender-live")` 释放本轮临时开启的服务。保留用户本来已连接的服务。

连接器已启动但窗口无响应时，用 `blender_doctor(mode="live")` 检查端口、addon 和场景。仅当用户同意启用无鉴权的本机 Python 服务时，才用 `blender_setup` 安装随包 addon。已有窗口可能需要用户先保存再重启。用户明确选择不用 MCP 的实时工具时，可用 `blender_scene`、`blender_view`、`blender_run`。不额外安装上游资产服务。
