"""把从下往上的尺寸表转换为可复用的造型代码。只接受几何参数，不执行输入表达式。"""

import math
import re

UNITS = {"mm": 0.001, "cm": 0.01, "m": 1.0}
SHAPES = ("box", "cylinder", "cone", "sphere", "torus")
FINISHES = ("plain", "walnut", "oak", "marble", "linen", "brushed", "metallic", "glass", "glaze")
HOLE_FIELDS = {
    "diameter": {"type": "number", "exclusiveMinimum": 0, "description": "孔直径"},
    "x": {"type": "number", "description": "孔中心相对本件中心的 X 偏移，默认 0"},
    "y": {"type": "number", "description": "孔中心相对本件中心的 Y 偏移，默认 0"},
    "corner_inset": {
        "type": "number",
        "exclusiveMinimum": 0,
        "description": "板件四角孔心距边距离，只填一组，省略 x、y",
    },
    "blind_depth": {"type": "number", "exclusiveMinimum": 0, "description": "盲孔从顶面向下的深度，通孔省略"},
}
FIELDS = {
    "name": {"type": "string", "description": "部件名"},
    "shape": {"type": "string", "enum": list(SHAPES)},
    "diameter": {
        "type": "number",
        "exclusiveMinimum": 0,
        "description": "圆柱、锥、球、环的外直径",
    },
    "width": {
        "type": "number",
        "exclusiveMinimum": 0,
        "description": "盒子或椭球的长度（沿 X）",
    },
    "depth": {
        "type": "number",
        "exclusiveMinimum": 0,
        "description": "盒子或椭球的宽度（沿 Y），默认同 width",
    },
    "height": {
        "type": "number",
        "minimum": 0,
        "description": "本层厚度，球体默认等于直径。总高已知时待推算层填 0",
    },
    "color": {"type": "string", "description": "#RRGGBB，指定颜色时必填，含金属"},
    "finish": {
        "type": "string",
        "enum": list(FINISHES),
        "description": "胡桃木 walnut、橡木 oak、大理石 marble、亚麻 linen、拉丝金属 brushed、光面金属 metallic、玻璃 glass、釉面 glaze。纯色省略",
    },
    "metallic": {"type": "number", "minimum": 0, "maximum": 1},
    "roughness": {"type": "number", "minimum": 0, "maximum": 1},
    "bevel": {"type": "number", "minimum": 0, "description": "盒子或圆柱倒角宽度"},
    "count": {"type": "integer", "minimum": 1, "maximum": 64, "description": "水平圆周等距摆放件数，默认 1"},
    "spread": {"type": "number", "minimum": 0, "description": "多件时各中心到圆心的距离"},
    "x": {"type": "number", "description": "相对中心的 X 偏移，居中省略"},
    "y": {"type": "number", "description": "相对中心的 Y 偏移，居中省略"},
    "z": {"type": "number", "minimum": 0, "description": "校验底面高度，自动叠放时省略"},
    "holes": {
        "type": "array",
        "maxItems": 64,
        "description": "本件沿 Z 钻孔，通孔填直径和位置。孔不单独成层",
        "items": {
            "type": "object",
            "properties": HOLE_FIELDS,
            "required": ["diameter"],
            "additionalProperties": False,
        },
    },
}

