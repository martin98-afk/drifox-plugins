"""棱镜热加载会接管实际消息列和外层视口，卸载后各自恢复。"""

import importlib.util
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest


def test_prism_list_reload(monkeypatch, tmp_path):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    pytest.importorskip("PyQt5.QtWidgets")
    from PyQt5.QtCore import QCoreApplication, QEvent, Qt
    from PyQt5.QtWidgets import QApplication, QScrollArea, QWidget

    app = QApplication.instance() or QApplication([])
    sdk = SimpleNamespace(
        get_app_data_dir=lambda: tmp_path,
        is_light_theme=lambda: False,
        theme_manager=SimpleNamespace(get_current_theme_id=lambda: "true-black"),
    )
    monkeypatch.setitem(sys.modules, "drifox_zero.sdk", sdk)
    path = Path(__file__).parents[1] / "plugins/prism/ui/__init__.py"
    spec = importlib.util.spec_from_file_location("_test_prism_ui", path)
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, spec.name, module)
    spec.loader.exec_module(module)
    monkeypatch.setitem(module.DEFAULT, "pets", 0)
    monkeypatch.setitem(module.DEFAULT, "wallpaper", "none")
    chat = QWidget()
    chat.resize(540, 460)
    area = chat.chat_scroll_area = QScrollArea(chat)
    area.resize(440, 350)
    area.setWidgetResizable(True)
    area.setWidget(QWidget())
    chat.chat_container = area.widget()
    bar = chat._session_bar = QWidget(chat)
    bar.setObjectName("sessionBar")

    def refresh():
        bar._base_color = "solid" if area.widget().autoFillBackground() else None

    bar.refresh_theme = refresh
    viewport = area.viewport()
    viewport.setAutoFillBackground(True)
    chat.show()
    app.processEvents()
    registry = SimpleNamespace(chat_window_snapshot=lambda: {"test": chat})
    for _ in range(2):
        module.register_ui(registry)
        try:
            skin = module._plugin.skins[chat]
            for w in (viewport, chat.chat_container):
                assert not w.autoFillBackground()
                assert w.testAttribute(Qt.WA_NoSystemBackground)
                w.setAutoFillBackground(True)
            refresh()
            chat.update()
            # 不等 350 ms 轮询，下一帧前就要撤掉实底和缓存的渐变。
            QCoreApplication.sendPostedEvents(None, QEvent.UpdateRequest)
            assert not viewport.autoFillBackground() and not chat.chat_container.autoFillBackground()
            assert bar._base_color is None
            previous = area.takeWidget()
            area.setWidget(QWidget())
            skin.sync_list()
            assert skin.container is area.widget() and not area.widget().autoFillBackground()
            assert previous.autoFillBackground() and not previous.testAttribute(Qt.WA_NoSystemBackground)
            chat.chat_container = area.widget()
            previous.deleteLater()
        finally:
            module.unload_ui(registry)
        assert viewport.autoFillBackground() and area.widget().autoFillBackground()
        assert bar._base_color == "solid"
        assert not viewport.testAttribute(Qt.WA_NoSystemBackground)
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
    chat.close()
