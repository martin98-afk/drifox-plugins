"""新对话的字符场。缓存字形，每次只重算波峰与亮度，不依赖视频回调。"""

from math import ceil, cos, sin
from random import Random
from time import monotonic

from PyQt5.QtCore import QPoint, QPointF, QRect, Qt
from PyQt5.QtGui import QColor, QFontDatabase, QPainter, QPixmap, QRadialGradient, QRegion

GLYPHS = "0+ 1    · /   * "


def ink(color, opacity):
    c = QColor(color)
    c.setAlphaF(min(1.0, max(0.0, opacity)))
    return c


def tile(scale, color):
    pix = QPixmap(ceil(448 * scale), ceil(300 * scale))
    pix.setDevicePixelRatio(scale)
    pix.fill(Qt.transparent)
    rng = Random(42)
    q = QPainter(pix)
    try:
        font = QFontDatabase.systemFont(QFontDatabase.FixedFont)
        font.setPixelSize(11)
        q.setFont(font)
        q.setPen(color)
        for y in range(20):
            for x in range(64):
                char = rng.choice(GLYPHS)
                if char != " ":
                    q.drawText(QRect(x * 7, y * 15, 7, 15), Qt.AlignCenter, char)
    finally:
        q.end()
    return pix


class GlyphRipple:
    def __init__(self):
        self.key = None
        self.buffer = QPixmap()
        self.scroll_until = 0
        self.reset()

    def reset(self):
        self.start = self.now = monotonic()
        self.last_frame = 0
        self.typing_at = -10
        self.pointer = None
        self.dirty = QRegion()
        self.waves = []

    def advance(self, window, cursor, now, idle, typing, live, skin):
        if now < self.scroll_until:
            return
        if typing and now - self.typing_at > 0.55:
            self.typing_at = now
        if now - self.last_frame < (0.145 if idle else 0.05):
            return
        self.now = self.last_frame = now
        pos = window.mapFromGlobal(cursor)
        self.pointer = pos if window.rect().contains(pos) else None
        t = (now - self.start) * skin.opt["glyph_speed"] / 100
        radius = skin.opt["glyph_radius"]
        cx, cy = window.width() * 0.5, window.height() * 0.32
        center = QPoint(round(cx + sin(t * 0.72) * cx * 0.48), round(cy + cos(t * 0.91) * cy * 0.38))
        self.waves = [(center, radius + 42, t * 0.52, 0.62)]
        if self.pointer is not None:
            self.waves.append((pos, radius, t * 0.85, 1.0))
        age = now - self.typing_at
        if 0 <= age < 1.38 and skin.input and skin.input.isVisible():
            origin = window.mapFromGlobal(skin.input.mapToGlobal(QPoint(skin.input.width() // 3, 0)))
            self.waves.append((origin, radius + 32, age * 0.95, 1 - age / 1.38))

        dirty = QRegion()
        for pt, r, _, _ in self.waves:
            dirty |= QRegion(QRect(pt.x() - r, pt.y() - r, r * 2, r * 2))
        # 旧波峰也必须擦除。视频有新帧时直接合并进它的绘制。
        if not live:
            window.update(self.dirty | dirty)
        self.dirty = dirty

    def paint(self, painter, w, skin):
        gain = skin.opt["glyph_strength"] / 100
        if not gain:
            return
        scale = min(2.0, w.devicePixelRatioF())
        key = (scale, skin.fg.rgba())
        if key != self.key:
            self.grid = tile(scale, skin.fg)
            self.key = key
        painter.save()
        painter.setOpacity(gain * (0.16 if skin.light else 0.12))
        painter.drawTiledPixmap(w.rect(), self.grid)
        painter.restore()
        if skin.opt["motion"]:
            peak = QColor("#183384" if skin.light else "#e2faff")
            for pt, r, phase, level in self.waves:
                self.wave(painter, w, pt, r, phase, gain * level, skin.accent, peak)

    def wave(self, p, w, center, radius, phase, gain, accent, peak):
        # 仅在波纹包围盒内用字形做透明度蒙版，不盖住原壁纸。
        area = QRect(center.x() - radius, center.y() - radius, 2 * radius, 2 * radius).intersected(w.rect())
        if area.isEmpty() or gain <= 0:
            return
        scale = self.key[0]
        if self.buffer.isNull() or self.buffer.devicePixelRatio() != scale:
            self.buffer = QPixmap(ceil(560 * scale), ceil(560 * scale))
            self.buffer.setDevicePixelRatio(scale)
        local = QRect(QPoint(), area.size())
        q = QPainter(self.buffer)
        try:
            q.setCompositionMode(QPainter.CompositionMode_Source)
            q.fillRect(local, Qt.transparent)
            q.setCompositionMode(QPainter.CompositionMode_SourceOver)
            q.drawTiledPixmap(local, self.grid, area.topLeft())
            q.setCompositionMode(QPainter.CompositionMode_SourceIn)
            brush = QRadialGradient(QPointF(center - area.topLeft()), radius)
            for i in range(33):
                r = i / 32
                crest = (0.5 + 0.5 * cos((r * 2.35 - phase) * 6.283185)) ** 3
                opacity = (0.21 + crest * 0.97) * (1 - r * r)
                brush.setColorAt(r, ink(peak if crest > 0.8 else accent, opacity))
            q.fillRect(local, brush)
        finally:
            q.end()
        p.save()
        p.setOpacity(min(1, gain))
        p.setClipRect(area, Qt.IntersectClip)
        p.drawPixmap(area.topLeft(), self.buffer)
        p.restore()
