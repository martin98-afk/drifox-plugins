# -*- coding: utf-8 -*-
"""卡片内确认栏无头冒烟：归属、尺寸、按钮、取消和确认。

跑法：python plugins/meeting-notes/tests/smoke_dialogs.py
"""

import importlib.util
import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

UI_DIR = str(Path(__file__).resolve().parent.parent / "ui")

pkg = type(sys)("meeting_notes_ui")
pkg.__path__ = [UI_DIR]
sys.modules["meeting_notes_ui"] = pkg
spec = importlib.util.spec_from_file_location("meeting_notes_ui.__init__", os.path.join(UI_DIR, "__init__.py"))
ui = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ui)

from importlib import import_module  # noqa: E402

import plugins.qt_frontend  # noqa: E402,F401  注册测试宿主的公开组件
from PyQt5.QtWidgets import QApplication, QPushButton, QWidget  # noqa: E402

app = QApplication.instance() or QApplication(sys.argv)
host = QWidget()

theme_mod = import_module("meeting_notes_ui.theme")
dialogs = import_module("meeting_notes_ui.dialogs")

theme = theme_mod.Theme({"colors": {}, "is_dark": True, "font_family": "Microsoft YaHei", "font_size": 14})
host.resize(580, 280)
host.show()
bar = dialogs.Notice(host)
bar.resize(host.width(), 160)
called = []
for accept in (False, True):
    bar.present(theme, "warning", "删除会议", "确定删除「周会」？录音与纪要会一并删除。",
                [("确认删除", lambda: called.append(True), True)])
    app.processEvents()
    assert host.isAncestorOf(bar) and not bar.isWindow()
    assert 80 < bar.height() < host.height() and bar.width() <= host.width()
    labels = [b.text() for b in bar.findChildren(QPushButton) if b.isVisible()]
    assert labels == ["取消", "确认删除"], labels
    (bar.actions.itemAt(0).widget() if accept else bar.dismiss).click()
    assert not bar.isVisible()
    assert called == ([True] if accept else [])
print("SMOKE DIALOG OK")
