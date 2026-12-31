"""用全新网站存储加载官方入口，检查登录跳转、界面隔离与卸载。不填写登录信息。"""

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
        view = widget.cloud
        assert view and not widget.local, widget.notice.text()
        print("引擎", type(view).__name__, flush=True)
        if app.platformName() == "cocoa":
            assert type(view).__name__ == "MacWeb"
        for _ in range(120):
            QTest.qWait(250)
            if (
                widget.location.host() == "chatgpt.com"
                and widget.location.path() == "/auth/login"
            ):
                break
        assert widget.origin.text() == "chatgpt.com", widget.origin.text()
        assert widget.location.path() == "/auth/login", "未进入登录页面"
        QTest.qWait(2200)
        if len(sys.argv) > 2 and app.platformName() == "offscreen":
            widget.grab().save(str(Path(sys.argv[2]) / "official.png"))
        assert widget.target == "https://chatgpt.com/space"
        widget.offline()
        for _ in range(120):
            QTest.qWait(50)
            if widget.local.ready:
                break
        assert widget.local.ready and not view.isVisible()
        QTest.mouseClick(widget.return_button, Qt.LeftButton)
        QTest.qWait(300)
        assert widget.cloud is view and view.isVisible() and widget.local.isHidden()
        print("通过：官方入口、登录跳转、切换本机、恢复原窗口")
    finally:
        unload_ui({})
        assert widget._stopped and widget.cloud is None
        widget.close()
        QTest.qWait(350)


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
