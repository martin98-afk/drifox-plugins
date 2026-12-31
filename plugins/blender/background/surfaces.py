"""可打包的本地材质。颜色贴图用固定种子生成，可随工程和 GLB 跨机器使用。"""

import math

import bpy
import numpy as np

# 默认 sRGB 底色、金属度、粗糙度。允许用户分别覆盖。
FINISHES = {
    "plain": ("#B6BEC7", 0.0, 0.4),
    "walnut": ("#79492F", 0.0, 0.42),
    "oak": ("#C7945E", 0.0, 0.53),
    "marble": ("#E4E2DC", 0.0, 0.23),
    "linen": ("#C1AF99", 0.0, 0.86),
    "brushed": ("#A8AFB8", 0.92, 0.32),
    "metallic": ("#BBC1C8", 1.0, 0.25),
    "glass": ("#F2FAFF", 0.0, 0.08),
    "glaze": ("#77A9A1", 0.0, 0.22),
}


def _linear(channel):
    v = int(channel, 16) / 255
    return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4


def _srgb(value):
    return value * 12.92 if value <= 0.0031308 else 1.055 * value ** (1 / 2.4) - 0.055


def _pattern(finish, size):
    """以周期噪声生成明度变化，纹理边界可重复。"""
    rng = np.random.default_rng(42)
    x = np.arange(size, dtype=np.float32)[None, :] / size
    y = x.T

    def noise(cols, rows, u=x, v=y):
        values = 2 * rng.random((rows, cols), dtype=np.float32) - 1
        a, b = u * cols, v * rows
        i, j = np.floor(a).astype(np.int32), np.floor(b).astype(np.int32)
        a, b = a - i, b - j
        i, j = i % cols, j % rows
        a, b = a * a * (3 - 2 * a), b * b * (3 - 2 * b)
        i2, j2 = (i + 1) % cols, (j + 1) % rows
        low = values[j, i] * (1 - a) + values[j, i2] * a
        high = values[j2, i] * (1 - a) + values[j2, i2] * a
        return low * (1 - b) + high * b

    grain = rng.random((size, size), dtype=np.float32) - 0.5
    if finish in ("walnut", "oak"):
        v = y + 0.032 * noise(2, 4) + 0.009 * noise(4, 9) + 0.0015 * noise(12, 31)
        rings = (0.5 + 0.5 * np.sin(math.tau * (v * 32 + 0.8 * noise(3, 10, v=v)))) ** 5
        fibres = noise(10, 290, v=v)
        pores = np.maximum(0, noise(54, 350, v=v) - 0.48)
        variation = 0.16 * noise(2, 16, v=v) + 0.10 * noise(4, 64, v=v) + 0.07 * fibres
        contrast = 1.0 if finish == "walnut" else 0.67
        return 1.04 + contrast * (variation - 0.16 * rings - 0.43 * pores) + 0.052 * grain
    if finish == "marble":
        vein = x + y + 0.245 * noise(3, 3) + 0.053 * noise(10, 10) + 0.016 * noise(35, 35)
        band = np.abs(np.sin(math.tau * (vein + 0.004 * noise(90, 90))))
        return 0.99 + 0.07 * noise(5, 6) - 0.32 * np.exp(-14 * band) + 0.03 * grain
    if finish == "linen":
        warp = np.cos(math.tau * x * 96)
        weft = np.cos(math.tau * y * 96)
        return 0.95 + 0.07 * (warp + weft) + 0.046 * (noise(120, 4) + noise(4, 120)) + 0.1 * grain
    return 0.98 + 0.08 * noise(5, size) + 0.04 * grain


def _texture(finish, color):
    rgb = [round(255 * min(1.0, max(0.0, _srgb(v)))) for v in color]
    filename = f"df_{finish}_{bytes(rgb).hex()}.png"
    image = bpy.data.images.get(filename)
    if image and image.get("df_tile") == filename:
        return image
    size = 512
    pixels = np.ones((size, size, 4), dtype=np.float32)
    pixels[:, :, :3] = np.clip(_pattern(finish, size)[:, :, None] * np.array(rgb) / 255, 0, 1)
    image = bpy.data.images.new(filename, width=size, height=size, alpha=False)
    image.colorspace_settings.name = "sRGB"
    image.pixels.foreach_set(pixels.ravel())
    image.file_format = "PNG"
    image.filepath_raw = "//" + filename
    image["df_tile"] = filename
    image.pack()
    return image


def material(name, color=None, metallic=None, roughness=None, finish="plain"):
    """十六进制按 sRGB 解读，三元组按线性 RGB 解读。"""
    if finish not in FINISHES:
        raise ValueError(f"{name} 的 finish 可选 {', '.join(FINISHES)}")
    base, metal, rough = FINISHES[finish]
    if color is None:
        color = base
    if isinstance(color, str):
        value = color.removeprefix("#")
        if len(value) != 6:
            raise ValueError(f"{name} 颜色请用 #RRGGBB")
        color = [_linear(value[i : i + 2]) for i in (0, 2, 4)]
    red, green, blue = color
    mat = bpy.data.materials.new(name)
    mat.diffuse_color = (red, green, blue, 1)
    mat.use_nodes = True
    tree = mat.node_tree
    node = next(n for n in tree.nodes if n.type == "BSDF_PRINCIPLED")
    node.inputs["Base Color"].default_value = mat.diffuse_color
    node.inputs["Metallic"].default_value = metal if metallic is None else metallic
    node.inputs["Roughness"].default_value = rough if roughness is None else roughness
    if finish == "glass":
        node.inputs["Transmission Weight"].default_value = 1.0
        node.inputs["IOR"].default_value = 1.48
    elif finish == "glaze":
        node.inputs["Coat Weight"].default_value = 0.38
        node.inputs["Coat Roughness"].default_value = 0.12
    elif finish not in {"plain", "metallic"}:
        tex = tree.nodes.new("ShaderNodeTexImage")
        tex.image = _texture(finish, color)
        tex.location = (node.location.x - 360, node.location.y)
        tree.links.new(tex.outputs["Color"], node.inputs["Base Color"])
        mat["df_texture"] = finish
    return mat


def project_uv(obj):
    """没有 UV 时按局部主轴分面投影，已有 UV 原样保留。"""
    mesh = obj.data
    if obj.type != "MESH" or mesh.uv_layers or not mesh.polygons:
        return
    xyz = np.empty((len(mesh.vertices), 3), dtype=np.float32)
    mesh.vertices.foreach_get("co", xyz.ravel())
    xyz -= (xyz.min(axis=0) + xyz.max(axis=0)) / 2
    span = np.ptp(xyz, axis=0)
    xyz /= max(span.max(), 1e-8)
    indices = np.empty(len(mesh.loops), dtype=np.int32)
    mesh.loops.foreach_get("vertex_index", indices)
    normal = np.empty((len(mesh.polygons), 3), dtype=np.float32)
    mesh.polygons.foreach_get("normal", normal.ravel())
    lengths = np.empty(len(mesh.polygons), dtype=np.int32)
    mesh.polygons.foreach_get("loop_total", lengths)
    axis = np.repeat(np.abs(normal).argmax(axis=1), lengths)
    a, b, c = xyz[indices].T
    u, v = np.where(axis == 0, b, a), np.where(axis == 2, b, c)
    if span.argmax() == 2:
        u, v = v, u
    uv = mesh.uv_layers.new(name="UVMap")
    uv.uv.foreach_set("vector", (np.column_stack((u, v)) + 0.5).ravel())
    mesh.update()
