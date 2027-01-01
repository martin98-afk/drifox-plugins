"""Qt 原控件表面绘制。背景与折射采样共用窗口坐标，不截取窗口内容。"""

import math
from time import monotonic

from PyQt5.QtCore import QPoint, QPointF, QRectF, Qt
from PyQt5.QtGui import (
    QColor,
    QFont,
    QImage,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QRadialGradient,
    QConicalGradient,
)

# Codex Prism native-theme.js, GPL-3.0-only
PALETTES = [
    ("#0e0e11", "#f1f2f5", "#76bdea"),
    ("#141413", "#f5f0e6", "#efb77b"),
    ("#f4f7fb", "#192237", "#2c6ac6"),
    ("#f6f4ee", "#28211c", "#ae5529"),
]


def alpha(color, opacity):
    c = QColor(color)
    c.setAlphaF(max(0, min(1, opacity)))
    return c


def paint_image(p, w, root, image, zoom=1, dy=0):
    if image.isNull():
        return
    origin = w.mapTo(root, QPoint())
    scale = max(root.width() / image.width(), root.height() / image.height()) * zoom
    rect = QRectF(
        (root.width() - image.width() * scale) / 2 - origin.x(),
        (root.height() - image.height() * scale) / 2 - origin.y() + dy,
        image.width() * scale,
        image.height() * scale,
    )
    p.drawImage(rect, image)


