# -*- coding: utf-8 -*-
"""cua.py — desktop-automation 的驱动内核适配层。

## 分工

- `bridge/cua_stdio_bridge.py`：以白名单 Python 转发 stdio，把驱动挂上宿主 MCP。
- 本文件：把驱动的 63 个原子工具收成模型好用的一层，并把它自己的官方用法
  （`get_guide`）落成代码约束。

## 为什么要收窄

63 个 schema 全量注入会吃掉大量上下文，模型会在 `click` / `click_point` /
`double_click` / `browser_click` 之间反复犹豫。HanaAgent 的做法是只暴露一个
`computer`，用 `action` 枚举收窄选择面——本层照抄该设计。

## 驱动的官方工作循环（get_guide topic=overview 原文要点）

1. 定向读：`get_window_state({pid, window_id, query:"Save"})` 约 2K 字符，
   全量快照约 42K。用 `max_elements` / `max_depth` 收窄，找不到目标才放宽。
2. 按 `element_token` 操作：读回来的行 `[N]` 全名是 `<snapshot_id>:N`
   （如 `s0000002a:11`，不是 `"11"`）。像素坐标只在树里没有的自绘表面用。
3. `run_steps` 带 `observe:{}` 批量执行，已知动作一次发完；它在首个失败处停，
   只回传「自上次读之后的变化」，因此**不要再补一次单独的读**。
   需要分支/循环时用 `run_script`。
4. 重读窗口传 `since:"latest"` 拿增量；只看图时用 `include_accessibility_tree:false`。
5. 在检查点校验（有意义的变更后、收尾前），不是每个动作后都验；
   用 `verify_state` 或一次定向读即可。

## 会话模型

驱动本身不需要显式租约：`session` 只是给多步任务打的公开标签，省略就用
传输层隐式会话。本层因此不维护 lease 缓存，只缓存「当前目标窗口」
（pid + window_id），免得模型每步都要重报。
"""

from __future__ import annotations

import os
import re
import sys
import threading
from typing import Any, Dict, List, Optional, Tuple

from loguru import logger

PLUGIN_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
BRIDGE = os.path.join(PLUGIN_ROOT, "bridge", "cua_stdio_bridge.py")

#: 驱动的 action 枚举（照 Hana 的 k7n，去掉 Hana 自造的 status/list_apps/start/stop，
#: 改用驱动原生工具名，避免再造一层语言）
ACTIONS = (
    "list_windows",
    "get_state",
    "click",
    "double_click",
    "right_click",
    "drag",
    "type_text",
    "press_key",
    "hotkey",
    "scroll",
    "set_value",
    "launch_app",
    "kill_app",
    "bring_to_front",
    "set_window_frame",
    "verify",
)


def platform_key() -> str:
    if sys.platform == "win32":
        return "win32"
    if sys.platform == "darwin":
        return "darwin"
    return "linux"


def driver_dir() -> str:
    return os.path.join(PLUGIN_ROOT, "deps", platform_key())


def driver_path() -> str:
    exe = "cua-driver.exe" if platform_key() == "win32" else "cua-driver"
    return os.path.join(driver_dir(), exe)


def is_wayland() -> bool:
    return os.environ.get("XDG_SESSION_TYPE", "").strip().lower() == "wayland"


def unavailable_reason() -> str:
    """驱动不可用的原因；空串表示可用。"""
    if not os.path.isfile(driver_path()):
        return (
            f"电脑控制驱动未安装：缺少 {driver_path()}。"
            "插件安装包可能未包含当前平台产物。"
        )
    if platform_key() == "linux" and is_wayland():
        return (
            "当前是 Wayland 会话，电脑控制驱动只支持 X11。"
            "可在登录界面切换到 Xorg 会话后重试。"
        )
    return ""


