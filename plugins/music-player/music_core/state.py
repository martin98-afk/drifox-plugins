# -*- coding: utf-8 -*-
"""music-player 播放状态：队列、当前曲目、音量。

状态只在内存里（重启不续播）；曲库与收藏落盘在 library。
"""

from __future__ import annotations

import threading
import time
from typing import Any, Dict, List, Optional

_lock = threading.RLock()
_state: Dict[str, Any] = {
    "queue": [],
    "index": -1,
    "playing": False,
    "volume": 70,
    "muted": False,
    "repeat": "all",
    "shuffle": False,
    "position": 0,
    "duration": 0,
    "list_id": "recent",
    "updated_at": 0.0,
}


def snapshot() -> Dict[str, Any]:
    with _lock:
        return dict(_state, queue=list(_state["queue"]))


def current() -> Optional[Dict[str, Any]]:
    with _lock:
        idx = _state["index"]
        q = _state["queue"]
        if 0 <= idx < len(q):
            return dict(q[idx])
    return None


def set_queue(tracks: List[Dict[str, Any]], start: int = 0,
              list_id: str = "recent") -> Dict[str, Any]:
    with _lock:
        _state["queue"] = [dict(t) for t in tracks]
        _state["index"] = max(0, min(start, len(tracks) - 1)) if tracks else -1
        _state["list_id"] = list_id
        _state["updated_at"] = time.time()
        return snapshot()


def set_index(idx: int) -> Dict[str, Any]:
    with _lock:
        q = _state["queue"]
        _state["index"] = max(0, min(idx, len(q) - 1)) if q else -1
        _state["updated_at"] = time.time()
        return snapshot()


def step(delta: int) -> Dict[str, Any]:
    with _lock:
        q = _state["queue"]
        if not q:
            return snapshot()
        _state["index"] = (_state["index"] + delta) % len(q)
        _state["updated_at"] = time.time()
        return snapshot()


def next_index() -> int:
    """返回下一首索引，遵循随机与单曲循环设置。"""
    with _lock:
        q = _state["queue"]
        idx = int(_state["index"])
        if not q:
            return -1
        if _state.get("repeat") == "one":
            return idx
        if _state.get("shuffle") and len(q) > 1:
            import random
            choices = [i for i in range(len(q)) if i != idx]
            return random.choice(choices)
        nxt = idx + 1
        if nxt >= len(q):
            return 0 if _state.get("repeat", "all") == "all" else -1
        return nxt


def update(**fields: Any) -> Dict[str, Any]:
    with _lock:
        for k, v in fields.items():
            if k in _state:
                _state[k] = v
        _state["updated_at"] = time.time()
        return snapshot()


def add_tracks(tracks: List[Dict[str, Any]]) -> Dict[str, Any]:
    with _lock:
        _state["queue"].extend(dict(t) for t in tracks)
        if _state["index"] < 0 and _state["queue"]:
            _state["index"] = 0
        _state["updated_at"] = time.time()
        return snapshot()


def remove_at(idx: int) -> Dict[str, Any]:
    with _lock:
        q = _state["queue"]
        if 0 <= idx < len(q):
            q.pop(idx)
            if _state["index"] >= len(q):
                _state["index"] = len(q) - 1
        _state["updated_at"] = time.time()
        return snapshot()


def clear() -> Dict[str, Any]:
    with _lock:
        _state["queue"] = []
        _state["index"] = -1
        _state["playing"] = False
        _state["position"] = 0
        _state["duration"] = 0
        _state["updated_at"] = time.time()
        return snapshot()
