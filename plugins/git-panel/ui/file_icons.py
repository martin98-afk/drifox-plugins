"""源代码管理文件图标，使用 Seti 的字形与明暗配色。"""
import json
from functools import lru_cache
from pathlib import Path

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QFont, QRawFont


@lru_cache(maxsize=1)
def _theme():
    assets = Path(__file__).with_name("icons")
    theme = json.loads((assets / "seti.json").read_text(encoding="utf-8"))
    font = QRawFont(str(assets / "seti.ttf"), 24, QFont.PreferDefaultHinting)
    return theme, font


@lru_cache(maxsize=1024)
def file_glyph(name):
    theme, _ = _theme()
    name = name.casefold()
    key = theme["names"].get(name)
    parts = name.split(".")
    for i in range(1, len(parts)):
        if key:
            break
        key = theme["extensions"].get(".".join(parts[i:]))
    return theme["glyphs"].get(key, theme["glyphs"]["_default"])


@lru_cache(maxsize=256)
def _outline(glyph):
    _, font = _theme()
    index, = font.glyphIndexesForString(glyph)
    return font.pathForGlyph(index)


def paint_file_icon(painter, rect, name, dark):
    glyph, night, day = file_glyph(name)
    path = _outline(glyph)
    painter.save()
    painter.setRenderHint(painter.Antialiasing)
    painter.translate(QPointF(rect.center()) - path.boundingRect().center())
    painter.setPen(Qt.NoPen)
    painter.setBrush(QColor(night if dark else day))
    painter.drawPath(path)
    painter.restore()
