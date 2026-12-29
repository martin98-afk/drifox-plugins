"""只在用户打开此页时通过宿主能力浏览历史。网页不接收本机数据。"""

import threading
from html import escape

from PyQt5.QtCore import QSize, Qt, QTimer, pyqtSignal
from PyQt5.QtGui import QTextCursor
from PyQt5.QtWidgets import (
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QSplitter,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from drifox_zero.sdk import LineEdit, PrimaryPushButton, PushButton, isDarkTheme


from .session_text import export_chat, transcript


def _search(history, rows, query, cancelled):
    needle = query.casefold()
    hits = {}
    if len(needle) >= 3 and history.get("search_content"):
        for hit in history["search_content"](query, limit=100, is_cancelled=cancelled):
            hits[hit["session_id"]] = hit
    result = []
    for row in rows:
        sid = row.get("session_id")
        if not sid:
            continue
        if sid in hits or any(
            needle in str(row.get(k) or "").casefold() for k in ("title", "project", "session_id")
        ):
            result.append((row, hits.get(sid, {})))
    return result


class SessionPanel(QWidget):
    _done = pyqtSignal(object, object, object)

    def __init__(self, caps, back, parent):
        super().__init__(parent)
        self._caps = caps
        self._rows = []
        self._cancel = {}
        self._sid = ""
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._filter)
        self._done.connect(self._receive)
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 12, 16, 14)
        root.setSpacing(10)
        bar = QHBoxLayout()
        self.back = PushButton("‹  返回 Magpie", self)
        self.back.clicked.connect(back)
        bar.addWidget(self.back)
        heading = QLabel("DriFox 会话", self)
        heading.setStyleSheet("font-size:17px;font-weight:600;")
        bar.addWidget(heading)
        bar.addStretch()
        self.refresh = PushButton("刷新", self)
        self.refresh.clicked.connect(lambda: self.load(self._sid))
        self.export = PushButton("导出 Markdown", self)
        self.export.setToolTip("将选中会话的全部用户与助手文字保存到本机，可能包含敏感内容")
        self.export.clicked.connect(self._export)
        bar.addWidget(self.export)
        bar.addWidget(self.refresh)
        root.addLayout(bar)
        self.search = LineEdit(self)
        self.search.setPlaceholderText("搜索标题、项目或会话 ID，输入至少 3 个字符可查正文")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._changed)
        self.search.returnPressed.connect(self._filter)
        root.addWidget(self.search)
        self.status = QLabel(self)
        self.status.setTextFormat(Qt.PlainText)
        self.status.setWordWrap(True)
        root.addWidget(self.status)
        split = QSplitter(Qt.Horizontal, self)
        split.setChildrenCollapsible(False)
        self.listing = QListWidget(split)
        self.listing.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.listing.setTextElideMode(Qt.ElideRight)
        self.listing.setUniformItemSizes(True)
        self.listing.setSpacing(2)
        self.listing.currentItemChanged.connect(self._selected)
        self.listing.itemActivated.connect(self._resume)
        detail = QWidget(split)
        right = QVBoxLayout(detail)
        right.setContentsMargins(8, 0, 0, 0)
        self.title = QLabel(detail)
        self.title.setWordWrap(True)
        self.title.setTextFormat(Qt.PlainText)
        self.title.setStyleSheet("font-weight:600;font-size:15px;")
        self.meta = QLabel(detail)
        self.meta.setTextFormat(Qt.PlainText)
        self.meta.setWordWrap(True)
        self.meta.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.body = QTextBrowser(detail)
        self.body.document().setDocumentMargin(12)
        self.body.setOpenLinks(False)
        self.body.setOpenExternalLinks(False)
        right.addWidget(self.title)
        right.addWidget(self.meta)
        right.addWidget(self.body, 1)
        row = QHBoxLayout()
        self.older = PushButton("更早消息", detail)
        self.older.clicked.connect(lambda: self._preview(self._before))
        self.latest = PushButton("最新", detail)
        self.latest.clicked.connect(lambda: self._preview())
        self.resume = PrimaryPushButton("继续对话", detail)
        self.resume.clicked.connect(self._resume)
        row.addWidget(self.older)
        row.addWidget(self.latest)
        row.addStretch()
        row.addWidget(self.resume)
        right.addLayout(row)
        split.setSizes([238, 454])
        root.addWidget(split, 1)
        note = QLabel("仅在本机读取已保存的历史。搜索词和正文不会传给 Magpie 网页。", self)
        note.setWordWrap(True)
        root.addWidget(note)
        self._reset()
        self.theme()

    def theme(self):
        dark = isDarkTheme()
        self._accent = "#81c4ff" if dark else "#176598"
        bg = "rgba(133,167,198,.08)" if dark else "rgba(51,110,152,.045)"
        self.setStyleSheet(
            f"QListWidget, QTextBrowser {{background:{bg};border:1px solid rgba(120,146,168,.20);"
            "border-radius:9px;padding:5px;} QListWidget::item {border-radius:6px;padding:6px;}"
            "QListWidget::item:selected {background:rgba(60,153,220,.19);"
            f"color:{self._accent};}} QListWidget::item:hover {{background:rgba(60,153,220,.10);}}"
        )
        self.status.setStyleSheet(f"color:{self._accent};")
        self.meta.setStyleSheet("font-size:12px;color:" + ("#afc1d4" if dark else "#566a7f"))
        self.body.setStyleSheet("QTextBrowser {border-radius:8px; border:1px solid rgba(120,146,168,.23);}")

    def _stop(self, kind):
        if event := self._cancel.pop(kind, None):
            event.set()

    def _read(self, kind, work, render):
        self._stop(kind)
        event = self._cancel[kind] = threading.Event()

        def run():
            try:
                result = work(event.is_set)
            except Exception:
                result = None
            if not event.is_set():
                try:
                    self._done.emit(event, render, result)
                except RuntimeError:
                    pass

        threading.Thread(target=run, daemon=True, name="magpie-history-" + kind).start()

    def _receive(self, event, render, result):
        if not event.is_set() and self.isVisible():
            render(result)

    def clear(self):
        self._timer.stop()
        for kind in list(self._cancel):
            self._stop(kind)
        self._rows = []
        self._history = None
        self.listing.clear()
        self._reset()

    def _reset(self):
        self._sid = self._anchor = ""
        self.title.setText("选择会话")
        self.meta.clear()
        self.body.clear()
        for button in (self.export, self.resume, self.older, self.latest):
            button.setEnabled(False)

    def load(self, selected=""):
        self.clear()
        self._preferred = selected
        self.search.setEnabled(False)
        self.status.setText("正在读取本机会话…")
        try:
            self._history = self._caps("session.history")
            if not self._history or "list" not in self._history:
                raise PermissionError
        except Exception:
            self.status.setText("未能读取历史。请检查插件的会话读取权限，然后刷新。")
            return
        history = self._history
        self._read("list", lambda _: history["list"](), self._loaded)

    def _loaded(self, rows):
        if rows is None:
            self.status.setText("读取历史失败，请检查会话权限后刷新。")
            return
        self.search.setEnabled(True)
        self._rows = rows
        self._filter()

    def _changed(self):
        self._stop("search")
        self._preferred = ""
        self._timer.start(280)

    def _filter(self):
        self._timer.stop()
        if not self._history or not self.search.isEnabled():
            return
        query = self.search.text().strip()
        history, rows = self._history, self._rows
        self.status.setText("正在搜索…" if query else "正在整理会话…")
        self.listing.clear()
        self._read("search", lambda stop: _search(history, rows, query, stop), self._show_rows)

    def _show_rows(self, matches):
        self.listing.clear()
        self._reset()
        if matches is None:
            self.status.setText("搜索未完成，请缩短搜索词或刷新。")
            return
        preferred, self._preferred = self._preferred, ""
        chosen = -1
        for index, (row, hit) in enumerate(matches):
            sid = row["session_id"]
            title = row.get("title") or "未命名会话"
            subtitle = (
                hit.get("snippet")
                or (row.get("project") or "未分组")
                + "   ·   "
                + str(row.get("last_time") or row.get("saved_at") or "")[:10]
            )
            item = QListWidgetItem(f"{' '.join(title.split())}\n{' '.join(subtitle.split())}")
            item.setSizeHint(QSize(0, 58))
            item.setData(Qt.UserRole, (row, hit))
            item.setToolTip(escape(title))
            self.listing.addItem(item)
            if sid == preferred:
                chosen = index
        text = f"共 {len(matches)} 个会话"
        if preferred:
            text += "   ·   已定位到所选会话" if chosen >= 0 else "   ·   当前列表没有对应的会话"
        if len(self.search.text().strip()) >= 3:
            text += "   ·   正文最多显示 100 项匹配"
        if not matches and not preferred:
            text = "没有匹配的会话，请更换搜索词" if self._rows else "暂无已保存的会话"
        self.status.setText(text)
        if matches and (not preferred or chosen >= 0):
            self.listing.setCurrentRow(max(chosen, 0))
            self.listing.scrollToItem(self.listing.currentItem())

    def _selected(self, item, previous):
        self._stop("preview")
        self._stop("export")
        self._reset()
        if not item:
            return
        row, hit = item.data(Qt.UserRole)
        self._sid = row["session_id"]
        self.title.setText((row.get("title") or "未命名会话")[:100])
        when = str(row.get("last_time") or row.get("saved_at") or "").replace("T", " ")[:16]
        self.meta.setText(f"{row.get('project') or '未分组'}   ·   {when}\n{self._sid}")
        self.export.setEnabled(bool(self._history.get("messages")))
        self.resume.setEnabled(True)
        self._preview(anchor=hit.get("message_id") or "", index=hit.get("message_index"))

    def _preview(self, before=None, anchor="", index=None):
        # 流式生成的最后一条消息可能还没有稳定 ID，按绝对序号读取所在窗口。
        if not anchor and isinstance(index, int):
            before = index + 1
        sid, history = self._sid, self._history
        self._anchor = anchor
        self.older.setEnabled(False)
        self.latest.setEnabled(False)
        self.body.setPlainText("正在读取消息…")
        self._read(
            "preview",
            lambda _: history["message_window"](
                sid,
                limit=36,
                content_limit=6000,
                before_index=before,
                message_around_id=anchor,
            ),
            lambda page: self._render(page, before, anchor, index),
        )

    def _render(self, page, before, anchor, index):
        if page is None:
            self.body.setPlainText("预览不可用，可在 DriFox 中打开原会话。")
            return
        self._before = page.get("next_before_index")
        self.older.setEnabled(bool(page.get("has_more_before") and self._before is not None))
        self.latest.setEnabled(bool(before is not None or anchor))
        self.body.setHtml(transcript(page, anchor, index, self._accent) or "这一段没有可预览的对话文本。")
        if anchor or index is not None:
            self.body.find("匹配正文")
        elif before is None:
            self.body.moveCursor(QTextCursor.End)

    def _export(self):
        sid, history, title = self._sid, self._history, self.title.text()
        path, _ = QFileDialog.getSaveFileName(self, "保存会话文字到本机", "DriFox.md", "Markdown (*.md)")
        if not path or sid != self._sid or not self.isVisible():
            return
        self.export.setEnabled(False)
        self.status.setText("正在导出会话文字…")

        def finished(ok):
            self.export.setEnabled(True)
            self.status.setText(
                "已保存 Markdown 到本机" if ok else "未能导出，请检查会话是否有文字和保存位置是否可写。"
            )

        self._read("export", lambda stop: export_chat(history, sid, title, path, stop), finished)

    def _resume(self):
        if not self._sid:
            return
        try:
            manage = self._caps("session.manage")
            select = manage.get("request_select") or manage["select"]
            if not select(self._sid, self._anchor):
                self.status.setText("该会话已不可用，请刷新列表。")
                return
            self._caps("ui.card.hide")("magpie:web", global_scope=True)
        except Exception:
            self.status.setText("未能跳转，请检查会话切换权限或在 DriFox 历史中打开。")

    def hideEvent(self, event):
        self.clear()
        self.search.clear()
        self._timer.stop()
        super().hideEvent(event)
