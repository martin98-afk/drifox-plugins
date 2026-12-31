"""整页工作区。工作线程串行处理附件和数据库，主线程仅处理窗口操作。"""

import base64
import json
import weakref
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PyQt5.QtCore import QObject, pyqtSignal, pyqtSlot
from PyQt5.QtWebChannel import QWebChannel
from PyQt5.QtWidgets import QApplication, QFileDialog, QLabel, QVBoxLayout, QWidget
from drifox_zero.sdk import WebView, caps_for, isDarkTheme
from . import files

PAGES = weakref.WeakSet()
WEB = Path(__file__).resolve().parents[1] / "web"


def document(dark):
    css = "\n".join(
        (WEB / f).read_text(encoding="utf-8") for f in ("space.css", "editor.css")
    )
    js = "\n".join(
        (WEB / f).read_text(encoding="utf-8")
        for f in (
            "base.js",
            "home.js",
            "menus.js",
            "front.js",
            "editor.js",
            "artifacts.js",
            "chat.js",
            "app.js",
        )
    )
    return (
        (WEB / "index.html")
        .read_text(encoding="utf-8")
        .replace("THEME", "dark" if dark else "light")
        .replace(
            "STYLES",
            css.replace(
                "COVERS",
                base64.b64encode((WEB / "templates.jpg").read_bytes()).decode(),
            ),
        )
        .replace("SCRIPTS", js.replace("</script>", "<\\/script>"))
    )


class Bridge(QObject):
    reply = pyqtSignal(str)
    event = pyqtSignal(str)

    @pyqtSlot(str)
    def request(self, raw):
        self.parent().dispatch(json.loads(raw))


