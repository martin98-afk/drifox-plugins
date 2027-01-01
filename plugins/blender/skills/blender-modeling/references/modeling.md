# 自由建模的几何和材质

**常规造型优先用 df，脚本只写执行语句，省去导入、解释性注释、手写节点和保存。** 圆形截面用 `df.cylinder`，方形用 `df.box`。从地面 z=0 向上搭，先求每层的底高和顶高，再用二者的平均值当中心 Z。平面排列只变 X/Y。用 `df.corners(dx,dy,z)` 取矩形四角，dx/dy 为中心距。用 `df.radial(count,radius,z)` 沿水平圆周均布。不要再移动已就位的部件。

例如一组圆柱阵列落在金属基座上。先算尺寸和接触面，再创建部件。

```python
steel = df.material("拉丝钢", "#969EA6", metallic=0.85, roughness=0.48)
h, t = 0.12, 0.015
df.box("基座", (0.32, 0.32, t), at=(0, 0, t/2), mat=steel, bevel=0.002)
for i, pos in enumerate(df.radial(6, 0.11, t + (h-t)/2)):
    df.cylinder(f"支柱{i}", radius=0.02, depth=h-t, at=pos, mat=steel, bevel=0.002)
```

`bpy`、`bmesh`、`math`、`mathutils`、`Vector`、`Matrix`、`df` 已就绪。可用完整 Blender Python API，包括自定义网格、布尔、骨骼、曲面、几何节点、着色节点和动画。只依赖 Blender 内置模块。用数据 API 优先，后台没有可供操作的 3D 视口。

`df` 是省代码的常用造型函数，返回真实 Blender 数据。`at` 是位置，`rot` 是 XYZ 欧拉弧度，默认均为 `(0,0,0)`。`mat` 接受材质、已有材质名或 `"#RRGGBB"`。`bevel` 是倒角宽度，默认 0。位置、材质、倒角、旋转参数均可省略，建议按关键字传入。

| 调用 | 几何含义 |
|---|---|
| `df.material(name, color=None, metallic=None, roughness=None, finish="plain")` | 颜色为 sRGB 十六进制或线性 RGB 三元组，不填则采用材质默认值 |
| `df.project_uv(obj)` | 为无 UV 的网格按局部主轴分面投影，已有 UV 将保留 |
| `df.touch(moving, target, overlap_mm=0)` | 两个参数可传名称或对象。按世界坐标下的采样点平移第一件，让两件接触。可额外推进少量毫米。已贴近或相交不移动。移动件须无子级、动画或约束，仅支持普通对象父级。复查失败恢复原位。请同时传 `contacts` 核对其他连接 |
| `df.box(name, size, at, mat, bevel, rot)` | size 是长、宽、高全尺寸，中心定位 |
| `df.cylinder(name, radius, depth, at, mat, bevel, rot, segments=64, top=None)` | 默认沿 Z，中心定位。top 是顶面半径，设 0 做尖锥 |
| `df.sphere(name, radii, at, mat, rot, segments=48)` | 单半径或 XYZ 三个半径 |
| `df.torus(name, major, minor, at, mat, rot)` | 圆环主半径和管截面半径 |
| `df.tube(name, points, radius, mat, smooth=True, cyclic=False)` | 三维点序列形成可编辑曲线，适合把手、线缆、枝条。非闭合路径自动添加端盖和焊接修改器，螺旋曲线同样处理 |
| `df.between(name, start, end, radius, mat, bevel=0, segments=48)` | 直接连接三维起点与终点的实心圆杆，端点分别在两侧端面中心 |
| `df.hole(target, start, end, radius, segments=64)` | 用世界坐标中的两点和半径钻出圆孔，隐蔽的圆柱切削体随目标移动。通孔需穿透两侧，盲孔只穿出一侧 |
| `df.boolean(target, operand, operation="DIFFERENCE")` | 两个独立封闭网格的布尔修改器。可选 DIFFERENCE 差集、UNION 并集、INTERSECT 交集。保留修改器，隐藏第二个网格。移动整个组件时同时移动运算体 |
| `df.helix(name, radius, pitch, turns, wire_radius, at, mat, rot)` | 可编辑贝塞尔螺旋。radius 是中心线半径，pitch 是每圈沿局部 Z 的位移，turns 是圈数，wire_radius 是线材半径，at 位于起始轴心。线材有自身厚度，检查相邻圈间距 |
| `df.lathe(name, profile, at, mat, rot, segments=80, smooth=True)` | (半径,z) 轮廓沿外侧由下向上，绕 Z 旋转。轴端点封口，首尾相同闭环 |
| `df.loft(name, sections, at, mat, rot, wall=0, base=None, smooth=True, segments=96)` | 底面定位。截面为 (z, 外直径) 或 (z, X 全宽, Y 全深, 中心 x, 中心 y)，从 z=0 递增。水平壁厚 wall 与底厚 base 采用场景单位。wall>0 开口，base=0 贯通 |
| `df.extrude(name, outline, depth, at, mat, bevel, rot)` | XY 简单多边形点列，沿正负 Z 各挤出一半厚度 |
| `df.text(name, body, size, at, mat, rot, depth=0, spacing=1, font=None, as_mesh=False)` | 文字居中，正面朝局部 +Z。font 用本地字体路径。默认可编辑，铭牌可设厚度并用 as_mesh=True 将端盖整理后转网格 |
| `df.mesh(name, verts, faces, at, mat, rot, bevel=0, smooth=False)` | 自由顶点和面，顶点下标从 0 开始，逆时针朝外 |

例如在厚 6 毫米的面板上开四个通孔，孔距 90 × 40 毫米，直径 5 毫米。两端各多伸出 1 毫米。每次布尔和钻孔都返回原目标，可继续加工。重开工程后可通过 `plate.modifiers` 中的布尔修改器找到对应的 `.object`，调整孔位。避免相切和共面，导出后检查孔位、深度及边界边。

```python
plate = df.box("面板", (.11,.06,.006), at=(0,0,.003), mat="#708492")
for x,y,_ in df.corners(.09,.04,0):
    df.hole(plate, (x,y,-.001), (x,y,.007), .0025)
```

用 `df.material("木面", finish="walnut")` 制作胡桃木。还能用 oak、linen、拉丝金属 brushed、光面金属 metallic、marble、glass、釉面 glaze 和纯色 plain。带纹理的网格由 df 造型函数自动生成 UV。给已有网格换上纹理时先调用 `df.project_uv(obj)`。曲线和复杂曲面请单独检查接缝和 UV。玻璃需要真实厚度、可见的背景反射与充足的光线反弹次数。

例如用同一个轮廓做有内壁的器皿。按实际任务自行设计，选取需要的函数。

```python
glaze = df.material("青釉", "#368F91", roughness=0.21)
profile = [(0, 0), (.036, 0), (.039, .003), (.044, .093),
           (.043, .095), (.041, .095), (.040, .093), (.035, .006), (0, .006)]
df.lathe("杯身", profile, mat=glaze)
df.tube("手柄", [(.041,0,.076), (.068,0,.071), (.066,0,.035), (.038,0,.024)], .005, glaze)
```

- 硬表面用应用缩放后的网格、圆角、布尔和法线。轴对称产品用截面旋转，复杂有机形体用截面放样、细分与曲线控制，细节控制密度。文字要核对字体是否覆盖所用字符。
- 打印件优先封闭网格与真实厚度，不能把相交部件当作已并集。检查边界、孤立边、超过两面共边、零面积面和自交，另验壁厚、公差与部件连通。曲线端盖或交换格式拆点可造成索引边界。报告不能代替切片或实物验证。