class ComputerUse:
    """驱动调用门面。MCP server 名固定为 `cua`（见 .mcp.json）。"""

    SERVER = "cua"

    def __init__(self, mcp_manager=None):
        self._mgr = mcp_manager
        self._lock = threading.Lock()
        self._pid: Optional[int] = None
        self._window_id: Optional[int] = None
        self._snapshot_id: str = ""
        self._target_label: str = ""

    # ── 基础设施 ────────────────────────────────────────────
    def _manager(self):
        if self._mgr is not None:
            return self._mgr
        try:
            from app.plugins.capabilities.resolve import pool_for

            pool = pool_for(plugin="desktop-automation", surface="tool") or {}
            getter = pool.get("mcp.call")
            mgr = getter() if callable(getter) else getter
            if mgr is not None:
                self._mgr = mgr
        except Exception as e:  # noqa: BLE001
            logger.debug(f"[desktop-automation] 取 mcp.call 失败: {e}")
        if self._mgr is None:
            try:
                from app.tools.mcp_tools import MCPClientManager

                self._mgr = MCPClientManager.get_instance()
            except Exception as e:  # noqa: BLE001
                raise RuntimeError(f"MCP 客户端不可用: {e}") from e
        return self._mgr

    def call(self, tool: str, args: Optional[dict] = None, timeout: float = 120.0):
        mgr = self._manager()
        return mgr.call_tool_sync(f"mcp__{self.SERVER}__{tool}", args or {}, timeout=timeout)

    @staticmethod
    def split(res) -> Tuple[bool, str, list]:
        text = res.content if isinstance(res.content, str) else str(res.content or "")
        imgs = res.image_data or []
        if isinstance(imgs, dict):
            imgs = [imgs] if imgs.get("data") else []
        if not res.success:
            return False, (res.error or text or "驱动返回失败"), imgs
        return True, text, imgs

    # ── 目标窗口 ────────────────────────────────────────────
    def reset(self) -> None:
        with self._lock:
            self._pid = None
            self._window_id = None
            self._snapshot_id = ""
            self._target_label = ""

    @property
    def target(self) -> Dict[str, Any]:
        with self._lock:
            return {
                "pid": self._pid,
                "window_id": self._window_id,
                "snapshot_id": self._snapshot_id,
                "label": self._target_label,
            }

    def _bind(self, pid: int, window_id: Optional[int], label: str) -> None:
        with self._lock:
            self._pid = int(pid)
            self._window_id = int(window_id) if window_id else None
            self._snapshot_id = ""
            self._target_label = label

    def bind(self, pid: int, window_id: Optional[int] = None, label: str = "") -> None:
        """显式绑定目标窗口（供 launch_app 等已知 pid 的场景）。"""
        self._bind(pid, window_id, label)

    def select_window(self, needle: str = "") -> Tuple[bool, str]:
        """按名字挑目标窗口；needle 为空时取列表第一个。

        驱动的 list_windows 行格式：
            - notepad.exe (pid 13528) "无标题 - 记事本" [window_id: 2951560]

        进程名在 pid 之前、标题在引号内。模型给的名字可能是任一者
        （"notepad.exe" 或 "记事本"），所以两个字段都要匹配。
        """
        ok, text, _ = self.split(self.call("list_windows", {}))
        if not ok:
            return False, text

        rows: List[Tuple[int, int, str, str]] = []
        for line in text.splitlines():
            m = re.search(r"(\S+?)\s+\(pid (\d+)\).*?\[window_id: (\d+)\]", line)
            if not m:
                continue
            proc = m.group(1)
            title = ""
            tm = re.search(r'"([^"]*)"', line)
            if tm:
                title = tm.group(1)
            rows.append((int(m.group(2)), int(m.group(3)), title, proc))

        if not rows:
            return False, f"当前没有可操作窗口：\n{text[:800]}"

        key = (needle or "").strip().lower()
        chosen = None
        if key:
            # 先精确匹配标题，再匹配进程名，最后宽松包含
            for pid, wid, title, proc in rows:
                if key == title.lower() or key == proc.lower():
                    chosen = (pid, wid, title, proc)
                    break
            if chosen is None:
                for pid, wid, title, proc in rows:
                    hay = f"{title} {proc}".lower()
                    if key in hay:
                        chosen = (pid, wid, title, proc)
                        break
        if chosen is None:
            if key:
                names = "\n".join(f"- {p or '?'} | {t} (pid {i})" for i, _, t, p in rows[:15])
                return False, f"没找到匹配 “{needle}” 的窗口。当前窗口：\n{names}"
            chosen = rows[0]

        pid, wid, title, proc = chosen
        label = f"{title} ({proc})" if proc and proc.lower() not in title.lower() else (title or proc)
        self._bind(pid, wid, label)
        return True, f"目标窗口：{label} (pid {pid}, window_id {wid})"

    # ── 观察 ────────────────────────────────────────────────
    def state(
        self,
        query: str = "",
        include_screenshot: bool = True,
        since: str = "",
        max_elements: int = 0,
        max_depth: int = 0,
        pid: Optional[int] = None,
        window_id: Optional[int] = None,
    ):
        """读窗口状态。返回 (ok, text, images)。"""
        tgt = self.target
        pid = pid if pid is not None else tgt["pid"]
        window_id = window_id if window_id is not None else tgt["window_id"]
        if pid is None:
            return False, "尚未选定窗口。先执行 action=list_windows 选一个，或 launch_app 打开应用。", []

        args: Dict[str, Any] = {"pid": int(pid)}
        if window_id:
            args["window_id"] = int(window_id)
        if query:
            args["query"] = query
        if since:
            args["since"] = since
        if max_elements:
            args["max_elements"] = int(max_elements)
        if max_depth:
            args["max_depth"] = int(max_depth)
        if include_screenshot:
            args["include_screenshot"] = True

        ok, text, imgs = self.split(self.call("get_window_state", args, timeout=180))
        if ok:
            m = re.search(r"snapshot_id=(\S+)", text)
            if m:
                with self._lock:
                    self._snapshot_id = m.group(1)
        return ok, text, imgs

    # ── 动作 ────────────────────────────────────────────────
    def resolve_token(self, element) -> str:
        """把模型给的序号/短 token 补成完整 element_token。

        驱动要求 `<snapshot_id>:N`；模型常只写 `3` 或 `s0000000a:3`。
        前者用最近一次读到的 snapshot_id 补全（这正是驱动的语义），
        后者原样返回。
        """
        raw = str(element or "").strip()
        if not raw:
            return ""
        if ":" in raw:
            return raw
        snap = self.target["snapshot_id"]
        if not snap:
            return raw
        return f"{snap}:{raw}"

    def act(
        self,
        tool: str,
        args: Dict[str, Any],
        pid: Optional[int] = None,
        window_id: Optional[int] = None,
        timeout: float = 120.0,
    ):
        """执行单个动作，自动补目标窗口。"""
        tgt = self.target
        pid = pid if pid is not None else tgt["pid"]
        window_id = window_id if window_id is not None else tgt["window_id"]
        if pid is not None:
            args.setdefault("pid", int(pid))
        if window_id is not None:
            args.setdefault("window_id", int(window_id))
        if "element_token" in args:
            args["element_token"] = self.resolve_token(args["element_token"])
        return self.split(self.call(tool, args, timeout=timeout))

    def run_steps(self, steps: List[dict], observe: Optional[dict] = None, **kw):
        """批量执行。驱动官方推荐的主路径：一次发完已知动作并顺带观察变化。

        驱动的每个步骤都要自己带 pid（window_id 可选），不像单动作工具那样能
        从顶层参数继承；这里统一补，模型只需写 tool + args。
        """
        tgt = self.target
        prepared: List[dict] = []
        for step in steps:
            if not isinstance(step, dict):
                continue
            sargs = dict(step.get("args") or {})
            if tgt["pid"] is not None:
                sargs.setdefault("pid", tgt["pid"])
            if tgt["window_id"] is not None and step.get("tool") not in (
                "press_key",
                "hotkey",
                "move_cursor",
            ):
                sargs.setdefault("window_id", tgt["window_id"])
            if "element_token" in sargs:
                sargs["element_token"] = self.resolve_token(sargs["element_token"])
            prepared.append({"tool": step.get("tool"), "args": sargs})

        payload: Dict[str, Any] = {"steps": prepared, "observe": observe if observe is not None else {}}
        if tgt["pid"] is not None and isinstance(payload["observe"], dict):
            payload["observe"].setdefault("pid", tgt["pid"])
            if tgt["window_id"]:
                payload["observe"].setdefault("window_id", tgt["window_id"])
        payload.update(kw)
        return self.split(self.call("run_steps", payload, timeout=300))


_INSTANCE: Optional[ComputerUse] = None
_INSTANCE_LOCK = threading.Lock()


def get_computer(mcp_manager=None) -> ComputerUse:
    global _INSTANCE
    with _INSTANCE_LOCK:
        if _INSTANCE is None:
            _INSTANCE = ComputerUse(mcp_manager)
        elif mcp_manager is not None:
            _INSTANCE._mgr = mcp_manager
        return _INSTANCE
