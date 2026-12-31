"""升级回归：离线环境直接进入首页，不产生浏览器配置，支持关闭重开。"""

import sys
import os
from pathlib import Path
import tempfile


def guest(directory):
    from PyQt5.QtCore import Qt
    from PyQt5.QtTest import QTest
    from PyQt5.QtWidgets import QApplication
    from ui import register_ui, unload_ui

    app = QApplication([])
    slots = []
    register_ui({"ui.slots": lambda *args, **kw: slots.append(kw)})
    widget = slots[0]["widget_class"](
        context={"capabilities": {"storage.data_dir": directory}}
    )
    widget.setAttribute(Qt.WA_ShowWithoutActivating, True)
    widget.resize(860, 820)
    widget.move(-6000, -6000)
    widget.show()
    try:
        for _ in range(150):
            QTest.qWait(50)
            if widget.ready:
                break
        assert widget.ready, widget.message.text()
        view = widget.view
        assert not hasattr(widget, "cloud")
        assert not (directory / "plugin_data" / "spaces" / "web").exists()
        QTest.qWait(550)

        def check():
            resp = []
            view.page().runJavaScript(
                "document.querySelectorAll('.sample-card').length", resp.append
            )
            for _ in range(100):
                if resp:
                    break
                QTest.qWait(25)
            assert resp == [3], resp

        check()
        widget.hide()
        QTest.qWait(250)
        widget.show()
        QTest.qWait(600)
        assert widget.view is view
        check()
        print("通过：离线首页、模板呈现、关闭重开")
    finally:
        unload_ui({})
        assert widget._stopped and widget.view is None
        widget.close()
        QTest.qWait(350)
        app.quit()


if __name__ == "__main__":
    host = Path(sys.argv[1]).resolve()
    sys.path[:0] = [str(host), str(Path(__file__).resolve().parents[1])]
    with tempfile.TemporaryDirectory() as d:
        os.environ.update(
            DRIFOX_DATA_DIR=d, DRIFOX_NO_CODEBUDDY_REFRESH="1", DRIFOX_SERVO_SWEEP="0"
        )
        from drifox_zero import configure

        configure(host)
        guest(Path(d))
