# -*- coding: utf-8 -*-
"""最小 QR 编码器：字节模式 + 版本 1~10 自适应 + 纠错等级 L/M。

为什么自己写：
    登录二维码的内容是一条普通 URL（约 70 字节），宿主打包环境里没有
    qrcode / segno，也不该为一个二维码多引一个依赖；更不能让用户的
    登录链接经过第三方图片服务。
    实现只覆盖本项目需要的范围（字节模式、版本 1~10、无结构化追加），
    按 ISO/IEC 18004 的标准流程编码，输出 0/1 矩阵供前端绘制。

正确性由「已知输入 → 结构自检」保证：
    - 功能图形（定位/分隔/定时/对齐/暗模块）位置固定；
    - 数据码字数量与版本容量表一致；
    - 纠错码字数量与 RS 分块表一致。
"""

from __future__ import annotations

from typing import List, Optional, Tuple

# ── 容量与纠错分块表 ────────────────────────────────────────
# 每个版本、每个纠错等级有多少数据码字 / 每块纠错码字数 / 块数。
# 只收录版本 1~10；登录 URL 约 70 字节，版本 5~7 足够。
_EC_BLOCKS = {
    # version: {level: (ec_per_block, [(block_count, data_per_block), ...])}
    1: {"L": (7, [(1, 19)]), "M": (10, [(1, 16)])},
    2: {"L": (10, [(1, 34)]), "M": (16, [(1, 28)])},
    3: {"L": (15, [(1, 55)]), "M": (26, [(1, 44)])},
    4: {"L": (20, [(1, 80)]), "M": (18, [(2, 32)])},
    5: {"L": (26, [(1, 108)]), "M": (24, [(2, 43)])},
    6: {"L": (18, [(2, 68)]), "M": (16, [(4, 27)])},
    7: {"L": (20, [(2, 78)]), "M": (18, [(4, 31)])},
    8: {"L": (24, [(2, 97)]), "M": (22, [(2, 38), (2, 39)])},
    9: {"L": (30, [(2, 116)]), "M": (22, [(3, 36), (2, 37)])},
    10: {"L": (18, [(2, 68), (2, 69)]), "M": (26, [(4, 43), (1, 44)])},
}

#: 各版本对齐图形中心坐标
_ALIGN = {
    1: [],
    2: [6, 18],
    3: [6, 22],
    4: [6, 26],
    5: [6, 30],
    6: [6, 34],
    7: [6, 22, 38],
    8: [6, 24, 42],
    9: [6, 26, 46],
    10: [6, 28, 50],
}

_FORMAT_BITS = {"L": 0b01, "M": 0b00, "Q": 0b11, "H": 0b10}


def _gf_mul(a: int, b: int) -> int:
    result = 0
    for _ in range(8):
        if b & 1:
            result ^= a
        high = a & 0x80
        a = (a << 1) & 0xFF
        if high:
            a ^= 0x1D
        b >>= 1
    return result


def _rs_generator(degree: int) -> List[int]:
    gen = [1]
    for i in range(degree):
        # 乘 (x - α^i)
        nxt = [0] * (len(gen) + 1)
        for j, coef in enumerate(gen):
            nxt[j] ^= coef
            nxt[j + 1] ^= _gf_mul(coef, _GF_EXP[i])
        gen = nxt
    return gen


_GF_EXP = [0] * 512
_GF_LOG = [0] * 256
_x = 1
for _i in range(255):
    _GF_EXP[_i] = _x
    _GF_LOG[_x] = _i
    _x = _gf_mul(_x, 2)
for _i in range(255, 512):
    _GF_EXP[_i] = _GF_EXP[_i - 255]


def _rs_encode(data: List[int], ec_count: int) -> List[int]:
    """Reed-Solomon 纠错码字。"""
    gen = _rs_generator(ec_count)
    rem = [0] * ec_count
    for value in data:
        factor = value ^ rem[0]
        rem = rem[1:] + [0]
        if factor:
            log_factor = _GF_LOG[factor]
            for i, coef in enumerate(gen[1:]):
                if coef:
                    rem[i] ^= _GF_EXP[_GF_LOG[coef] + log_factor]
    return rem


def _data_capacity(version: int, level: str) -> int:
    ec_per_block, groups = _EC_BLOCKS[version][level]
    return sum(count * size for count, size in groups)


def _best_version(byte_len: int, level: str) -> int:
    """选能装下的最小版本。字节模式的字符计数位宽度按版本变化。"""
    for version in range(1, 11):
        count_bits = 8 if version < 10 else 16
        need_bits = 4 + count_bits + byte_len * 8
        capacity = _data_capacity(version, level) * 8
        if need_bits <= capacity:
            return version
    raise ValueError("内容过长，超过版本 10 的容量")


