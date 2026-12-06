import importlib.util
import os
import sys
import types
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

# 无 PyQt5 的纯逻辑环境（CI/本地 venv）：注入最小 stub，只覆盖注册冒烟所需符号。
# 宿主环境有真 PyQt5 时 find_spec 命中，不会走这里。
if importlib.util.find_spec("PySide6") is None:
    pyqt5 = types.ModuleType("PySide6")
    qtcore = types.ModuleType("PySide6.QtCore")
    qtwidgets = types.ModuleType("PySide6.QtWidgets")

    class _Signal:
        def __init__(self, *args, **kwargs):
            pass

        def __get__(self, obj, objtype=None):
            return self

        def connect(self, *args, **kwargs):
            pass

        def emit(self, *args, **kwargs):
            pass

    qtcore.Signal = lambda *args, **kwargs: _Signal()

    class QWidget:
        def __init__(self, *args, **kwargs):
            pass

    class QLabel(QWidget):
        def setWordWrap(self, *args):
            pass

        def setStyleSheet(self, *args):
            pass

    class QVBoxLayout:
        def __init__(self, *args, **kwargs):
            pass

        def setContentsMargins(self, *args):
            pass

        def addWidget(self, *args):
            pass

        def removeWidget(self, *args):
            pass

    qtwidgets.QWidget = QWidget
    qtwidgets.QLabel = QLabel
    qtwidgets.QVBoxLayout = QVBoxLayout
    pyqt5.QtCore = qtcore
    pyqt5.QtWidgets = qtwidgets
    sys.modules["PySide6"] = pyqt5
    sys.modules["PySide6.QtCore"] = qtcore
    sys.modules["PySide6.QtWidgets"] = qtwidgets
