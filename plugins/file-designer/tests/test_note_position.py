"""用真实宿主 WebView 检查标注框定位和保存，可设置 DRIFOX_TEST_SHOTS 留存截图。"""
import importlib
import os
import sys
from pathlib import Path
from types import ModuleType

import pytest

PLUGIN = Path(__file__).resolve().parents[1]


def test_note_position_and_editing(monkeypatch, tmp_path):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    pytest.importorskip("plugins.qt_frontend")
    sdk = pytest.importorskip("drifox_zero.sdk")
    from PyQt5.QtTest import QTest
    from PyQt5.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    package = ModuleType("fd_note_probe")
    package.__path__ = [str(PLUGIN / "ui")]
    monkeypatch.setitem(sys.modules, package.__name__, package)
    mod = importlib.import_module("fd_note_probe.docx_window")
    monkeypatch.setattr(sdk, "caps_for", lambda key, **kw: tmp_path if key == "storage.data_dir" else None)
    card = mod.DocxWindowCard()
    card.resize(482, 480)
    card.show()
    path = tmp_path / "demo.csv"
    path.write_text("列名,金额\n显示器,123\n键盘,98", encoding="utf-8")
    page = card._view.page()

    def evaluate(script):
        out = []
        page.runJavaScript(script, out.append)
        for _ in range(160):
            if out:
                return out[0]
            QTest.qWait(20)
        pytest.fail("标注脚本未返回")

    def verify(name=""):
        QTest.qWait(150)
        geometry = evaluate("""(function(){
          function bounds(selector) { return document.querySelector(selector).getBoundingClientRect() }
          var r = bounds('#note-box'), input = bounds('.nb-input'), save = bounds('.nb-save')
          var footer = document.querySelector('#fd-status.on')
          var target = document.elementFromPoint(save.left + 8, save.top + 8)
          return [r.left, r.top, r.right, r.bottom, bounds('#fd-bar').bottom,
                  window.innerWidth, window.innerHeight, footer && footer.getBoundingClientRect().top,
                  input.width, !!target && target.closest('.nb-save') !== null, document.activeElement.className]
        })()""")
        if name and os.environ.get("DRIFOX_TEST_SHOTS"):
            dest = Path(os.environ["DRIFOX_TEST_SHOTS"])
            dest.mkdir(exist_ok=True, parents=True)
            assert card.grab().save(str(dest / ("file-designer-" + name + ".png")))
        x, y, right, bottom, bar, width, height, status, editor, save, focus = geometry
        assert x >= 0 and y >= bar and right <= width and bottom <= height, geometry
        assert not status or bottom <= status, geometry
        assert editor > 36 and save and focus == "nb-input", geometry

    try:
        assert card.open_path(path), card._last_status
        for _ in range(80):
            if evaluate("!!(window.__bridge && document.querySelector('td[data-anchor]'))"):
                break
            QTest.qWait(50)
        else:
            pytest.fail(card._last_status)
        page.runJavaScript("document.getElementById('fd-btn-annotate').click()")
        for _ in range(100):
            if evaluate("document.body.classList.contains('annotate')"):
                break
            QTest.qWait(20)
        page.runJavaScript("""
            window.firstCell = document.querySelector('td[data-anchor]')
            firstCell.click()
            document.querySelector('.nb-input').value = '请核对金额单位'
        """)
        verify("annotate-notice")
        assert evaluate("document.querySelector('#note-box').getBoundingClientRect().top >= firstCell.getBoundingClientRect().bottom")
        card.resize(268, 315)
        QTest.qWait(550)
        verify("annotate-narrow")
        assert evaluate("document.querySelector('.nb-input').value") == "请核对金额单位"
        page.runJavaScript("document.querySelector('.nb-save').click()")
        for _ in range(100):
            if card._annotations:
                break
            QTest.qWait(20)
        assert card._annotations[0]["comment"] == "请核对金额单位"
        page.runJavaScript("document.querySelector('.nbadge').click()")
        verify()
        page.runJavaScript("window.__closeNote(false); window.__openNote(firstCell)")
        verify()
        card._zoom(9)
        QTest.qWait(500)
        verify("annotate-zoom")
        for point in ("1,1", "innerWidth - 1,1", "1,innerHeight - 1", "innerWidth - 1,innerHeight - 1",
                      "NaN,undefined"):
            page.runJavaScript("window.__closeNote(false); window.__openNoteMulti([firstCell], " + point + ")")
            verify()
        page.runJavaScript("""
            document.activeElement.value = '已取消的草稿'
            document.activeElement.dispatchEvent(new KeyboardEvent('keydown', {key: 'Escape', bubbles: true}))
        """)
        assert evaluate("window.__noteOpen") is False
        page.runJavaScript("""
            document.querySelector('.nbadge').click()
            document.body.style.zoom = '1.6'
        """)
        QTest.qWait(550)
        verify()
        assert evaluate("document.activeElement.value") == "请核对金额单位"
        page.runJavaScript("""
            document.activeElement.value = '确认单位为元'
            document.activeElement.dispatchEvent(new KeyboardEvent('keydown', {key: 'Enter', bubbles: true}))
        """)
        assert evaluate("window.__noteOpen") is False
        for _ in range(100):
            if card._annotations[0]["comment"] == "确认单位为元":
                break
            QTest.qWait(20)
        assert card._annotations[0]["comment"] == "确认单位为元"
    finally:
        card.close()
        card.deleteLater()
        QTest.qWait(200)
        app.processEvents()
