# -*- coding: utf-8 -*-
"""downloader 数据目录与任务存储。

纪律：宿主进程内取路径一律走能力池 storage.data_dir，不复刻宿主目录探测。
任务表落 JSONL（按天分片），单任务状态就地更新。
"""
from __future__ import annotations

import json
import os
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

PLUGIN_NAME = "downloader"

_lock = threading.RLock()


def _fallback_app_data() -> Optional[Path]:
    """能力池不可用时（宿主外脚本、测试）回退到 ~/.drifox。"""
    env = os.environ.get("DRIFOX_APP_DATA_DIR", "").strip()
    if env:
        return Path(env).resolve()
    try:
        home = Path.home() / ".drifox"
        return home if home.is_dir() else None
    except Exception:
        return None


def data_root(app_data: Optional[str] = None) -> Optional[Path]:
    """<app_data>/plugin_data/downloader/；不存在则创建。"""
    base: Optional[Path] = None
    if app_data:
        base = Path(str(app_data)).resolve()
    else:
        try:
            from app.plugins.sdk import caps_for

            root = caps_for("storage.data_dir")
            base = Path(str(root)).resolve() if root else None
        except Exception:
            base = None
        if base is None:
            base = _fallback_app_data()
    if not base:
        return None
    out = base / "plugin_data" / PLUGIN_NAME
    try:
        out.mkdir(parents=True, exist_ok=True)
    except Exception:
        return None
    return out


def default_download_dir(app_data: Optional[str] = None) -> Path:
    """默认下载目录：配置里没填时用 系统下载目录/Drifox。"""
    try:
        home = Path.home()
        downloads = home / "Downloads"
        if not downloads.is_dir():
            downloads = home
        target = downloads / "Drifox"
    except Exception:
        target = Path(os.getcwd()) / "DrifoxDownloads"
    try:
        target.mkdir(parents=True, exist_ok=True)
    except Exception:
        pass
    return target


def tasks_file(root: Path, day: Optional[str] = None) -> Path:
    day = day or time.strftime("%Y-%m-%d")
    return root / f"tasks-{day}.jsonl"


def new_task_id() -> str:
    return uuid.uuid4().hex[:12]


class TaskStore:
    """任务表：内存索引 + JSONL 追加写。

    写入策略：每次状态变更追加一行完整快照（同一 id 后写覆盖先读），
    读取时按 id 取最后一条。这样进程崩溃也不会丢已落盘的状态。
    """

    def __init__(self, root: Optional[Path]):
        self._root = root
        self._tasks: Dict[str, Dict[str, Any]] = {}
        self._loaded = False

    @property
    def available(self) -> bool:
        return self._root is not None

    def _ensure_loaded(self) -> None:
        if self._loaded or self._root is None:
            return
        with _lock:
            if self._loaded:
                return
            try:
                files = sorted(self._root.glob("tasks-*.jsonl"))
            except Exception:
                files = []
            for f in files:
                try:
                    with open(f, "r", encoding="utf-8") as fh:
                        for line in fh:
                            line = line.strip()
                            if not line:
                                continue
                            try:
                                rec = json.loads(line)
                            except Exception:
                                continue
                            tid = rec.get("id")
                            if tid:
                                self._tasks[tid] = rec
                except Exception:
                    continue
            self._loaded = True

    def upsert(self, task: Dict[str, Any]) -> None:
        if self._root is None:
            return
        self._ensure_loaded()
        with _lock:
            self._tasks[task["id"]] = task
            try:
                with open(tasks_file(self._root), "a", encoding="utf-8") as fh:
                    fh.write(json.dumps(task, ensure_ascii=False) + "\n")
            except Exception:
                pass

    def get(self, task_id: str) -> Optional[Dict[str, Any]]:
        self._ensure_loaded()
        with _lock:
            rec = self._tasks.get(task_id)
            return dict(rec) if rec else None

    def list(self, limit: int = 200) -> List[Dict[str, Any]]:
        self._ensure_loaded()
        with _lock:
            items = list(self._tasks.values())
        items.sort(key=lambda r: r.get("created_at", 0), reverse=True)
        return items[:limit]

    def prune(self, keep_days: int) -> int:
        """删掉超过 keep_days 天的历史任务记录。返回删除条数。"""
        if self._root is None or keep_days <= 0:
            return 0
        self._ensure_loaded()
        cutoff = time.time() - keep_days * 86400
        removed = 0
        with _lock:
            for tid in list(self._tasks.keys()):
                rec = self._tasks[tid]
                if rec.get("status") in ("running", "pending"):
                    continue
                if rec.get("created_at", 0) < cutoff:
                    del self._tasks[tid]
                    removed += 1
        return removed
