"""沿水平截面放样。外廓只在控制截面之间插值，保证直径不越过相邻给定值。"""

import math


def _slopes(z, values):
    """单调分段三次插值。在极值处切线水平，平直段不会鼓包。"""
    step = [b - a for a, b in zip(z, z[1:])]
    delta = [(b - a) / h for a, b, h in zip(values, values[1:], step)]
    slopes = [delta[0]]
    for i, (a, b) in enumerate(zip(delta, delta[1:])):
        if a * b <= 0:
            slopes.append(0)
        else:
            p, q = 2 * step[i + 1] + step[i], step[i + 1] + 2 * step[i]
            slopes.append((p + q) / (p / a + q / b))
    return slopes + [delta[-1]]


def _sample(rows, smooth, floor):
    z = [row[0] for row in rows]
    slopes = [_slopes(z, values) for values in list(zip(*rows))[1:]]
    rings = []
    for i, (start, end) in enumerate(zip(rows, rows[1:])):
        h = end[0] - start[0]
        rings.append(start)
        levels = [start[0] + h * j / 8 for j in range(1, 8)] if smooth else []
        if start[0] < floor < end[0]:
            levels = [v for v in levels if not math.isclose(v, floor, rel_tol=1e-6)]
            levels.append(floor)
        for level in sorted(levels):
            t = (level - start[0]) / h
            section = [level]
            for a, b, m in zip(start[1:], end[1:], slopes):
                if smooth:
                    v = a + (b - a) * t * t * (3 - 2 * t)
                    v += h * t * (1 - t) * ((1 - t) * m[i] - t * m[i + 1])
                else:
                    v = a + t * (b - a)
                section.append(v)
            rings.append(section)
    return rings + [rows[-1]]


def _section(row):
    if len(row) not in (2, 3, 5) or not all(math.isfinite(v) for v in row):
        raise ValueError("截面请按 (z, 外径)、(z, X 全宽, Y 全深) 或追加中心 x、y 的顺序填写")
    z, width = row[:2]
    depth = row[2] if len(row) > 2 else width
    x, y = row[3:] if len(row) == 5 else (0, 0)
    if min(width, depth) < 0 or bool(width) != bool(depth):
        raise ValueError("截面的两个直径须同时大于零，实心尖端可同时为零")
    return z, width / 2, depth / 2, x, y


def geometry(sections, wall=0, base=None, smooth=True, segments=96):
    """底部 Z 为 0。wall 指同高截面两主轴的单侧内缩量，base 为底厚。"""
    rows = [_section(s) for s in sections]
    if len(rows) < 2 or rows[0][0] != 0 or any(a[0] >= b[0] for a, b in zip(rows, rows[1:])):
        raise ValueError("请至少提供两个截面，z 从 0 开始并严格递增")
    base = wall if base is None else base
    if not 0 <= base < rows[-1][0] or wall < 0 or (base and not wall):
        raise ValueError("底厚 base 需要小于总高。空心请给正的 wall，实心请省略 base")
    if segments < 3 or not any(row[1] for row in rows):
        raise ValueError("放样至少需要三段圆周和一个有宽度的截面")
    if any(not row[1] for row in rows[1:-1]) or (wall and any(min(row[1:3]) <= wall for row in rows)):
        raise ValueError("内部截面不能收成点，空心截面的两个外径都必须超过 wall 的两倍")
    # 归一化后的控制高度与用户输入的底厚可能只差浮点尾数，不能重复造环。
    base = next((r[0] for r in rows[1:-1] if math.isclose(r[0], base, rel_tol=1e-7)), base)
    rings = _sample(rows, smooth, base)
    verts, faces, flat = [], [], []
    angles = [(math.cos(i * math.tau / segments), math.sin(i * math.tau / segments)) for i in range(segments)]

    def ring(row, inset=0):
        z, a, b, x, y = row
        first = len(verts)
        if a == 0:
            verts.append((x, y, z))
            return [first] * segments
        verts.extend((x + (a - inset) * u, y + (b - inset) * v, z) for u, v in angles)
        return range(first, first + segments)

    def bridge(lower, upper, planar=False):
        for i in range(segments):
            j = (i + 1) % segments
            if planar:
                flat.append(len(faces))
            faces.append(tuple(dict.fromkeys((lower[i], lower[j], upper[j], upper[i]))))

    def cap(indices, down=False):
        if indices[0] != indices[1]:
            flat.append(len(faces))
            faces.append(tuple(reversed(indices) if down else indices))

    first = last = ring(rings[0])
    for row in rings[1:]:
        current = ring(row)
        bridge(last, current)
        last = current
    if not wall:
        cap(first, down=True)
        cap(last)
    else:
        for index, row in enumerate(reversed(rings)):
            if row[0] < base:
                break
            current = ring(row, wall)
            bridge(last, current, planar=index == 0)
            last = current
        if base:
            cap(first, down=True)
            cap(last)
        else:
            bridge(last, first, planar=True)
    return verts, faces, flat
