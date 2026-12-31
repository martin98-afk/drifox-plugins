"""工程保存后才添加预览用摄影棚。自动取景覆盖世界包围盒的八个角。"""

from itertools import product

import bpy
from mathutils import Vector

VIEWS = {
    "iso": (0.72, -1.35, 0.72),
    "front": (0, -1, 0),
    "right": (1, 0, 0),
    "top": (0, 0, 1),
    "back": (0, 1, 0),
    "left": (-1, 0, 0),
    "bottom": (0, 0, -1),
}


def _aim(direction):
    return (-Vector(direction)).to_track_quat("-Z", "Y")


def frame_workspace(info):
    center = (Vector(info["max"]) + Vector(info["min"])) / 2
    span = max(info["size"])
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type == "VIEW_3D":
                space = area.spaces.active
                view = space.region_3d
                view.view_location = center
                view.view_rotation = _aim(VIEWS["iso"])
                view.view_distance = span * 2.4
                space.clip_start = max(0.00001, span / 1000)
                space.clip_end = max(100, span * 100)
                space.shading.color_type = "MATERIAL"
                space.overlay.show_floor = False
                space.overlay.show_axis_x = space.overlay.show_axis_y = False
                space.overlay.show_cursor = False
                space.overlay.show_relationship_lines = False


def _link(scene, data, location, direction):
    obj = bpy.data.objects.new(data.name, data)
    scene.collection.objects.link(obj)
    obj.location = location
    obj.rotation_euler = _aim(direction).to_euler()
    return obj


def _light(scene, center, span, name, offset, power, size, tint):
    light = bpy.data.lights.new(name, "AREA")
    light.shape = "DISK"
    light.energy = power * span**2
    light.size = size * span
    light.color = tint
    _link(scene, light, center + Vector(offset) * span, offset)


def _studio(scene, center, span):
    # 独立于用户工程的临时灯光和背景，不让摄影棚的网格进入导出物。
    for obj in scene.objects:
        if obj.type == "LIGHT":
            obj.hide_render = True
    world = bpy.data.worlds.new("预览环境")
    world.use_nodes = True
    nodes = world.node_tree.nodes
    links = world.node_tree.links
    bg = next(node for node in nodes if node.type == "BACKGROUND")
    bg.inputs["Color"].default_value = (0.36, 0.40, 0.48, 1)
    bg.inputs["Strength"].default_value = 0.55
    path = nodes.new("ShaderNodeLightPath")
    mix = nodes.new("ShaderNodeMixShader")
    paper = nodes.new("ShaderNodeBackground")
    paper.inputs["Color"].default_value = (0.82, 0.85, 0.92, 1)
    links.new(path.outputs["Is Camera Ray"], mix.inputs[0])
    links.new(bg.outputs[0], mix.inputs[1])
    links.new(paper.outputs[0], mix.inputs[2])
    output = next(node for node in nodes if node.type == "OUTPUT_WORLD")
    links.new(mix.outputs[0], output.inputs["Surface"])
    scene.world = world
    _light(scene, center, span, "主光", (-1.1, -1.4, 1.8), 90, 1.5, (1, 0.90, 0.80))
    _light(scene, center, span, "补光", (1.5, -0.7, 0.6), 45, 1.4, (0.73, 0.84, 1))
    _light(scene, center, span, "轮廓光", (0.3, 1.4, 1.2), 95, 1.2, (0.93, 0.96, 1))
    camera = bpy.data.cameras.new("预览相机")
    camera.type = "ORTHO"
    camera.clip_start = max(0.000001, span / 1000)
    camera.clip_end = max(10, span * 10)
    scene.camera = _link(scene, camera, center, VIEWS["iso"])
    return scene.camera


def _frame(camera, direction, center, span, corners):
    q = _aim(direction)
    camera.rotation_euler = q.to_euler()
    camera.location = center + Vector(direction).normalized() * (3 * span)
    coords = [q.inverted() @ (Vector(corner) - center) for corner in corners]
    extent = max(abs(v[axis]) for v in coords for axis in (0, 1))
    camera.data.ortho_scale = extent * 2.22


def _floor(scene, center, span, bottom):
    """斜视图保留接触阴影。正投影测量图隐藏地面，避免遮挡零件。"""
    mesh = bpy.data.meshes.new("预览地面")
    mesh.from_pydata([(-5, -5, 0), (5, -5, 0), (5, 5, 0), (-5, 5, 0)], [], [(0, 1, 2, 3)])
    floor = bpy.data.objects.new(mesh.name, mesh)
    scene.collection.objects.link(floor)
    floor.location = (center.x, center.y, bottom - span * 0.0001)
    floor.scale = (span, span, span)
    mat = bpy.data.materials.new("预览底色")
    mat.diffuse_color = (0.63, 0.67, 0.72, 1)
    mat.roughness = 1
    mesh.materials.append(mat)
    return floor


def render(folder, info, views, resolution, samples, done):
    scene = bpy.context.scene
    span = max(info["size"])
    center = (Vector(info["max"]) + Vector(info["min"])) / 2
    corners = list(product(*zip(info["min"], info["max"])))
    render = scene.render
    render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = samples
    scene.cycles.max_bounces = 6
    scene.cycles.use_denoising = True
    render.use_compositing = render.use_sequencer = render.use_border = False
    render.use_multiview = False
    render.resolution_percentage = 100
    render.image_settings.file_format = "PNG"
    render.image_settings.color_mode = "RGB"
    render.image_settings.color_depth = "8"
    render.use_file_extension = True
    if "scene" in views:
        if not scene.camera:
            raise ValueError("scene 预览需要工程相机，请设置 scene.camera 或改用 iso")
        scale = resolution / max(render.resolution_x, render.resolution_y)
        render.resolution_x = round(render.resolution_x * scale)
        render.resolution_y = round(render.resolution_y * scale)
        _still(folder, render, "scene", done)
    if set(views) - {"scene"}:
        render.film_transparent = False
        render.resolution_x = render.resolution_y = resolution
        render.pixel_aspect_x = render.pixel_aspect_y = 1
        camera = _studio(scene, center, span)
        floor = _floor(scene, center, span, info["min"][2]) if "iso" in views else None
        for view in views:
            if view != "scene":
                if floor:
                    floor.hide_render = view != "iso"
                _frame(camera, VIEWS[view], center, span, corners)
                _still(folder, render, view, done)


def _still(folder, render, view, done):
    path = folder / f"{view}.png"
    render.filepath = str(path)
    if "FINISHED" not in bpy.ops.render.render(write_still=True) or not path.is_file():
        raise RuntimeError(f"未生成 {view} 预览")
    done(path)
