"""把从下往上的尺寸表转换为可复用的造型代码。只接受几何参数，不执行输入表达式。"""

import math
import re

UNITS = {"mm": 0.001, "cm": 0.01, "m": 1.0}
SHAPES = ("box", "cylinder", "cone", "sphere", "torus")
FINISHES = ("plain", "walnut", "oak", "marble", "linen", "brushed", "glass", "glaze")
FIELDS = {
    "name": {"type": "string", "description": "部件名"},
    "shape": {"type": "string", "enum": list(SHAPES)},
    "diameter": {
        "type": "number",
        "exclusiveMinimum": 0,
        "description": "圆柱、圆锥、球或圆环的外径，直接填直径",
    },
    "width": {
        "type": "number",
        "exclusiveMinimum": 0,
        "description": "长方体或椭球的长度（长沿 X，如长30宽8取30）",
    },
    "depth": {
        "type": "number",
        "exclusiveMinimum": 0,
        "description": "长方体或椭球的宽度（宽沿 Y），默认等于 width",
    },
    "height": {
        "type": "number",
        "minimum": 0,
        "description": "本层厚度或高度，球体默认用直径。指定总高时，待推算的这一层填 0",
    },
    "color": {"type": "string", "description": "颜色填 #RRGGBB，用户指定颜色（包括金属表面颜色）时必填"},
    "finish": {
        "type": "string",
        "enum": list(FINISHES),
        "description": "可选的材质。胡桃木 walnut、橡木 oak、大理石 marble、亚麻 linen、拉丝金属 brushed、玻璃 glass、陶瓷釉面 glaze。纯色时省略此字段",
    },
    "metallic": {"type": "number", "minimum": 0, "maximum": 1},
    "roughness": {"type": "number", "minimum": 0, "maximum": 1},
    "bevel": {"type": "number", "minimum": 0, "description": "盒子或圆柱倒角宽度"},
    "count": {"type": "integer", "minimum": 1, "maximum": 64, "description": "水平圆周等距摆放件数，默认 1"},
    "spread": {"type": "number", "minimum": 0, "description": "多件时各中心到圆心的距离"},
    "x": {"type": "number", "description": "本层整体 X 方向偏移"},
    "y": {"type": "number", "description": "本层整体 Y 方向偏移"},
}

PARAMS = {
    "unit": {"type": "string", "enum": list(UNITS), "description": "所有尺寸使用的单位，默认 cm"},
    "total_height": {
        "type": "number",
        "exclusiveMinimum": 0,
        "description": "仅当用户明确给定总高时填写。未知层高度填 0。否则省略此参数，让工具自动计算",
    },
    "bottom_to_top": {
        "type": "array",
        "minItems": 1,
        "maxItems": 64,
        "description": "第一个元素必须是触地的底部（如脚、支柱、底盘），最后一个是顶部（如盖板、桌面、屋顶）。按空间顺序排列，每层可有多个部件",
        "items": {
            "type": "object",
            "properties": FIELDS,
            "required": ["name", "shape"],
            "additionalProperties": False,
        },
    },
}


def _number(value):
    if type(value) not in (int, float) or not math.isfinite(value):
        raise ValueError(f"请直接填写有限数值，收到 {value!r}")
    return float(value)


def _heights(layers, height):
    sizes = []
    for layer in layers:
        if not isinstance(layer, dict):
            raise ValueError("bottom_to_top 每一层需要一份部件参数")
        if extra := set(layer) - FIELDS.keys():
            raise ValueError(f"请移除不支持的字段 {', '.join(sorted(extra))}。Z 位置由各层高度自动确定")
        shape = layer.get("shape")
        if "diameter" in layer:
            width = depth = _number(layer["diameter"])
            if shape == "box" or any(_number(layer[k]) != width for k in ("width", "depth") if k in layer):
                raise ValueError("圆形只需 diameter，盒子或椭球用 width 和 depth，二者请不要混填")
        elif shape in ("box", "sphere") and "width" in layer:
            width = _number(layer["width"])
            depth = _number(layer.get("depth", width))
        else:
            raise ValueError("圆形请提供 diameter 直径，盒子请提供 width 和 depth")
        thick = _number(layer.get("height", width if shape == "sphere" else 0))
        sizes.append([width, depth, thick])
    pending = [index for index, size in enumerate(sizes) if size[2] == 0]
    if pending:
        names = "、".join(str(layers[i].get("name") or f"第 {i + 1} 层") for i in pending)
        if height is None:
            raise ValueError(
                f"{names}缺少高度。未给定总高时，请对照原始需求为每一层填写实际的 height，必须大于 0。"
            )
        if len(pending) > 1:
            raise ValueError(f"{names}都没有高度。给定 total_height 时只能留一层的 height 为 0")
        sizes[pending[0]][2] = height - sum(s[2] for s in sizes)
    return sizes


