---
name: blender-modeling
description: Drive a running Blender from the conversation to build or modify 3D models — blockout, hard-surface props, primitives-based forms, materials and renders. Use when the user asks to model, sculpt, assemble, rig a simple object, match a reference image's proportions, or export a mesh in Blender, including "在 Blender 里做个 …", "把这个尺寸做出来", "按这张参考图还原", "改一下这个模型", "渲一张看看".
---

# Blender 建模

工具面（MCP `blender`）：`execute_blender_code`、`get_viewport_screenshot`、`get_scene_info`、`get_object_info`、`asset` 系列。
通道坏了先跑 `blender_doctor`，addon 没装跑 `blender_setup`。

## 铁律

1. **先看再动**。开场先 `get_scene_info` + 一张 `get_viewport_screenshot`，不要凭对话想象场景。
2. **小步闭环**。一次执行 10~30 行，立刻截图。禁止一口气写两百行再调试。
3. **数值说话**。尺寸、间距、角度用 `bpy` 读回来（`obj.dimensions`、`bound_box`、`matrix_world.translation`），不要用眼睛判断「差不多」。
4. **不毁现场**。改已有物体前先记录它的关键属性；不确定的操作先在副本上做。
5. **单位是米**。Blender 默认 1 单位 = 1 米；用户给了厘米/毫米要显式换算。

## 六步

| 步 | 动作 | 判据 |
|---|---|---|
| 1 拆形 | 把目标拆成基本体：盒 / 柱 / 球 / 环 / 挤出轮廓 | 能用 <10 个基本体描述的，别上雕刻 |
| 2 体块 | 先摆体块，只对比例，不加细节 | 三视图截图里轮廓对了再往下 |
| 3 对齐 | 尺寸、轴向、中心点对齐 | `dimensions` 与目标误差 <2% |
| 4 细化 | 倒角 / 布尔 / 挤出 / 细分 | 每加一个修改器截一次图 |
| 5 材质 | 先给个能分辨的基色，纹理后置 | 视口里能看出材质分区 |
| 6 验收 | 前 / 侧 / 顶三视图 + 尺寸核对 | 用户要求的特征逐条打勾 |

## 常用操作的正确写法

```python
import bpy

# 清场：只删指定集合里的东西，别 bpy.ops.object.select_all(action='SELECT') 一把梭
for obj in list(bpy.data.objects):
    if obj.name.startswith("DF_"):
        bpy.data.objects.remove(obj, do_unlink=True)

# 基本体 + 立刻定位（不要依赖界面光标位置）
bpy.ops.mesh.primitive_cube_add(size=1, location=(0, 0, 0.5))
box = bpy.context.object
box.name = "DF_body"
box.scale = (0.4, 0.2, 0.5)          # 先缩再 apply，否则修改器按未缩放坐标算
bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)

# 倒角用修改器，不直接改网格（可随时调参数）
bev = box.modifiers.new("Bevel", 'BEVEL')
bev.width = 0.01
bev.segments = 3

# 读回真实尺寸
print("dims", tuple(round(v, 4) for v in box.dimensions))
```

## 修改器栈顺序

`Mirror` → `Bevel` → `Boolean` → `Subdivision` → `Displace`。
顺序错了会出现「倒角把布尔缝合线也倒掉」「细分把锐边磨圆」这类返工。

- 锐边：`Mark Sharp` + 平滑着色，别靠加很多段数硬撑
- 布尔：两个物体都要 **apply scale**，且不能共面；共面会让结果出穿刺面。布尔后立刻 `audit`（看看是否有非流形）
- 微调形体优先 `Simple Deform` / `Lattice`，别手动顶点微调

## 出图

- 视口截图：`get_viewport_screenshot`（默认从当前视角，最快）
- 多角度：先设 `bpy.context.scene.camera` 或用 `bpy.ops.view3d.view_axis` 在 GUI 里转视角再截；要固定构图就用相机 + `bpy.ops.render.render(write_still=True)` 出图并给用户路径
- 渲染引擎默认 EEVEE；需要真实感再换 Cycles，并提醒用户这会慢

## 常见坑

| 症状 | 原因 | 改法 |
|---|---|---|
| 截图全黑 | Blender 窗口没在前台 | 用 addon 的 offscreen 路径（`get_viewport_screenshot` 已默认走它）；还黑就检查 GPU 上下文 |
| 布尔结果破面 | 未 apply scale / 共面 | apply scale 后给布尔物体错开 0.0001 |
| 物体在原点堆一起 | 用了 `primitive_*_add()` 不传 location | 显式传 `location=` |
| 修改器没效果 | 物体未选中/未激活，或栈顺序错 | 检查 `modifiers` 顺序与 `show_viewport` |
| 导出后比例不对 | 父级缩放没 apply | 导出前 `transform_apply(scale=True)` 全链路 |
| 执行报 `Context` 错 | 操作符依赖区域上下文 | 改用 `bpy.data.*` 直接建数据，或 `bpy.context.temp_override` |
| 通道超时 | 主线程卡在模态对话框 | 让用户关掉 Blender 里的弹窗，或重启 addon 服务 |

## 交付

- 存 `.blend`：`bpy.ops.wm.save_as_mainfile(filepath=...)`
- 导出：`bpy.ops.export_scene.gltf(filepath=..., export_format='GLB')`（游戏/网页）或 `fbx`（DCC 互通）
- 交付前跑一遍自检：物体数量、总尺寸、是否非流形（`bpy.ops.mesh.select_non_manifold`）、材质是否丢失
