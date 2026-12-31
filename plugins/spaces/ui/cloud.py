"""官方资料空间使用独立网页视图。本机编辑器的 WebChannel 永远不绑定到远程页面。"""

import sys
import weakref
from pathlib import Path

from drifox_zero.sdk import WebView, caps_for, isDarkTheme
from PyQt5.QtCore import Qt, QUrl, QTimer
from PyQt5.QtGui import QDesktopServices, QIcon, QPixmap
from PyQt5.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QMenu,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from .files import library

PANELS = weakref.WeakSet()
PATHS = {
    "back": "M15 5l-7 7 7 7",
    "forward": "M9 5l7 7-7 7",
    "refresh": "M20 5v6h-6M20 11a8 8 0 1 0-1.6 6",
    "open": "M10 5H5v14h14v-5M13 4h7v7M20 4l-9 9",
    "more": "M5 12h.2M12 12h.2M19 12h.2",
    "home": "M3 11l9-8 9 8M5 10v10h5v-6h4v6h5V10",
}


def icon(key, color):
    image = QPixmap()
    width = 3 if key == "more" else 1.65
    svg = f'<svg xmlns="http://www.w3.org/2000/svg" width="32" height="32" viewBox="0 0 24 24"><path stroke="{color}" stroke-width="{width}" fill="none" stroke-linecap="round" stroke-linejoin="round" d="{PATHS[key]}"/></svg>'
    image.loadFromData(svg.encode(), "SVG")
    return QIcon(image)


