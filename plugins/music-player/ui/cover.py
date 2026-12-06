# -*- coding: utf-8 -*-
"""music-player 图片异步加载：后台线程下载，主线程转 QPixmap。

同一 url 命中缓存不重复请求；线程一次一张，避免并发拉图。
"""

from __future__ import annotations

import urllib.request

from PyQt5.QtCore import QObject, QThread, pyqtSignal
from PyQt5.QtGui import QPixmap
from loguru import logger

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) DrifoxMusicPlayer/1.0"


class _Worker(QObject):
    done = pyqtSignal(bytes)
    failed = pyqtSignal(str)

    def __init__(self, url: str):
        super().__init__()
        self._url = url

    def run(self):
        try:
            req = urllib.request.Request(self._url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=15) as resp:
                self.done.emit(resp.read())
        except Exception as e:  # noqa: BLE001
            self.failed.emit(str(e))


class ImageLoader(QObject):
    """一次一张，回调主线程；带 url→QPixmap 缓存。"""

    loaded = pyqtSignal(str, object)  # (url, QPixmap)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._thread = None
        self._worker = None
        self._url = ""
        self._cache = {}

    def cached(self, url: str):
        return self._cache.get(url or "")

    def load(self, url: str) -> None:
        url = (url or "").strip()
        if not url:
            return
        if url in self._cache:
            self.loaded.emit(url, self._cache[url])
            return
        if url == self._url and self._thread is not None:
            return
        self._url = url
        try:
            self._thread = QThread(self)
            self._worker = _Worker(url)
            self._worker.moveToThread(self._thread)
            self._thread.started.connect(self._worker.run)
            self._worker.done.connect(lambda data, u=url: self._on_bytes(u, data))
            self._worker.failed.connect(self._on_fail)
            self._thread.start()
        except Exception as e:  # noqa: BLE001
            logger.warning(f"[music-player] 图片线程启动失败: {e}")

    def _on_bytes(self, url: str, data: bytes) -> None:
        try:
            pix = QPixmap()
            if pix.loadFromData(data) and not pix.isNull():
                self._cache[url] = pix
                self.loaded.emit(url, pix)
        except Exception as e:  # noqa: BLE001
            logger.warning(f"[music-player] 图片解码失败: {e}")
        self._stop()

    def _on_fail(self, msg: str) -> None:
        logger.debug(f"[music-player] 图片下载失败: {msg}")
        self._stop()

    def _stop(self) -> None:
        try:
            if self._thread is not None:
                self._thread.quit()
                self._thread.wait(1500)
        except Exception:
            pass
        self._thread = None
        self._worker = None
        self._url = ""