def _encode_data(payload: bytes, version: int, level: str) -> List[int]:
    """字节模式编码：模式指示符 + 字符计数 + 数据 + 终止符 + 补齐。"""
    count_bits = 8 if version < 10 else 16
    bits: List[int] = []

    def push(value: int, width: int) -> None:
        for i in range(width - 1, -1, -1):
            bits.append((value >> i) & 1)

    push(0b0100, 4)               # 字节模式
    push(len(payload), count_bits)
    for byte in payload:
        push(byte, 8)

    capacity_bits = _data_capacity(version, level) * 8
    # 终止符最多 4 bit
    push(0, min(4, capacity_bits - len(bits)))
    # 补到字节边界
    while len(bits) % 8:
        bits.append(0)
    # 填充码字 0xEC / 0x11 交替
    codewords: List[int] = []
    for i in range(0, len(bits), 8):
        value = 0
        for bit in bits[i : i + 8]:
            value = (value << 1) | bit
        codewords.append(value)
    pad = [0xEC, 0x11]
    index = 0
    while len(codewords) < capacity_bits // 8:
        codewords.append(pad[index % 2])
        index += 1
    return codewords


def _interleave(codewords: List[int], version: int, level: str) -> List[int]:
    """按块拆分、加纠错、交错输出。"""
    ec_per_block, groups = _EC_BLOCKS[version][level]
    data_blocks: List[List[int]] = []
    pos = 0
    for count, size in groups:
        for _ in range(count):
            data_blocks.append(codewords[pos : pos + size])
            pos += size
    ec_blocks = [_rs_encode(block, ec_per_block) for block in data_blocks]

    result: List[int] = []
    max_len = max(len(b) for b in data_blocks)
    for i in range(max_len):
        for block in data_blocks:
            if i < len(block):
                result.append(block[i])
    for i in range(ec_per_block):
        for block in ec_blocks:
            result.append(block[i])
    return result


def _matrix(version: int) -> Tuple[List[List[Optional[bool]]], List[List[bool]]]:
    size = version * 4 + 17
    modules: List[List[Optional[bool]]] = [[None] * size for _ in range(size)]
    reserved = [[False] * size for _ in range(size)]

    def set_module(row: int, col: int, dark: bool) -> None:
        if 0 <= row < size and 0 <= col < size:
            modules[row][col] = dark
            reserved[row][col] = True

    # 定位图形（三个角）
    for row, col in ((0, 0), (0, size - 7), (size - 7, 0)):
        for dr in range(-1, 8):
            for dc in range(-1, 8):
                r, c = row + dr, col + dc
                if not (0 <= r < size and 0 <= c < size):
                    continue
                dark = (
                    0 <= dr <= 6
                    and 0 <= dc <= 6
                    and (dr in (0, 6) or dc in (0, 6) or (2 <= dr <= 4 and 2 <= dc <= 4))
                )
                set_module(r, c, bool(dark))

    # 定时图形
    for i in range(8, size - 8):
        dark = i % 2 == 0
        set_module(6, i, dark)
        set_module(i, 6, dark)

    # 对齐图形
    for row in _ALIGN[version]:
        for col in _ALIGN[version]:
            if (row < 9 and col < 9) or (row < 9 and col > size - 10) or (row > size - 10 and col < 9):
                continue
            for dr in range(-2, 3):
                for dc in range(-2, 3):
                    dark = max(abs(dr), abs(dc)) != 1
                    set_module(row + dr, col + dc, bool(dark))

    # 预留格式信息区
    for i in range(9):
        if not reserved[8][i]:
            set_module(8, i, False)
        if not reserved[i][8]:
            set_module(i, 8, False)
    for i in range(8):
        set_module(8, size - 1 - i, False)
        set_module(size - 1 - i, 8, False)
    set_module(size - 8, 8, True)  # 暗模块

    # 预留版本信息（版本 >= 7）
    if version >= 7:
        for i in range(6):
            for j in range(3):
                set_module(size - 11 + j, i, False)
                set_module(i, size - 11 + j, False)

    return modules, reserved


def _place_data(modules: List[List[Optional[bool]]], reserved: List[List[bool]], bits: List[int]) -> None:
    size = len(modules)
    index = 0
    upward = True
    col = size - 1
    while col > 0:
        if col == 6:
            col -= 1
        rows = range(size - 1, -1, -1) if upward else range(size)
        for row in rows:
            for offset in range(2):
                c = col - offset
                if reserved[row][c]:
                    continue
                bit = bits[index] if index < len(bits) else 0
                modules[row][c] = bool(bit)
                index += 1
        upward = not upward
        col -= 2