class SpacePanel(QWidget):
    def __init__(self, parent=None, context=None):
        super().__init__(parent)
        self.context = context or {}
        self.provider = self.local = self.cloud = None
        self.pending = None
        self._stopped = False
        self.target = library.HOME
        self.location = QUrl()
        self.buttons = {}
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(0)
        self.bar = QFrame(self)
        self.bar.setObjectName("spacesBar")
        row = QHBoxLayout(self.bar)
        row.setContentsMargins(7, 4, 7, 4)
        row.setSpacing(1)
        for key, title in (
            ("back", "后退"),
            ("forward", "前进"),
            ("refresh", "重新加载"),
            ("home", "资料空间首页"),
        ):
            row.addWidget(self.button(key, title, lambda _, k=key: self.navigate(k)))
        self.origin = QLabel(self.bar)
        self.origin.setTextFormat(Qt.PlainText)
        self.origin.setAlignment(Qt.AlignCenter)
        self.origin.setMinimumWidth(0)
        row.addWidget(self.origin, 1)
        row.addWidget(
            self.button("open", "在系统浏览器中打开官方资料空间", self.external)
        )
        row.addWidget(self.button("more", "更多", self.menu))
        self.return_button = QPushButton("返回 ChatGPT Space", self.bar)
        self.return_button.clicked.connect(lambda: self.official())
        row.addWidget(self.return_button)
        self.return_button.hide()
        box.addWidget(self.bar)
        self.pages = QStackedWidget(self)
        box.addWidget(self.pages, 1)
        self.notice = QLabel("正在连接 ChatGPT Space…", self)
        self.notice.setAlignment(Qt.AlignCenter)
        self.notice.setWordWrap(True)
        self.pages.addWidget(self.notice)
        self.on_theme_changed()
        PANELS.add(self)

    def button(self, key, title, fn):
        button = QPushButton(self.bar)
        button.setToolTip(title)
        button.setAccessibleName(title)
        button.setFixedSize(29, 28)
        button.setCursor(Qt.PointingHandCursor)
        button.clicked.connect(fn)
        self.buttons[key] = button
        return button

    def on_theme_changed(self, *_):
        dark = isDarkTheme()
        ink, paper, hover, border = (
            ("#d5d5d5", "#212121", "#353535", "#343434")
            if dark
            else ("#585a5c", "#ffffff", "#f1f1f1", "#ededed")
        )
        self.bar.setStyleSheet(f"""
            QFrame#spacesBar {{background:{paper};border:0;border-bottom:1px solid {border}}}
            QLabel,QPushButton {{color:{ink};font-size:12px;background:transparent;border:none}}
            QPushButton {{border-radius:8px;padding:4px}}
            QPushButton:hover {{background:{hover}}}
        """)
        for key, button in self.buttons.items():
            button.setIcon(icon(key, ink))
        if self.local:
            self.local.on_theme_changed()

    def set_context(self, context):
        self.context = context or {}
        if self.local:
            self.local.set_context(context)
        self.on_theme_changed()

    def set_context_provider(self, provider):
        self.provider = provider
        if self.local:
            self.local.set_context_provider(provider)

    def show_card(self):
        self.show()

    def showEvent(self, event):
        super().showEvent(event)
        if self._stopped:
            return
        if self.pending is not None:
            data, self.pending = self.pending, None
            self.on_card_revealed(data)
        elif not self.cloud and not self.local:
            self.official()

    def on_card_revealed(self, payload):
        if not payload or self._stopped:
            return
        if not self.isVisible():
            self.pending = payload
        elif payload.get("id") or payload.get("query") or payload.get("local"):
            self.offline(payload)
        else:
            self.official(library.space_url(payload.get("url")) or library.HOME)

    def base(self):
        ctx = (self.provider() if callable(self.provider) else self.context) or {}
        caps = ctx.get("capabilities")
        root = (
            caps.get("storage.data_dir")
            if caps is not None
            else caps_for("storage.data_dir", plugin="spaces", surface="ui")
        )
        path = root() if callable(root) else root
        if not path:
            raise ValueError("请授予插件数据目录权限。")
        return Path(path) / "plugin_data" / "spaces" / "web"

    def new_view(self):
        base = self.base()
        if sys.platform == "darwin" and QApplication.platformName() == "cocoa":
            try:
                from .mac_web import MacWeb

                return MacWeb(self.pages, base)
            except (ImportError, RuntimeError, AttributeError, TypeError, LookupError):
                pass
        base.mkdir(parents=True, exist_ok=True)
        view = WebView(self.pages, storage_dir=base, isolated=True)
        view.setInputMethodPersistent(True)
        view.popupRequested.connect(self.popup)
        return view

    def official(self, url=""):
        if self._stopped:
            return
        if url:
            self.target = library.space_url(url) or library.HOME
        self.return_button.hide()
        for button in self.buttons.values():
            button.show()
        if self.cloud:
            self.pages.setCurrentWidget(self.cloud)
            if url:
                self.cloud.setUrl(QUrl(self.target))
            else:
                self.changed(self.cloud.url())
            return
        self.origin.setText("chatgpt.com")
        try:
            self.cloud = view = self.new_view()
            self.pages.addWidget(view)
            self.pages.setCurrentWidget(view)
            view.urlChanged.connect(self.changed)
            view.renderProcessTerminated.connect(self.failed)
            view.loadFinished.connect(self.loaded)
            view.setUrl(QUrl(self.target))
        except Exception:
            self.failed()

    def failed(self, *_):
        if self._stopped:
            return
        self.notice.setText(
            "无法打开 ChatGPT Space。请检查网络后重新加载，或点右上角在系统浏览器中打开。"
        )
        if not self.local or self.pages.currentWidget() != self.local:
            self.pages.setCurrentWidget(self.notice)
        self.dispose_cloud()

    def loaded(self, ok):
        if self.sender() != self.cloud or not self.cloud:
            return
        if ok:
            self.changed(self.cloud.url())
        elif self.pages.currentWidget() == self.cloud:
            self.origin.setText("加载失败，请重试或用浏览器打开")

    def changed(self, url):
        if self.pages.currentWidget() != self.cloud:
            return
        self.location = QUrl(url)
        self.origin.setText(url.host() or "ChatGPT Space")
        if library.space_url(url.toString()):
            self.target = url.toString()

    def popup(self, url):
        if not self.cloud or self.pages.currentWidget() != self.cloud:
            return
        u = QUrl(url, QUrl.StrictMode)
        if u.scheme() == "https" and u.host() and not u.userInfo():
            self.cloud.setUrl(u)

    def navigate(self, key):
        if not self.cloud:
            self.official()
        elif key == "home":
            self.official(library.HOME)
        else:
            getattr(self.cloud, "reload" if key == "refresh" else key)()

    def link(self):
        url, ok = QInputDialog.getText(
            self, "打开资料空间链接", "粘贴来自 chatgpt.com/space 的链接"
        )
        if ok:
            value = library.space_url(url.strip())
            if value:
                self.official(value)
            else:
                self.origin.setText("请使用官方资料空间链接")
                QTimer.singleShot(3000, self.restore_origin)

    def restore_origin(self):
        if self.cloud:
            self.changed(self.cloud.url())

    def external(self):
        if not QDesktopServices.openUrl(QUrl(self.target)):
            self.origin.setText("系统浏览器无法打开链接")

    def menu(self):
        button = self.buttons["more"]
        menu = QMenu(self)
        menu.addAction("打开资料空间链接…", self.link)
        menu.addAction(
            "复制资料空间链接", lambda: QApplication.clipboard().setText(self.target)
        )
        menu.addAction("在系统浏览器中打开", self.external)
        menu.addSeparator()
        menu.addAction("本机资料（独立存储）", lambda: self.offline())
        menu.exec_(button.mapToGlobal(button.rect().bottomLeft()))
        menu.deleteLater()

    def offline(self, payload=None):
        if not self.local:
            from .page import SpacePage

            self.local = SpacePage(self.pages, self.context)
            self.local.set_context_provider(self.provider)
            self.pages.addWidget(self.local)
        if payload:
            self.local.on_card_revealed(payload)
        self.pages.setCurrentWidget(self.local)
        self.return_button.show()
        self.origin.setText("本机资料 · 未同步")
        for button in self.buttons.values():
            button.hide()

    def dispose_cloud(self):
        if self.cloud:
            view, self.cloud = self.cloud, None
            self.pages.removeWidget(view)
            if hasattr(view, "shutdown"):
                view.shutdown()
            view.deleteLater()

    def shutdown(self):
        self._stopped = True
        self.dispose_cloud()
        if self.local:
            self.local.shutdown()
