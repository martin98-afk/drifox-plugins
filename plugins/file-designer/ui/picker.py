# -*- coding: utf-8 -*-
"""拾取模式：body.pick 切换 → JS 点击回传锚点与矩形 → 视口截图裁剪 → input.write 回填。

回填文本格式化见 pick_format.py（纯函数）；本模块只管 Qt 侧：桥、截图、能力池写入。
"""

import time
from pathlib import Path

from PyQt5.QtCore import QObject, pyqtSlot


class DocxBridge(QObject):
    """QWebChannel 桥：页面 JS → Python。挂在 window 上防 GC。"""

    def __init__(self, window):
        super().__init__(window)
        self._window = window

    @pyqtSlot(str, float, float, float, float, str)
    def pick(self, anchor, x, y, w, h, preview):
        self._window.on_element_picked(anchor, x, y, w, h, preview)

    @pyqtSlot(str, float, float, float, float)
    def pick_many(self, items_json, x, y, w, h):
        self._window.on_elements_picked(items_json, x, y, w, h)

    @pyqtSlot(str, str, int, str, float, float, float, float, str)
    def annotate_added(self, anchors_json, comment, seq, snippet, x, y, w, h, styles_json=""):
        self._window.on_annotation_added(
            anchors_json, comment, seq, snippet, x, y, w, h, styles_json)

    @pyqtSlot(str, str)
    def annotate_updated(self, seq, comment):
        self._window.on_annotation_updated(seq, comment)

    @pyqtSlot(str)
    def annotate_deleted(self, seq):
        self._window.on_annotation_deleted(seq)

    @pyqtSlot()
    def escape(self):
        self._window.set_pick_mode(False)
        self._window.set_annotate_mode(False)

    # ── WebView 内工具栏 / 菜单（HTML 按钮经此回 Python） ──

    @pyqtSlot()
    def ui_open(self):
        self._window._on_open_clicked()

    @pyqtSlot()
    def ui_toggle_pick(self):
        self._window.toggle_pick()

    @pyqtSlot()
    def ui_toggle_annotate(self):
        self._window.toggle_annotate()

    @pyqtSlot()
    def ui_send_annotations(self):
        self._window._send_annotations()

    @pyqtSlot()
    def ui_retry_save(self):
        if self._window._annotations_dirty:
            self._window._save_annotations()

    @pyqtSlot()
    def ui_request_clear_annotations(self):
        self._window.request_clear_annotations()

    @pyqtSlot()
    def ui_clear_annotations(self):
        self._window._clear_annotations()

    @pyqtSlot()
    def ui_reload(self):
        self._window._reload_document()

    @pyqtSlot()
    def ui_open_external(self):
        self._window._open_external()

    @pyqtSlot()
    def ui_zoom_in(self):
        self._window._zoom(1)

    @pyqtSlot()
    def ui_zoom_out(self):
        self._window._zoom(-1)


def make_picks_dir():
    """截图目录：能力池 storage.data_dir（数据根，自拼 plugin_data/<name>/）。"""
    try:
        from drifox_zero.sdk import caps_for

        root = Path(str(caps_for("storage.data_dir", plugin="file-designer", surface="ui")))
        root = root / "plugin_data" / "file-designer" / "picks"
    except Exception:
        root = Path.home() / ".drifox" / "plugin_data" / "file-designer" / "picks"
    root.mkdir(parents=True, exist_ok=True)
    return root


def write_ref(title, text, *, focus=False):
    """以引用附件注入输入框（与浏览器插件批注同一条能力）。

    input.write(context_title=..., context_text=...) 把引用存成应用管理的
    .md 附件放进附件栏，编辑器正文不被打字；宿主太旧不支持关键字时退回纯文本。
    """
    try:
        from drifox_zero.sdk import caps_for

        write = caps_for("input.write", plugin="file-designer", surface="ui")
    except Exception:
        write = None
    if write is None:
        return False
    try:
        write("", append=True, focus=focus, context_title=title, context_text=text)
        return True
    except TypeError:
        try:
            write(text, append=True, focus=focus)
            return True
        except Exception:
            return False
    except Exception:
        return False


def capture_view_rect(view, x, y, w, h):
    """view.grab() 全视口 → 按 CSS 矩形（dpr 换算）裁剪 → PNG 存盘。失败返回 None。"""
    pm = view.grab()
    if pm.isNull() or w <= 0 or h <= 0:
        return None
    dpr = view.devicePixelRatioF() or 1.0
    ix = max(0, min(int(x * dpr), pm.width() - 1))
    iy = max(0, min(int(y * dpr), pm.height() - 1))
    iw = min(int(w * dpr), pm.width() - ix)
    ih = min(int(h * dpr), pm.height() - iy)
    if iw <= 0 or ih <= 0:
        return None
    cropped = pm.copy(ix, iy, iw, ih)
    if cropped.isNull():
        return None
    path = make_picks_dir() / f"pick_{int(time.time() * 1000)}.png"
    return path if cropped.save(str(path), "PNG") else None