class SpacePage(QWidget):
    finished = pyqtSignal(str, object, object)

    def __init__(self, parent=None, context=None):
        super().__init__(parent)
        self.context = context or {}
        self.provider = None
        self.view = self.store = None
        self.ready = self._stopped = False
        self.pending = {}
        self.jobs = {}
        self.chats = []
        self.candidates = []
        self.pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="spaces")
        self.destroyed.connect(lambda _, pool=self.pool: pool.shutdown(wait=False))
        self.finished.connect(self.complete)
        self.bridge = Bridge(self)
        self.setAcceptDrops(True)
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        self.message = QLabel("正在打开资料空间…", self)
        box.addWidget(self.message)
        PAGES.add(self)

    def set_context(self, context):
        self.context = context or {}
        self.on_theme_changed()

    def set_context_provider(self, provider):
        self.provider = provider

    def cap(self, key):
        ctx = (self.provider() if callable(self.provider) else self.context) or {}
        if ctx.get("capabilities") is not None:
            return ctx["capabilities"].get(key)
        return caps_for(key, plugin="spaces", surface="ui")

    def showEvent(self, event):
        super().showEvent(event)
        if not self.view and not self._stopped:
            self.boot()
        elif self.ready:
            self.send("visibility", visible=True)
            self.send("sync")

    def hideEvent(self, event):
        if self.ready:
            self.send("flush")
            self.send("visibility", visible=False)
        super().hideEvent(event)

    def show_card(self):
        self.show()

    def boot(self):
        try:
            root = self.cap("storage.data_dir")
            self.base = root() if callable(root) else root
            if not self.base:
                raise ValueError("请授予插件数据目录权限。")
            view = WebView(self)
            self.channel = QWebChannel(view)
            self.channel.registerObject("space", self.bridge)
            view.page().setWebChannel(self.channel)
            if hasattr(view, "setInputMethodPersistent"):
                view.setInputMethodPersistent(True)
            view.renderProcessTerminated.connect(self.failed)
            self.layout().addWidget(view)
            self.view = view
            self.message.hide()
            view.setHtml(document(isDarkTheme()))
        except Exception as exc:
            self.message.setText("无法打开资料空间。" + str(exc))
            self.message.show()

    def failed(self, *_):
        if self.view:
            self.view.hide()
        self.ready = False
        self.message.setText("资料空间渲染进程已退出，请重新打开工作页。")
        self.message.show()
        self.release()

    def release(self):
        if self.view:
            self.view.page().setWebChannel(None)
            self.view.deleteLater()
            self.view = None

    def shutdown(self):
        self.ready = False
        self._stopped = True
        self.release()
        self.pool.shutdown(wait=False)

    def on_theme_changed(self, *_):
        if self.ready:
            self.send("theme", dark=isDarkTheme())

    def send(self, event, **kwargs):
        self.bridge.event.emit(
            json.dumps(dict(event=event, **kwargs), ensure_ascii=False)
        )

    def on_card_revealed(self, payload):
        if not payload:
            return
        if self.ready:
            self.send("reveal", **payload)
        else:
            self.pending = payload

    def dragEnterEvent(self, event):
        if self.ready and any(url.isLocalFile() for url in event.mimeData().urls()):
            event.acceptProposedAction()

    def dropEvent(self, event):
        paths = [
            url.toLocalFile() for url in event.mimeData().urls() if url.isLocalFile()
        ]
        if self.ready and paths:
            event.acceptProposedAction()
            self.dropped = paths
            self.send("drop")

    def reply(self, rid, value=None, error=""):
        self.bridge.reply.emit(
            json.dumps(dict(rid=rid, data=value, error=error), ensure_ascii=False)
        )

    def dispatch(self, req):
        action = req["action"]
        p = req["args"]
        rid = req["rid"]
        if self._stopped:
            return
        try:
            if action == "ready":
                self.ready = True
                self.reply(rid, self.pending)
                self.pending = {}
                return
            if action == "copy":
                QApplication.clipboard().setText(p["text"])
                self.reply(rid, True)
                return
            if action in {"sessions", "sessionFiles", "collect"}:
                p["history"] = self.cap("session.history")
                if not p["history"]:
                    raise ValueError("未取得会话历史读取权限。")
            if action == "upload":
                if p.get("drop"):
                    paths = getattr(self, "dropped", [])
                    self.dropped = []
                else:
                    paths = QFileDialog.getOpenFileNames(self, "上传文件")[0]
                if not paths:
                    self.reply(rid, None)
                    return
                p["paths"] = paths
            if action == "export":
                name = files.clean_name(p["name"])
                target = QFileDialog.getSaveFileName(self, "下载", name)[0]
                if not target:
                    self.reply(rid, False)
                    return
                p["target"] = target
            self.jobs[rid] = (action, p)
            job = self.pool.submit(self.work, action, p)

            def done(f):
                try:
                    self.finished.emit(
                        rid, f.result() if not f.exception() else None, f.exception()
                    )
                except RuntimeError:
                    pass

            job.add_done_callback(done)
        except Exception as exc:
            self.reply(rid, error=str(exc))

    def work(self, action, p):
        if self.store is None:
            self.store = files.library.Library(self.base)
        store = self.store
        if action == "sessions":
            self.chats = [r for r in p["history"]["list"]() if r.get("session_id")]
            return [r.get("title") or "未命名会话" for r in self.chats]
        if action == "sessionFiles":
            sid = self.chats[p["index"]]["session_id"]
            self.candidates, before = files.chat_files(
                p["history"], sid, p.get("before")
            )
            return dict(
                items=[
                    {"name": Path(path).name, "path": path, "source": source}
                    for path, source in self.candidates
                ],
                before=before,
            )
        if action == "collect":
            choices = [self.candidates[i] for i in p["indices"]]
            return files.load_files(
                store, [path for path, _ in choices], p["parent"], dict(choices)
            )
        if action == "upload":
            return files.load_files(store, p["paths"], p["parent"])
        if action == "export":
            return files.export(store, p["id"], p["target"], p["pack"])
        if action == "image":
            return files.image(
                store.request("binary", id=p["id"]), 320 if p.get("thumb") else 1600
            )
        if action == "preview":
            return files.snapshot(store, p["id"])
        if action == "chat":
            paths = []
            parts = []
            for key in p.get("ids", []):
                r = store.request("read", id=key)
                if r["kind"] in {"file", "image"}:
                    paths.append(files.snapshot(store, key))
                else:
                    parts.append(
                        f"{r['title']} · drifox-space:{key} · rev {r['rev']}\n"
                        + (p.get("quote") or r["body"][:20000])
                    )
            return (paths, "\n\n".join(parts))
        if action not in {
            "notifications",
            "index",
            "read",
            "seq",
            "search",
            "create",
            "open",
            "move",
            "edit",
            "order",
            "pin",
            "favorite",
            "duplicate",
            "prefs",
            "trash",
            "restore",
            "purge",
            "comment",
            "comments",
            "resolve",
            "remove_comment",
            "history",
            "version",
            "revert",
        }:
            raise ValueError("操作不可用。")
        return store.request(action, **p)

    def complete(self, rid, value, error):
        if self._stopped:
            return
        action, p = self.jobs.pop(rid)
        try:
            if error:
                raise error
            if action == "chat":
                paths, context = value
                write = self.cap("input.write")
                attach = self.cap("input.attach") if paths else None
                if not write or (paths and not attach):
                    raise ValueError("未取得当前窗口的草稿权限。")
                if paths:
                    attach(paths)
                write(
                    p.get("prompt", ""),
                    append=True,
                    context_title="资料空间",
                    context_text=context,
                )
                value = True
            if action == "preview":
                api = self.cap("file.open")
                if (
                    Path(value).suffix.lower()
                    not in {
                        ".docx",
                        ".pptx",
                        ".xlsx",
                        ".pdf",
                        ".csv",
                        ".txt",
                        ".md",
                        ".xmind",
                    }
                    or not api
                    or not api["open"](value, fallback=False)
                ):
                    raise ValueError("未找到可用的预览插件，请下载后查看。")
                value = True
            self.reply(rid, value)
        except Exception as exc:
            self.reply(rid, error=str(exc) or "操作失败，请重试。")
