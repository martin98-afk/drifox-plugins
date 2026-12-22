# -*- coding: utf-8 -*-
"""notes：QWebChannel 宿主桥 + Node 子进程管理。

原版 CodeFox 插件 `main.js` 原样在 Node 子进程运行，本模块只做：
- 把 JS `window.pluginBridge.invoke(channel, payload)` 转给 Python →
  Node `onPanelInvoke(channel, payload)`；
- 为 Node 提供每次请求的 workspace（project_root/project_name）；
- 内建 `app.getAppearance`（主题 base + locale）；
- 把 Node 发来的 clipboard 事件落到 Qt 剪贴板。
"""
from __future__ import annotations

import json
import os
import queue
import shutil
import subprocess
import threading
import time
from pathlib import Path
from typing import Any, Callable, Dict, Optional

from PyQt5.QtCore import QObject, pyqtSignal, pyqtSlot
from loguru import logger

PLUGIN_NAME = "notes"
PLUGIN_DIR = Path(__file__).resolve().parents[1]
NODE_HOST = PLUGIN_DIR / "compat" / "node_host.js"
PROTOCOL_PREFIX = "@@DNFX@@"
NODE_TIMEOUT_S = 30.0
LOCALE = "zh-CN"


def _data_root() -> Path:
    """插件数据目录；优先宿主 storage.data_dir 能力，回退 ~/.drifox。"""
    try:
        from app.plugins.sdk import caps_for

        getter = caps_for("storage.data_dir", plugin=PLUGIN_NAME, surface="ui")
        if getter is not None:
            base = getter() if callable(getter) else getter
            if base:
                return Path(str(base)) / "plugin_data" / PLUGIN_NAME
    except Exception:  # noqa: BLE001
        pass
    return Path.home() / ".drifox" / "plugin_data" / PLUGIN_NAME


