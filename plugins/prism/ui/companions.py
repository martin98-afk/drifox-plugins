"""停靠在原生输入框上沿的小伙伴。"""

import math
from time import monotonic

from PyQt5.QtCore import Qt
from PyQt5.QtGui import QPainter, QColor
from PyQt5.QtWidgets import QWidget

# 每一个字符是一个像素，眼睛与四肢单独绘制。
SPRITES = [
    (
        "  #       #    ",
        "  #+     +#    ",
        "  #++###++#    ",
        "  #+*****+#    ",
        "  #*******#  # ",
        " #*********# +#",
        " #*********# +#",
        " #*o*****o*# +#",
        "  #***+***# +# ",
        "   #+++++###  ",
        "   #*****+#   ",
        "   #*****+#   ",
        "   ##+##+##   ",
    ),
    (
        "               ",
        "               ",
        "               ",
        " + +       + + ",
        " +#+  +++  +#+ ",
        "  * +*****+ *  ",
        "  #*********#  ",
        "   +*******+   ",
        "   +*******+   ",
        "    #+++++#    ",
        "   + +   + +   ",
        "  #  #   #  #  ",
        "               ",
    ),
    (
        "     #    #   ",
        "    #+   +#   ",
        "   ##+++++#   ",
        "  #********#  ",
        "  #********#  ",
        "  #********#  ",
        "  #********#  ",
        "   #**++++#   ",
        " # #*+++++# # ",
        " +#+******#+# ",
        "  #+******+#  ",
        "   #++##++#   ",
        "              ",
    ),
    (
        "               ",
        "               ",
        "    *   *      ",
        "     * *       ",
        "      +        ",
        "     +++++   ++",
        "   +******+ ++ ",
        "  +********++  ",
        " +*********+   ",
        " +**oooooo+    ",
        "  +oooooo+     ",
        "   ++++++      ",
        "               ",
    ),
]
COLORS = [
    ("#563d8d", "#ad8dff", "#d2baff"),
    ("#983e29", "#fb865a", "#ffbd88"),
    ("#186254", "#57caa3", "#b1f1b3"),
    ("#284794", "#5898ff", "#9fdaff"),
]


class Pet(QWidget):
    def __init__(self, parent, owner, index):
        super().__init__(parent)
        self.owner = owner
        self.index = index
        self.grip = self.offset = None
        self.until = 0
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedSize(49, 51)
        self.setToolTip("点一下互动 · 拖动调整位置 · 双击归位")

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.grip = event.pos()
            self.until = monotonic() + 1
            self.owner.wake()
            self.update()

    def mouseMoveEvent(self, event):
        if self.grip is not None:
            pt = self.mapToParent(event.pos() - self.grip)
            self.offset = pt - self.owner.anchor()
            self.owner.place()

    def mouseReleaseEvent(self, event):
        self.grip = None

    def mouseDoubleClickEvent(self, event):
        self.offset = None
        self.owner.place()

    def paintEvent(self, event):
        p = QPainter(self)
        n = self.index
        now = monotonic()
        moving = self.owner.opt["motion"]
        t = now if moving else 0
        jump = now < self.until
        typing = self.owner.busy or now < self.owner.typing
        dy = int(6 * abs(math.sin(t * 10))) if jump else int(1.7 * math.sin(3 * t + n)) if moving else 0
        p.translate(1, 11 - dy)
        p.scale(3, 3)
        c = dict(zip("#*+o", map(QColor, (*COLORS[n], "#ffdaed"))))
        for row, line in enumerate(SPRITES[n]):
            for x, ch in enumerate(line):
                if ch != " ":
                    p.fillRect(x, row, 1, 1, c[ch])
        eye = QColor("#241b36")
        for x in ((4, 8), (5, 9), (5, 9), (3,))[n]:
            p.fillRect(x, 5 if n in (0, 2) else 7, 1, 1 + int(t % 4 > 0.15), eye)
        if self.owner.opt["winter"]:
            p.fillRect(3, 9, 8, 1, QColor("#e94263"))
            p.fillRect(4, 9, 2, 3, QColor("#e94263"))
            p.fillRect(4, 11, 2, 1, QColor("white"))
        if typing:
            p.fillRect(1, 11, 12, 2, eye)
            for x in range(2, 13, 2):
                p.fillRect(x, 11 + int((t * 6 + x / 4) % 2), 1, 1, c["+"])
        elif jump:
            for x, y in [(5, -2), (7, -2), (5, -1), (6, -1), (7, -1), (6, 0)]:
                p.fillRect(x, y, 1, 1, QColor("#ff7799"))
        p.end()
