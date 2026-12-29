"""只加载当前选中图的预览。切图不阻塞主窗口。"""

import threading
from urllib.parse import urlencode

from PyQt5 import sip
from PyQt5.QtCore import Qt, pyqtSignal
from PyQt5.QtGui import QImage, QPixmap
from PyQt5.QtWidgets import QComboBox, QDialog, QHBoxLayout, QLabel, QVBoxLayout
from drifox_zero.sdk import PrimaryPushButton, PushButton


class Gallery(QDialog):
    loaded = pyqtSignal(int, QImage)

    def __init__(self, page, title, images):
        super().__init__(page)
        self.setWindowTitle("队列与出图")
        self.setMinimumWidth(420)
        self.run = page.run
        self.images = images
        self.loading = False
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(title))
        self.select = QComboBox()
        self.select.setMinimumContentsLength(32)
        self.select.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        for i, (node, img) in enumerate(images):
            self.select.addItem(f"{i + 1} · 节点 {node} · {img['subfolder']}/{img['filename']}")
        layout.addWidget(self.select)
        self.preview = QLabel("正在获取预览…")
        self.preview.setAlignment(Qt.AlignCenter)
        self.preview.setMinimumSize(420, 270)
        layout.addWidget(self.preview)
        buttons = QHBoxLayout()
        buttons.addStretch()
        cancel = PushButton("取消", self)
        cancel.clicked.connect(self.reject)
        buttons.addWidget(cancel)
        save = PrimaryPushButton("保存并将路径带回主窗", self)
        save.clicked.connect(self.accept)
        buttons.addWidget(save)
        layout.addLayout(buttons)
        self.loaded.connect(self._display)
        self.select.currentIndexChanged.connect(self._load)
        self._load()

    def selected(self):
        return self.images[self.select.currentIndex()][1]

    def _load(self):
        if self.loading:
            return
        self.loading = True
        self.preview.setText("正在获取预览…")
        index = self.select.currentIndex()
        query = urlencode({**self.selected(), "preview": "jpeg;80"})

        def fetch():
            image = QImage()
            try:
                raw = self.run.get("/api/view?" + query, limit=12 << 20, timeout=12)
                image = QImage.fromData(raw, "JPEG").scaled(550, 350, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            except Exception:
                pass
            if not sip.isdeleted(self):
                self.loaded.emit(index, image)

        threading.Thread(target=fetch, daemon=True).start()

    def _display(self, index, image):
        self.loading = False
        if self.select.currentIndex() != index:
            self._load()
        elif image.isNull():
            self.preview.setText("预览不可用，仍可尝试保存原图。")
        else:
            self.preview.setPixmap(QPixmap.fromImage(image))