class NodeRuntime:
    """长驻 Node 子进程；每次请求带 workspace，stdout 行协议前缀 @@DNFX@@。"""

    def __init__(self, event_cb: Optional[Callable[[Dict[str, Any]], None]] = None) -> None:
        self._event_cb = event_cb
        self._proc: Optional[subprocess.Popen] = None
        self._queue: "queue.Queue[Dict[str, Any]]" = queue.Queue()
        self._lock = threading.Lock()
        self._seq = 0
        self._stderr_path: Optional[Path] = None
        self._closed = False
        self._last_error = ""

    # ── 启动 ──────────────────────────────────────────────
    def ensure(self) -> subprocess.Popen:
        if self._proc is not None and self._proc.poll() is None:
            return self._proc
        if self._closed:
            raise RuntimeError("Node 宿主已关闭")
        node = shutil.which("node")
        if not node:
            raise RuntimeError("未找到 node 可执行文件（请安装 Node.js 并确保在 PATH 中）")
        data_dir = _data_root()
        try:
            data_dir.mkdir(parents=True, exist_ok=True)
        except Exception:  # noqa: BLE001
            pass
        env = dict(os.environ)
        env["DRIFOX_NOTE_DATA_DIR"] = str(data_dir)
        env["DRIFOX_LOCALE"] = LOCALE
        self._stderr_path = data_dir / "node_host.stderr.log"
        try:
            stderr_file = open(self._stderr_path, "ab")
        except Exception:  # noqa: BLE001
            stderr_file = subprocess.DEVNULL

        proc = subprocess.Popen(
            [node, str(NODE_HOST)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=stderr_file,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
            env=env,
        )
        self._proc = proc
        self._queue = queue.Queue()
        threading.Thread(
            target=self._reader,
            args=(proc, self._queue),
            daemon=True,
            name="sidebar-note-node-reader",
        ).start()

        deadline = time.monotonic() + NODE_TIMEOUT_S
        while True:
            msg = self._read_msg(deadline)
            if msg is None:
                self._terminate(proc)
                raise RuntimeError("Node 宿主启动超时/提前退出：" + self._stderr_tail())
            kind = msg.get("type")
            if kind == "ready":
                logger.info(f"[{PLUGIN_NAME}] Node host ready dataDir={msg.get('dataDir')}")
                return proc
            if kind == "fatal":
                self._terminate(proc)
                raise RuntimeError("Node 宿主 onLoad 失败：" + str(msg.get("error") or ""))
            self._dispatch(msg)

    def _reader(self, proc: subprocess.Popen, q: "queue.Queue[Dict[str, Any]]") -> None:
        try:
            stream = proc.stdout
            if stream is None:
                return
            for line in stream:
                if not line.startswith(PROTOCOL_PREFIX):
                    continue
                try:
                    obj = json.loads(line[len(PROTOCOL_PREFIX):])
                except Exception:  # noqa: BLE001
                    continue
                if isinstance(obj, dict):
                    q.put(obj)
        except Exception:  # noqa: BLE001
            pass

    def _read_msg(self, deadline: float) -> Optional[Dict[str, Any]]:
        remain = deadline - time.monotonic()
        if remain <= 0:
            return None
        try:
            return self._queue.get(timeout=remain)
        except queue.Empty:
            return None

    def _stderr_tail(self) -> str:
        path = self._stderr_path
        if not path or not path.exists():
            return ""
        try:
            data = path.read_bytes()[-600:]
            return data.decode("utf-8", "replace").strip().splitlines()[-1] if data else ""
        except Exception:  # noqa: BLE001
            return ""

    # ── 请求 ──────────────────────────────────────────────
    def request(self, channel: str, payload: Dict[str, Any], workspace: Dict[str, Any]) -> Any:
        with self._lock:
            proc = self.ensure()
            self._seq += 1
            rid = f"n{self._seq}"
            body = json.dumps(
                {"id": rid, "channel": channel, "payload": payload, "workspace": workspace},
                ensure_ascii=False,
            )
            try:
                if proc.stdin is None:
                    raise RuntimeError("Node stdin 不可用")
                proc.stdin.write(body + "\n")
                proc.stdin.flush()
            except Exception as e:  # noqa: BLE001
                self._terminate(proc)
                raise RuntimeError("写 Node 宿主失败：" + str(e)) from e
            deadline = time.monotonic() + NODE_TIMEOUT_S
            while True:
                msg = self._read_msg(deadline)
                if msg is None:
                    self._terminate(proc)
                    raise RuntimeError("Node 宿主响应超时")
                if msg.get("id") == rid:
                    if msg.get("ok"):
                        return msg.get("result")
                    err = RuntimeError(str(msg.get("error") or "Node 宿主请求失败"))
                    code = str(msg.get("code") or "")
                    if code:
                        setattr(err, "code", code)
                    raise err
                self._dispatch(msg)

    def _dispatch(self, msg: Dict[str, Any]) -> None:
        if self._event_cb is not None:
            try:
                self._event_cb(msg)
            except Exception:  # noqa: BLE001
                pass

    # ── 退出 ──────────────────────────────────────────────
    def shutdown(self) -> None:
        self._closed = True
        with self._lock:
            proc, self._proc = self._proc, None
        if proc is None:
            return
        try:
            if proc.stdin is not None:
                proc.stdin.write(json.dumps({"type": "shutdown"}) + "\n")
                proc.stdin.flush()
        except Exception:  # noqa: BLE001
            pass
        try:
            proc.wait(timeout=2)
        except Exception:  # noqa: BLE001
            self._terminate(proc)

    def _terminate(self, proc: subprocess.Popen) -> None:
        try:
            if proc.stdin is not None:
                proc.stdin.close()
        except Exception:  # noqa: BLE001
            pass
        try:
            proc.terminate()
            proc.wait(timeout=1)
        except Exception:  # noqa: BLE001
            try:
                proc.kill()
            except Exception:  # noqa: BLE001
                pass


class NoteHostBridge(QObject):
    """QWebChannel 对象（noteHost）。JS 侧唯一入口：invoke(channel, payload) + 两个事件信号。"""

    appearanceChanged = pyqtSignal(str)
    workspaceChanged = pyqtSignal(str)

    def __init__(self, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self._runtime = NodeRuntime(event_cb=self._on_node_event)
        self._is_dark = True
        self._project_root = ""
        self._project_name = ""
        self._last_appearance: Optional[Dict[str, Any]] = None
        self._last_workspace: Optional[Dict[str, Any]] = None
        try:
            from PyQt5.QtWidgets import QApplication

            app = QApplication.instance()
            if app is not None:
                app.aboutToQuit.connect(self.shutdown)
        except Exception:  # noqa: BLE001
            pass

    # ── JS → Python：所有通道 ────────────────────────────
    @pyqtSlot(str, result=str)
    def invoke(self, request_json: str) -> str:
        try:
            req = json.loads(request_json or "{}")
            if not isinstance(req, dict):
                raise ValueError("请求不是 JSON 对象")
            channel = str(req.get("channel") or "")
            payload = req.get("payload") if isinstance(req.get("payload"), dict) else {}
            if channel == "app.getAppearance":
                return self._ok({"base": "dark" if self._is_dark else "light", "locale": LOCALE})
            result = self._runtime.request(channel, payload, self._workspace_payload())
            return self._ok(result)
        except Exception as e:  # noqa: BLE001
            logger.warning(f"[{PLUGIN_NAME}] invoke failed: {e}")
            return self._err(str(e))

    @staticmethod
    def _ok(data: Any) -> str:
        return json.dumps({"ok": True, "data": data}, ensure_ascii=False, default=str)

    @staticmethod
    def _err(message: str) -> str:
        return json.dumps({"ok": False, "error": message}, ensure_ascii=False)

    def _workspace_payload(self) -> Dict[str, Any]:
        return {"project_root": self._project_root, "project_name": self._project_name}

    # ── 宿主上下文 → 前端事件 ────────────────────────────
    def set_context(self, is_dark: bool, project_root: str, project_name: str) -> None:
        is_dark = bool(is_dark)
        project_root = str(project_root or "")
        project_name = str(project_name or "")
        self._is_dark = is_dark
        self._project_root = project_root
        self._project_name = project_name

        appearance = {"base": "dark" if is_dark else "light", "locale": LOCALE}
        if appearance != self._last_appearance:
            self._last_appearance = appearance
            try:
                self.appearanceChanged.emit(json.dumps(appearance, ensure_ascii=False))
            except Exception:  # noqa: BLE001
                pass

        workspace = self._workspace_payload()
        if workspace != self._last_workspace:
            self._last_workspace = workspace
            try:
                self.workspaceChanged.emit(json.dumps(workspace, ensure_ascii=False))
            except Exception:  # noqa: BLE001
                pass

    # ── Node 事件 → Qt ────────────────────────────────────
    def _on_node_event(self, event: Dict[str, Any]) -> None:
        kind = event.get("event")
        if kind == "clipboard":
            text = str(event.get("text") or "")
            try:
                from PyQt5.QtWidgets import QApplication

                app = QApplication.instance()
                if app is not None:
                    app.clipboard().setText(text)
            except Exception as e:  # noqa: BLE001
                logger.warning(f"[{PLUGIN_NAME}] clipboard 写入失败: {e}")
        elif kind == "toast":
            logger.info(f"[{PLUGIN_NAME}] toast: {event.get('message')}")
        # ui.revealView：commands 映射为 no-op，这里不会触发；忽略

    def shutdown(self) -> None:
        try:
            self._runtime.shutdown()
        except Exception:  # noqa: BLE001
            pass
