"""需要在宿主的隔离桌面测试设施下运行，验证注册、打开和卸载。"""

import os
import shutil
import sqlite3
from contextlib import closing
from pathlib import Path

from PyQt5.QtCore import Qt, QPoint
from plugins.qt_frontend.ui_plugin_registry import UIPluginRegistry
from plugins.qt_frontend.utils import theme_mode


def test_desktop(ui_app, qtbot):
    name = "spaces"
    key = "spaces:home"
    base = ui_app["data_dir"]
    path = base / "plugins" / name
    shutil.copytree(
        Path(__file__).resolve().parents[1],
        path,
        ignore=shutil.ignore_patterns("__pycache__", ".ruff_cache", ".pytest_cache"),
    )
    tm = ui_app["tm"]
    registry = UIPluginRegistry.get_instance()
    qtbot.waitUntil(
        lambda: not ui_app["chat_window"]._initialization_in_progress, timeout=30000
    )
    mode = os.environ.get("DRIFOX_SELFTEST_THEME", "light")
    theme_mode.set_mode(mode, save=False)
    tm.resize(1155, 886)
    assert registry.load_plugin(name, path)
    try:
        registry.toggle_floating_card(key)
        card = registry.get_floating_card_widget(key)
        db = base / "plugin_data/spaces/library.sqlite3"
        qtbot.waitUntil(
            lambda: card.isVisible() and card.ready and db.is_file(), timeout=10000
        )
        qtbot.wait(850)
        assert not hasattr(card, "cloud")
        create = card.cap("engine.session")
        assert callable(create)
        session = create("spaces", hook_policy="none", permission_strategy="auto_deny")
        assert callable(session.turn)
        session.cancel()
        info = []
        card.view.page().runJavaScript(
            "document.documentElement.className", info.append
        )
        qtbot.waitUntil(lambda: bool(info), timeout=2000)
        assert info[0] == mode
        folder = os.environ.get("DRIFOX_SELFTEST_OUTPUT")
        if folder:
            tm.grab().save(str(Path(folder) / ("start-" + mode + ".png")))
        target = card.view._view
        qtbot.mouseClick(target, Qt.LeftButton, pos=QPoint(160, 265))
        qtbot.wait(800)
        with closing(sqlite3.connect(db)) as conn:
            assert conn.execute("SELECT title FROM items").fetchone() == (
                "待办事项清单",
            )
        if folder:
            tm.grab().save(str(Path(folder) / ("page-" + mode + ".png")))
        qtbot.mouseClick(target, Qt.LeftButton, pos=QPoint(34, 28))
        qtbot.wait(800)
        if folder:
            tm.grab().save(str(Path(folder) / ("home-" + mode + ".png")))
        qtbot.mouseClick(target, Qt.LeftButton, pos=QPoint(160, 470))
        qtbot.wait(650)
        qtbot.mouseClick(target, Qt.LeftButton, pos=QPoint(target.width() - 168, 28))
        qtbot.wait(650)
        if folder:
            tm.grab().save(str(Path(folder) / ("quote-" + mode + ".png")))
        assert ui_app["chat_window"]._attachments
    finally:
        registry.unload_plugin(name)
