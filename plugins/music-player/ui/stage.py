# -*- coding: utf-8 -*-
"""music-player 舞台：封面铺满 + 信息与歌词叠加。

版式对齐 hana 的歌词态：
- 封面铺满整块，左侧不裁切，右缘渐隐
- 顶部压暗保证标题可读，底部压暗过渡到队列
- 无封面时铺斜纹 + 音符占位
"""

from __future__ import annotations

from typing import List, Optional, Tuple

from PySide6.QtCore import QPointF, QRect, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import QVBoxLayout, QWidget

from .theme import (  # noqa: E402
    accent_qcolor, ink_qcolor, paper_qcolor, track_qcolor,
)


class StageWidget(QWidget):
    """封面 + 渐隐 + 斜纹兜底。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._pix: Optional[QPixmap] = None
        self._playing = False
        self._phase = 0.0
        self._ripples: List[Tuple[float, float, float]] = []
        self.setMouseTracking(True)
        self.setMinimumHeight(180)
        self._motion = QTimer(self)
        self._motion.setInterval(40)
        self._motion.timeout.connect(self._advance_motion)

    def set_cover(self, pix: Optional[QPixmap]) -> None:
        self._pix = pix
        self.update()

    def set_playing(self, playing: bool) -> None:
        self._playing = bool(playing)
        if self._playing:
            self._motion.start()
        else:
            self._motion.stop()
        self.update()

    def _advance_motion(self) -> None:
        self._phase = (self._phase + 0.035) % 1.0
        self._ripples = [(x, y, radius + 3.0) for x, y, radius in self._ripples if radius < max(self.width(), self.height()) * 0.8]
        self.update()

    def mouseMoveEvent(self, event) -> None:
        if self._playing:
            self._ripples.append((float(event.pos().x()), float(event.pos().y()), 10.0))
            if not self._motion.isActive():
                self._motion.start()
        self.update()
        super().mouseMoveEvent(event)

    def mousePressEvent(self, event) -> None:
        self._ripples.append((float(event.pos().x()), float(event.pos().y()), 4.0))
        if not self._motion.isActive():
            self._motion.start()
        self.update()
        super().mousePressEvent(event)

    def _paint_fallback(self, p: QPainter, w: int, h: int) -> None:
        p.fillRect(self.rect(), QColor(paper_qcolor()))
        # 斜纹
        stripe = QColor(ink_qcolor())
        stripe.setAlpha(10)
        p.save()
        p.setPen(Qt.NoPen)
        p.setBrush(stripe)
        for x in range(-h, w + h, 12):
            p.drawPolygon(
                QPointF(x, 0), QPointF(x + 1, 0), QPointF(x + 1 + h, h), QPointF(x + h, h)
            )
        p.restore()
        # 中央音符
        p.setPen(QColor(track_qcolor()))
        f = QFont()
        f.setPixelSize(54)
        p.setFont(f)
        p.drawText(self.rect(), Qt.AlignCenter, "♪")

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setRenderHint(QPainter.SmoothPixmapTransform, True)
        w, h = self.width(), self.height()

        if self._pix is None or self._pix.isNull():
            self._paint_fallback(p, w, h)
            p.end()
            return

        p.fillRect(self.rect(), QColor(paper_qcolor()))

        # 全幅封面舞台。参考图把照片铺满，再用由左至右的主色雾化层承载歌词。
        scaled = self._pix.scaled(
            w, h, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation
        )
        sx = max(0, (scaled.width() - w) // 2)
        sy = max(0, (scaled.height() - h) // 2)
        cw = min(w, scaled.width())
        ch = min(h, scaled.height())
        cropped = scaled.copy(sx, sy, cw, ch)
        p.drawPixmap(0, 0, cropped)

        wash = QLinearGradient(0, 0, w, 0)
        wash.setColorAt(0.0, QColor(12, 18, 28, 40))
        wash.setColorAt(0.46, QColor(20, 25, 34, 68))
        wash.setColorAt(0.72, QColor(20, 24, 30, 128))
        wash.setColorAt(1.0, QColor(20, 24, 30, 188))
        p.fillRect(self.rect(), wash)
        top = QLinearGradient(0, 0, 0, h * 0.34)
        top.setColorAt(0.0, QColor(0, 0, 0, 130))
        top.setColorAt(1.0, QColor(0, 0, 0, 0))
        p.fillRect(QRect(0, 0, w, int(h * 0.34)), top)
        bottom = QLinearGradient(0, h * 0.60, 0, h)
        bottom.setColorAt(0.0, QColor(0, 0, 0, 0))
        bottom.setColorAt(1.0, QColor(0, 0, 0, 160))
        p.fillRect(QRect(0, int(h * 0.60), w, h - int(h * 0.60)), bottom)

        # 参考播放器的音频反应层。QtMultimedia 没有跨平台 analyser，
        # 播放状态驱动低频呼吸，保留轻量且可打断的涟漪观感。
        if self._playing:
            cx = int(w * 0.52)
            cy = int(h * 0.56)
            p.save()
            p.setPen(Qt.NoPen)
            for i in range(3):
                progress = (self._phase + i / 3.0) % 1.0
                radius = max(18.0, min(w, h) * (0.16 + progress * 0.40))
                alpha = int(62 * (1.0 - progress) ** 2)
                color = QColor(accent_qcolor())
                color.setAlpha(max(0, alpha))
                p.setBrush(Qt.NoBrush)
                p.setPen(color)
                p.drawEllipse(QPointF(cx, cy), radius, radius)
            p.restore()
        if self._ripples:
            p.save()
            p.setBrush(Qt.NoBrush)
            for x, y, radius in self._ripples:
                alpha = max(0, int(70 * (1.0 - radius / max(1.0, max(w, h) * 0.8))))
                color = QColor(accent_qcolor())
                color.setAlpha(alpha)
                p.setPen(color)
                p.drawEllipse(QPointF(x, y), radius, radius * 0.62)
            p.restore()
        p.end()
