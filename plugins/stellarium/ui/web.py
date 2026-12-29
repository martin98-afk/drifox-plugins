"""直接在 DriFox 中打开原版 Stellarium Web，桌面模式在菜单中按需启动。"""

from __future__ import annotations

import weakref
from concurrent.futures import Future, InvalidStateError
from pathlib import Path

from PyQt5 import sip
from PyQt5.QtCore import Qt, QTimer
from PyQt5.QtWidgets import (
    QFileDialog, QHBoxLayout, QLabel, QLineEdit, QMenu, QPushButton, QSizePolicy,
    QStackedWidget, QVBoxLayout, QWidget,
)

from .observe import Observe
from .page import SkyPage, cap
from .sky import observation, web_command
from .web_session import Session

WEB_PAGES = weakref.WeakSet()
BAR = """
QWidget#skyBar {background:#0e1727;border-bottom:1px solid #263449}
#skyBar QPushButton, #skyBar QLineEdit {
  border:1px solid transparent; border-radius:7px; color:#d5e2f5;
  background:transparent; min-height:20px; font-size:13px; padding:4px 8px;
}
#skyBar QLineEdit {background:#18263c; border-color:#2a3c56;}
#skyBar QLineEdit:focus {border-color:#86b9ff;}
#skyBar QPushButton:hover {background:#253754;}
#skyBar QPushButton:pressed {background:#314767;}
#skyBar QPushButton#share {color:#b4d7ff; background:#1b3352;}
#skyBar QPushButton#share:hover {background:#24446c;}
#skyBar QPushButton:disabled {color:#697a92;}
#skyBar QLabel {color:#a7c7ed; font-size:13px;}
"""


