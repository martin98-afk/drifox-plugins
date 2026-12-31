"""在 Blender 内部作为 df 使用。长度用场景单位，旋转用 XYZ 欧拉弧度。"""

import math

import bmesh
import bpy
from mathutils import Matrix

from . import profiles
from .surfaces import material, project_uv

ORIGIN = (0, 0, 0)


def radial(count, radius, z=0, offset=0):
    """水平圆周上的等距坐标，offset 为起始弧度。"""
    if count < 1:
        raise ValueError("环形阵列的数量应为正整数")
    return [
        (radius * math.cos(a), radius * math.sin(a), z)
        for a in (offset + i * math.tau / count for i in range(count))
    ]


def corners(dx, dy, z=0):
    """给定 X 和 Y 方向中心距，返回矩形四角的坐标。"""
    return [(x * dx / 2, y * dy / 2, z) for x in (-1, 1) for y in (-1, 1)]


def _place(name, data, at, mat, rot, bevel=0):
    obj = bpy.data.objects.new(name, data)
    bpy.context.collection.objects.link(obj)
    obj.location = at
    obj.rotation_euler = rot
    if isinstance(mat, str):
        if mat.startswith("#"):
            mat = bpy.data.materials.get(mat) or material(mat, mat)
        else:
            mat = bpy.data.materials[mat]
    if mat is not None:
        data.materials.append(mat)
        if mat.get("df_texture"):
            project_uv(obj)
    if bevel > 0:
        mod = obj.modifiers.new("倒角", "BEVEL")
        mod.width = bevel
        mod.segments = 4
        mod.harden_normals = True
        obj.modifiers.new("加权法线", "WEIGHTED_NORMAL")
    return obj


def _finish(bm, name, at, mat, rot, bevel):
    data = bpy.data.meshes.new(name)
    bm.to_mesh(data)
    bm.free()
    data.update()
    return _place(name, data, at, mat, rot, bevel)


def box(name, size, at=ORIGIN, mat=None, bevel=0, rot=ORIGIN):
    """size 是长宽高全尺寸，变换已烘入网格。"""
    if len(size) != 3 or min(size) <= 0:
        raise ValueError(f"{name} 的 size 需要三个正数")
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1, matrix=Matrix.Diagonal((*size, 1)))
    return _finish(bm, name, at, mat, rot, bevel)


def cylinder(name, radius, depth, at=ORIGIN, mat=None, bevel=0, rot=ORIGIN, segments=64, top=None):
    """默认沿 Z，top 可指定顶面半径，设 0 为锥体。"""
    upper = radius if top is None else top
    if min(radius, depth) <= 0 or upper < 0 or segments < 3:
        raise ValueError(f"{name} 的半径、高度或分段数无效")
    bm = bmesh.new()
    bmesh.ops.create_cone(
        bm, cap_ends=True, cap_tris=False, segments=segments, radius1=radius, radius2=upper, depth=depth
    )
    bm.normal_update()
    for face in bm.faces:
        face.smooth = segments >= 16 and abs(face.normal.z) < 0.99999
    for edge in bm.edges:
        edge.smooth = all(f.smooth for f in edge.link_faces)
    return _finish(bm, name, at, mat, rot, bevel)


def sphere(name, radii, at=ORIGIN, mat=None, rot=ORIGIN, segments=48):
    if isinstance(radii, (int, float)):
        radii = (radii,) * 3
    if len(radii) != 3 or min(radii) <= 0 or segments < 4:
        raise ValueError(f"{name} 的半径或分段数无效")
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(
        bm, u_segments=segments, v_segments=segments // 2, radius=1, matrix=Matrix.Diagonal((*radii, 1))
    )
    for face in bm.faces:
        face.smooth = True
    return _finish(bm, name, at, mat, rot, 0)


def mesh(name, verts, faces, at=ORIGIN, mat=None, rot=ORIGIN, bevel=0, smooth=False):
    """自定义网格，面用从零开始的顶点序号。"""
    verts = list(verts)
    faces = [tuple(face) for face in faces]
    if not verts or not faces or any(len(set(f)) < 3 or min(f) < 0 or max(f) >= len(verts) for f in faces):
        raise ValueError(f"{name} 缺少顶点、有效面或面索引越界")
    data = bpy.data.meshes.new(name)
    data.from_pydata(verts, [], faces)
    data.validate(verbose=False)
    data.update()
    if smooth:
        data.shade_smooth()
    return _place(name, data, at, mat, rot, bevel)


def extrude(name, outline, depth, at=ORIGIN, mat=None, bevel=0, rot=ORIGIN):
    """将 XY 平面简单多边形沿 Z 等距挤出，支持凹多边形。"""
    xy = list(outline)
    if xy and xy[0] == xy[-1]:
        xy.pop()
    n = len(xy)
    area = sum(x * v - y * u for (x, y), (u, v) in zip(xy, xy[1:] + xy[:1]))
    if not area or n < 3 or depth <= 0:
        raise ValueError(f"{name} 轮廓面积和挤出厚度必须非零")
    if area < 0:
        xy.reverse()
    verts = [(x, y, z) for z in (-depth / 2, depth / 2) for x, y in xy]
    faces = [range(n - 1, -1, -1), range(n, 2 * n)]
    for i in range(n):
        j = (i + 1) % n
        faces.append((i, j, j + n, i + n))
    return mesh(name, verts, faces, at, mat, rot, bevel)