def _material(name, layer):
    finish, color = layer.get("finish", "plain"), layer.get("color")
    if finish not in FINISHES:
        raise ValueError(
            f"{name} 的 finish 可选 {', '.join(FINISHES)}。纯色请删除 finish，改用 color 填 #RRGGBB"
        )
    metal, rough = (_number(layer[k]) if k in layer else None for k in ("metallic", "roughness"))
    if (
        color is not None
        and (not isinstance(color, str) or not re.fullmatch("#[0-9a-fA-F]{6}", color))
        or metal is not None
        and not 0 <= metal <= 1
        or rough is not None
        and not 0 <= rough <= 1
    ):
        raise ValueError(f"{name} 请使用 #RRGGBB 颜色和 0~1 的金属度、粗糙度")
    return f"mat = df.material(label, {color!r}, metallic={metal}, roughness={rough}, finish={finish!r})"


def _part(layer, size, base, scale):
    name, shape = layer.get("name"), layer.get("shape")
    if not isinstance(name, str) or not name.strip() or shape not in SHAPES:
        raise ValueError("请为每层填写名称和有效形状")
    if min(size) <= 0 or base < 0:
        raise ValueError(f"{name} 尺寸要大于零，底面高度不能为负。请核对总高与各层")
    w, d, h = [n * scale for n in size]
    x, y = [_number(layer.get(k, 0)) * scale for k in ("x", "y")]
    bevel = _number(layer.get("bevel", 0)) * scale
    count, spread = layer.get("count", 1), _number(layer.get("spread", 0)) * scale
    if type(count) is not int or not 1 <= count <= 64 or (spread > 0) != (count > 1) or spread < 0:
        raise ValueError(f"{name} 单件省略 spread，多件请填 count (2~64) 和正的分布半径 spread")
    if not 0 <= bevel <= min(w, d, h) / 2 or (bevel and shape not in {"box", "cylinder"}):
        raise ValueError(f"{name} 请检查倒角是否适用且不超过最短边的一半")
    if shape == "torus" and w <= 2 * h:
        raise ValueError(f"{name} 圆环的外径应大于管径的两倍")
    z = base * scale + h / 2
    forms = {
        "box": f"box(label, {(w, d, h)!r}, at, mat, bevel={bevel})",
        "cylinder": f"cylinder(label, {w / 2}, {h}, at, mat, bevel={bevel})",
        "cone": f"cylinder(label, {w / 2}, {h}, at, mat, bevel={bevel}, top=0)",
        "sphere": f"sphere(label, {(w / 2, d / 2, h / 2)!r}, at, mat)",
        "torus": f"torus(label, {(w - h) / 2}, {h / 2}, at, mat)",
    }
    return [
        f"label = {name!r}",
        _material(name, layer),
        f"for dx, dy, z in df.radial({count}, {spread}, {z}, offset={math.pi / count if count > 2 else 0}):",
        f"    at = ({x} + dx, {y} + dy, z)",
        "    df." + forms[shape],
    ]


def script(layers, unit="cm", height=None):
    if unit not in UNITS or not isinstance(layers, list) or not 1 <= len(layers) <= 64:
        raise ValueError("请填写 1~64 层和 mm、cm 或 m 单位")
    target = _number(height) if height is not None else None
    if target is not None and target <= 0:
        raise ValueError("total_height 必须大于零")
    sizes = _heights(layers, target)
    lines = ["import df"]
    high = 0.0
    count = 0
    for layer, size in zip(layers, sizes):
        lines.extend(_part(layer, size, high, UNITS[unit]))
        high += size[2]
        count += layer.get("count", 1)
    if count > 512:
        raise ValueError("单次最多生成 512 个部件，更大的阵列请用 blender_build 做实例")
    if target is not None and not math.isclose(high, target, rel_tol=1e-6):
        parts = " + ".join(f"{layer['name']} {size[2]:g}" for layer, size in zip(layers, sizes))
        choices = [
            f"{layer['name']} height={size[2] + target - high:g}"
            for layer, size in zip(layers, sizes)
            if size[2] + target > high
        ]
        if not choices:
            raise ValueError(
                f"总高错误。{parts} = {high:g} {unit}，应为 {target:g} {unit}。"
                "单独调整一层无法满足目标，请核对各层高度、排列方式和单位。"
            )
        hint = " 或".join(choices)
        raise ValueError(
            f"总高错误。{parts} = {high:g} {unit}，应为 {target:g} {unit}。"
            "保留用户给出的明确尺寸，只需修正一项。请对照最初需求重新调用 blender_assemble。"
            f"{hint}。水平长、宽分别用 width、depth。"
        )
    return "\n".join(lines) + "\n"


