"""本机网页的侧栏容器。网络和进程等待不进入 Qt 事件循环。"""

import json
import threading
from pathlib import Path

from PyQt5 import sip
from PyQt5.QtCore import QTimer, Qt, QUrl, pyqtSignal
from PyQt5.QtGui import QDesktopServices, QIcon
from PyQt5.QtWidgets import (
    QFileDialog, QHBoxLayout, QLabel, QMenu, QMessageBox, QVBoxLayout, QWidget,
)

from .local import Local


def explanation(exc):
    if isinstance(exc, PermissionError):
        return "访问或进程启动未获授权。可自行启动本机服务后重新加载。"
    if isinstance(exc, RuntimeError):
        return str(exc)[:240]
    if isinstance(exc, OSError):
        return "未能完成连接或读写，请检查网络、端口和目录权限。"
    if isinstance(exc, ValueError):
        return "请检查插件配置、端口和服务返回的内容。"
    return "操作未完成，请核对上游版本、运行环境和插件权限。"


class Workspace(QWidget):
    progress = pyqtSignal(str)
    finished = pyqtSignal(object, object, str)
    permission = pyqtSignal(object, object)

    def __init__(self, parent, app):
        super().__init__(parent)
        self.app = app
        self.closed = self.online = self.busy = self.authorized = False
        self.run = self.view = None
        self.progress.connect(self.notice)
        self.finished.connect(self._finish)
        self.permission.connect(self._authorize_send)
        self.ask_on_send = getattr(app, "ASK_ON_SEND", False)
        self.asking = False
        self.setObjectName("localWorkspace")
        self.setAttribute(Qt.WA_StyledBackground)
        self.refresh_theme()
        self._build()
        self.clock = QTimer(self)
        self.clock.timeout.connect(self._tick)
        self.clock.start(500)
        self.watch = QTimer(self)
        self.watch.setSingleShot(True)
        self.watch.timeout.connect(self._failed)

    def _build(self):
        from drifox_zero.sdk import PrimaryPushButton, PushButton

        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(0)
        row = QHBoxLayout()
        row.setContentsMargins(10, 6, 10, 6)
        row.setSpacing(7)
        self.badge = QLabel(self.app.TITLE)
        self.badge.setMinimumWidth(0)
        row.addWidget(self.badge, 1)
        self.model = PushButton("连接模型", self)
        self.model.clicked.connect(self._toggle)
        self.model.hide()
        row.addWidget(self.model)
        self.browser = PushButton("浏览器打开", self)
        self.browser.clicked.connect(self._browse)
        self.browser.hide()
        row.addWidget(self.browser)
        self.more = PushButton("更多 ▾", self)
        self.more.clicked.connect(self._menu)
        row.addWidget(self.more)
        box.addLayout(row)
        self.info = QLabel(self)
        self.info.setWordWrap(True)
        self.info.setTextFormat(Qt.PlainText)
        self.info.setContentsMargins(14, 6, 14, 8)
        self.info.hide()
        box.addWidget(self.info)
        self.guide = QWidget(self)
        box.addWidget(self.guide, 1)
        guide = QVBoxLayout(self.guide)
        guide.setContentsMargins(28, 16, 28, 30)
        guide.setSpacing(14)
        guide.addStretch()
        icon = QLabel(self)
        icon.setPixmap(QIcon(str(Path(self.app.__file__).parents[1] / "icon.svg")).pixmap(54, 54))
        guide.addWidget(icon, 0, Qt.AlignHCenter)
        self.head = QLabel(self.app.TITLE)
        self.head.setStyleSheet("font-size: 24px; font-weight: 600")
        guide.addWidget(self.head, 0, Qt.AlignHCenter)
        detail = QLabel(self.app.INTRO)
        detail.setAlignment(Qt.AlignCenter)
        detail.setContentsMargins(8, 0, 8, 6)
        detail.setWordWrap(True)
        description = QHBoxLayout()
        description.addStretch(1)
        description.addWidget(detail, 4)
        description.addStretch(1)
        guide.addLayout(description)
        self.start = PrimaryPushButton("安装并启动", self)
        self.start.clicked.connect(self._start)
        self.choose = PushButton("选择已有目录…", self)
        self.choose.clicked.connect(self._choose)
        self.reload = PushButton("重新加载", self)
        self.reload.clicked.connect(self._reload)
        for button in (self.start, self.choose, self.reload):
            button.setMinimumWidth(165)
            guide.addWidget(button, 0, Qt.AlignHCenter)
        guide.addStretch()

    def refresh_theme(self):
        from drifox_zero.sdk import Colors

        Colors.refresh()
        self.setStyleSheet(f"QWidget#localWorkspace {{background: {Colors.CARD_BG_SOLID};}}"
                           f"QWidget#localWorkspace QLabel {{ color: {Colors.TEXT_PRIMARY}; }}")

    def notice(self, value):
        self.info.setText(value)
        self.info.setVisible(bool(value))

    def _menu(self):
        menu = QMenu(self)
        if self.online:
            for label, fn in self.app.ACTIONS:
                menu.addAction(label, lambda checked=False, fn=fn: fn(self)).setEnabled(not self.busy)
            if self.view:
                menu.addAction("引用选中文字", self._quote)
            menu.addSeparator()
        menu.addAction("重新加载", self._reload).setEnabled(not self.busy)
        if self.run and self.run.root.is_dir():
            menu.addAction("打开应用目录", lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.run.root))))
        menu.addAction("插件设置", self._settings)
        menu.addAction("安装说明", lambda: QDesktopServices.openUrl(QUrl(self.app.HELP)))
        menu.exec_(self.more.mapToGlobal(self.more.rect().bottomLeft()))
        menu.deleteLater()

    def _settings(self):
        jump = self.app.capability("ui.settings.open")
        if not jump or not jump(section="config"):
            self.notice("请从插件管理打开本插件设置。")

    def _choose(self):
        folder = QFileDialog.getExistingDirectory(self, "选择已配置好的 " + self.app.TITLE + " 目录")
        if not folder:
            return
        try:
            self.app.validate(Path(folder))
            save = self.app.capability("plugin.config.write")
            if not save or not save("install_dir", folder):
                raise RuntimeError("未能保存目录，请在插件设置中填写。")
            self._connect("start")
        except Exception as exc:
            self.notice(explanation(exc))

    def _browse(self):
        if self.online:
            QDesktopServices.openUrl(QUrl(self.run.url))

    def _quote(self):
        view = self.view
        origin = json.dumps(self.run.origin)

        def selected(text):
            if sip.isdeleted(self) or self.view is not view:
                return
            if text:
                self.write(text, self.app.TITLE)
            else:
                self.notice("请先在当前应用中选中文字。")

        view.page().runJavaScript(f"location.origin === {origin} ? String(getSelection()).slice(0,32000) : ''",
                                  selected)

    def write(self, text, title=None):
        send = self.app.capability("input.write")
        try:
            if send:
                result = send("", append=True, context_title=title, context_text=text) if title else send(
                    text, append=True)
                if result is not False:
                    self.notice("已放入主窗，尚未发送。")
                    return
        except Exception:
            pass
        self.notice("主窗输入不可用。" + ("" if title else "已保存至 " + text))

    def task(self, work, done):
        if self.busy or self.closed:
            return
        self.busy = True
        for button in (self.choose, self.start, self.reload):
            button.setEnabled(False)

        def execute():
            result, error = None, ""
            try:
                result = work()
            except Exception as exc:
                error = explanation(exc)
            if not sip.isdeleted(self) and not self.closed:
                self.finished.emit(done, result, error)

        threading.Thread(target=execute, daemon=True, name=self.app.NAME + "-work").start()

    def _finish(self, done, result, error):
        if self.closed:
            return
        self.busy = False
        for button in (self.choose, self.start, self.reload):
            button.setEnabled(True)
        if error:
            if not self.online:
                self._offline()
            self.notice(error)
            return
        try:
            done(result)
        except Exception as exc:
            self.notice(explanation(exc))

    def show_card(self):
        self.show()
        if not self.busy and not self.closed:
            try:
                current = Local(self.app)
                if self.view and self.run.key == current.key:
                    return
            except Exception:
                pass
            self._connect("auto")

    def _start(self):
        self._connect("install" if self.run.managed and not self.run.root.exists() else "start")

    def _reload(self):
        self._connect("auto")

    def _connect(self, action):
        if self.busy or self.closed:
            return
        self._detach()
        self._pause()
        self._drop()
        self.online = False
        self.model.hide()
        self.browser.hide()
        self.guide.show()
        self.start.hide()
        self.choose.hide()
        try:
            self.run = Local(self.app)
        except Exception as exc:
            self.notice(explanation(exc))
            return
        run = self.run
        def progress(message):
            if not self.closed and not sip.isdeleted(self):
                self.progress.emit(message)

        run.progress = progress
        self.badge.setText(f"{self.app.TITLE}  ·  {run.port}")
        self.notice("正在检查本机服务…")
        self.task(lambda: run.connect(action), self._connected)

    def _offline(self):
        if self.run:
            install = self.run.managed and not self.run.root.exists()
            self.start.setText("安装并启动" if install else "启动服务")
            self.start.show()
            self.choose.show()

    def _connected(self, state):
        if state != "online":
            if state == "offline":
                self._offline()
                self.notice("本机服务尚未启动。已有服务可在「更多」中设置对应端口。")
            elif state == "protected":
                self.notice("服务需要验证，请检查本机认证配置。")
            else:
                self.notice("端口上运行的是其他服务或版本不兼容。请在「更多」中更改端口。")
            return
        self.online = True
        self.browser.show()
        self.model.setVisible(bool(self.run.bridge))
        self._attach()
        self._tick()
        self.notice("正在载入原版网页…")
        try:
            from drifox_zero.sdk import WebView

            if hasattr(self.app, "web_view"):
                view = self.view = self.app.web_view(self, self.run)
            else:
                view = self.view = WebView(self, storage_dir=self.run.base / "web" / str(self.run.port))
            if hasattr(self.app, "script"):
                view.page().setUserContent(scripts=[self.app.script(self.run)], remote=True)
            view.loadFinished.connect(self._loaded)
            view.renderProcessTerminated.connect(self._failed)
            self.layout().addWidget(view, 1)
            self.guide.hide()
            view.show()
            self.retried = False
            self.watch.start(45000)
            view.setUrl(QUrl(self.run.url))
        except Exception:
            self._failed()

    def _loaded(self, ok):
        if self.sender() is not self.view:
            return
        self.watch.stop()
        if not ok:
            self._failed()
            return
        self.notice("")
        if hasattr(self.app, "empty_page"):
            view = self.view

            def check(empty):
                if sip.isdeleted(self) or view is not self.view or not empty:
                    return
                if self.retried:
                    self._drop()
                    self.guide.show()
                    self.notice("工作台未能加载，可用浏览器打开。")
                    return
                self.retried = True
                self.watch.start(45000)
                view.page().runJavaScript("location.reload()", lambda _: None)

            view.page().runJavaScript(self.app.empty_page(self.run), check)

    def _failed(self, *_):
        if self.sender() and self.sender() not in (self, self.view, self.watch):
            return
        self._drop()
        self.guide.show()
        self.notice("本机服务已启动。内嵌页面未能加载，可用浏览器打开。")

    def _drop(self):
        self.watch.stop()
        if self.view:
            view, self.view = self.view, None
            view.hide()
            view.deleteLater()

    def _attach(self):
        if self.ask_on_send and self.online and self.isVisible() and self.run.bridge:
            self.run.bridge.authorize = self._request_permission
            self.run.bridge.report = self.progress.emit

    def _request_permission(self):
        if self.closed or sip.isdeleted(self):
            return
        done = threading.Event()
        self.permission.emit(self.run.bridge, done)
        done.wait(90)
        done.set()

    def _authorize_send(self, bridge, done):
        try:
            if (not self.closed and self.isVisible() and self.online and self.run.bridge is bridge
                    and not bridge.remaining and not done.is_set() and not self.asking):
                self._confirm(bridge, done)
        finally:
            done.set()

    def _tick(self):
        if not self.online or not self.run.bridge:
            return
        if self.run.bridge.closed:
            self.authorized = False
            self.model.hide()
            self.online = False
            self.browser.hide()
            self.notice("本机进程已退出，请从「更多」重新加载。")
            return
        left = self.run.bridge.remaining
        if self.authorized and not left and not self.run.bridge.sessions:
            self._pause(cancel=False)
            if not self.info.text():
                self.notice("本轮次数已用完，下次发送时重新确认。" if self.ask_on_send
                            else "本轮模型次数已用完，可再次点击「连接模型」。")
        label = "暂停 · 不限次数" if left == float("inf") else f"暂停 · 剩余 {left}"
        self.model.setText(label if left else ("发送时连接模型" if self.ask_on_send else "连接模型"))

    def _toggle(self):
        if self.busy or not self.online or not self.run.bridge:
            return
        if self.run.bridge.remaining:
            self._pause()
            self._tick()
            return
        self._confirm(self.run.bridge)

    def _confirm(self, bridge, pending=None):
        if self.asking:
            return
        count = self.run.options["budget"]
        amount = f"最多发起 {count} 次" if count else "不限次数地发起"
        detail = "角色对话和上下文将发送给当前模型，可能产生费用。切离工作页会暂停新请求。"
        if self.ask_on_send:
            detail = "会发送角色上下文、文字、语音转写及已附加的画面。可能产生费用。切离工作页会暂停。"
        self.asking = True
        try:
            choice = QMessageBox.question(self, "使用 DriFox 当前模型",
                    f"允许 {self.app.TITLE} 本轮{amount}聊天请求？" + detail,
                    QMessageBox.Yes | QMessageBox.Cancel, QMessageBox.Cancel)
        finally:
            self.asking = False
        if self.closed or sip.isdeleted(self) or not self.isVisible() or bridge is not self.run.bridge:
            return
        if pending and pending.is_set():
            self.notice("本次授权等待超时，请重发。")
            return
        if choice != QMessageBox.Yes:
            self.notice("未授权，本条消息没有发送到模型。")
            return
        if not self.app.capability("engine.session"):
            self.notice("请先授予模型会话权限。")
            return
        self.notice("")
        self.authorized = True
        bridge.enable(count)
        self._tick()
        if hasattr(self.app, "play"):
            run = self.run
            def resume():
                try:
                    self.app.play(run, True)
                except Exception:
                    run.bridge.pause()
                    raise

            self.task(resume, lambda _: self.notice(""))

    def _pause(self, cancel=True):
        if not self.run or not self.run.bridge:
            return
        run = self.run
        if cancel:
            run.bridge.pause()
        if self.authorized and hasattr(self.app, "play"):
            def stop():
                try:
                    self.app.play(run, False)
                except Exception:
                    pass

            threading.Thread(target=stop, daemon=True).start()
        self.authorized = False

    def showEvent(self, event):
        super().showEvent(event)
        self._attach()

    def _detach(self):
        if self.run and self.run.bridge and self.run.bridge.authorize == self._request_permission:
            self.run.bridge.authorize = None
            self.run.bridge.report = None

    def hideEvent(self, event):
        self._detach()
        self._pause()
        super().hideEvent(event)

    def shutdown(self):
        if self.closed:
            return
        self.closed = True
        self.clock.stop()
        self._detach()
        self._pause()
        if self.run:
            self.run.cancel.set()
        self._drop()
