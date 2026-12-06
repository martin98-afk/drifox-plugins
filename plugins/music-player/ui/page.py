"""按需打开的音乐工作区。关闭页签时释放网页、音频和本地服务。"""

import json
import shutil
import weakref
from pathlib import Path

from PySide6.QtCore import QEvent, QProcess, QTimer, Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QApplication, QFileDialog, QLabel, QVBoxLayout, QWidget
from qfluentwidgets import isDarkTheme

from music_core import library

PLAYER = Path(__file__).resolve().parents[1] / "player"


def setting(key, default):
    try:
        from app.plugins.sdk import caps_for
        read = caps_for("plugin.config.read", plugin="music-player", surface="ui")
        return read(key, default) if read else default
    except (ImportError, RuntimeError, TypeError, ValueError):
        return default


class MusicPlayerPage(QWidget):
    _instances = weakref.WeakSet()

    def __init__(self, parent=None, context=None):
        super().__init__(parent)
        self._instances.add(self)
        self.process = None
        self.view = None
        self._view_opening = False
        self.layout_box = QVBoxLayout(self)
        self.layout_box.setContentsMargins(0, 0, 0, 0)
        self.layout_box.setSpacing(0)
        self.message = QLabel("正在打开音乐播放器…", self)
        self.message.setAlignment(Qt.AlignCenter)
        self.message.setWordWrap(True)
        self.layout_box.addWidget(self.message)
        self.banner = None
        self.variant = None
        self._appearance = ""
        QApplication.instance().aboutToQuit.connect(self.cleanup)

    def showEvent(self, event):
        super().showEvent(event)
        if self.process is None:
            self.start()

    def event(self, event):
        if event.type() == QEvent.ParentChange and self.parentWidget() is None and getattr(self, "process", None):
            self.cleanup()
        elif event.type() == QEvent.PaletteChange and getattr(self, "view", None):
            appearance = "dark" if isDarkTheme() else "light"
            if appearance != self._appearance:
                self._appearance = appearance
                self.execute("window.drifoxTheme?.(" + json.dumps(appearance) + ")")
        return super().event(event)

    def start(self):
        node = shutil.which("node")
        root = library.data_root()
        if not node or not root:
            self.show_error("播放器需要 Node.js 22.16 或更新版本，以及可写的插件数据目录。")
            return
        self.variant = setting("player_style", "simple")
        if self.variant not in ("simple", "classic"):
            self.variant = "simple"
        from music_core.player_bridge import IDS, migrate
        migrate(root, root / IDS[self.variant])
        self._appearance = "dark" if isDarkTheme() else "light"
        self.message.setText("正在打开音乐播放器…")
        self.message.show()
        proc = QProcess(self)
        self.process = proc
        self.profile_path = root / "web-profile"
        proc.readyReadStandardOutput.connect(self.read_messages)
        proc.readyReadStandardError.connect(lambda: proc.readAllStandardError())
        proc.finished.connect(lambda code, _: self.show_error(f"播放器服务已退出（{code}）") if self.process is proc else None)
        proc.errorOccurred.connect(lambda _: self.show_error(proc.errorString()) if self.process is proc else None)
        proc.start(node, [str(PLAYER / "server.mjs"), str(root), self.variant, self._appearance,
                          str(setting("default_volume", 70)), str(setting("default_server", "netease"))])

    def read_messages(self):
        proc = self.process
        while proc and proc.canReadLine():
            try:
                msg = json.loads(bytes(proc.readLine()).decode("utf-8"))
                if msg["action"] == "ready":
                    self.open_view(msg["url"])
                elif msg["action"] == "banner":
                    self.update_banner(msg["args"].get("text", ""))
                elif msg["action"] == "control":
                    request = msg["request"]
                    def answer(raw, proc=proc, request=request):
                        if self.process is proc:
                            proc.write((json.dumps({"request": request, "value": json.loads(raw or "null")}) + "\n").encode())
                    script = "window.drifoxPlayback?.(" + json.dumps(msg["args"]) + ")"
                    self.execute(script, answer)
                elif "request" in msg:
                    self.reply(proc, msg)
            except (KeyError, ValueError, OSError, ImportError, RuntimeError) as exc:
                self.show_error(str(exc))

    def open_view(self, url):
        """在宿主已经初始化的 Qt WebEngine 中加载播放器。

        以前 Windows x64 走 ``edge_view.EdgeView``，该模块通过 ctypes 手写
        WebView2 COM vtable。WebView2 的异步回调会在 Qt 事件线程之外执行，
        其中直接调用 QWidget/QtGui，并且回调对象在异步操作完成前就被释放。
        这会在源码版和打包版同时触发原生访问冲突，表现为打开页签后整个进程
        卡死或退出。宿主启动阶段已经按要求初始化 QtWebEngine，因此播放器
        复用同一条受 Qt 管理的生命周期，避免第二套原生浏览器嵌入。
        """
        if self._view_opening or self.view is not None:
            return
        self._view_opening = True

        def create_view():
            self._view_opening = False
            if (self.process is None or self.process.state() != QProcess.Running
                    or self.view is not None):
                return
            try:
                from PySide6.QtWebEngineWidgets import QWebEngineView

                view = QWebEngineView(self)
                view.loadFinished.connect(self._on_load_finished)
                view.renderProcessTerminated.connect(self._on_render_process_terminated)
                self.view = view
                self.layout_box.addWidget(view)
                self.message.hide()
                view.load(QUrl(url))
            except (ImportError, RuntimeError, TypeError, ValueError) as exc:
                self.show_error(f"播放器网页初始化失败：{exc}")

        # 让 QProcess 的 ready 信号先返回事件循环，再创建原生 WebEngine 子窗口。
        QTimer.singleShot(0, create_view)

    def _on_load_finished(self, ok):
        if not ok and self.view is not None:
            self.show_error("播放器网页加载失败，请检查本地播放器服务。")

    def _on_render_process_terminated(self, status, exit_code):
        self.show_error(f"播放器渲染进程已退出（{status}, {exit_code}）。")

    def reply(self, proc, msg):
        args = msg.get("args") or {}
        reply = {"request": msg["request"], "value": None}
        if msg["action"] == "pick":
            if args.get("mode") == "directory":
                paths = [QFileDialog.getExistingDirectory(self, "选择音乐文件夹", str(args.get("initial", "")))]
            else:
                paths = QFileDialog.getOpenFileNames(self, "选择音频文件", str(args.get("initial", "")), "音频 (*.mp3 *.m4a *.wav *.flac *.ogg)")[0]
            reply["value"] = {"resources": [{"kind": "local-file", "path": p} for p in paths if p]}
        elif msg["action"] == "copy":
            QApplication.clipboard().setText(str(args.get("text", "")))
        elif msg["action"] == "external":
            url = QUrl(str(args.get("url", "")))
            if url.scheme() == "https" and url.host() == "github.com":
                QDesktopServices.openUrl(url)
            else:
                reply["error"] = "外部链接无效"
        if proc is self.process:
            proc.write((json.dumps(reply) + "\n").encode())

    def execute(self, script, callback=None):
        if self.view is None:
            return
        if hasattr(self.view, "execute"):
            self.view.execute(script, callback)
        elif callback:
            self.view.page().runJavaScript(script, lambda value: callback(json.dumps(value)))
        else:
            self.view.page().runJavaScript(script)

    def show_error(self, text):
        self._view_opening = False
        self.message.setText(text)
        if self.view:
            self.view.hide()
        self.message.show()

    def update_banner(self, text):
        from shiboken6 import isValid
        if self.banner and not isValid(self.banner):
            self.banner = None
        window = self.window()
        host = window.get_current_window() if hasattr(window, "get_current_window") else None
        layout = getattr(host, "_bottom_input_layout", None)
        if not layout or not text:
            if self.banner:
                self.banner.hide()
            return
        if self.banner is None:
            self.banner = QLabel()
            self.banner.setTextFormat(Qt.PlainText)
            self.banner.setWordWrap(True)
        layout.insertWidget(0, self.banner)
        self.banner.setText(text)
        self.banner.show()

    def cleanup(self):
        from shiboken6 import isValid
        if self.banner and isValid(self.banner):
            self.banner.hide()
            self.banner.deleteLater()
        self.banner = None
        view, self.view = self.view, None
        if view:
            if hasattr(view, "dispose"):
                view.dispose()
            view.hide()
            view.deleteLater()
        proc, self.process = self.process, None
        if proc:
            proc.closeWriteChannel()
            if not proc.waitForFinished(500):
                proc.kill()
                proc.waitForFinished(500)
            proc.deleteLater()

    def closeEvent(self, event):
        self.cleanup()
        super().closeEvent(event)