class WebSky(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("stellariumWeb")
        self.setStyleSheet("QWidget#stellariumWeb {background:#090f1a;}")
        self.setAttribute(Qt.WA_StyledBackground)
        self.session = Session(self)
        self.desktop = None
        self._disposed = False
        self.session.status.connect(self._status)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.bar = QWidget()
        self.bar.setObjectName("skyBar")
        self.bar.setStyleSheet(BAR)
        self.row = QHBoxLayout(self.bar)
        self.row.setSpacing(4)
        self.row.setContentsMargins(10, 7, 9, 7)
        self.search = QLineEdit()
        self.search.setPlaceholderText("中文天体名或编号，如木星、M42")
        self.search.setMinimumWidth(55)
        self.search.setAttribute(Qt.WA_MacShowFocusRect, False)
        self.search.returnPressed.connect(self._focus)
        self.row.addWidget(self.search, 1)
        self.locate = self._button("定位", self._focus)
        self.notice = QLabel()
        self.notice.setTextFormat(Qt.PlainText)
        self.notice.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.row.addWidget(self.notice, 1)
        self.retry = self._button("重新加载", self._reload)
        self.settings = self._button("观测设置", lambda: self.request("status", done=self._settings))
        self.tour = self._button("地平线上", self._tour)
        self.share = self._button("引用到对话", lambda: self.request("status", done=self._quote))
        self.share.setObjectName("share")
        self.more = self._button("•••", self._menu)
        self.more.setToolTip("更多操作")
        self.tools = [self.search, self.locate, self.settings, self.tour, self.share]
        self.stack = QStackedWidget()
        self.stack.addWidget(QWidget())
        self.stack.setMinimumSize(250, 190)
        layout.addWidget(self.bar)
        layout.addWidget(self.stack, 1)
        self._status("正在打开星图…")
        WEB_PAGES.add(self)

    def _button(self, name, fn):
        b = QPushButton(name)
        b.setCursor(Qt.PointingHandCursor)
        b.clicked.connect(lambda: fn())
        self.row.addWidget(b)
        return b

    def _arrange(self):
        web = not self._desktop_active()
        idle = web and self.session.ready and not self.notice.text()
        self.search.setVisible(idle)
        self.locate.setVisible(idle)
        self.notice.setVisible(not idle)
        self.retry.setVisible(web and not self.session.ready and not self.session.timer.isActive())
        self.tour.setVisible(web and self.session.ready and self.width() >= 545)
        for b in (self.share, self.settings):
            b.setVisible(web and self.session.ready and self.width() >= 420)
        self.more.setText("•••" if web else "返回 Web 星图")
        self.share.setText("引用" if self.width() < 600 else "引用到对话")

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._arrange()

    def _desktop_active(self):
        return self.desktop is not None and self.stack.currentWidget() is self.desktop

    def _status(self, message):
        if self._disposed or self._desktop_active():
            return
        self.notice.setText(message)
        self.notice.setToolTip(message)
        for widget in self.tools:
            widget.setEnabled(self.session.ready)
        self._arrange()

    def _feedback(self, message):
        self._status(message)
        def clear():
            if not sip.isdeleted(self) and self.session.ready and self.notice.text() == message:
                self._status("")
        QTimer.singleShot(3800, clear)

    def show_card(self):
        self.show()
        if not self._desktop_active():
            self._open()

    def _open(self):
        if self._disposed:
            return
        if not self.session.view:
            try:
                from drifox_zero.sdk import WebView

                root = cap("storage.data_dir")
                data = Path(root() if callable(root) else root).absolute() / "plugin_data" / "stellarium" / "web"
                view = WebView(self.stack, storage_dir=data)
                if hasattr(view, "setInputMethodPersistent"):
                    view.setInputMethodPersistent(True)
                self.stack.addWidget(view)
                self.stack.setCurrentWidget(view)
                self.session.attach(view)
            except Exception:
                self._status("无法启动 DriFox 网页组件，请重新加载。")
        elif self._desktop_active():
            self.stack.setCurrentWidget(self.session.view)
            self._status("" if self.session.ready else "正在连接星图…")

    def _desktop(self):
        if not self.desktop:
            self.desktop = SkyPage(self.stack)
            self.stack.addWidget(self.desktop)
        self.stack.setCurrentWidget(self.desktop)
        self.notice.setText("独立桌面版 · 快照与远程控制")
        self._arrange()
        self.desktop.show_card()

    def _reload(self):
        if self.session.view:
            self.session.load()
        else:
            self._open()

    def on_card_revealed(self, payload=None):
        payload = payload or {}
        if payload.get("backend") == "desktop":
            self._desktop()
            return True
        promise = payload.get("reply")
        if isinstance(promise, Future) and promise.cancelled():
            return False
        self._open()
        action = payload.get("action", "open")
        if action == "open":
            return True
        if not isinstance(promise, Future) or not isinstance(payload.get("args"), dict):
            return False

        def deliver(reply):
            try:
                promise.set_result(reply)
            except InvalidStateError:
                return
            if reply.get("error") and not self._disposed and self.session.ready:
                self._feedback(reply["error"])

        self.session.send(action, payload["args"], deliver, promise.cancelled)
        return True

    def request(self, action, args=None, done=None):
        def receive(reply):
            if self._disposed:
                return
            try:
                if reply.get("error"):
                    self._feedback(reply["error"])
                elif done:
                    done(reply["data"])
            except (ValueError, KeyError, TypeError, AttributeError):
                self._feedback("原站数据格式已改变，请重新加载。")
        self.session.send(action, args or {}, receive)

    def _focus(self, target=None):
        try:
            args = web_command("view", {"target": target or self.search.text()})
        except ValueError as exc:
            self._feedback(str(exc))
            return
        self.request("view", args, lambda _: self.search.clear())

    def _settings(self, state):
        Observe(self, state).open()

    def _tour(self):
        self.request("tour", web_command("tour", {}), self._targets)

    def _targets(self, data):
        menu = QMenu(self)
        menu.setAttribute(Qt.WA_DeleteOnClose)
        menu.addSection("地平线上方 · 未考虑光照与天气")
        for obj in data["targets"]:
            action = menu.addAction(f"{obj['target']}　高度 {obj['altitude']:.1f}°　方位 {obj['azimuth']:.1f}°")
            action.triggered.connect(lambda _, name=obj["target"]: self._focus(name))
        if not data["targets"]:
            menu.addAction("暂无地平线上方的精选天体").setEnabled(False)
        anchor = self.tour if self.tour.isVisible() else self.more
        menu.popup(anchor.mapToGlobal(anchor.rect().bottomLeft()))

    def _quote(self, state):
        try:
            cap("input.write")("", append=True, context_title="Stellarium Web · 观测记录",
                               context_text=observation(state))
            cap("ui.card.hide")("stellarium:sky", global_scope=True)
        except Exception:
            self._feedback("无法引用，请检查输入框权限。")

    def _save(self):
        frame = self.session.view.grab()
        path, _ = QFileDialog.getSaveFileName(self, "保存星图画面", "stellarium-web.png", "PNG 图片 (*.png)")
        if path:
            self._feedback("已保存星图画面" if frame.save(path, "PNG") else "无法保存，请检查路径。")

    def _menu(self):
        if self._desktop_active():
            self._open()
            return
        menu = QMenu(self)
        menu.setAttribute(Qt.WA_DeleteOnClose)
        if self.session.ready:
            if not self.tour.isVisible():
                menu.addAction("地平线上", self._tour)
            if not self.settings.isVisible():
                menu.addAction("观测设置", lambda: self.request("status", done=self._settings))
                menu.addAction("引用到对话", lambda: self.request("status", done=self._quote))
            menu.addAction("回到现在", lambda: self.request("view", {"mjd": "now", "running": True}))
            menu.addAction("复原初始视角", lambda: self.request("restore"))
            menu.addAction("保存星图画面…", self._save)
            menu.addSeparator()
        menu.addAction("重新加载", self._reload)
        menu.addAction("独立桌面版…", self._desktop)
        menu.popup(self.more.mapToGlobal(self.more.rect().bottomRight()))

    def shutdown(self):
        if self._disposed:
            return
        self._disposed = True
        self.session.shutdown()
        if self.desktop and not sip.isdeleted(self.desktop):
            self.desktop.shutdown()
