"""核对指定部件在世界坐标中的表面关系，不修改工程和网格。"""

import math

import bpy
from mathutils import Vector
from mathutils.bvhtree import BVHTree


class ContactChecks:
    """只为指定部件建立加速树。限制额外内存和采样量，不限制作品总面数。"""

    def __init__(self, pairs):
        self.pairs = pairs
        self.wanted = {name for pair in pairs for name in pair}
        self.surfaces = {}
        self.remaining = 250_000

    def collect(self, name, mesh, world):
        if name not in self.wanted:
            return
        if name in self.surfaces:
            self.surfaces[name] = "存在同名实例，请拆分或指定唯一名称"
            return
        n = len(mesh.loops) - 2 * len(mesh.polygons)
        if not n:
            self.surfaces[name] = "没有可用表面"
            return
        if n > min(self.remaining, 100_000) or len(mesh.vertices) > 200_000:
            self.surfaces[name] = "检查的网格过密，建议在简化副本上核对"
            return
        self.remaining -= n
        vertices = [world @ v.co for v in mesh.vertices]
        mesh.calc_loop_triangles()
        faces = [t.vertices[:] for t in mesh.loop_triangles]
        tree = BVHTree.FromPolygons(vertices, faces, all_triangles=True)
        stride = max(1, math.ceil(len(vertices) / 2048))
        self.surfaces[name] = (tree, vertices[::stride])

    def results(self, meters_per_unit):
        rows = []
        for a, b in self.pairs:
            row = {"a": a, "b": b}
            for name in (a, b):
                surface = self.surfaces.get(name, "找不到参与渲染的部件")
                if isinstance(surface, str):
                    row.update(status="unavailable", reason=f"{name} {surface}")
                    break
            else:
                row.update(_compare(self.surfaces[a], self.surfaces[b], meters_per_unit * 1000))
            rows.append(row)
        return rows


def _compare(first, second, mm):
    a, left = first
    b, right = second
    if a.overlap(b):
        return {"status": "intersect"}
    # 双向顶点到三角面的最近点只给距离上界。边对边、面内最短距离可能更小。
    best = math.inf
    delta = None
    for points, target, sign in ((left, b, 1), (right, a, -1)):
        for point in points:
            hit, _, _, distance = target.find_nearest(point)
            if hit is not None and distance < best:
                best = distance
                delta = (hit - point) * (sign * mm)
    if delta is None:
        return {"status": "unavailable", "reason": "没有有效的采样点"}
    return {
        "status": "near" if best * mm <= 0.001 else "not_detected",
        "sample_mm": best * mm,
        "offset_mm": list(delta),
    }


def _measure(moving, target, scale):
    bpy.context.view_layer.update()
    graph = bpy.context.evaluated_depsgraph_get()
    checks = ContactChecks([(moving.name, target.name)])
    for obj in (moving, target):
        ev = obj.evaluated_get(graph)
        mesh = ev.to_mesh()
        try:
            if mesh is not None:
                checks.collect(obj.name, mesh, ev.matrix_world)
        finally:
            ev.to_mesh_clear()
    row = checks.results(scale)[0]
    if row["status"] == "unavailable":
        raise ValueError(f"无法检查接触。{row['reason']}")
    return row


def touch(moving, target, overlap_mm=0):
    """沿最近的采样点向量平移第一件，保留姿态。已贴近或相交则不动。"""
    scene = bpy.context.scene
    moving, target = (scene.objects.get(v) if isinstance(v, str) else v for v in (moving, target))
    if not all(isinstance(obj, bpy.types.Object) for obj in (moving, target)) or moving == target:
        raise ValueError("df.touch 需要两个不同的场景物体或准确名称")
    if moving.children or moving.constraints or moving.animation_data or moving.parent_type != "OBJECT":
        raise ValueError("df.touch 只平移无子级、约束或动画的独立部件，复杂层级请用 bpy 调整")
    if isinstance(overlap_mm, bool) or not math.isfinite(overlap_mm) or overlap_mm < 0:
        raise ValueError("overlap_mm 请填写非负的毫米数")
    scale = scene.unit_settings.scale_length if scene.unit_settings.system != "NONE" else 1.0
    before = _measure(moving, target, scale)
    if before["status"] != "not_detected":
        return moving
    step = Vector(before["offset_mm"])
    step *= (1 + overlap_mm / before["sample_mm"]) / (scale * 1000)
    if moving.parent:
        step = (moving.parent.matrix_world @ moving.matrix_parent_inverse).to_3x3().inverted() @ step
    original = moving.location.copy()
    try:
        moving.location += step
        if _measure(moving, target, scale)["status"] == "not_detected":
            raise ValueError("移动后仍未检出接触，已恢复原位。请核对目标、模型精度或减小 overlap_mm")
    except Exception:
        moving.location = original
        bpy.context.view_layer.update()
        raise
    return moving