class Glass:
    def colors(self):
        opt = self.opt
        i = opt["light" if self.light else "dark"]
        self.bg, self.fg, self.accent = map(QColor, PALETTES[i])
        if opt["accent"] == "auto" and self.wall.hue is not None:
            self.accent = QColor.fromHsv(self.wall.hue, 190 if self.light else 118, 130 if self.light else 250)
        elif opt["accent"].startswith("#"):
            self.accent = QColor(opt["accent"])

    def ripple(self, p, w):
        # 稳定的字符网格单次栅格化，指针附近只刷新小块。
        key = (w.size(), self.light)
        if self.grid_key != key:
            grid = QImage(w.size(), QImage.Format_ARGB32_Premultiplied)
            grid.fill(Qt.transparent)
            q = QPainter(grid)
            f = QFont("Menlo")
            f.setPixelSize(10)
            q.setFont(f)
            q.setPen(alpha(self.fg, 0.085))
            for y in range(15, w.height(), 15):
                line = "".join(
                    "0+ 1    · /   * "[((x * 331 + y * 79) ^ (x * y * 17 >> 4)) % 16] for x in range(w.width() // 6)
                )
                q.drawText(0, y, line)
            q.end()
            self.grid_key = key
            self.grid = grid
        p.drawImage(0, 0, self.grid)
        if not self.opt["motion"]:
            return
        pt = w.mapFromGlobal(self.cursor)
        if not w.rect().contains(pt):
            return
        t = monotonic() * 4
        p.setPen(alpha(self.accent, 0.66))
        f = QFont("Menlo")
        f.setPixelSize(10)
        p.setFont(f)
        for x in range(pt.x() // 7 - 18, pt.x() // 7 + 19):
            for y in range(pt.y() // 15 - 8, pt.y() // 15 + 9):
                r = math.hypot(x * 7 - pt.x(), y * 15 - pt.y())
                if r < 125 and math.sin(r * 0.09 - t) > 0.12:
                    p.setOpacity((1 - r / 125) * 0.85)
                    p.drawText(x * 7, y * 15, "01+·/"[(x * y + int(t)) % 5])
        p.setOpacity(1)

    def paint(self, w, kind):
        if kind == "send" and (
            getattr(w, "is_stop_mode", lambda: True)() or getattr(w, "_before_save_tip", None) is not None
        ):
            return False
        if kind == "clear":
            return True
        p = QPainter(w)
        try:
            p.setRenderHint(QPainter.Antialiasing)
            p.setRenderHint(QPainter.SmoothPixmapTransform)
            if kind == "send":
                q = QPointF(w.width() * 0.5, w.height() * 0.5)
                ready = getattr(w, "_send_enabled", False)
                p.setPen(Qt.NoPen)
                p.setBrush(alpha(self.accent, 1 if ready else 0.35))
                p.drawEllipse(q, 16, 16)
                ink = "#0c1724" if self.accent.lightness() > 158 and ready else "#ffffff"
                p.setPen(QPen(QColor(ink), 1.9, Qt.SolidLine, Qt.RoundCap))
                for end in (QPointF(-5, 0), QPointF(5, 0), QPointF(0, 6)):
                    p.drawLine(q - QPointF(0, 5), q + end)
            elif kind in ("base", "side", "chat", "work"):
                self.panel(p, w, kind)
            else:
                self.glass(p, w, kind)
        finally:
            p.end()
        return True

    def panel(self, p, w, kind):
        o = self.opt
        rect = w.rect()
        p.fillRect(rect, self.bg)
        if kind != "base":
            image = self.wall.image
            if o["blur"] and not image.isNull():
                if self.blur_key != (image.cacheKey(), o["blur"]):
                    self.blur_key = (image.cacheKey(), o["blur"])
                    self.blurred = image.scaledToWidth(max(32, 600 // o["blur"]), Qt.SmoothTransformation)
                image = self.blurred
            paint_image(p, w, self.root, image)
            opacity = o["shade"] / 100
            if self.light:
                opacity = 0.54 + 0.46 * opacity
            p.fillRect(rect, alpha(self.bg, opacity))
        if kind == "chat":
            p.fillRect(rect, alpha(self.bg, o["veil"] / 100))
            if self.welcome and o["ripple"]:
                self.ripple(p, w)
            g = QLinearGradient(0, 0, 0, 65)
            g.setColorAt(0, alpha(self.bg, 0.47))
            g.setColorAt(1, alpha(self.bg, 0))
            p.fillRect(0, 0, w.width(), 65, g)
        elif kind != "base":
            p.fillRect(rect, alpha(self.bg, o["panel"] / 100))
            p.setPen(QPen(alpha(self.fg, 0.17), 1))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(QRectF(rect).adjusted(0.5, 0.5, -0.5, -0.5), 12, 12)

    def glass(self, p, w, kind):
        o = self.opt
        top = kind == "input"
        tool = kind == "tools"
        composer = tool or top
        user = kind == "user"
        radius = min(o["radius"], w.width() / 2)
        r = QRectF(w.rect()).adjusted(0.6, 0.6, -0.6, -0.6)
        if top:
            r.adjust(0, 0, 0, 44)
        elif tool and self.input and self.input.isVisible():
            r.adjust(0, -self.input.height(), 0, 0)
        if not composer:
            radius = min(radius, r.height() / 2)
        path = QPainterPath()
        path.addRoundedRect(r, radius, radius)
        power = o["glow"] / 100
        strength = o["glass"] / 100
        pos = w.mapFromGlobal(self.cursor)
        active = self.active and o["motion"] and r.adjusted(-70, -70, 70, 70).contains(QPointF(pos))
        if strength and not self.wall.image.isNull():
            p.save()
            p.setClipPath(path)
            p.setOpacity(0.26 * strength)
            paint_image(p, w, self.root, self.wall.soft)
            if composer:
                inner = QPainterPath()
                inner.addRoundedRect(r.adjusted(4, 4, -4, -4), max(0, radius - 4), max(0, radius - 4))
                p.setClipPath(path.subtracted(inner))
                p.setOpacity(0.72 * strength)
                paint_image(p, w, self.root, self.wall.image, 1 + 0.055 * strength, 6)
            p.restore()
        fill = QLinearGradient(r.topLeft(), r.bottomRight())
        density = o["bubble"] / 100 if not composer else 0.52 + 0.25 * o["panel"] / 100
        if self.light:
            density += 0.13
        fill.setColorAt(0, alpha(self.bg, density + 0.09))
        fill.setColorAt(1, alpha(self.bg, density))
        p.fillPath(path, fill)
        if strength and not composer:
            p.save()
            p.setClipPath(path)
            sheen = QLinearGradient(r.topLeft(), r.bottomLeft())
            sheen.setColorAt(0, alpha(self.fg, 0.1 * strength))
            sheen.setColorAt(0.28, alpha(self.fg, 0))
            sheen.setColorAt(1, alpha(self.accent, 0.04 * strength))
            p.fillPath(path, sheen)
            p.restore()
        if user:
            p.fillPath(path, alpha(self.accent, 0.21))
        rim = QLinearGradient(r.topLeft(), r.bottomRight())
        focus = composer and self.edit and self.edit.hasFocus()
        for stop, c, a in [
            (0, self.fg, 0.64),
            (0.26, self.accent, 0.78),
            (0.48, self.fg, 0.18),
            (0.74, self.accent, 0.39),
            (1, self.fg, 0.63),
        ]:
            rim.setColorAt(stop, alpha(c, (0.09 + power * a) * (1 if focus else 0.73 if composer or user else 0.44)))
        p.strokePath(path, QPen(rim, 1.3 if composer else 1))
        if active and power:
            halo = QRadialGradient(QPointF(pos), 170)
            halo.setColorAt(0, alpha(self.accent, power * 0.85))
            halo.setColorAt(1, alpha(self.accent, 0))
            p.strokePath(path, QPen(halo, 2))
            p.setOpacity(0.11)
            p.fillPath(path, halo)
            p.setOpacity(1)
        if composer and self.flow and o["motion"]:
            g = QConicalGradient(r.center(), -360 * self.flow)
            g.setColorAt(0, alpha(self.accent, 0))
            g.setColorAt(0.04, self.fg)
            g.setColorAt(0.1, self.accent)
            g.setColorAt(0.33, alpha(self.accent, 0))
            g.setColorAt(1, alpha(self.accent, 0))
            p.strokePath(path, QPen(g, 2.6))
