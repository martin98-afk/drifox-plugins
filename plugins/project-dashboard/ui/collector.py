# -*- coding: utf-8 -*-
"""project-dashboard 异步采集 — QThread worker + 模块级缓存 + 欢迎卡片重渲染

render_func 主线程同步调用，git/文件采集耗时（数百 ms）必须后台执行：
- 模块级单例 worker，避免重复启动
- 采集完成 → 缓存写入 + 将欢迎卡重渲染排队到 GUI 线程
- UIEventBus.publish 是同步直调，只能在 GUI 线程发布

⚠️ 线程生命周期约束（踩过的坑，勿回退）：
1. QThread 的退出必须由 worker.run() 内的 ``QThread.currentThread().quit()``
   负责，不能用 ``worker.finished -> thread.quit`` 的 queued 连接。
2. 缓存写入必须在 worker 线程就地完成（``_finalize_collect``），不依赖任何
   跨线程信号投递 —— 见该函数文档。
"""

import time
from datetime import datetime
from typing import Optional

from PyQt5.QtCore import QCoreApplication, QObject, Qt, QThread, pyqtSignal, pyqtSlot
from loguru import logger

# Worker 会在退出前清理采集状态，仍须持有线程直至 finished。
_live_threads: set[QThread] = set()

_PLUGIN_NAME = "project-dashboard"
_MODE_KEY = "project-dashboard"

# HEAD 查询 TTL（秒）：build_cache_key 主线程同步跑 git，短 TTL 缓存避免每次渲染都起子进程
_HEAD_TTL = 5.0
_head_cache: dict = {}  # project_root -> (ts, head)
# error 结果缓存 TTL（秒）：避免错误被永久固定（如 root 解析暂时失败），过期自动重采
_ERROR_TTL = 60.0

_collector: Optional["_Collector"] = None


class _CollectWorker(QObject):
    """后台采集 worker

    收尾职责在 run() 内自主完成（写缓存 / 清运行态 / 线程退出），
    不依赖 finished 信号的跨线程投递 —— 原因见 _finalize_collect 文档。
    """

    finished = pyqtSignal(object)  # dict
    error = pyqtSignal(str)

    def __init__(self, project_root: str, is_dark: bool, collector: "_Collector"):
        super().__init__()
        self._root = project_root
        self._is_dark = is_dark
        self._collector = collector

    def run(self):
        from .dashboard import collect_data

        thread = QThread.currentThread()
        try:
            data = collect_data(self._root)
            data["is_dark"] = self._is_dark
        except Exception as e:
            err = f"采集失败: {e}"
            _finalize_collect({"error": err}, self._collector)
            self._release()
            thread.quit()
            self.error.emit(err)
            return
        _finalize_collect(data, self._collector)
        self._release()
        # 退出本采集线程的事件循环。quit() 线程安全，退出事件由本线程 exec 消费；
        # 不能依赖 worker.finished -> thread.quit 的 queued 连接（见 _finalize_collect）。
        thread.quit()
        self.finished.emit(data)

    def _release(self):
        """释放管理器引用：此后 is_running() 立即为 False，新采集不被旧线程阻拦"""
        self._collector._thread = None
        self._collector._worker = None


