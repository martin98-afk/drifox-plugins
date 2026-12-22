# -*- coding: utf-8 -*-
"""notes WebView 卡片：原版 views + SDK Servo WebView（QWebChannel noteHost）。

原版 views/index.html、views/app.js、views/styles.css 原样使用，仅在加载时内联：
- styles.css → <style>
- 追加 qrc:///qtwebchannel/qwebchannel.js（setHtml 会替换为内联 QWebChannel 客户端）
- 注入 web/bridge_shim.js（window.pluginBridge 适配层）
- app.js 原样内联
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Callable, Dict, Optional

from PyQt5.QtCore import Qt, QTimer
from PyQt5.QtWidgets import QLabel, QVBoxLayout, QWidget
from loguru import logger

PLUGIN_NAME = "notes"
CARD_ID = "notes"
_PLUGIN_DIR = Path(__file__).resolve().parents[1]
_VIEWS_DIR = _PLUGIN_DIR / "views"
_WEB_DIR = _PLUGIN_DIR / "web"
_INDEX_HTML = _VIEWS_DIR / "index.html"
_INDEX_CSS = _VIEWS_DIR / "styles.css"
_INDEX_JS = _VIEWS_DIR / "app.js"
_SHIM_JS = _WEB_DIR / "bridge_shim.js"


class OriginalNoteCard(QWidget):
    _CONTEXT_KEYS = ("project_root", "project_name", "is_dark", "colors")

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._context_provider: Optional[Callable[[], dict]] = None
        self._context: Dict[str, Any] = {}
        self._view = None
        self._page = None
        self._channel = None
        self._bridge = None
        self._booted = False
        self._theme_timer: Optional[QTimer] = None

        self.setObjectName("originalNoteCard")
        self.setAttribute(Qt.WA_StyledBackground, True)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self._placeholder = QLabel("正在加载笔记…", self)
        self._placeholder.setAlignment(Qt.AlignCenter)
        self._placeholder.setWordWrap(True)
        layout.addWidget(self._placeholder)

    # ── 宿主上下文 ──────────────────────────────────────
    def set_context_provider(self, provider: Callable[[], dict]) -> None:
        self._context_provider = provider

    def _extract_context(self, ctx: Any) -> None:
        if isinstance(ctx, dict):
            for key in self._CONTEXT_KEYS:
                if key in ctx:
                    self._context[key] = ctx[key]

    def set_context(self, context: Dict[str, Any]) -> None:
        self._extract_context(context)
        self._push_theme()

    def _pull_context(self) -> Dict[str, Any]:
        if callable(self._context_provider):
            try:
                self._extract_context(self._context_provider() or {})
            except Exception as e:  # noqa: BLE001
                logger.warning(f"[{PLUGIN_NAME}] 拉取上下文失败: {e}")
        return self._context

    # ── 页面文档 ────────────────────────────────────────
    def _document(self) -> str:
        html = _INDEX_HTML.read_text(encoding="utf-8")
        css = _INDEX_CSS.read_text(encoding="utf-8")
        html = re.sub(
            r'<link\b[^>]*href=["\']\.?/?styles\.css["\'][^>]*>',
            lambda _: "<style>" + css + "</style>",
            html,
            flags=re.IGNORECASE,
        )
        shim = _SHIM_JS.read_text(encoding="utf-8").replace("</script>", "<\\/script>")
        app_js = _INDEX_JS.read_text(encoding="utf-8").replace("</script>", "<\\/script>")
        html = re.sub(
            r'<script\b[^>]*src=["\']\.?/?app\.js["\'][^>]*>\s*</script>',
            lambda _: (
                '<script src="qrc:///qtwebchannel/qwebchannel.js"></script>\n'
                "<script>" + shim + "</script>\n"
                "<script>" + app_js + "</script>"
            ),
            html,
            flags=re.IGNORECASE,
        )
        return html

    # ── WebView 懒建 ────────────────────────────────────
    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if not self._booted:
            self._ensure_view()
        self._push_theme()

    def _ensure_view(self) -> None:
        if self._booted:
            return
        if not _INDEX_HTML.exists():
            self._placeholder.setText(f"未找到 views/index.html\n{_INDEX_HTML}")
            return
        try:
            from PyQt5.QtWebChannel import QWebChannel

            from app.plugins.sdk import WebView

            from .bridge import NoteHostBridge

            view = WebView(self)
            bridge = NoteHostBridge(view)
            channel = QWebChannel(view)
            channel.registerObject("noteHost", bridge)
            view.page().setWebChannel(channel)
            view.loadFinished.connect(self._on_load_finished)
            view.setHtml(self._document())

            self._bridge = bridge
            self._channel = channel
            self._page = view.page()
            self._view = view

            layout = self.layout()
            if layout is not None:
                layout.replaceWidget(self._placeholder, view)
            self._placeholder.hide()
            self._booted = True
            logger.info(f"[{PLUGIN_NAME}] WebView loaded")
        except Exception as e:  # noqa: BLE001
            logger.exception(f"[{PLUGIN_NAME}] 创建 WebView 失败: {e}")
            self._placeholder.setText("笔记加载失败：\n" + str(e))

    def _on_load_finished(self, ok: bool) -> None:
        if not ok:
            logger.warning(f"[{PLUGIN_NAME}] web load failed")
            return
        self._push_theme()
        if self._theme_timer is None:
            self._theme_timer = QTimer(self)
            self._theme_timer.setInterval(1500)
            self._theme_timer.timeout.connect(self._push_theme)
            self._theme_timer.start()

    def _push_theme(self) -> None:
        if self._bridge is None:
            return
        ctx = self._pull_context()
        colors = ctx.get("colors") if isinstance(ctx.get("colors"), dict) else {}
        if "is_dark" in ctx:
            is_dark = bool(ctx.get("is_dark"))
        else:
            is_dark = self._is_dark(str(colors.get("background") or colors.get("bg_primary") or ""))
        try:
            self._bridge.set_context(
                is_dark,
                str(ctx.get("project_root") or ""),
                str(ctx.get("project_name") or ""),
            )
        except Exception as e:  # noqa: BLE001
            logger.warning(f"[{PLUGIN_NAME}] 推送上下文失败: {e}")

    @staticmethod
    def _is_dark(color: str) -> bool:
        c = (color or "").strip().lstrip("#")
        if len(c) == 3:
            c = "".join(ch * 2 for ch in c)
        if len(c) != 6:
            return False
        try:
            r, g, b = int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)
        except ValueError:
            return False
        return (r * 299 + g * 587 + b * 114) / 1000 < 128

    def on_theme_changed(self, *args, **kwargs) -> None:
        self._push_theme()

    def closeEvent(self, event) -> None:  # noqa: N802
        try:
            if self._bridge is not None:
                self._bridge.shutdown()
        except Exception:  # noqa: BLE001
            pass
        super().closeEvent(event)
