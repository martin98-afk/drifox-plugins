# -*- coding: utf-8 -*-
"""downloader 下载引擎：URL 任务 + 命令型任务，统一任务表与进度。

只用标准库（urllib / subprocess），不引入第三方依赖。
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import threading
import time
import urllib.parse
import urllib.request
import weakref
from collections import deque
from pathlib import Path
from typing import Any, Dict, Optional

from loguru import logger

from .store import TaskStore, data_root, default_download_dir, new_task_id

PLUGIN_NAME = "downloader"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) DrifoxDownloader/1.0"

_lock = threading.RLock()
_store: Optional[TaskStore] = None
_cancelled: Dict[str, threading.Event] = {}
_active = 0
_semaphore: Optional[threading.Semaphore] = None


def _cfg(key: str, default: Any) -> Any:
    try:
        from drifox_zero.sdk import caps_for

        reader = caps_for("plugin.config.read")
        if reader:
            val = reader(key, default)
            return default if val is None else val
    except Exception:
        pass
    return default


def store() -> TaskStore:
    global _store
    with _lock:
        if _store is None:
            _store = TaskStore(data_root())
        return _store


def _sem() -> threading.Semaphore:
    global _semaphore
    with _lock:
        if _semaphore is None:
            try:
                n = int(_cfg("max_concurrent", 3))
            except Exception:
                n = 3
            _semaphore = threading.Semaphore(max(1, min(8, n)))
        return _semaphore


# 工作线程只向队列写入，不访问 Qt。卡片销毁或隐藏后队列随之释放。
_panels = weakref.WeakValueDictionary()


def panel_notices() -> deque:
    channel = deque(maxlen=16)
    with _lock:
        _panels[id(channel)] = channel
    return channel


def _notify(title: str, body: str, kind: str = "info") -> None:
    with _lock:
        channels = list(_panels.values())
        if channels:
            for channel in channels:
                channel.append((title, body, kind))
            return
    try:
        from drifox_zero.sdk import caps_for

        fn = caps_for("ui.notify")
        if fn:
            fn(title, body, kind=kind)
    except Exception:
        pass


def _update(task_id: str, **fields: Any) -> Dict[str, Any]:
    st = store()
    rec = st.get(task_id) or {"id": task_id}
    rec.update(fields)
    rec["updated_at"] = time.time()
    st.upsert(rec)
    return rec


def _emit_progress(task_id: str, done: int, total: int, started: float) -> None:
    elapsed = max(0.001, time.time() - started)
    speed = done / elapsed
    _update(
        task_id,
        bytes_done=done,
        bytes_total=total,
        speed=int(speed),
        percent=round(done * 100.0 / total, 2) if total > 0 else 0.0,
    )


def _target_path(url: str, filename: str, out_dir: Optional[str]) -> Path:
    base = Path(out_dir).expanduser() if out_dir else Path(
        str(_cfg("download_dir", "") or "")
    )
    if not str(base) or str(base) == ".":
        base = default_download_dir()
    base.mkdir(parents=True, exist_ok=True)

    name = (filename or "").strip()
    if not name:
        try:
            name = os.path.basename(urllib.parse.urlparse(url).path) or ""
        except Exception:
            name = ""
        name = urllib.parse.unquote(name)
    if not name:
        name = "download.bin"
    name = re.sub(r'[\\/:*?"<>|]+', "_", name)

    target = base / name
    if target.exists():
        stem, suffix = target.stem, target.suffix
        i = 1
        while target.exists():
            target = base / f"{stem}({i}){suffix}"
            i += 1
    return target


def _download_worker(task_id: str, url: str, filename: str, out_dir: Optional[str]) -> None:
    ev = _cancelled.get(task_id) or threading.Event()
    _cancelled[task_id] = ev
    sem = _sem()
    sem.acquire()
    try:
        if ev.is_set():
            _update(task_id, status="cancelled", error="已取消")
            return
        target = _target_path(url, filename, out_dir)
        _update(task_id, status="running", path=str(target), started_at=time.time())

        req = urllib.request.Request(url, headers={"User-Agent": UA})
        started = time.time()
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                total = int(resp.headers.get("Content-Length") or 0)
                chunk_kb = int(_cfg("chunk_kb", 256) or 256)
                chunk = max(16, min(4096, chunk_kb)) * 1024
                limit_kb = int(_cfg("speed_limit_kb", 0) or 0)
                done = 0
                last_emit = 0.0
                tmp = target.with_suffix(target.suffix + ".part")
                with open(tmp, "wb") as fh:
                    while True:
                        if ev.is_set():
                            fh.close()
                            try:
                                tmp.unlink()
                            except Exception:
                                pass
                            _update(task_id, status="cancelled", error="已取消")
                            return
                        buf = resp.read(chunk)
                        if not buf:
                            break
                        fh.write(buf)
                        done += len(buf)
                        now = time.time()
                        if now - last_emit >= 0.5:
                            _emit_progress(task_id, done, total, started)
                            last_emit = now
                        if limit_kb > 0:
                            expected = done / (limit_kb * 1024.0)
                            drift = expected - (now - started)
                            if drift > 0:
                                time.sleep(min(drift, 0.5))
                tmp.replace(target)
                _emit_progress(task_id, done, total, started)
                _update(
                    task_id,
                    status="done",
                    bytes_done=done,
                    bytes_total=total or done,
                    percent=100.0,
                    finished_at=time.time(),
                )
                if _cfg("notify_on_done", True):
                    _notify("下载完成", target.name)
        except Exception as e:  # noqa: BLE001
            _update(task_id, status="failed", error=str(e), finished_at=time.time())
            _notify("下载失败", f"{url[:60]}：{e}", kind="error")
    finally:
        _cancelled.pop(task_id, None)
        sem.release()


def submit_download(
    url: str,
    filename: str = "",
    out_dir: Optional[str] = None,
) -> Dict[str, Any]:
    if not url or not re.match(r"^https?://", url, re.I):
        raise ValueError("只支持 http(s) 链接")
    task_id = new_task_id()
    rec = {
        "id": task_id,
        "kind": "url",
        "title": filename or os.path.basename(urllib.parse.urlparse(url).path) or url[:60],
        "url": url,
        "status": "pending",
        "created_at": time.time(),
        "bytes_done": 0,
        "bytes_total": 0,
        "percent": 0.0,
        "path": "",
        "error": "",
    }
    store().upsert(rec)
    t = threading.Thread(
        target=_download_worker,
        args=(task_id, url, filename, out_dir),
        daemon=True,
        name=f"dl-{task_id}",
    )
    t.start()
    return rec


def _command_worker(task_id: str, command: str, cwd: Optional[str]) -> None:
    ev = _cancelled.get(task_id) or threading.Event()
    _cancelled[task_id] = ev
    try:
        _update(task_id, status="running", started_at=time.time())
        creation = 0
        if os.name == "nt":
            creation = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        proc = subprocess.Popen(
            command,
            shell=True,
            cwd=cwd or None,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=creation,
        )
        last_lines: list[str] = []
        started = time.time()
        assert proc.stdout is not None
        for line in proc.stdout:
            if ev.is_set():
                proc.terminate()
                _update(task_id, status="cancelled", error="已取消")
                return
            last_lines.append(line.rstrip())
            if len(last_lines) > 40:
                last_lines.pop(0)
            _update(
                task_id,
                tail="\n".join(last_lines[-8:]),
                elapsed=round(time.time() - started, 1),
            )
        code = proc.wait()
        if code == 0:
            _update(
                task_id,
                status="done",
                percent=100.0,
                finished_at=time.time(),
                tail="\n".join(last_lines[-20:]),
            )
            if _cfg("notify_on_done", True):
                _notify("命令完成", command[:60])
        else:
            _update(
                task_id,
                status="failed",
                error=f"退出码 {code}",
                finished_at=time.time(),
                tail="\n".join(last_lines[-20:]),
            )
            _notify("命令失败", f"{command[:60]}（退出码 {code}）", kind="error")
    except Exception as e:  # noqa: BLE001
        _update(task_id, status="failed", error=str(e), finished_at=time.time())
    finally:
        _cancelled.pop(task_id, None)


def submit_command(command: str, cwd: Optional[str] = None) -> Dict[str, Any]:
    if not command.strip():
        raise ValueError("命令不能为空")
    task_id = new_task_id()
    rec = {
        "id": task_id,
        "kind": "command",
        "title": command[:80],
        "command": command,
        "cwd": cwd or "",
        "status": "pending",
        "created_at": time.time(),
        "percent": 0.0,
        "tail": "",
        "error": "",
    }
    store().upsert(rec)
    threading.Thread(
        target=_command_worker,
        args=(task_id, command, cwd),
        daemon=True,
        name=f"cmd-{task_id}",
    ).start()
    return rec


def cancel(task_id: str) -> bool:
    rec = store().get(task_id)
    if not rec:
        return False
    if rec.get("status") in ("done", "failed", "cancelled"):
        return False
    ev = _cancelled.get(task_id)
    if ev is not None:
        ev.set()
        return True
    _update(task_id, status="cancelled", error="已取消")
    return True


def wait(task_id: str, timeout: float = 60.0) -> Dict[str, Any]:
    deadline = time.time() + max(1.0, timeout)
    while time.time() < deadline:
        rec = store().get(task_id)
        if rec and rec.get("status") in ("done", "failed", "cancelled"):
            return rec
        time.sleep(0.3)
    return store().get(task_id) or {"id": task_id, "status": "pending"}


def summary(limit: int = 50) -> Dict[str, Any]:
    st = store()
    items = st.list(limit)
    counts = {"running": 0, "pending": 0, "done": 0, "failed": 0, "cancelled": 0}
    for it in items:
        counts[it.get("status", "pending")] = counts.get(it.get("status", "pending"), 0) + 1
    return {"counts": counts, "items": items}


def human_size(n: Any) -> str:
    try:
        v = float(n or 0)
    except Exception:
        return "-"
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if v < 1024 or unit == "TB":
            return f"{v:.1f} {unit}" if unit != "B" else f"{int(v)} B"
        v /= 1024.0
    return "-"


def which_aria2() -> str:
    return shutil.which("aria2c") or ""