class _Collector(QObject):
    """异步采集管理器（模块级单例）"""

    def __init__(self):
        super().__init__()
        app = QCoreApplication.instance()
        if app is not None and self.thread() is not app.thread():
            self.moveToThread(app.thread())
        self._thread: Optional[QThread] = None
        self._worker: Optional[_CollectWorker] = None
        self._cache: Optional[dict] = None
        self._cache_key: tuple = ()
        self._cache_ts: float = 0.0  # 缓存写入时间（error TTL 用）
        # 刷新事件可能同时通知多个窗口，保留各自的结果，防止两页反复触发采集。
        self._previous = {}

    def get_cached(self, cache_key: tuple) -> Optional[dict]:
        """缓存命中返回 data，否则 None

        error 结果带 TTL：过期视为未命中，允许自动重采恢复。
        """
        if self._cache_key == cache_key:
            data, timestamp = self._cache, self._cache_ts
        else:
            data, timestamp = self._previous.get(cache_key, (None, 0.0))
        if data and data.get("error") and time.monotonic() - timestamp >= _ERROR_TTL:
            return None
        return data

    def start(self, project_root: str, is_dark: bool, cache_key: tuple):
        """启动后台采集（幂等：正在跑则跳过）"""
        if self._thread is not None and self._thread.isRunning():
            return
        if self._cache is not None and self._cache_key != cache_key:
            self._previous[self._cache_key] = (self._cache, self._cache_ts)
            if len(self._previous) > 16:
                self._previous.pop(next(iter(self._previous)))
        # 新数据就绪前，同一个 key 的第二次渲染只能看见加载态。
        self._cache = None
        self._cache_key = cache_key
        self._cleanup()
        w = _CollectWorker(project_root, is_dark, self)
        t = QThread()
        w.moveToThread(t)
        t.started.connect(w.run)
        # 兜底：receiver 线程存活时 _on_done 还会再执行一次（幂等，见其文档）
        w.finished.connect(self._on_done, Qt.QueuedConnection)
        w.finished.connect(w.deleteLater)
        w.error.connect(self._on_error, Qt.QueuedConnection)
        w.error.connect(w.deleteLater)
        _live_threads.add(t)
        t.finished.connect(self._retire_thread, Qt.QueuedConnection)
        t.finished.connect(t.deleteLater)
        self._thread, self._worker = t, w
        t.start()

    @pyqtSlot()
    def _retire_thread(self):
        _live_threads.discard(self.sender())

    @pyqtSlot(object)
    def _on_done(self, data: dict):
        """完成信号在 GUI 线程排队执行；缓存及运行态已由 worker 收尾。"""
        if data.get("error"):
            logger.error(f"[project-dashboard] collect error: {data['error']}")
        else:
            logger.info("[project-dashboard] collect done")
        notify_refresh()

    @pyqtSlot(str)
    def _on_error(self, err: str):
        logger.error(f"[project-dashboard] collect error: {err}")
        notify_refresh()

    def _cleanup(self):
        """清理残留引用（线程已退出 + deleteLater 排队处理）"""
        self._thread = None
        self._worker = None


def _finalize_collect(data: dict, collector: "_Collector") -> None:
    """采集收尾：写缓存 + 日志 + 清运行态。在 worker 线程内直接调用。

    ⚠️ 不能依赖 ``_on_done`` 信号回调做这件事：QThread 必须在 exec() 退出后
    才能析构，而原实现把 ``w.finished`` 同时接到 ``_on_done``（首行就把
    ``self._thread`` 置 None）与 ``t.quit``（异步生效，此刻 exec() 仍在跑）——
    QThread 对象失去最后一个 Python 引用即析构，而线程尚在运行，Qt 直接
    ``qFatal: QThread: Destroyed while thread is still running``，缓存写入之类
    的后续代码根本到不了。
    修法：①缓存写入在 worker 线程就地完成；②线程退出改由 ``run()`` 内
    ``QThread.currentThread().quit()`` 负责。
    """
    collector._cache = data
    collector._cache_ts = time.monotonic()
    if data.get("error"):
        logger.error(f"[project-dashboard] collect error: {data['error']}")
    else:
        logger.info("[project-dashboard] collect done")


def notify_refresh() -> None:
    """仅在 GUI 线程经欢迎卡自身渲染队列刷新当前看板页。"""
    app = QCoreApplication.instance()
    if app is None or QThread.currentThread() is not app.thread():
        return
    try:
        from drifox_zero.sdk import caps_for

        refresh = caps_for("ui.welcome.refresh", plugin="project-dashboard", surface="ui")
        if refresh:
            refresh(_MODE_KEY)
    except Exception as e:
        logger.debug(f"[project-dashboard] 欢迎卡片刷新失败: {e}")

def get_collector() -> _Collector:
    """获取异步采集单例"""
    global _collector
    if _collector is None:
        _collector = _Collector()
    return _collector


def build_cache_key(project_root: str, data: Optional[dict] = None) -> tuple:
    """缓存 key：git 根 + HEAD + 日期（HEAD 变化自动重采）

    HEAD 查询带 5s TTL 缓存：主线程同步调用多次渲染时避免重复启动 git 子进程。
    """
    now = time.monotonic()
    cached = _head_cache.get(project_root)
    if cached is not None and now - cached[0] < _HEAD_TTL:
        head = cached[1]
    else:
        try:
            from .dashboard import _run_git

            head = _run_git(project_root, "rev-parse", "--short", "HEAD") or "none"
        except Exception:
            head = "none"
        _head_cache[project_root] = (now, head)
    return (project_root, head, datetime.now().strftime("%Y-%m-%d"))