SECTION_FIELDS = {
    "name": {"type": "string", "description": "该处的外形特征，例如底、肩、腰、颈、口沿"},
    "z": {"type": "number", "minimum": 0, "description": "该截面离底面的绝对高度，从 0 开始递增"},
    "diameter": {"type": "number", "minimum": 0, "description": "该截面的外直径，椭圆时为 X 全宽"},
    "depth": {"type": "number", "minimum": 0, "description": "沿 Y 的全深，圆形省略"},
    "x": FIELDS["x"],
    "y": FIELDS["y"],
}
LOFT_PARAMS = {
    "unit": {"type": "string", "enum": list(UNITS), "description": "总高、最大直径与偏心量的单位，默认 cm"},
    "total_height": {"type": "number", "exclusiveMinimum": 0, "description": "最终成品总高度"},
    "max_diameter": {"type": "number", "exclusiveMinimum": 0, "description": "最终最宽截面的外直径"},
    "wall_mm": {
        "type": "number",
        "minimum": 0,
        "description": "单侧水平壁厚，固定用毫米。正数生成顶部开口，0 为实心",
    },
    "base_mm": {
        "type": "number",
        "minimum": 0,
        "description": "底厚，固定用毫米。默认与 wall_mm 相同，0 为贯通管",
    },
    "sections": {
        "type": "array",
        "minItems": 2,
        "maxItems": 64,
        "description": "从底部 z=0 到顶部，每个轮廓转折都要写名称和对应外径。收缩处直径比前一处小，外扩处比前一处大。内壁自动生成",
        "items": {
            "type": "object",
            "properties": SECTION_FIELDS,
            "required": ["z", "diameter"],
            "additionalProperties": False,
        },
    },
    "smooth": {"type": "boolean", "description": "默认平滑插值。false 逐段直线连接截面"},
    **{k: FIELDS[k] for k in ("color", "finish", "metallic", "roughness")},
}


def loft_script(
    name, sections, total_height, max_diameter, unit="cm", wall_mm=0, base_mm=None, smooth=True, **material
):
    if not isinstance(name, str) or not isinstance(sections, list) or not 2 <= len(sections) <= 64:
        raise ValueError("请提供作品名和 2~64 个截面")
    if unit not in UNITS or type(smooth) is not bool:
        raise ValueError("请使用 mm、cm 或 m 单位，smooth 仅允许布尔值")
    scale = UNITS[unit]
    height, widest = _number(total_height) * scale, _number(max_diameter) * scale
    wall = _number(wall_mm) / 1000
    base = _number(base_mm) / 1000 if base_mm is not None else wall
    if height <= 0 or widest <= 0 or wall < 0 or not 0 <= base < height or (base and not wall):
        raise ValueError("总高和外径必须为正数。请检查壁厚、底厚的毫米值，实心件省略 base_mm")
    rows = []
    for index, row in enumerate(sections):
        if (
            not isinstance(row, dict)
            or set(row) - SECTION_FIELDS.keys()
            or not {"z", "diameter"} <= row.keys()
        ):
            raise ValueError(f"第 {index + 1} 个截面必须有 z 和 diameter，可选 depth、x 和 y")
        width = row["diameter"]
        if "name" in row and not isinstance(row["name"], str):
            raise ValueError(f"第 {index + 1} 个截面名称应为文本")
        values = (row["z"], width, row.get("depth", width), row.get("x", 0), row.get("y", 0))
        z, width, depth, x, y = map(_number, values)
        if (not rows and z != 0) or (rows and z <= rows[-1][0]):
            raise ValueError("sections 中的 z 需要从 0 开始严格递增，最后一层对应成品顶部")
        if min(width, depth) < 0 or bool(width) != bool(depth):
            raise ValueError("外径与深度请填正数，圆截面省略 depth，实心尖端可同时为零")
        rows.append((z, width, depth, x * scale, y * scale))
    span = max(max(row[1:3]) for row in rows)
    if not span:
        raise ValueError("至少需要一个正直径的截面")
    kz, kr = height / rows[-1][0], widest / span
    rows = [(z * kz, w * kr, d * kr, x, y) for z, w, d, x, y in rows]
    if wall and any(min(row[1:3]) <= 2 * wall for row in rows):
        raise ValueError("内壁已挤到中心，请增加最小外径或减小 wall_mm，壁厚始终用毫米")
    outline, changes = [], []
    for i, (z, w, d, _, _) in enumerate(rows):
        size = f"{w * 1000:g}" if w == d else f"{w * 1000:g}×{d * 1000:g}"
        outline.append(f"{sections[i].get('name', '')}{z * 1000:g}/{size}")
        if i and w != rows[i - 1][1]:
            change = "变宽" if w > rows[i - 1][1] else "收窄"
            if not changes or changes[-1] != change:
                changes.append(change)
    summary = "截面高度/外径（mm） " + " → ".join(outline)
    summary += (
        "\n从下到上的宽度变化 " + (" → ".join(changes) or "等宽") + "。请核对是否包含要求的全部轮廓转折。"
    )
    return "\n".join(
        [
            "import df",
            f"label = {name or '截面造型'!r}",
            _material(name, material),
            f"df.loft(label, {rows!r}, mat=mat, wall={wall}, base={base}, smooth={smooth})",
            f"print('总高 {height * 1000:g} mm，最大截面直径 {widest * 1000:g} mm，水平壁厚 {wall * 1000:g} mm，底厚 {base * 1000:g} mm')",
            f"print({summary!r})",
            "",
        ]
    )
