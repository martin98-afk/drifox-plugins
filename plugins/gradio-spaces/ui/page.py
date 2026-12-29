"""应用库、原版网页和可审核的 Gradio 调用表单。"""

from __future__ import annotations

import json
import threading
import weakref
from pathlib import Path

import httpx
from PyQt5 import sip
from PyQt5.QtCore import Qt, QUrl, pyqtSignal
from PyQt5.QtGui import QDesktopServices
from PyQt5.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QListWidget,
    QListWidgetItem,
    QPlainTextEdit,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)
from drifox_zero.sdk import Colors, LineEdit, PrimaryPushButton, PushButton, WebView, caps_for

from . import client, store
from .form import Parameters, label

PAGES = weakref.WeakSet()


def cap(key):
    return caps_for(key, plugin="gradio-spaces", surface="ui")


def button(parent, title, fn, primary=False):
    b = (PrimaryPushButton if primary else PushButton)(title, parent)
    b.clicked.connect(lambda _: fn())
    return b


def row(layout, *controls):
    line = QHBoxLayout()
    line.setSpacing(7)
    for widget in controls:
        if isinstance(widget, tuple):
            line.addWidget(*widget)
        else:
            line.addWidget(widget)
    layout.addLayout(line)
    return line


def _worker(weak, token, op):
    def notify(done, value):
        page = weak()
        if page is not None and not sip.isdeleted(page) and not token.is_set():
            page.update_task.emit(token, done, value)

    try:
        result = op(token, lambda s: notify(False, s))
    except httpx.HTTPStatusError as exc:
        result = ValueError(f"应用返回 HTTP {exc.response.status_code}，请检查公开访问权限、休眠或排队状态。")
    except httpx.HTTPError:
        result = ValueError("连接失败或超时。请检查地址、代理或应用状态，也可以在浏览器打开。")
    except (ValueError, InterruptedError) as exc:
        result = exc
    except Exception as exc:
        result = ValueError(f"无法处理应用响应（{type(exc).__name__}），请改用原网页。")
    notify(True, result)


