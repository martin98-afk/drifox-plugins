"""原版星图快照和未获取快照时的地平坐标指示。"""

import math

from PyQt5.QtCore import QPointF, QRectF, Qt
from PyQt5.QtGui import QColor, QFont, QPainter, QPainterPath, QPen, QPixmap, QRadialGradient
from PyQt5.QtWidgets import QDialog, QLabel, QSizePolicy, QVBoxLayout, QWidget


class SkyCanvas(QWidget):
    def __init__(self):
        super().__init__()
        self.setMinimumSize(245, 160)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.state = None
        self.image = QPixmap()
        self.setAccessibleName("星图快照或方位示意图")

    def display(self, state, data):
        self.state = state
        self.image = QPixmap()
        if data:
            self.image.loadFromData(data, "PNG")
        self.setCursor(Qt.ArrowCursor if self.image.isNull() else Qt.PointingHandCursor)
        self.setToolTip("外圈为地平线，圆心为天顶" if self.image.isNull() else "点击放大原版星图")
        self.update()

    def mouseReleaseEvent(self, event):
        if self.image.isNull() or event.button() != Qt.LeftButton:
            return super().mouseReleaseEvent(event)
        dialog = QDialog(self)
        dialog.setAttribute(Qt.WA_DeleteOnClose)
        dialog.setWindowTitle("Stellarium · 原版星图　Esc 关闭")
        view = QLabel(dialog)
        size = self.screen().availableGeometry().size() * 0.9
        view.setPixmap(self.image.scaled(size, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(view)
        dialog.setFixedSize(view.sizeHint())
        dialog.open()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        area = QRectF(self.rect())
        clip = QPainterPath()
        clip.addRoundedRect(area, 13, 13)
        p.setClipPath(clip)
        p.fillRect(area, QColor("#040813"))
        if not self.image.isNull():
            size = self.image.size().scaled(self.size(), Qt.KeepAspectRatio)
            p.drawPixmap((self.width() - size.width()) // 2, (self.height() - size.height()) // 2,
                         size.width(), size.height(), self.image)
        else:
            self._compass(p, area)
        p.end()

    def _compass(self, p, area):
        center = area.center()
        r = min(self.width(), self.height()) * 0.365
        gradient = QRadialGradient(center, 1.8 * r)
        gradient.setColorAt(0, QColor("#203663"))
        gradient.setColorAt(1, QColor("#080f22"))
        p.fillRect(area, gradient)
        p.translate(center)
        p.setPen(QPen(QColor("#405779"), 0.8))
        for fraction in (1, 2 / 3, 1 / 3):
            p.drawEllipse(QPointF(), fraction*r, fraction*r)
        for i in range(72):
            p.drawLine(QPointF(0, -r), QPointF(0, -r * (0 if i % 9 == 0 else .96)))
            p.rotate(5)
        font = QFont(self.font())
        font.setPixelSize(12)
        p.setFont(font)
        p.setPen(QColor("#b9c9e6"))
        for x, y, label in [(0, -1, "北"), (1, 0, "东"), (0, 1, "南"), (-1, 0, "西")]:
            p.drawText(QRectF(x*(r+15)-13, y*(r+15)-12, 26, 24), Qt.AlignCenter, label)
        obj = self.state["object"] if self.state else {}
        if "azimuth" in obj and "altitude" in obj:
            theta = math.radians(obj["azimuth"])
            distance = r * (1 - max(0, min(90, obj["altitude"])) / 90)
            point = QPointF(distance * math.sin(theta), -distance * math.cos(theta))
            p.setPen(QPen(QColor("#f4ca78"), 1.4))
            p.drawLine(QPointF(), point)
            p.setBrush(QColor("#ffd38b"))
            p.drawEllipse(point, 5, 5)
        else:
            # 等待连接时的行星插画不代表实际星位。
            p.rotate(-24)
            radius = .33*r
            globe = QRadialGradient(QPointF(-.5*radius, -.5*radius), 1.65*radius)
            globe.setColorAt(0, QColor("#d8eaff"))
            globe.setColorAt(.55, QColor("#7291de"))
            globe.setColorAt(1, QColor("#233257"))
            p.setBrush(globe)
            p.setPen(Qt.NoPen)
            p.drawEllipse(QPointF(), radius, radius)
            p.setPen(QPen(QColor("#ffd89d"), 2.8))
            p.setBrush(Qt.NoBrush)
            p.drawArc(QRectF(-radius*1.72, -radius*.31, radius*3.44, radius*.62), 44*16, -268*16)