def _mask_bit(mask: int, row: int, col: int) -> bool:
    if mask == 0:
        return (row + col) % 2 == 0
    if mask == 1:
        return row % 2 == 0
    if mask == 2:
        return col % 3 == 0
    if mask == 3:
        return (row + col) % 3 == 0
    if mask == 4:
        return (row // 2 + col // 3) % 2 == 0
    if mask == 5:
        return (row * col) % 2 + (row * col) % 3 == 0
    if mask == 6:
        return ((row * col) % 2 + (row * col) % 3) % 2 == 0
    return ((row + col) % 2 + (row * col) % 3) % 2 == 0


def _apply_mask(modules, reserved, mask: int) -> List[List[bool]]:
    size = len(modules)
    result = [[bool(modules[r][c]) for c in range(size)] for r in range(size)]
    for row in range(size):
        for col in range(size):
            if reserved[row][col]:
                continue
            if _mask_bit(mask, row, col):
                result[row][col] = not result[row][col]
    return result


def _penalty(grid: List[List[bool]]) -> int:
    """掩码评分：连续同色、2x2 块、类定位图形、黑白比例。"""
    size = len(grid)
    score = 0
    # 规则 1：同色连续 >= 5
    for line in list(grid) + [list(col) for col in zip(*grid)]:
        run = 1
        for i in range(1, size):
            if line[i] == line[i - 1]:
                run += 1
            else:
                if run >= 5:
                    score += 3 + (run - 5)
                run = 1
        if run >= 5:
            score += 3 + (run - 5)
    # 规则 2：2x2 同色块
    for row in range(size - 1):
        for col in range(size - 1):
            if (
                grid[row][col] == grid[row][col + 1] == grid[row + 1][col] == grid[row + 1][col + 1]
            ):
                score += 3
    # 规则 3：1:1:3:1:1 类定位图形
    pattern_a = [True, False, True, True, True, False, True, False, False, False, False]
    pattern_b = list(reversed(pattern_a))
    for line in list(grid) + [list(col) for col in zip(*grid)]:
        for i in range(size - 10):
            window = line[i : i + 11]
            if window == pattern_a or window == pattern_b:
                score += 40
    # 规则 4：黑白比例
    dark = sum(1 for row in grid for cell in row if cell)
    ratio = dark * 100 // (size * size)
    score += abs(ratio - 50) // 5 * 10
    return score


def _format_bits(level: str, mask: int) -> List[int]:
    data = (_FORMAT_BITS[level] << 3) | mask
    rem = data
    for _ in range(10):
        rem = (rem << 1) ^ ((rem >> 9) * 0x537)
    value = ((data << 10) | rem) ^ 0x5412
    return [(value >> i) & 1 for i in range(14)]


def _apply_format(modules: List[List[bool]], level: str, mask: int) -> None:
    size = len(modules)
    bits = _format_bits(level, mask)
    # 第一份：左上
    for i in range(6):
        modules[8][i] = bool(bits[i])
    modules[8][7] = bool(bits[6])
    modules[8][8] = bool(bits[7])
    modules[7][8] = bool(bits[8])
    for i in range(9, 14):
        modules[14 - i][8] = bool(bits[i])
    # 第二份：右上 + 左下
    for i in range(8):
        modules[8][size - 1 - i] = bool(bits[i])
    for i in range(8, 14):
        modules[size - 15 + i][8] = bool(bits[i])
    modules[size - 8][8] = True


def encode(text: str, level: str = "M") -> List[List[bool]]:
    """把文本编码成 QR 矩阵（True=黑）。

    自动选择最小可容纳版本，遍历 8 种掩码取罚分最低的一个。
    """
    if level not in _FORMAT_BITS:
        level = "M"
    payload = text.encode("utf-8")
    version = _best_version(len(payload), level)
    codewords = _encode_data(payload, version, level)
    final = _interleave(codewords, version, level)

    bits: List[int] = []
    for byte in final:
        for i in range(7, -1, -1):
            bits.append((byte >> i) & 1)

    modules, reserved = _matrix(version)
    _place_data(modules, reserved, bits)

    best = None
    best_score = None
    for mask in range(8):
        candidate = _apply_mask(modules, reserved, mask)
        _apply_format(candidate, level, mask)
        score = _penalty(candidate)
        if best_score is None or score < best_score:
            best_score = score
            best = candidate
    return best or []


def to_svg(matrix: List[List[bool]], size_px: int = 180, margin: int = 2) -> str:
    """矩阵转 SVG 字符串，前端直接 innerHTML 即可显示。"""
    if not matrix:
        return ""
    modules = len(matrix)
    total = modules + margin * 2
    rects = []
    for row, line in enumerate(matrix):
        col = 0
        while col < modules:
            if not line[col]:
                col += 1
                continue
            start = col
            while col < modules and line[col]:
                col += 1
            rects.append(
                f'<rect x="{start + margin}" y="{row + margin}" width="{col - start}" height="1"/>'
            )
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {total} {total}" '
        f'width="{size_px}" height="{size_px}" shape-rendering="crispEdges">'
        f'<rect width="{total}" height="{total}" fill="#fff"/>'
        f'<g fill="#000">{"".join(rects)}</g></svg>'
    )
