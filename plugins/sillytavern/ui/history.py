"""只在用户打开挑选器时读取本地会话，确认前不把标题和内容交给网页。"""

import threading

from PyQt5 import sip
from PyQt5.QtCore import Qt, pyqtSignal
from PyQt5.QtWidgets import QDialog, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QVBoxLayout


class HistoryPicker(QDialog):
    loaded = pyqtSignal(object)

    def __init__(self, parent, history):
        from drifox_zero.sdk import LineEdit, PrimaryPushButton, PushButton

        super().__init__(parent)
        self.setWindowTitle("选择 DriFox 历史对话")
        self.resize(490, 460)
        self.history = history
        self.result_session = None
        box = QVBoxLayout(self)
        self.search = LineEdit(self)
        self.search.setPlaceholderText("按标题、项目或日期查找")
        box.addWidget(self.search)
        self.listing = QListWidget(self)
        box.addWidget(self.listing, 1)
        footer = QHBoxLayout()
        self.status = QLabel("正在读取历史…", self)
        footer.addWidget(self.status, 1)
        cancel = PushButton("取消", self)
        cancel.clicked.connect(self.reject)
        footer.addWidget(cancel)
        self.choose = PrimaryPushButton("下一步", self)
        self.choose.setEnabled(False)
        footer.addWidget(self.choose)
        box.addLayout(footer)
        self.choose.clicked.connect(self._select)
        self.listing.itemActivated.connect(self._select)
        self.search.textChanged.connect(self._filter)
        self.loaded.connect(self._loaded)
        self._query(history["list"])

    def _query(self, getter):
        def read():
            try:
                result = getter()
            except Exception:
                result = None
            if not sip.isdeleted(self):
                self.loaded.emit(result)

        threading.Thread(target=read, daemon=True, name="sillytavern-history").start()

    def _loaded(self, result):
        if isinstance(result, list):
            for row in result:
                if not row.get("session_id"):
                    continue
                title = " ".join((row.get("title") or "未命名会话").split())
                date = str(row.get("last_time") or row.get("saved_at") or "")[:10]
                item = QListWidgetItem("  ·  ".join(filter(None, (date, row.get("project"), title))))
                item.setData(Qt.UserRole, row["session_id"])
                self.listing.addItem(item)
            self._filter()
        elif isinstance(result, dict):
            self.result_session = result
            self.accept()
        else:
            self.status.setText("读取失败，请重新选择")
            self.listing.setEnabled(True)
            self.search.setEnabled(True)
            self.choose.setEnabled(self.listing.currentItem() is not None)

    def _filter(self):
        needle = self.search.text().casefold().strip()
        found = 0
        for index in range(self.listing.count()):
            item = self.listing.item(index)
            match = needle in item.text().casefold()
            item.setHidden(not match)
            if match:
                if not found:
                    self.listing.setCurrentItem(item)
                found += 1
        self.status.setText(f"{found} 个会话" if found else "没有匹配的会话")
        self.choose.setEnabled(bool(found))

    def _select(self):
        if not self.choose.isEnabled():
            return
        sid = self.listing.currentItem().data(Qt.UserRole)
        self.listing.setEnabled(False)
        self.search.setEnabled(False)
        self.choose.setEnabled(False)
        self.status.setText("正在读取对话…")
        self._query(lambda: self.history["session"](sid))
