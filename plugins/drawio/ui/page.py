"""draw.io 官方在线编辑器。宿主只接受本次工作页的回执。"""

from __future__ import annotations

import json
import time
import uuid
import weakref
from pathlib import Path

from PyQt5 import sip
from PyQt5.QtCore import QIODevice, QSaveFile, QTimer, Qt, QUrl
from PyQt5.QtGui import QDesktopServices
from PyQt5.QtWidgets import (
    QApplication,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QMenu,
    QMessageBox,
    QVBoxLayout,
    QWidget,
)

from . import diagram, svg_export
from .shell import EditorShell

PAGES = weakref.WeakSet()


def cap(key):
    from drifox_zero.sdk import caps_for

    return caps_for(key, plugin="drawio", surface="ui")


def write_file(path, data):
    target = QSaveFile(str(path))
    if not target.open(QIODevice.WriteOnly) or target.write(data) != len(data) or not target.commit():
        raise OSError("写入失败，请检查目录权限与磁盘空间。")


def stamp(path):
    try:
        info = path.stat()
        return info.st_mtime_ns, info.st_size
    except OSError:
        return None


class DrawPage(QWidget):
    def __init__(self, parent=None, context=None):
        super().__init__(parent)
        from drifox_zero.sdk import Colors, PushButton, PrimaryPushButton

        Colors.refresh()
        self.hidden_at = 0
        self.view = self.shell = self.path = self.pending = self.draft = self.folder = None
        self.original = self.xml = diagram.BLANK
        self.file_stamp = None
        self.ready = self.loaded = self.busy = self.dirty = False
        self.setObjectName("drawioPage")
        self.setAttribute(Qt.WA_StyledBackground)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        bar = QHBoxLayout()
        bar.setSpacing(6)
        bar.setContentsMargins(12, 7, 12, 7)
        layout.addLayout(bar)
        self.name = QLabel(self)
        self.name.setTextFormat(Qt.PlainText)
        self.name.setMinimumWidth(32)
        bar.addWidget(self.name, 1)
        self.commands = []
        for text, action in [
            ("打开", self.open_file),
            ("保存", lambda: self.request("save")),
            ("导出", self.export_menu),
            ("引用到主窗", lambda: self.request("quote")),
            ("更多", self.more),
        ]:
            button = (PrimaryPushButton if text == "保存" else PushButton)(text, self)
            button.clicked.connect(lambda _, fn=action: fn())
            bar.addWidget(button)
            self.commands.append(button)
        self.status = QLabel("正在连接 draw.io 官方在线编辑器…", self)
        self.status.setTextFormat(Qt.PlainText)
        self.status.setContentsMargins(14, 4, 12, 6)
        self.status.setWordWrap(True)
        self.status.setTextInteractionFlags(Qt.TextSelectableByMouse)
        layout.addWidget(self.status)
        self.poll = QTimer(self)
        self.poll.setInterval(350)
        self.poll.timeout.connect(self.tick)
        self.flush = QTimer(self)
        self.flush.setSingleShot(True)
        self.flush.setInterval(650)
        self.flush.timeout.connect(self._draft)
        self.refresh_theme()
        self.update_bar()
        PAGES.add(self)

    def refresh_theme(self):
        from drifox_zero.sdk import Colors

        Colors.refresh()
        self.setStyleSheet(
            f"#drawioPage {{background:{Colors.CARD_BG_SOLID};}} #drawioPage QLabel {{color:{Colors.TEXT_PRIMARY};}}"
        )
        self.name.setStyleSheet("font-weight:600;")
        self.status.setStyleSheet(f"font-size:12px;color:{Colors.TEXT_SECONDARY};")

    def update_bar(self):
        title = self.path.name if self.path else "未命名图表"
        self.name.setText(("● " if self.dirty else "") + title)
        self.name.setToolTip(str(self.path or title))
        for button in self.commands[1:4]:
            button.setEnabled(self.loaded and not self.pending)
        self.commands[0].setEnabled(not self.pending)

    def show_card(self):
        self.show()
        if not self.view:
            self.connect_editor()

    def connect_editor(self):
        from drifox_zero.sdk import WebView

        self.release()
        self.status.setText("正在加载在线编辑器 embed.diagrams.net …")
        try:
            storage = cap("storage.data_dir")
            data = storage() if callable(storage) else storage
            if data:
                self.folder = Path(data).absolute() / "plugin_data/drawio"
            self.shell = EditorShell()
            self.view = WebView(self, storage_dir=self.folder / "web" if self.folder else None)
            self.view.destroyed.connect(self.shell.stop)
            scripts = [
                Path(__file__).with_name(name).read_text(encoding="utf-8") for name in ("hit-test.js", "menus.js")
            ]
            self.view.page().setUserContent(scripts=scripts, remote=True)
            if hasattr(self.view, "setInputMethodPersistent"):
                self.view.setInputMethodPersistent(True)
            self.view.renderProcessTerminated.connect(self.failed)
            self.layout().addWidget(self.view, 1)
            self.view.show()
            self.start = time.monotonic()
            self.view.setUrl(QUrl(self.shell.url))
            self.poll.start()
        except (RuntimeError, OSError) as exc:
            self.release()
            self.status.setText("编辑器无法启动，请检查本机网络和数据目录。" + str(exc))

    def failed(self, *_):
        if self.sender() is self.view:
            self.release()
            self.status.setText("编辑器已退出。点「更多 → 重新加载」恢复最近的图表。")

    def js(self, expression, callback=None):
        if not self.view:
            return
        view = self.view

        def done(value):
            if callback and not sip.isdeleted(self) and self.view is view:
                callback(value)

        url = json.dumps(self.shell.url)
        view.page().runJavaScript(f"location.href === {url} && window.draw ? ({expression}) : null", done)

    def post(self, **msg):
        self.js("window.draw.post(" + json.dumps(msg, ensure_ascii=False) + ")")

    def tick(self):
        now = time.monotonic()
        if not self.loaded and now - self.start > 45:
            self.status.setText("加载时间较长。请检查网络，或点「更多 → 重新加载」。")
            self.start = now
        if self.pending and now - self.pending[2] > 35:
            self.pending = None
            self.update_bar()
            self.status.setText("导出超时，请重试。")
        if self.busy or (not self.isVisible() and not self.pending and self.loaded and now - self.hidden_at > 2):
            return
        self.busy = True
        self.js("window.draw.take()", self.receive)

    def hideEvent(self, event):
        self.hidden_at = time.monotonic()
        super().hideEvent(event)

    def receive(self, raw):
        self.busy = False
        if not raw:
            return
        try:
            for msg in json.loads(raw):
                self.event_received(msg)
        except (ValueError, TypeError, OSError, RuntimeError) as exc:
            self.status.setText(str(exc) or "本次操作未能完成。")
        self.update_bar()

    def event_received(self, msg):
        event = msg.get("event")
        if event == "init":
            self.ready = True
            self.load()
        elif event == "load":
            self.loaded = True
            self.status.setText("点编辑器左上角的面板图标 → 形状，展开图形库。点击保存才会写入源文件。")
        elif event in ("autosave", "save") and self.loaded:
            self.xml = diagram.validate(msg.get("xml"))
            self.dirty = True
            self.flush.start()
            if event == "save" and not self.pending:
                self.save(False)
        elif event == "export" and self.pending and msg.get("id") == self.pending[0]:
            _, action, _, fmt = self.pending
            self.pending = None
            if msg.get("format") != fmt:
                raise ValueError("导出格式与请求不匹配。")
            if fmt == "svg":
                svg = svg_export.normalize(diagram.decode_image(msg.get("data"), fmt))
                self.export_image(action, svg_export.png(svg) if action == "png" else svg)
                return
            self.xml = diagram.validate(msg.get("xml"))
            if action == "copy":
                QApplication.clipboard().setText(self.xml)
                self.status.setText("已复制图表 XML。")
            elif action == "quote":
                self.quote()
            else:
                self.save(action == "saveas")
        elif event == "error":
            self.pending = None
            self.status.setText("编辑器报告错误，请检查图表内容或重新加载。")

    def load(self):
        self.loaded = False
        self.start = time.monotonic()
        self.update_bar()
        if self.ready:
            self.post(action="load", xml=self.xml, autosave=1, title=self.path.name if self.path else "未命名图表")

    def replace(self, text, path=None):
        try:
            diagram.validate(text)
            diagram.expanded(text)
        except ValueError as exc:
            self.status.setText(str(exc))
            return False
        if self.pending:
            self.status.setText("上一个导出请求还在进行，请稍后重试。")
            return False
        if (
            self.loaded
            and QMessageBox.question(
                self,
                "切换图表",
                "将内容载入 draw.io 在线编辑器并关闭当前图表。请先保存需要保留的修改。继续吗？",
                QMessageBox.Yes | QMessageBox.Cancel,
                QMessageBox.Cancel,
            )
            != QMessageBox.Yes
        ):
            return False
        self._draft()
        self.draft = None
        self.path = path
        self.file_stamp = stamp(path) if path else None
        self.xml = self.original = text
        self.dirty = not path and text != diagram.BLANK
        self.load()
        return True

    def merge(self):
        if not self.loaded or self.pending:
            self.status.setText("请等待当前编辑操作完成。")
            return
        try:
            xml = diagram.validate(QApplication.clipboard().text().strip())
            diagram.expanded(xml)
        except ValueError as exc:
            self.status.setText(str(exc))
            return
        if (
            QMessageBox.question(
                self,
                "合并图表",
                "将剪贴板中的 XML 交给在线编辑器合并。请核对元素 ID 并先保存当前版本。继续吗？",
                QMessageBox.Yes | QMessageBox.Cancel,
                QMessageBox.Cancel,
            )
            == QMessageBox.Yes
        ):
            self.post(action="merge", xml=xml)
            self.status.setText("已请求合并，请核对画布上的变化。")

    def open_file(self, recover=False):
        root = str(self.folder / "drafts") if recover and self.folder else ""
        name, _ = QFileDialog.getOpenFileName(
            self, "打开本机草稿" if recover else "在 draw.io 在线编辑器中打开", root, "图表 (*.drawio *.xml)"
        )
        if not name:
            return
        path = Path(name)
        try:
            if path.stat().st_size > diagram.LIMIT:
                raise ValueError
            self.replace(path.read_text(encoding="utf-8-sig"), None if recover else path)
        except (OSError, ValueError):
            self.status.setText("无法读取，请选择小于 12 MiB 的 UTF-8 图表文件。")

    def on_card_revealed(self, payload):
        xml = payload.get("xml")
        if not xml:
            return True
        if (
            not self.loaded
            and QMessageBox.question(
                self,
                "导入 AI 草图",
                "将这张草图载入 draw.io 在线编辑器？",
                QMessageBox.Yes | QMessageBox.Cancel,
                QMessageBox.Cancel,
            )
            != QMessageBox.Yes
        ):
            return False
        return self.replace(xml)

    def request(self, action):
        if not self.loaded or self.pending:
            self.status.setText("请等待图表加载或上一次导出完成。")
            return
        # Servo 的网页画布在复杂图上可能返回空白 PNG。两个格式共用同一页的 SVG。
        fmt = "svg" if action in ("png", "svg") else "xml"
        rid = uuid.uuid4().hex
        self.pending = (rid, action, time.monotonic(), fmt)
        self.update_bar()
        self.status.setText("正在获取当前图表…")
        self.post(action="export", format=fmt, requestId=rid)

    def _draft(self):
        self.flush.stop()
        if not self.folder or not self.dirty:
            return
        try:
            root = self.folder / "drafts"
            root.mkdir(parents=True, exist_ok=True)
            if not self.draft:
                self.draft = root / (time.strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:8] + ".drawio")
            write_file(self.draft, self.xml.encode())
            self.status.setText("已缓存本机草稿，尚未保存到源文件。")
        except OSError:
            self.status.setText("本机草稿写入失败，请及时保存文件。")

    def save(self, as_new):
        path = self.path
        if path and stamp(path) != self.file_stamp:
            as_new = True
            self.status.setText("原文件已在外部变更，请另存或确认覆盖。")
        if not path or as_new:
            name, _ = QFileDialog.getSaveFileName(
                self, "保存可编辑图表", str(path or "未命名图表.drawio"), "draw.io (*.drawio);;XML (*.xml)"
            )
            if not name:
                self.status.setText("已取消保存。")
                return
            path = Path(name)
        write_file(path, self.xml.encode())
        self.path = path
        self.file_stamp = stamp(path)
        self.dirty = False
        self.flush.stop()
        if self.draft:
            self.draft.unlink(missing_ok=True)
            self.draft = None
        self.status.setText("已保存到 " + str(path))
        self.post(action="status", message="已保存", modified=False)

    def quote(self):
        write = cap("input.write")
        if not write:
            raise RuntimeError("未取得主窗引用权限。")
        text = diagram.reference(self.original, self.xml)
        write("", context_title="draw.io · " + (self.path.name if self.path else "当前图表"), context_text=text)
        self.status.setText("已引用图表和修改摘要。")

    def export_image(self, fmt, raw):
        path = (self.path or Path("图表")).with_suffix("." + fmt)
        name, _ = QFileDialog.getSaveFileName(self, "导出当前图页", str(path), f"{fmt.upper()} (*.{fmt})")
        if not name:
            self.status.setText("已取消导出。")
            return
        if self.path and Path(name).resolve() == self.path.resolve():
            raise ValueError("请选择与图表源文件不同的文件名。")
        write_file(name, raw)
        self.status.setText("已导出 " + name)
        show = cap("ui.artifacts.show")
        if show and fmt == "png":
            show([{"path": name, "kind": "image"}])

    def menu(self, button, entries):
        menu = QMenu(self)
        menu.setAttribute(Qt.WA_DeleteOnClose)
        for label, fn in entries:
            menu.addAction(label, fn)
        menu.popup(button.mapToGlobal(button.rect().bottomLeft()))

    def export_menu(self):
        self.menu(
            self.commands[2],
            [("PNG 图片", lambda: self.request("png")), ("SVG 矢量图", lambda: self.request("svg"))],
        )

    def more(self):
        self.menu(
            self.commands[-1],
            [
                ("新建空白图", lambda: self.replace(diagram.BLANK)),
                ("从剪贴板导入 XML", lambda: self.replace(QApplication.clipboard().text().strip())),
                ("合并剪贴板修改", self.merge),
                ("另存为…", lambda: self.request("saveas")),
                ("复制当前 XML", lambda: self.request("copy")),
                ("恢复本机草稿…", lambda: self.open_file(True)),
                ("重新加载", self.reload),
                ("在浏览器打开空白编辑器", lambda: QDesktopServices.openUrl(QUrl("https://app.diagrams.net/"))),
            ],
        )

    def reload(self):
        if self.pending:
            self.status.setText("请先等待导出完成。")
            return
        if (
            self.loaded
            and QMessageBox.question(
                self,
                "重新加载",
                "将使用最近一次编辑器回传的图表重新加载，尚未回传的编辑可能丢失。继续吗？",
                QMessageBox.Yes | QMessageBox.Cancel,
                QMessageBox.Cancel,
            )
            != QMessageBox.Yes
        ):
            return
        self.connect_editor()

    def release(self):
        self.poll.stop()
        self.ready = self.loaded = self.busy = False
        self.pending = None
        if self.shell:
            self.shell.stop()
            self.shell = None
        if self.view:
            self.view.hide()
            self.view.deleteLater()
            self.view = None
        self.update_bar()

    def shutdown(self):
        self._draft()
        self.release()
