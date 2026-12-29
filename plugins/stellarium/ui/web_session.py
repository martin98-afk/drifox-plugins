"""当前卡片的 Servo 会话。按序执行星图操作，页面切换时不重建 WebGL 上下文。"""

from __future__ import annotations

import json
import time
from collections import deque
from pathlib import Path

from PyQt5 import sip
from PyQt5.QtCore import QObject, QTimer, QUrl, pyqtSignal

URL = "https://stellarium.com/sky/"
GUARD = "location.origin === 'https://stellarium.com' && location.pathname.startsWith('/sky/')"
ENGINE = (Path(__file__).parent / "web_engine.js").read_text(encoding="utf-8")


def command_script(serial, action, args):
    data = json.dumps([serial, action, args], ensure_ascii=True, allow_nan=False)
    return f"({GUARD}) && window.driFoxSky?.request(...{data})"


class Session(QObject):
    status = pyqtSignal(str)

    def __init__(self, parent):
        super().__init__(parent)
        self.view = None
        self.ready = self.waiting = self.closed = False
        self.attempt = self.generation = self.serial = self.navigation = 0
        self.queue = deque()
        self.timer = QTimer(self)
        self.timer.setInterval(145)
        self.timer.timeout.connect(self.tick)

    def attach(self, view):
        self.view = view
        view.loadFinished.connect(self._loaded)
        view.renderProcessTerminated.connect(self._crashed)
        view.urlChanged.connect(self._navigated)
        self.load()

    def load(self, retry=False):
        if not retry:
            self.attempt = 0
            self._cancel("页面已重新加载，操作已取消。")
        # 站内切换天体也会触发 Servo 的 loadStarted。只认本次主动导航注入的文档序号，
        # 避免切换目标打断工具，或重载时旧文档提前应答。
        self.navigation += 1
        self.view.page().setUserContent(scripts=[f"{ENGINE}({self.navigation})"], remote=True)
        self.generation += 1
        self.ready = self.waiting = False
        self.started = time.monotonic()
        self.timer.start()
        self.status.emit("正在重新连接星图…" if self.attempt else "正在加载 Stellarium Web…")
        self.view.setUrl(QUrl(URL))

    def _navigated(self, url):
        if self.closed or url.isEmpty() or url.toString() == "about:blank":
            return
        if not url.toString().startswith(URL):
            self._fail("当前网页不在星图内。点「重新加载」返回。")

    def _loaded(self, ok):
        if self.closed or self.ready or not self.view.url().toString().startswith(URL):
            return
        if not ok:
            self._retry()
            return
        self.tick()

    def _crashed(self, *_):
        if not self.closed:
            self._fail("星图渲染进程已退出，请重新加载。")

    def _retry(self):
        if self.attempt:
            self._fail("星图未就绪，请检查网络后重新加载。")
            return
        self.attempt += 1
        self.load(retry=True)

    def _cancel(self, message):
        self.generation += 1
        self.waiting = False
        self.timer.stop()
        while self.queue:
            self.queue.popleft()[3]({"error": message})

    def _fail(self, message):
        self.ready = False
        self._cancel(message)
        self.status.emit(message)

    def shutdown(self):
        self.closed = True
        self._cancel("星图页已关闭。")
        if self.view and not sip.isdeleted(self.view):
            self.view.hide()
            self.view.deleteLater()
        self.view = None

    def send(self, action, args, callback, cancelled=lambda: False):
        if not self.view or self.closed or (not self.ready and not self.timer.isActive()):
            callback({"error": "星图尚未连接，请在工作页重新加载。"})
            return
        if len(self.queue) >= 10:
            callback({"error": "星图有多项操作等待执行，请稍后再试。"})
            return
        self.serial += 1
        self.queue.append((self.serial, action, args, callback, cancelled, time.monotonic() + 55))
        if self.ready:
            self.status.emit("正在读取星图…" if action != "view" else "正在调整星图…")
        self.timer.start()
        self.tick()

    def tick(self):
        if self.closed or not self.view:
            return
        now = time.monotonic()
        if not self.ready and now - self.started > 25:
            self._retry()
            return
        if self.queue:
            serial, action, args, callback, cancelled, deadline = self.queue[0]
            if cancelled() or now > deadline:
                self.queue.popleft()
                self.generation += 1
                self.waiting = False
                self.view.page().runJavaScript(f"({GUARD}) && window.driFoxSky?.cancel({serial})")
                callback({"error": "星图操作已取消或超时。"})
                return
        elif self.ready:
            self.timer.stop()
            self.status.emit("")
            return
        if self.waiting:
            return
        generation = self.generation
        self.waiting = True
        probe = not self.ready
        if probe:
            source = (f"({GUARD}) && window.driFoxSky?.navigation === {self.navigation} "
                      "&& window.driFoxSky.ready()")
        else:
            source = command_script(serial, action, args)

        def finish(raw):
            if sip.isdeleted(self) or self.closed or self.generation != generation:
                return
            self.waiting = False
            if probe:
                if raw is True:
                    self.ready = True
                    self.status.emit("")
                    self.tick()
                return
            if raw in (None, "null"):
                return
            try:
                reply = json.loads(raw) if isinstance(raw, str) and len(raw) < 120000 else {}
                if not isinstance(reply, dict) or not isinstance(reply.get("data"), dict):
                    error = reply.get("error") if isinstance(reply, dict) else None
                    reply = {"error": str(error or "未获得星图响应，请重新加载。")[:350]}
            except ValueError:
                reply = {"error": "星图回执格式异常。"}
            self.queue.popleft()
            if not self.queue:
                self.timer.stop()
                self.status.emit("")
            callback(reply)

        self.view.page().runJavaScript(source, finish)
