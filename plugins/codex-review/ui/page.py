"""审查窗口与本地桥。网络和 DriFox 模型请求在后台运行，不向网页开放通用请求或令牌。"""

from __future__ import annotations

import json
import threading
from pathlib import Path

from PyQt5.QtCore import QObject, QTimer, pyqtSignal, pyqtSlot
from PyQt5.QtWebChannel import QWebChannel
from PyQt5.QtWidgets import QInputDialog, QLineEdit, QVBoxLayout, QWidget

from . import api, model_review
from .service import Service
from .storage import Store

GITHUB_REVIEW = "service.integrations:github_review"


def github_service(pool):
    return pool[GITHUB_REVIEW] if GITHUB_REVIEW in pool else None


def document():
    def asset(name):
        return Path(__file__).with_name(name).read_text(encoding="utf-8")

    scripts = "\n".join(asset(name + ".js") for name in ("shared", "overview", "diff", "controls", "chat", "view"))
    return (
        asset("view.html")
        .replace("/* 样式 */", asset("view.css"))
        .replace("/* 交互 */", scripts.replace("</script>", "<\\/script>"))
    )


class Bridge(QObject):
    @pyqtSlot(int, str, str)
    def action(self, key, method, data):
        page = self.parent()
        try:
            page.request(key, method, json.loads(data))
        except Exception as exc:
            page.reply(key, "error", str(exc))


def run(signal, key, task):
    def send(kind, value):
        try:
            signal.emit(key, kind, value)
        except RuntimeError:
            pass  # 窗口已关闭

    try:
        send("done", task(lambda text: send("progress", text)))
    except model_review.Cancelled:
        send("error", "已取消")
    except Exception as exc:
        send("error", str(exc) or type(exc).__name__)


class ReviewPage(QWidget):
    returned = pyqtSignal(int, str, object)
    closed = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.provider = lambda: {}
        self.view = self.service = self.mic = None
        self.disposed = False
        self.ready = False
        self.recording = QTimer(self)
        self.recording.setSingleShot(True)
        self.recording.timeout.connect(self.cancel_mic)
        self.returned.connect(self.reply)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

    def set_context_provider(self, provider):
        self.provider = provider

    def show_card(self):
        self.show()
        self.refresh_style()

    def showEvent(self, event):
        super().showEvent(event)
        if self.view is None:
            from drifox_zero.sdk import WebView

            self.view = WebView(self)
            self.layout().addWidget(self.view)
            self.channel = QWebChannel(self.view)
            self.bridge = Bridge(self)
            self.channel.registerObject("reviewHost", self.bridge)
            self.view.page().setWebChannel(self.channel)
            self.view.setHtml(document())
        elif self.ready:
            self.refresh_style()
            ctx = self.provider() or {}
            review = github_service(ctx.get("capabilities") or {})
            identity = review() if review else None
            if self.folder != ctx.get("project_root", "") or identity != self.service.identity:
                self.reply(0, "reload", None)

    def hideEvent(self, event):
        self.cancel_mic()
        super().hideEvent(event)

    def cancel_mic(self):
        if self.mic:
            self.mic.finish()
            self.mic = None
            self.recording.stop()
            self.reply(0, "cancelMic", None)

    def refresh_style(self):
        if self.ready:
            self.reply(0, "theme", bool((self.provider() or {}).get("is_dark")))

    def shutdown(self):
        self.disposed = True
        self.cancel_mic()
        if self.service:
            self.service.close()

    def reply(self, key, kind, value):
        if not self.disposed:
            payload = json.dumps([key, kind, value], ensure_ascii=True)
            self.view.page().runJavaScript(f"window.receiveReview.apply(null,{payload})")

    def connect_service(self, pool, ctx):
        if self.service:
            self.destroyed.disconnect(self.service.close)
            self.service.close()
        read = pool.get("secret.read")
        self.folder = ctx.get("project_root", "")
        self.store = Store(pool["storage.data_dir"])
        source = self.store.github_source()
        keys = {"gitlab": read("gitlab")} if read else {}
        if source == "auto" and read:
            keys["github"] = read("github")
        self.service = Service(pool["net.http"], self.folder, keys, github_service(pool), source)
        self.destroyed.connect(self.service.close)
        self.ready = True
        self.refresh_style()

    def request(self, key, method, data):
        ctx = self.provider() or {}
        pool = ctx.get("capabilities") or {}
        if method == "connect":
            self.connect_service(pool, ctx)
        if method in ("save", "drafts"):
            self.store.write(self.service.accounts, data, method == "drafts")
            return self.reply(key, "done", True)
        if method == "cancelLogin":
            self.service.cancel_login()
            return self.reply(key, "done", True)
        if method == "devicePage":
            return self.reply(key, "done", bool(pool["ui.url.open"]("https://github.com/login/device")))
        if method == "githubSource":
            self.store.set_github_source(data["source"])
            return self.reply(key, "done", True)
        if method == "credentials":
            name = data["provider"]
            if name not in api.SERVICES:
                raise ValueError("未知平台")
            token, ok = QInputDialog.getText(
                self,
                "连接 " + name,
                f"输入 {name}.com 个人访问令牌，留空移除已保存的令牌。\n凭据仅保存到系统密钥库。",
                QLineEdit.Password,
            )
            if ok and not pool["secret.write"](name, token.strip()):
                raise ValueError("无法保存到系统密钥库，请使用官方 CLI 登录。")
            if ok and name == "github":
                self.store.set_github_source("auto")
            return self.reply(key, "done", ok)
        if method == "copy":
            if not pool["ui.clipboard.write"](str(data["text"])):
                raise ValueError("复制失败")
            return self.reply(key, "done", True)
        if method == "open":
            target = api.parse(data["url"]).url
            if not pool["ui.url.open"](target):
                raise ValueError("打开浏览器失败。")
            return self.reply(key, "done", True)
        if method == "reviewModel":
            return self.reply(key, "done", model_review.model_info(pool)[1])
        if method in ("stop", "approveBatches"):
            review = self.service.review
            if review:
                if method == "stop":
                    review.stop.set()
                else:
                    review.approved.set()
            return self.reply(key, "done", True)
        if method == "mic":
            from .voice import Microphone

            voice = pool.get("service.voice-input:transcribe")
            if not voice or not voice("available"):
                raise ValueError("请先启用「语音输入」插件，并在其设置中配置硅基流动。")
            if not self.mic:
                self.mic = Microphone(self)
                self.recording.start(60000)
                return self.reply(key, "done", {"active": True})
            self.recording.stop()
            wav = self.mic.finish()
            self.mic = None

            def task(_):
                return {"text": voice("transcribe", wav, "Qwen/Qwen3-ASR-1.7B").get("text", "")}
        else:
            service = self.service
            if method == "githubLogin":
                service.begin_login()
            review = None
            if method == "private":
                review = model_review.Review(pool, ctx.get("session_id"))
                with service.lock:
                    service.review = review

            def task(update):
                value = service.perform(method, data, update, review=review)
                if method in ("connect", "detail"):
                    value.update(self.store.read(service.accounts, value if method == "detail" else None))
                return value

        threading.Thread(target=run, args=(self.returned, key, task), daemon=True).start()