def lathe(name, profile, at=ORIGIN, mat=None, rot=ORIGIN, segments=80, smooth=True):
    """(半径, z) 链绕 Z 旋转。轴上点收为单顶点，首尾相同复用同一圈。"""
    profile = list(profile)
    if len(profile) < 2 or segments < 3:
        raise ValueError(f"{name} 至少需要两个截面点和三段圆周")
    verts, faces, rings = [], [], []
    for k, point in enumerate(profile):
        radius, z = point
        if radius < 0:
            raise ValueError(f"{name} 旋转半径不可为负")
        if k and point == profile[0] and k == len(profile) - 1:
            rings.append(rings[0])
            continue
        if not radius:
            rings.append([len(verts)] * segments)
            verts.append((0, 0, z))
        else:
            rings.append(range(len(verts), len(verts) + segments))
            for i in range(segments):
                a = math.tau * i / segments
                verts.append((radius * math.cos(a), radius * math.sin(a), z))
    for lower, upper in zip(rings, rings[1:]):
        for i in range(segments):
            j = (i + 1) % segments
            face = tuple(dict.fromkeys((lower[i], lower[j], upper[j], upper[i])))
            if len(face) >= 3:
                faces.append(face)
    return mesh(name, verts, faces, at, mat, rot, smooth=smooth)


def torus(name, major, minor, at=ORIGIN, mat=None, rot=ORIGIN):
    """major 是管中心线半径，minor 是管截面半径。"""
    if not major > minor > 0:
        raise ValueError(f"{name} 需要 major > minor > 0")
    profile = [
        (major + minor * math.cos(i * math.tau / 24), minor * math.sin(i * math.tau / 24)) for i in range(24)
    ]
    return lathe(name, profile + profile[:1], at, mat, rot)


def loft(name, sections, at=ORIGIN, mat=None, rot=ORIGIN, wall=0, base=None, smooth=True, segments=96):
    """根据连续截面造型。定位点位于底面，wall 大于零时生成开口内壁。"""
    verts, faces, flat = profiles.geometry(sections, wall, base, smooth, segments)
    obj = mesh(name, verts, faces, at, mat, rot, smooth=True)
    for index in flat:
        obj.data.polygons[index].use_smooth = False
    return obj


def tube(name, points, radius, mat=None, smooth=True, cyclic=False):
    """用可编辑曲线生成线缆、把手、枝条。"""
    points = list(points)
    if len(points) < 2 or radius <= 0:
        raise ValueError(f"{name} 至少需要两个路径点和正半径")
    data = bpy.data.curves.new(name, "CURVE")
    data.dimensions = "3D"
    data.bevel_depth = radius
    data.bevel_resolution = 4
    data.use_fill_caps = True
    line = data.splines.new("BEZIER" if smooth else "POLY")
    knots = line.bezier_points if smooth else line.points
    knots.add(len(points) - 1)
    for knot, co in zip(knots, points):
        if smooth:
            knot.co = co
            knot.handle_left_type = knot.handle_right_type = "AUTO"
        else:
            knot.co = (*co, 1)
    line.use_cyclic_u = cyclic
    return _place(name, data, ORIGIN, mat, ORIGIN)


def text(name, body, size, at=ORIGIN, mat=None, rot=ORIGIN, depth=0, spacing=1, font=None, as_mesh=False):
    """以中心定位的可编辑文字。旋转 (pi/2, 0, 0) 使字面朝 -Y。"""
    if not body or size <= 0 or depth < 0:
        raise ValueError(f"{name} 需要非空文字、正字号和非负厚度")
    data = bpy.data.curves.new(name, "FONT")
    data.body = body
    data.align_x = data.align_y = "CENTER"
    data.size = size
    data.space_character = spacing
    data.extrude = depth / 2
    if font:
        data.font = bpy.data.fonts.load(font, check_existing=True)
    obj = _place(name, data, at, mat, rot)
    if depth:
        weld = obj.modifiers.new("焊接端盖", "WELD")
        weld.merge_threshold = min(size, depth) * 0.0001
    if not as_mesh:
        return obj
    # 个别字形在同一水平线上有多个顶点。只让端盖内边重排，保留字形轮廓和侧壁。
    graph = bpy.context.evaluated_depsgraph_get()
    mesh = bpy.data.meshes.new_from_object(obj.evaluated_get(graph))
    bm = bmesh.new()
    bm.from_mesh(mesh)
    caps = {f for f in bm.faces if all(v.co.z == f.verts[0].co.z for v in f.verts)}
    edges = [e for e in bm.edges if e.is_manifold and all(f in caps for f in e.link_faces)]
    bmesh.ops.beautify_fill(bm, faces=list(caps), edges=edges, method="AREA")
    bm.to_mesh(mesh)
    bm.free()
    mesh.update()
    bpy.data.objects.remove(obj, do_unlink=True)
    bpy.data.curves.remove(data)
    return _place(name, mesh, at, None, rot)
