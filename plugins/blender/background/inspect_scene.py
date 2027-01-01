"""对当前视图层求值后的几何做统计。以世界坐标顶点计算外包尺寸，包含实例。"""

import bpy
import numpy as np


def _metrics(mesh):
    edge_indices = np.empty(len(mesh.loops), dtype=np.int32)
    mesh.loops.foreach_get("edge_index", edge_indices)
    incidence = np.bincount(edge_indices, minlength=len(mesh.edges))
    areas = np.empty(len(mesh.polygons), dtype=np.float32)
    mesh.polygons.foreach_get("area", areas)
    return {
        "vertices": len(mesh.vertices),
        "faces": len(mesh.polygons),
        "triangles": len(mesh.loops) - 2 * len(mesh.polygons),
        "boundary_edges": int(np.count_nonzero(incidence == 1)),
        "loose_edges": int(np.count_nonzero(incidence == 0)),
        "multi_face_edges": int(np.count_nonzero(incidence > 2)),
        "zero_area_faces": int(np.count_nonzero(areas <= 0)),
    }


def _bounds(mesh, world):
    coords = np.empty(len(mesh.vertices) * 3, dtype=np.float32)
    mesh.vertices.foreach_get("co", coords)
    matrix = np.asarray(world)
    transformed = np.einsum("ij,kj->ik", coords.reshape((-1, 3)), matrix[:3, :3]) + matrix[:3, 3]
    if not np.isfinite(transformed).all():
        raise ValueError(f"{mesh.name} 存在无效坐标")
    return transformed.min(axis=0), transformed.max(axis=0)


def geometry():
    depsgraph = bpy.context.evaluated_depsgraph_get()
    for instance in depsgraph.object_instances:
        obj = instance.object
        # 4.5 会把已由曲线 to_mesh() 计入的自身网格再枚举一次。保留真实的集合和节点实例。
        if (
            instance.is_instance
            and obj.type == "MESH"
            and obj.original.type in {"CURVE", "FONT", "SURFACE"}
            and instance.parent
            and instance.parent.original == obj.original
        ):
            continue
        if (
            not instance.show_self
            or obj.hide_render
            or obj.type not in {"MESH", "CURVE", "FONT", "SURFACE", "META"}
        ):
            continue
        yield obj, instance.matrix_world.copy(), instance.is_instance


def inspect(checks=None):
    bpy.context.view_layer.update()
    scene = bpy.context.scene
    rows, totals, materials = [], {}, set()
    lower, upper = np.full(3, np.inf), np.full(3, -np.inf)
    for obj, world, is_instance in geometry():
        mesh = obj.to_mesh()
        try:
            if mesh is None or not mesh.vertices:
                continue
            low, high = _bounds(mesh, world)
            lower, upper = np.minimum(lower, low), np.maximum(upper, high)
            counts = _metrics(mesh)
            if checks:
                checks.collect(obj.name, mesh, world)
            for key, value in counts.items():
                totals[key] = totals.get(key, 0) + value
            names = [s.material.name for s in obj.material_slots if s.material]
            materials.update(names)
            rows.append(
                dict(
                    name=obj.name,
                    type=obj.type,
                    instance=is_instance,
                    min=low.tolist(),
                    max=high.tolist(),
                    size=(high - low).tolist(),
                    materials=names,
                    **counts,
                )
            )
        finally:
            obj.to_mesh_clear()
    if not totals.get("faces"):
        raise ValueError("场景中没有可见的面。请创建几何、检查隐藏状态或为路径设置粗细")
    scale = scene.unit_settings.scale_length if scene.unit_settings.system != "NONE" else 1.0
    result = dict(
        blender=bpy.app.version_string,
        scene=scene.name,
        objects=len(rows),
        materials=sorted(materials),
        min=lower.tolist(),
        max=upper.tolist(),
        size=(upper - lower).tolist(),
        meters_per_unit=scale,
        size_m=((upper - lower) * scale).tolist(),
        items=rows,
        **totals,
    )
    if checks:
        result["contacts"] = checks.results(scale)
    return result
