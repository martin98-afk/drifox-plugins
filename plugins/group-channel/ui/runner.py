# -*- coding: utf-8 -*-
"""一轮群聊的后台执行器。

对频道成员逐个调用 EngineSession（串行，后发言者能看到前面成员的回复）。
每个成员一轮一个隔离会话，插件自己维护上下文；宿主窗口的会话不受影响。

线程模型（照抄 cron-tasks 的实战结论）：
- QThread 主体负责轮询与硬超时；
- 真正阻塞的 ``session.turn`` 放在 daemon 线程，turn 内部超时不可信；
- 取消时另起短线程调 ``session.cancel()``，UI 线程绝不阻塞。
"""

from __future__ import annotations

import re
import threading
import time
from typing import Any, Callable, Dict, List, Optional

from PyQt5.QtCore import QThread, pyqtSignal
from loguru import logger

PLUGIN_NAME = "group-channel"
CANCEL_GRACE_SECONDS = 3.0
HARD_TIMEOUT_BUFFER = 30.0


class ChannelRunner(QThread):
    member_started = pyqtSignal(str)  # 成员显示名
    reply = pyqtSignal(object)  # {agent, name, text, error}
    round_finished = pyqtSignal()

    def __init__(
        self,
        channel_name: str,
        speakers: List[Dict[str, Any]],
        history: List[Dict[str, str]],
        user_text: str,
        create_session: Callable[..., Any],
        timeout: float = 120.0,
        reply_min_chars: int = 0,
        reply_max_chars: int = 300,
        proactive: bool = False,
        max_spoken: int = 3,
        max_silent: int = 2,
        parent=None,
    ):
        super().__init__(parent)
        self._channel_name = channel_name
        self._speakers = speakers
        self._reply_min = max(0, int(reply_min_chars or 0))
        self._reply_max = max(0, int(reply_max_chars or 0))
        self._proactive = bool(proactive)
        self._max_spoken = max(1, int(max_spoken or 1))
        self._max_silent = max(1, int(max_silent or 2))
        # history: [{"name": ..., "text": ...}]，已包含用户刚发的消息
        self._conversation: List[Dict[str, str]] = list(history)
        self._user_text = user_text
        self._create_session = create_session
        self._timeout = float(timeout or 120.0)

        self._cancelled = False
        self._session: Any = None
        self._session_lock = threading.Lock()
        self._cancel_dispatched = False

    # ── 取消 ─────────────────────────────────────────────
    def stop(self) -> None:
        self._cancelled = True
        self._dispatch_cancel()

    def _dispatch_cancel(self) -> None:
        with self._session_lock:
            session = self._session
        if session is None or self._cancel_dispatched:
            return
        self._cancel_dispatched = True

        def _cancel():
            try:
                session.cancel()
            except Exception as e:  # noqa: BLE001
                logger.debug(f"[{PLUGIN_NAME}] session.cancel 失败: {e}")

        threading.Thread(target=_cancel, daemon=True, name="group-channel-cancel").start()

    def _set_session(self, session: Any) -> None:
        with self._session_lock:
            self._session = session

    # ── 主循环 ───────────────────────────────────────────
    def run(self) -> None:  # noqa: C901
        silent = 0
        spoken = 0
        try:
            for speaker in self._speakers:
                if self._cancelled:
                    break
                if spoken >= self._max_spoken or silent >= self._max_silent:
                    break
                self.member_started.emit(speaker.get("name") or speaker.get("agent") or "")
                result = self._run_member(speaker)
                if result is None:
                    break
                if result.get("pass"):
                    silent += 1
                    self.reply.emit(result)
                    continue
                silent = 0
                spoken += 1
                self.reply.emit(result)
                # 失败也写进上下文，后续成员知道这次没拿到回复
                self._conversation.append(
                    {"name": result["name"], "text": result["text"]}
                )
        finally:
            with self._session_lock:
                self._session = None
            self.round_finished.emit()

    def _run_member(self, speaker: Dict[str, Any]) -> Optional[Dict[str, str]]:
        if self._cancelled:
            return None

        holder: Dict[str, Any] = {}
        done = threading.Event()
        name = speaker.get("name") or speaker.get("agent") or "成员"

        def _turn_worker():
            session = None
            try:
                kwargs: Dict[str, Any] = {"hook_policy": "none"}
                model_cfg = speaker.get("model_cfg") or {}
                if model_cfg:
                    kwargs["model_config_override"] = model_cfg
                tools = speaker.get("tools") or []
                kwargs["permission_strategy"] = "auto_allow" if tools else "auto_deny"
                session = self._create_session(PLUGIN_NAME, **kwargs)
                self._set_session(session)
                if self._cancelled:
                    holder["cancelled"] = True
                    return
                result = session.turn(
                    system=speaker.get("system") or None,
                    user=self._build_user_prompt(speaker),
                    tools=tools,
                    timeout=self._timeout,
                )
                if getattr(result, "cancelled", False):
                    holder["cancelled"] = True
                elif getattr(result, "timed_out", False):
                    holder["error"] = f"回复超时（>{int(self._timeout)}s）"
                elif getattr(result, "error", None):
                    holder["error"] = str(getattr(result, "error"))
                else:
                    holder["text"] = str(getattr(result, "text", "") or "").strip()
            except Exception as e:  # noqa: BLE001 - 后台线程异常必须转成消息
                logger.exception(f"[{PLUGIN_NAME}] {name} turn 异常")
                holder["error"] = f"{type(e).__name__}: {e}"
            finally:
                if session is not None:
                    try:
                        session.cleanup()
                    except Exception as e:  # noqa: BLE001
                        logger.debug(f"[{PLUGIN_NAME}] session.cleanup 失败: {e}")
                self._set_session(None)
                done.set()

        threading.Thread(
            target=_turn_worker, daemon=True, name="group-channel-turn"
        ).start()

        deadline = time.monotonic() + self._timeout + HARD_TIMEOUT_BUFFER
        while not done.wait(0.2):
            if self._cancelled:
                self._dispatch_cancel()
                done.wait(CANCEL_GRACE_SECONDS)
                return None
            if time.monotonic() > deadline:
                self._dispatch_cancel()
                done.wait(CANCEL_GRACE_SECONDS)
                return {
                    "agent": speaker.get("agent") or "",
                    "name": name,
                    "text": f"回复超时（>{int(self._timeout)}s，已强制收尾）",
                    "error": True,
                    "avatar": speaker.get("avatar") or "",
                    "pass": False,
                }

        if self._cancelled:
            return None

        if holder.get("cancelled"):
            return None
        if holder.get("error"):
            err = str(holder["error"])
            text = err if err.startswith("回复超时") else f"回复失败：{err}"
            return {
                "agent": speaker.get("agent") or "",
                "name": name,
                "text": text,
                "error": True,
                "avatar": speaker.get("avatar") or "",
                "pass": False,
            }
        text = (holder.get("text") or "").strip()
        cleaned = re.sub(r"<plan>.*?</plan>\s*", "", text, flags=re.S).strip()
        text = cleaned or text
        is_pass = (
            not text
            or text.strip() == "通过"
            or re.fullmatch(r"[\[\(（]?\s*pass\s*[\]\)）]?", text, flags=re.I)
            is not None
        )
        if is_pass:
            return {
                "agent": speaker.get("agent") or "",
                "name": name,
                "text": "",
                "error": False,
                "avatar": speaker.get("avatar") or "",
                "pass": True,
            }
        return {
            "agent": speaker.get("agent") or "",
            "name": name,
            "text": text,
            "error": False,
            "avatar": speaker.get("avatar") or "",
            "pass": False,
        }

    def _build_user_prompt(self, speaker: Dict[str, Any]) -> str:
        name = speaker.get("name") or speaker.get("agent") or "成员"
        recent = self._conversation[-30:]
        transcript = "\n".join(
            f"[{item.get('name') or '成员'}]: {item.get('text') or ''}" for item in recent
        )
        if self._reply_max and self._reply_min:
            length_line = f"- 发言控制在 {self._reply_min} 到 {self._reply_max} 字之间\n"
        elif self._reply_max:
            length_line = f"- 最多 {self._reply_max} 字\n"
        else:
            length_line = ""
        if self._proactive:
            task = (
                "频道里最近没有新的用户消息。如果你有想主动分享的内容就发言，"
                "否则只输出 [PASS]，不要输出其他内容。\n"
            )
        elif speaker.get("must_reply"):
            task = "有人 @ 了你，请回应这条消息，不要输出 [PASS]。\n"
        else:
            task = (
                "这是群聊。只有当你确实想补充、纠正、提问或表达情绪时才发言；"
                "无话可说只输出 [PASS]，不要输出其他内容。\n"
            )
        return (
            f"你是群聊频道「{self._channel_name}」的成员 {name}。\n"
            "下面是频道里最近的对话，按时间顺序排列：\n\n"
            f"{transcript}\n\n"
            f"{task}"
            "要求：\n"
            f"- 以 {name} 的身份说话，只输出发言正文，不要加名字前缀\n"
            "- 像 IM 聊天一样短句、口语化，可以适当用 emoji\n"
            f"{length_line}"
            "- 不要复述别人已经说过的内容，不要使用 Markdown 标题\n"
        )