PARAMS = {
    "unit": {"type": "string", "enum": list(UNITS), "description": "所有尺寸使用的单位，默认 cm"},
    "total_height": {
        "type": "number",
        "exclusiveMinimum": 0,
        "description": "仅当用户指定总高时填写，待推算层高度填 0",
    },
    "bottom_to_top": {
        "type": "array",
        "minItems": 1,
        "maxItems": 64,
        "description": "按空间顺序从下往上，第一层触地（脚、底盘），最后一层在顶部（桌面、屋顶）",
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
            raise ValueError(
                f"请移除不支持的字段 {', '.join(sorted(extra))}。居中摆放请删除 x、y、z，"
                "原点在底面中心，Z 位置由各层高度自动确定"
            )
        shape = layer.get("shape")
        holes = layer.get("holes")
        if (
            shape != "box"
            and isinstance(holes, list)
            and any(isinstance(spec, dict) and "corner_inset" in spec for spec in holes)
        ):
            raise ValueError(
                "四角孔请将 holes 移到板件（shape=box）内，原样保留 diameter 和 corner_inset。"
                "删除单独的孔层，不要展开成多个坐标。只加工一块矩形板时 bottom_to_top 只有一项"
            )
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
            if any(row.get("holes") for row in layers):
                raise ValueError(
                    f"{names}缺少高度。holes 已在所属部件加工孔位，请删除额外的孔层。"
                    "四角等距孔只需一组 diameter 和 corner_inset，其他实体仍需正的 height"
                )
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


def _holes(layer, size):
    """在部件局部坐标中解析孔位，避免把孔心距边缘的距离误作中心偏移量。"""
    holes = layer.get("holes", [])
    name = layer["name"]
    if not isinstance(holes, list) or len(holes) > 64:
        raise ValueError(f"{name} 的 holes 请填数组，每件最多 64 孔")
    if holes and layer["shape"] not in {"box", "cylinder"}:
        raise ValueError(f"{name} 只有盒子和圆柱可用 holes，异形件请用 blender_build 的 df.hole")
    w, d, h = size
    result = []
    for spec in holes:
        if not isinstance(spec, dict) or set(spec) - HOLE_FIELDS.keys() or "diameter" not in spec:
            raise ValueError(f"{name} 每个孔需 diameter，位置用 x、y 或 corner_inset，盲孔加 blind_depth")
        r = _number(spec["diameter"]) / 2
        depth = _number(spec["blind_depth"]) if "blind_depth" in spec else None
        if r <= 0 or (depth is not None and not 0 < depth < h):
            raise ValueError(f"{name} 孔径须为正，盲孔深度须在 0 和厚度 {h:g} 之间。通孔省略 blind_depth")
        if "corner_inset" in spec:
            inset = _number(spec["corner_inset"])
            if layer["shape"] != "box" or "x" in spec or "y" in spec or not 0 < inset < min(w, d) / 2:
                raise ValueError(f"{name} 的 corner_inset 仅用于矩形四角，须小于短边一半且不同时指定 x、y")
            points = [(a * (w / 2 - inset), b * (d / 2 - inset)) for a in (-1, 1) for b in (-1, 1)]
        else:
            points = [(_number(spec.get("x", 0)), _number(spec.get("y", 0)))]
        for x, y in points:
            clearance = min(w / 2 - abs(x), d / 2 - abs(y))
            if layer["shape"] == "cylinder":
                # 圆柱截面是内接 64 边形，按内切圆估计安全余量。
                clearance = w / 2 * math.cos(math.pi / 64) - math.hypot(x, y)
            if clearance <= r + layer.get("bevel", 0):
                hint = (
                    f"孔心从板中心 (0,0) 起算。若从左下角标注，请将每个 x 减 {w / 2:g}、y 减 {d / 2:g}。"
                    "四角等距孔可只写一组 diameter 和 corner_inset，省略 x、y"
                    if layer["shape"] == "box"
                    else "圆孔中心按圆盘中心偏移，请减小偏移或检查直径、倒角"
                )
                raise ValueError(f"{name} 的孔 ({x:g}, {y:g}) 越出或接触边界、倒角。{hint}")
            if any(math.hypot(x - u, y - v) <= r + radius for u, v, radius, _ in result):
                raise ValueError(f"{name} 的孔位相切或重叠。四角等距孔只填一组 corner_inset")
            if len(result) >= 64:
                raise ValueError(f"{name} 每件最多 64 孔")
            result.append((x, y, r, depth))
    return result


def _part(layer, size, base, scale):
    name, shape = layer.get("name"), layer.get("shape")
    if not isinstance(name, str) or not name.strip() or shape not in SHAPES:
        raise ValueError("请为每层填写名称和有效形状")
    if min(size) <= 0 or base < 0:
        raise ValueError(f"{name} 尺寸要大于零，底面高度不能为负。请核对总高与各层")
    if "z" in layer and not math.isclose(_number(layer["z"]), base, abs_tol=1e-8, rel_tol=1e-6):
        raise ValueError(
            f"{name} 的底面实际在 z={base:g}。居中摆放请删除 x、y、z，Z 位置由下方各层的高度自动确定。"
            "要开孔请在被加工的盒子或圆柱上填 holes，删除多余的孔层。切槽、斜孔或重叠时用 blender_build"
        )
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
    holes = _holes(layer, size)
    lines = [
        f"label = {name!r}",
        _material(name, layer),
        f"for dx, dy, z in df.radial({count}, {spread}, {z}, offset={math.pi / count if count > 2 else 0}):",
        f"    at = ({x} + dx, {y} + dy, z)",
        "    part = df." + forms[shape],
    ]
    top = (base + size[2]) * scale
    for dx, dy, radius, depth in holes:
        low = top - depth * scale if depth else base * scale - h * 0.1
        lines.extend(
            [
                f"    x, y = at[0] + {dx * scale}, at[1] + {dy * scale}",
                f"    df.hole(part, (x, y, {low}), (x, y, {top + h * 0.1}), {radius * scale})",
            ]
        )
    if holes:
        lines.append(
            f"print(label, '每件 {len(holes)} 个孔，孔心相对偏移 X、Y、半径、盲孔深度（None 为通孔）', {holes!r})"
        )
    return lines, count * (1 + len(holes))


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
        part, amount = _part(layer, size, high, UNITS[unit])
        lines.extend(part)
        if layer.get("x") or layer.get("y"):
            note = (
                f"请核对偏心摆放。{layer['name']} 相对中心偏移 X={layer.get('x', 0)} {unit}、"
                f"Y={layer.get('y', 0)} {unit}。若要求居中，请移除 x、y 后重新装配。"
            )
            lines.append(f"print({note!r})")
        high += size[2]
        count += amount
        if count > 512:
            raise ValueError("单次最多生成 512 个部件（含钻孔用的圆柱），更大的阵列请用 blender_build 做实例")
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
        hint = " 或 ".join(choices)
        fixed = "，".join(
            f"{layer['name']} {key}={layer[key]:g}"
            for layer in layers
            for key in ("diameter", "width", "depth")
            if key in layer
        )
        raise ValueError(
            f"总高错误。{parts} = {high:g} {unit}，应为 {target:g} {unit}。"
            "只修改用户未指定的那一层的 height，其他参数原样保留。"
            f"可选修正为 {hint}。保持 {fixed}。请对照最初需求重新调用 blender_assemble。"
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
