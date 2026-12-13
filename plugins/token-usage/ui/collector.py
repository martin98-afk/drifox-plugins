# -*- coding: utf-8 -*-
"""异步采集与欢迎卡片刷新。采集在线程中执行，所有 UI 通知仅在 GUI 线程处理。"""

import threading
import time
from datetime import date
from typing import Optional

from PyQt5.QtCore import QCoreApplication, QObject, Qt, QThread, pyqtSignal, pyqtSlot
from loguru import logger

_PLUGIN_NAME = "token-usage"
_MODE_KEY = "token-usage"
_ERROR_TTL = 60.0

_lock = threading.Lock()
_cache: Optional[dict] = None
_cache_key: Optional[tuple] = None
_cache_ts: float = 0.0
_running = False
_collector: Optional["_Collector"] = None


def build_cache_key() -> tuple:
    from . import data as data_mod

    db_path = data_mod.find_db()
    try:
        mtime_ns = db_path.stat().st_mtime_ns if db_path else 0
    except OSError:
        mtime_ns = 0
    return (mtime_ns, date.today().isoformat())


def get_cached() -> Optional[dict]:
    with _lock:
        if _cache is None:
            return None
        if _cache.get("error") and time.monotonic() - _cache_ts >= _ERROR_TTL:
            return None
        return _cache


def _is_stale() -> bool:
    with _lock:
        return _cache is not None and _cache_key != build_cache_key()


class _CollectWorker(QObject):
    finished = pyqtSignal(object)

    def __init__(self, cache_key: tuple, collector: "_Collector"):
        super().__init__()
        self._cache_key = cache_key
        self._collector = collector

    def run(self):
        from .data import collect

        try:
            data = collect()
        except Exception as e:
            logger.error(f"[{_PLUGIN_NAME}] 采集异常: {e}")
            data = {"daily": {}, "sessions": 0, "error": str(e)}
        _finalize_collect(data, self._cache_key)
        self._collector._thread = None
        self._collector._worker = None
        QThread.currentThread().quit()
        self.finished.emit(data)


class _Collector(QObject):
    def __init__(self):
        super().__init__()
        app = QCoreApplication.instance()
        if app is not None and self.thread() is not app.thread():
            self.moveToThread(app.thread())
        self._thread: Optional[QThread] = None
        self._worker: Optional[_CollectWorker] = None

    def is_running(self) -> bool:
        return self._thread is not None and self._thread.isRunning()

    def start(self, force: bool = False) -> bool:
        global _running
        if self.is_running():
            return False
        if force:
            invalidate()
        elif get_cached() is not None and not _is_stale():
            return False
        with _lock:
            if _running:
                return False
            _running = True
        worker = _CollectWorker(build_cache_key(), self)
        thread = QThread()
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        worker.finished.connect(self._on_done, Qt.QueuedConnection)
        worker.finished.connect(worker.deleteLater)
        thread.finished.connect(thread.deleteLater)
        self._thread, self._worker = thread, worker
        thread.start()
        logger.info(f"[{_PLUGIN_NAME}] 采集已启动")
        return True

    @pyqtSlot(object)
    def _on_done(self, data: dict):
        if data is get_cached():
            notify_refresh()


def _finalize_collect(data: dict, cache_key: tuple) -> None:
    global _cache, _cache_key, _cache_ts, _running
    with _lock:
        _cache = data
        _cache_key = cache_key
        _cache_ts = time.monotonic()
        _running = False
    if data.get("error"):
        logger.warning(f"[{_PLUGIN_NAME}] 采集返回错误: {data['error']}")
    else:
        logger.info(
            f"[{_PLUGIN_NAME}] 采集完成: {data.get('sessions', 0)} 会话 / "
            f"{len(data.get('daily', {}))} 天有记录"
        )


def invalidate() -> None:
    global _cache, _cache_key, _cache_ts
    with _lock:
        _cache = None
        _cache_key = None
        _cache_ts = 0.0


def notify_refresh() -> None:
    """通过欢迎卡自身的渲染队列替换占位；仅允许 GUI 线程调用。"""
    app = QCoreApplication.instance()
    if app is None or QThread.currentThread() is not app.thread():
        return
    refreshed = False
    try:
        from app.plugins.registries.ui_plugin_registry import UIPluginRegistry

        for wid, mw in list(UIPluginRegistry.get_instance()._window_main_widgets.items()):
            try:
                card = getattr(mw, "_welcome_card_cache", {}).get(wid)
                if getattr(card, "_welcome_mode", None) == _MODE_KEY:
                    card.set_welcome_mode(_MODE_KEY)
                    refreshed = True
            except RuntimeError as e:
                logger.debug(f"[{_PLUGIN_NAME}] 欢迎卡片已销毁: {e}")
    except Exception as e:
        logger.debug(f"[{_PLUGIN_NAME}] 直接刷新不可用: {e}")
    if refreshed:
        return
    try:
        from app.plugins.sdk import EV_WELCOME_TAB_REFRESHED, UIEventBus

        UIEventBus.get_instance().publish(
            EV_WELCOME_TAB_REFRESHED, mode_key=_MODE_KEY, plugin_name=_PLUGIN_NAME
        )
    except Exception as e:
        logger.debug(f"[{_PLUGIN_NAME}] 欢迎卡片刷新失败: {e}")


def get_collector() -> _Collector:
    global _collector
    if _collector is None:
        _collector = _Collector()
    return _collector


def refresh(force: bool = True) -> None:
    invalidate()
    get_collector().start(force=True)