class SpacesPage(QWidget):
    update_task = pyqtSignal(object, bool, object)

    def __init__(self, parent=None, context=None):
        super().__init__(parent)
        self.setObjectName("spacesPage")
        self.setAttribute(Qt.WA_StyledBackground)
        self.view = self.job = self.form = self.folder = self.done = None
        self.key = self.base = self.api = ""
        self.favorites = []
        self.methods = {}
        self.suggestion = {}
        self.visited = False
        self.update_task.connect(self._receive)
        Colors.refresh()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 10)
        layout.setSpacing(9)
        self.address = LineEdit(self)
        self.address.setPlaceholderText("作者/应用名、Space 网址、本机地址或搜索词")
        self.address.setClearButtonEnabled(True)
        self.address.returnPressed.connect(self.enter)
        self.library = button(self, "应用库", lambda: self.stack.setCurrentWidget(self.home))
        self.search_btn = button(self, "搜索", self.search)
        self.open_btn = button(self, "打开", lambda: self.open(False), True)
        self.api_btn = button(self, "调用接口", lambda: self.open(True))
        self.fav = button(self, "收藏", self.favorite)
        self.address.textChanged.connect(self.update_fav)
        row(layout, self.library, (self.address, 1), self.search_btn, self.open_btn, self.api_btn, self.fav)
        self.status = label("粘贴应用地址，或搜索 Hugging Face 上公开的 Gradio 应用。", self)
        self.status.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.stop = button(self, "停止等待", self.cancel)
        self.stop.hide()
        row(layout, (self.status, 1), self.stop)
        self.stack = QStackedWidget(self)
        layout.addWidget(self.stack, 1)
        self.home, self.web, self.runner = QWidget(), QWidget(), QWidget()
        for panel in [self.home, self.web, self.runner]:
            self.stack.addWidget(panel)
        self.build_home()
        self.build_web()
        self.build_runner()
        self.refresh_theme()
        PAGES.add(self)

    def build_home(self):
        layout = QVBoxLayout(self.home)
        layout.setContentsMargins(10, 12, 10, 8)
        title = label("Gradio Spaces", self.home)
        title.setStyleSheet("font-size:27px;font-weight:650;")
        row(
            layout,
            (title, 1),
            button(self, "本机 7860", lambda: self.pick("http://127.0.0.1:7860")),
            button(self, "热门应用", lambda: self.search("")),
        )
        layout.addWidget(label("单击填入地址，双击打开原版网页。点「调用接口」可在本地填写参数并取回结果。", self))
        body = QHBoxLayout()
        layout.addLayout(body, 1)
        self.pins = QListWidget(self)
        self.results = QListWidget(self)
        for title, items, stretch in [("我的收藏", self.pins, 2), ("发现应用", self.results, 3)]:
            col = QVBoxLayout()
            head = label(title, self)
            head.setStyleSheet("font-weight:600;margin-top:12px;")
            col.addWidget(head)
            col.addWidget(items)
            body.addLayout(col, stretch)
            items.itemClicked.connect(lambda item: self.pick(item.data(Qt.UserRole)))
            items.itemActivated.connect(lambda item: self.pick(item.data(Qt.UserRole), True))
        self.fill(self.results, [("black-forest-labs/FLUX.1-schnell", None), ("gradio/hello_world", None)])
        self.refresh_pins()

    def build_web(self):
        box = QVBoxLayout(self.web)
        box.setContentsMargins(0, 0, 0, 0)
        self.location = label("", self.web)
        self.location.setTextInteractionFlags(Qt.TextSelectableByMouse)
        row(
            box,
            (self.location, 1),
            button(self, "引用选区", self.quote_selected),
            button(self, "重新加载", self.reload),
            button(self, "浏览器打开", self.browse),
        )

    def build_runner(self):
        layout = QVBoxLayout(self.runner)
        layout.setContentsMargins(0, 4, 0, 0)
        self.destination = label("", self.runner)
        self.destination.setTextInteractionFlags(Qt.TextSelectableByMouse)
        layout.addWidget(self.destination)
        self.methods_box = QComboBox(self)
        self.methods_box.setMinimumWidth(80)
        self.methods_box.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.methods_box.currentIndexChanged.connect(self.change_form)
        self.run_btn = button(self, "确认运行", self.run, True)
        row(
            layout,
            (self.methods_box, 1),
            button(self, "填入主窗草稿", self.draft),
            button(self, "刷新接口", self.describe),
            self.run_btn,
        )
        self.scroll = QScrollArea(self)
        self.scroll.setWidgetResizable(True)
        layout.addWidget(self.scroll, 3)
        self.raw = QCheckBox("原始 JSON", self)
        self.raw.toggled.connect(self.render_result)
        self.latest = None
        row(layout, (label("运行结果", self), 1), self.raw)
        self.output = QPlainTextEdit(self)
        self.output.setReadOnly(True)
        self.output.setPlaceholderText("结果会显示在这里。仅在你点击「确认运行」后提交参数及选择的文件。")
        layout.addWidget(self.output, 2)
        self.downloads = QComboBox(self)
        self.downloads.setMinimumWidth(55)
        self.downloads.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.download_btn = button(self, "保存文件", self.download)
        row(
            layout,
            (self.downloads, 1),
            self.download_btn,
            button(self, "复制结果", self.copy_result),
            button(self, "引用到主窗", lambda: self.quote(self.output.toPlainText())),
        )
        self.clear_result()

    def refresh_theme(self):
        Colors.refresh()
        self.setStyleSheet(f"""
            #spacesPage {{background:{Colors.CARD_BG_SOLID};}}
            #spacesPage QLabel, #spacesPage QCheckBox {{color:{Colors.TEXT_PRIMARY};}}
            #spacesPage QListWidget, #spacesPage QPlainTextEdit, #spacesPage QComboBox,
            #spacesPage QScrollArea, #spacesPage QLineEdit {{
              background:{Colors.CARD_BG_SOLID};color:{Colors.TEXT_PRIMARY};
              border:1px solid {Colors.BORDER};border-radius:8px;padding:6px;}}
            #spacesPage QScrollArea QWidget#qt_scrollarea_viewport > QWidget {{background:{Colors.CARD_BG_SOLID};}}
            #spacesPage QListWidget::item {{padding:12px 8px;border-radius:6px;}}
            #spacesPage QListWidget::item:selected {{background:{Colors.SELECTED_BG};color:{Colors.TEXT_PRIMARY};}}
            #spacesPage QListWidget::item:hover {{background:{Colors.HOVER_BG};}}
        """)
        self.status.setStyleSheet(f"font-size:13px;color:{Colors.TEXT_SECONDARY};")

    def show_card(self):
        self.show()
        if self.visited:
            return
        self.visited = True
        root = cap("storage.data_dir")
        if callable(root):
            root = root()
        if root:
            self.folder = Path(root).absolute() / "plugin_data/gradio-spaces"
            try:
                values = json.loads((self.folder / "favorites.json").read_text(encoding="utf-8"))
                self.favorites = [client.normalize(v) for v in values if isinstance(v, str)]
                self.refresh_pins()
            except FileNotFoundError:
                pass
            except (OSError, ValueError, TypeError):
                self.status.setText("收藏文件不可用，请检查插件数据目录。")
        self.search("")

    def begin(self, notice, op, done):
        self.cancel()
        self.job = stop = threading.Event()
        self.done = done
        self.status.setText(notice)
        self.stop.show()
        self.run_btn.setEnabled(False)
        self.methods_box.setEnabled(False)
        self.scroll.setEnabled(False)
        self.download_btn.setEnabled(False)
        self.destroyed.connect(stop.set)
        threading.Thread(
            target=_worker, args=(weakref.ref(self), stop, op), daemon=True, name="gradio-spaces"
        ).start()

    def _receive(self, token, done, result):
        if token is not self.job or token.is_set():
            return
        if not done:
            self.status.setText(result)
            return
        callback = self.done
        self.cancel()
        if isinstance(result, Exception):
            self.status.setText(str(result))
            return
        try:
            callback(result)
        except (ValueError, AttributeError, TypeError, RuntimeError, OSError) as exc:
            self.status.setText(f"无法显示应用数据，请在原网页中打开。{type(exc).__name__}")

    def cancel(self):
        if self.job:
            self.job.set()
            self.destroyed.disconnect(self.job.set)
            self.status.setText("已停止本机等待。已提交的任务可能仍在服务端运行。")
        self.job = self.done = None
        self.stop.hide()
        self.run_btn.setEnabled(bool(self.form))
        self.methods_box.setEnabled(True)
        self.scroll.setEnabled(True)
        self.download_btn.setEnabled(self.downloads.count() > 0)

    def fill(self, items, rows):
        items.clear()
        for key, likes in rows:
            item = QListWidgetItem((f"♡ {likes:,}    " if likes is not None else "") + key)
            item.setData(Qt.UserRole, key)
            item.setToolTip(key)
            items.addItem(item)
        if not rows:
            blank = QListWidgetItem(
                "点击顶部「收藏」固定常用应用" if items is self.pins else "未找到应用，请尝试其他关键词"
            )
            blank.setFlags(Qt.NoItemFlags)
            items.addItem(blank)

    def search(self, query=None):
        self.stack.setCurrentWidget(self.home)
        term = self.address.text().strip() if query is None else query
        if "://" in term or "?" in term or "@" in term:
            self.status.setText("网址请点「打开」，搜索仅使用应用名或关键词。")
            return

        def display(rows):
            self.fill(self.results, rows)
            self.status.setText(f"找到 {len(rows)} 个公开应用 · 按点赞排序，最多列出 40 项。")

        self.begin("正在读取 Hugging Face 应用目录…", lambda stop, _: client.search(term, stop), display)

    def enter(self):
        try:
            client.normalize(self.address.text())
        except ValueError:
            self.search()
        else:
            self.open(False)

    def pick(self, key, launch=False):
        self.address.setText(key)
        self.address.setCursorPosition(0)
        if launch:
            self.open(False)

    def update_fav(self):
        try:
            saved = client.normalize(self.address.text()) in self.favorites
        except ValueError:
            saved = False
        self.fav.setText("取消收藏" if saved else "收藏")

    def refresh_pins(self):
        self.fill(self.pins, [(key, None) for key in self.favorites])
        self.update_fav()

    def favorite(self):
        try:
            key = client.normalize(self.address.text())
            if not self.folder:
                raise ValueError("请开启数据目录权限。")
            rows = [v for v in self.favorites if v != key] if key in self.favorites else [key, *self.favorites]
            store.save(self.folder / "favorites.json", rows)
            self.favorites = rows
            self.refresh_pins()
            self.status.setText("已更新应用库收藏。")
            self.cache_interfaces()
        except ValueError as exc:
            self.status.setText(str(exc))
        except OSError:
            self.status.setText("收藏写入失败，请检查插件数据目录。")

    def cache_interfaces(self):
        if self.folder:
            try:
                store.cache(self.folder, self.favorites, self.key, self.methods)
            except OSError:
                self.status.setText("接口记录无法写入，仍可使用表单。")

    def on_card_revealed(self, payload):
        if self.job and self.stack.currentWidget() == self.runner:
            self.status.setText("请先完成或停止当前任务，再接受新的应用建议。")
            return False
        self.cancel()
        self.suggestion = {}
        self.stack.setCurrentWidget(self.home)
        if not payload.get("space"):
            return True
        try:
            key = client.normalize(payload["space"])
        except (AttributeError, ValueError):
            self.status.setText("助手提供的地址无法识别。")
            return False
        self.pick(key)
        self.suggestion = dict(payload, space=key)
        self.status.setText("助手建议使用此应用。核对地址，再点「调用接口」预览参数或「打开」访问网页。")
        return True

    def open(self, as_api):
        try:
            key = client.normalize(self.address.text())
        except ValueError as exc:
            self.status.setText(str(exc))
            return

        def display(base):
            if (self.key, self.base) != (key, base):
                self.release_web()
                self.clear_api()
            self.key, self.base = key, base
            if as_api:
                if self.api and not self.suggestion:
                    self.stack.setCurrentWidget(self.runner)
                    self.status.setText("已恢复表单。")
                else:
                    self.describe()
            else:
                self.load_web()

        self.begin("正在解析应用地址…", lambda stop, _: client.resolve(key, stop), display)

    def load_web(self):
        self.stack.setCurrentWidget(self.web)
        if self.view:
            self.status.setText("已恢复网页。")
            return
        self.location.setText(self.base)
        self.status.setText("正在加载原版 Gradio 网页…")
        self.view = WebView(self.web, storage_dir=self.folder / "web" if self.folder else None)
        self.web.layout().addWidget(self.view, 1)
        if hasattr(self.view, "setInputMethodPersistent"):
            self.view.setInputMethodPersistent(True)
        self.view.loadFinished.connect(self.loaded)
        self.view.urlChanged.connect(self.navigation)
        self.view.renderProcessTerminated.connect(self.failed)
        self.view.setUrl(QUrl(self.base + "/"))

    def navigation(self, url):
        if self.sender() is self.view:
            self.location.setText(
                url.toDisplayString(QUrl.RemoveQuery | QUrl.RemoveFragment | QUrl.RemoveUserInfo)
            )

    def loaded(self, ok):
        if self.sender() is self.view and self.stack.currentWidget() == self.web and not self.job:
            self.status.setText(
                "原网页独立运行。也可点「调用接口」查看应用参数。"
                if ok
                else "加载失败，请检查应用状态或在浏览器中打开。"
            )

    def failed(self, *_):
        if self.sender() is self.view:
            self.release_web()
            self.status.setText("网页进程退出，请重新加载。")

    def reload(self):
        self.release_web()
        self.load_web()

    def browse(self):
        QDesktopServices.openUrl(QUrl(self.base + "/"))

    def quote_selected(self):
        view = self.view
        if view:

            def done(text):
                if (
                    not sip.isdeleted(self)
                    and self.view is view
                    and self.isVisible()
                    and self.stack.currentWidget() == self.web
                ):
                    self.quote(text)

            view.page().runJavaScript("String(window.getSelection() || '').slice(0, 262145)", done)

    def quote(self, text):
        if not text or not isinstance(text, str) or not text.strip():
            self.status.setText("请先在网页选择文字或运行接口。")
            return
        try:
            if len(text.encode("utf-8")) > 256 * 1024:
                self.status.setText("内容超过主窗引用上限 256 KiB，请缩小选区或复制结果。")
                return
            write = cap("input.write")
            if not write:
                raise RuntimeError
            write("", context_title="Gradio · " + self.key, context_text=text)
            self.status.setText("已引用到主窗，尚未发送。")
        except (ValueError, OSError):
            self.status.setText("无法保存引用，请检查内容大小与数据目录的写入权限。")
        except (TypeError, RuntimeError):
            self.status.setText("请检查主窗输入权限。")

    def clear_api(self):
        self.api = ""
        self.methods = {}
        self.methods_box.clear()
        self.clear_result()

    def describe(self):
        base = self.base
        self.begin("正在读取应用接口…", lambda stop, _: client.describe(base, stop), self.configure_api)

    def configure_api(self, details):
        self.clear_api()
        self.api, self.methods = details
        self.stack.setCurrentWidget(self.runner)
        self.destination.setText("提交到 " + self.base)
        hint = self.suggestion if self.suggestion.get("space") == self.key else {}
        endpoint = str(hint.get("endpoint") or "").strip("/")
        selected = "/" + endpoint
        self.methods_box.blockSignals(True)
        self.methods_box.addItems(list(self.methods))
        if selected in self.methods:
            self.methods_box.setCurrentText(selected)
        self.methods_box.blockSignals(False)
        values = hint.get("values", {}) if not endpoint or selected in self.methods else {}
        self.suggestion = {}
        self.change_form(values=values if isinstance(values, dict) else {})
        self.status.setText(
            "未找到指定接口，请手动选择。"
            if endpoint and selected not in self.methods
            else f"发现 {len(self.methods)} 个接口。请核对目标、参数和附件后再运行。"
        )

        if self.key in self.favorites:
            self.cache_interfaces()

    def change_form(self, *_, values=None):
        self.clear_result()
        self.form = None
        old = self.scroll.takeWidget()
        if old:
            old.deleteLater()
        spec = self.methods.get(self.methods_box.currentText())
        self.run_btn.setEnabled(False)
        if spec is not None:
            try:
                self.form = Parameters(self.scroll, spec["parameters"], values or {})
            except (ValueError, TypeError, AttributeError, OverflowError):
                self.status.setText("不能自动生成此接口的表单，请使用原网页。")
                return
            self.scroll.setWidget(self.form)
            self.run_btn.setEnabled(self.job is None)

    def draft(self):
        try:
            reader = cap("input.read")
            text = (reader() or {}).get("text") if reader else None
        except RuntimeError:
            text = None
        if self.form and not self.job and text and self.form.append_draft(text):
            self.status.setText("已追加到第一个文本参数，尚未提交。")
        else:
            self.status.setText("请检查主窗草稿、输入权限及是否有文本参数。")

    def run(self):
        if not self.form or self.job:
            return
        try:
            values = self.form.read()
        except ValueError as exc:
            self.status.setText(str(exc))
            return
        api, method = self.api, self.methods_box.currentText()
        self.clear_result()
        self.begin(
            "正在准备任务…",
            lambda stop, progress: client.predict(api, method, values, stop, progress),
            self.complete,
        )

    def clear_result(self):
        self.latest = None
        self.output.clear()
        self.downloads.clear()
        self.download_btn.setEnabled(False)

    def render_result(self):
        if self.latest is None:
            return
        if self.raw.isChecked():
            text = json.dumps(self.latest, ensure_ascii=False, indent=2)
        else:
            text = client.summary(
                self.latest, self.methods.get(self.methods_box.currentText(), {}).get("returns") or []
            )
        self.output.setPlainText(text)

    def complete(self, result):
        self.latest = result
        self.render_result()
        for url, name in client.files(self.api, result).items():
            self.downloads.addItem(name, url)
        self.download_btn.setEnabled(self.downloads.count() > 0)
        self.status.setText("任务完成。有文件可保存。" if self.downloads.count() else "任务完成。")

    def copy_result(self):
        if self.output.toPlainText():
            QApplication.clipboard().setText(self.output.toPlainText())
            self.status.setText("结果已复制。")

    def download(self):
        url = self.downloads.currentData()
        if not url:
            return
        name, _ = QFileDialog.getSaveFileName(self, "保存结果到本地", self.downloads.currentText())
        if name:
            self.begin("正在保存结果…", lambda stop, _: client.download(url, Path(name), stop), self.saved)

    def saved(self, path):
        self.status.setText("已保存到 " + str(path))
        show = cap("ui.artifacts.show")
        if show:
            kind = "image" if path.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp", ".gif"} else "file"
            show([{"path": str(path), "kind": kind}])

    def release_web(self):
        if self.view:
            self.view.hide()
            self.view.deleteLater()
            self.view = None

    def shutdown(self):
        self.cancel()
        self.release_web()
