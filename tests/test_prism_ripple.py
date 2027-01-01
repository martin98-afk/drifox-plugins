"""独立于 DriFox 启动，验证静置时仍由插件主动请求小范围重绘。"""

import runpy
from pathlib import Path
from types import SimpleNamespace

import pytest


def test_idle_animation_without_wallpaper_or_mouse_motion(monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    pytest.importorskip("PyQt5.QtWidgets")
    from PyQt5.QtCore import QPoint
    from PyQt5.QtWidgets import QApplication, QWidget

    app = QApplication.instance() or QApplication([])
    ripple = runpy.run_path(str(Path(__file__).parents[1] / "plugins/prism/ui/ripple.py"))["GlyphRipple"]()
    widget = QWidget()
    widget.resize(1200, 820)
    dirty = []
    monkeypatch.setattr(widget, "update", dirty.append)
    skin = SimpleNamespace(opt={"glyph_speed": 100, "glyph_radius": 142})
    cursor = widget.mapToGlobal(QPoint(-50, -50))
    t = ripple.start + 6
    ripple.advance(widget, cursor, t, True, False, False, skin)
    first = ripple.waves.copy()
    ripple.advance(widget, cursor, t + 0.01, True, False, False, skin)
    assert len(dirty) == 1
    ripple.advance(widget, cursor, t + 0.32, True, False, False, skin)
    assert ripple.waves != first and len(dirty) == 2
    assert dirty[-1].contains(first[0][0]) and dirty[-1].contains(ripple.waves[0][0])
    assert dirty[-1].boundingRect().width() < widget.width()
    ripple.advance(widget, cursor, t + 0.7, False, False, True, skin)
    assert len(dirty) == 2
    assert app
