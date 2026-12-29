"""在独立 Servo 窗口中检查官方编辑器菜单，需联网和 DriFox 源码环境。"""

import json
import os
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]

# 仅用于空白图测试。检查每行图标和实际菜单边界，避免拿菜单自报的样式做验证。
PROBE = """
(() => {
    if (location.origin !== 'https://embed.diagrams.net' || window.__menuProbe) return;
    window.__menuProbe = true;
    const rect = node => node.getBoundingClientRect();
    function report() {
        const item = document.querySelector('.geMenubar .geItem[aria-expanded=true]');
        const menu = document.querySelector('body > div.mxPopupMenu');
        if (!item || !menu) return;
        const a = rect(item), m = rect(menu);
        const icons = Array.from(menu.querySelectorAll('td > div[style*="background-image"]'));
        const bad = icons.filter(icon => {
            const r = rect(icon), row = rect(icon.closest('tr'));
            return Math.abs(r.top + r.bottom - row.top - row.bottom) > 3 ||
                   r.left < row.left || r.right > row.right;
        });
        parent.postMessage(JSON.stringify({
            event:'bounds', name:item.textContent.trim(), icons:icons.length, misplaced:bad.length,
            dx:m.left-a.left, dy:m.top-a.bottom, overflow:m.bottom-innerHeight,
            scroll:menu.scrollTop, height:innerHeight
        }), '*');
    }
    for (const event of ['mousedown', 'scroll']) {
        document.addEventListener(event, () => setTimeout(report, 150), true);
    }
})();
"""
BRIDGE = b"""<script>
window.addEventListener('message', e => {
    if (e.origin !== editorOrigin || e.source !== frame.contentWindow) return;
    try {
        const m = JSON.parse(e.data);
        if (m.event === 'bounds') window.latestMenu = m;
        if (m.event === 'init') window.draw.post({action:'load',xml:''});
        if (m.event === 'load') window.loadedDiagram = true;
    } catch {}
});
</script>"""


def run(work):
    from PyQt5.QtCore import QPoint, QPointF, Qt, QUrl
    from PyQt5.QtGui import QWheelEvent
    from PyQt5.QtTest import QTest
    from PyQt5.QtWidgets import QApplication
    from drifox_zero.sdk import WebView
    from ui.shell import EditorShell

    app = QApplication([])
    server = EditorShell()
    server.html = server.html.replace(b"</body>", BRIDGE + b"</body>")
    view = WebView(None, storage_dir=work / "web")
    scripts = [(ROOT / "ui" / file).read_text(encoding="utf-8") for file in ("hit-test.js", "menus.js")]
    view.page().setUserContent(scripts=[*scripts, PROBE], remote=True)

    def js(expression):
        replies = []
        view.page().runJavaScript(expression, replies.append)
        for _ in range(100):
            QTest.qWait(20)
            if replies:
                return replies[0]
        raise AssertionError("页面没有回应")

    def read(name):
        for _ in range(24):
            QTest.qWait(80)
            data = json.loads(js("JSON.stringify(window.latestMenu || {})"))
            if data.get("name") == name:
                break
        assert data.get("name") == name, (name, data)
        assert abs(data["dx"]) <= 1 and abs(data["dy"]) <= 1, data
        assert data["misplaced"] == 0 and data["overflow"] <= 1, data
        if name in ("文件", "查看"):
            assert data["icons"] > 0, data
        print("通过", data)
        return data

    try:
        view.resize(1050, 760)
        view.show()
        view.setUrl(QUrl(server.url))
        for _ in range(220):
            QTest.qWait(200)
            if js("Boolean(window.loadedDiagram)"):
                break
        else:
            raise AssertionError("未能加载 draw.io 官方编辑器")
        for w, h in [(1050, 760), (750, 450)]:
            view.resize(w, h)
            QTest.qWait(600)
            for x, name in [(30, "文件"), (74, "编辑"), (118, "查看")]:
                js("window.latestMenu = null")
                QTest.mouseClick(view._view, Qt.LeftButton, Qt.NoModifier, QPoint(x, 14))
                result = read(name)
                if name == "查看" and h == 450:
                    assert result["height"] == h
                    js("window.latestMenu = null")
                    point = QPoint(180, 260)
                    wheel = QWheelEvent(
                        QPointF(point),
                        QPointF(view._view.mapToGlobal(point)),
                        QPoint(0, -150),
                        QPoint(0, -120),
                        Qt.NoButton,
                        Qt.NoModifier,
                        Qt.ScrollUpdate,
                        False,
                    )
                    app.sendEvent(view._view, wheel)
                    assert read(name)["scroll"] > 0
                QTest.mouseClick(view._view, Qt.LeftButton, Qt.NoModifier, QPoint(w - 55, h - 100))
                QTest.qWait(250)
    finally:
        server.stop()
        view.close()
        view.deleteLater()
        QTest.qWait(250)


if __name__ == "__main__":
    host = Path(sys.argv[1]).resolve()
    sys.path[:0] = [str(host), str(ROOT)]
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    with tempfile.TemporaryDirectory() as tmp:
        os.environ["DRIFOX_DATA_DIR"] = tmp
        from drifox_zero import configure

        configure(host)
        run(Path(tmp))
