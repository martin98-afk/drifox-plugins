"""伙伴的界面字体、主题刷新及小尺寸操作图标。"""

from weakref import WeakSet

from shiboken6 import isValid
from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QPainter, QPalette, QPen, QPolygonF
from PySide6.QtWidgets import QPushButton, QSizePolicy

from app.plugins.sdk import Colors, font_size_css, get_font_family_css, scale_font_size


_surfaces = WeakSet()


def track_surface(widget):
    _surfaces.add(widget)
    widget.refresh_style()


def refresh_surfaces():
    for widget in list(_surfaces):
        if isValid(widget):
            widget.refresh_style()


def typography():
    Colors.refresh()
    return f"QWidget {{ {get_font_family_css()} {font_size_css(14)} color: {Colors.TEXT_PRIMARY}; }}"


class IconButton(QPushButton):
    """按主题文字颜色绘制线图标，换字体也能显示。"""

    paths = {
        "reply": [[(18, 6), (18, 12), (6, 12)], [(10, 8), (6, 12), (10, 16)]],
        "close": [[(7, 7), (17, 17)], [(17, 7), (7, 17)]],
        "expand": [[(5, 9), (12, 16), (19, 9)]],
        "collapse": [[(5, 15), (12, 8), (19, 15)]],
        "attach": [[(5, 12), (19, 12)], [(12, 5), (12, 19)]],
        "send": [[(12, 18), (12, 5)], [(6, 11), (12, 5), (18, 11)]],
    }

    def __init__(self, glyph, label, callback, scale=0.68):
        super().__init__()
        self.glyph = glyph
        self.scale = scale
        self.setObjectName("companionIcon")
        self.setToolTip(label)
        self.setAccessibleName(label)
        self.setCursor(Qt.PointingHandCursor)
        self.setAutoDefault(False)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        self.clicked.connect(callback)

    def sizeHint(self):
        side = max(26, scale_font_size(14) + 14)
        return QSize(side, side)

    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        side = min(self.width(), self.height()) * self.scale
        painter.translate((self.width() - side) / 2, (self.height() - side) / 2)
        painter.scale(side / 24, side / 24)
        color = self.palette().color(QPalette.ButtonText)
        painter.setPen(QPen(color, 2.2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        if self.glyph == "stop":
            painter.setPen(Qt.NoPen)
            painter.setBrush(color)
            painter.drawRoundedRect(QRectF(5, 5, 14, 14), 2, 2)
        else:
            for points in self.paths[self.glyph]:
                painter.drawPolyline(QPolygonF([QPointF(x, y) for x, y in points]))
