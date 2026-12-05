# -*- coding: utf-8 -*-
"""一轮群聊的后台执行器。

对频道成员逐个调用 EngineSession（串行，后发言者能看到前面成员的回复）。
每次发言使用一个隔离会话，插件自己维护上下文；宿主窗口的会话不受影响。

线程模型：
- QThread 主体负责轮询与硬超时；
- 真正阻塞的 ``session.turn`` 放在 daemon 线程，turn 内部超时不可信；
- 取消时另起短线程调 ``session.cancel()``，UI 线程绝不阻塞。
"""

from __future__ import annotations

from collections import deque
import threading
import time
import uuid
from typing import Any, Callable, Dict, List, Optional

from PyQt5.QtCore import QThread, pyqtSignal
from loguru import logger

from .conversation import invited, parse_reply
from .stickers import summary

PLUGIN_NAME = "group-channel"
HARD_TIMEOUT_BUFFER = 30.0


class ChannelRunner(QThread):
    member_started = pyqtSignal(str, str)  # 成员显示名、头像路径
    reply = pyqtSignal(object)  # {agent, name, text, error}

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
        stickers: Optional[Dict[str, str]] = None,
        parent=None,
    ):
        super().__init__(parent)
        self._channel_name = channel_name
        self._speakers = speakers
        self._reply_min = max(0, int(reply_min_chars or 0))
        self._reply_max = max(0, int(reply_max_chars or 0))
        self._proactive = bool(proactive)
        self._max_spoken = max(1, int(max_spoken or 1))
        self._stickers = stickers or {}
        # history: [{"name": ..., "text": ...}]，已包含用户刚发的消息
        self._conversation: List[Dict[str, str]] = list(history)
        self._user_text = user_text
        self._create_session = create_session
        self._timeout = float(timeout or 120.0)

        self._finish_after_member = threading.Event()
        self._cancelled = False
        self._session: Any = None
        self._session_lock = threading.Lock()
        self._cancel_dispatched = False

    # ── 取消 ─────────────────────────────────────────────
    def finish_after_member(self) -> None:
        """用户插话时，让正在进行的工具调用和回复正常收尾。"""
        self._finish_after_member.set()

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

        threading.Thread(
            target=_cancel, daemon=True, name="group-channel-cancel"
        ).start()

    def _set_session(self, session: Any) -> None:
        with self._session_lock:
            self._session = session

    # ── 主循环 ───────────────────────────────────────────
    def run(self) -> None:  # noqa: C901
        roster = {s["agent"]: s for s in self._speakers}
        directed = set(invited(roster.values(), self._user_text, []))
        pending = deque(sorted(roster, key=lambda key: key not in directed))
        spoken = 0
        reacted_keys = set()
        while pending and spoken < self._max_spoken and not self._cancelled:
            if self._finish_after_member.is_set():
                break
            key = pending.popleft()
            speaker = dict(
                roster[key],
                must_reply=key in directed,
                opening=self._proactive and spoken == 0,
            )
            directed.discard(key)
            self.member_started.emit(speaker["name"], speaker.get("avatar") or "")
            result = self._run_member(speaker)
            if result is None:
                break
            if result["pass"]:
                continue
            if result["error"]:
                self.reply.emit(result)
                roster.pop(key)
                continue
            target = None
            requested_reply = result.get("reply_to") or ""
            if requested_reply:
                target = next(
                    (item for item in self._conversation if item.get("id") == requested_reply),
                    None,
                )
            elif result.get("follow") and self._conversation:
                target = self._conversation[-1]
            if result.get("follow") or requested_reply:
                if target is not None:
                    result["reply_to"] = target.get("id") or ""
                    result["quote"] = f"{target['name']}：{target['text'][:80]}"
                elif requested_reply:
                    # 明确指定了不存在的 id 时不猜测成最新消息。
                    result["reply_to"] = ""

            if result.get("react"):
                if target is None:
                    continue
                result.update(
                    {
                        "message_id": target.get("id") or "",
                        "actor_id": speaker.get("agent") or key,
                        "actor_name": speaker.get("name") or key,
                    }
                )
                target["reactions"] = " ".join(
                    item
                    for item in (
                        target.get("reactions") or "",
                        f"{result['reaction']}×1",
                    )
                    if item
                )
                self.reply.emit(result)
                reacted_keys.add(key)
                pending = deque(
                    item
                    for item in dict.fromkeys([*pending, *roster])
                    if item != key and item not in reacted_keys
                )
                continue
            named_in_text = invited(roster.values(), result["text"], [])
            mentioned = invited(roster.values(), "", result["mentions"])
            targets = list(
                dict.fromkeys(t for t in mentioned + named_in_text if t != key)
            )[:2]
            tags = [f"@{roster[t]['name']}" for t in targets if t not in named_in_text]
            result["text"] = " ".join(filter(None, [*tags, result["text"]]))
            if not (result["text"] or result["sticker"]):
                continue
            result["id"] = uuid.uuid4().hex[:12]
            self.reply.emit(result)
            spoken += 1
            self._conversation.append(
                {
                    "id": result["id"],
                    "name": result["name"],
                    "text": summary(result["text"], result["sticker"]),
                    "quote": result.get("quote", ""),
                }
            )
            # 新消息可唤回已发过言或刚才沉默的成员，点名邀请优先。
            directed.update(targets)
            order = dict.fromkeys([*targets, *pending, *roster])
            pending = deque(
                sorted(
                    (
                        k
                        for k in order
                        if k != key and (k not in reacted_keys or k in targets)
                    ),
                    key=lambda k: k not in directed,
                )
            )

    def _run_member(self, speaker: Dict[str, Any]) -> Optional[Dict[str, Any]]:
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
                kwargs["permission_strategy"] = "auto_deny"
                session = self._create_session(PLUGIN_NAME, **kwargs)
                self._set_session(session)
                if self._cancelled:
                    holder["cancelled"] = True
                    return
                if tools:
                    # 只向本次独立会话放行已展示的工具，保留宿主的安全中心检查。
                    cache = session.core.permission_cache
                    for tool in tools:
                        tool_name = (tool.get("function") or tool)["name"]
                        cache.allow_session(tool_name)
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
                return None
            if time.monotonic() > deadline:
                self.stop()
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
        return {
            "agent": speaker["agent"],
            "name": name,
            "avatar": speaker.get("avatar", ""),
            "error": False,
            **parse_reply(holder.get("text", ""), self._stickers),
        }

    def _build_user_prompt(self, speaker: Dict[str, Any]) -> str:
        name = speaker.get("name") or speaker.get("agent") or "成员"
        recent = self._conversation[-30:]
        transcript = "\n".join(
            f"[{item.get('name') or '成员'}]: {item.get('text') or ''}"
            f" 〔消息ID:{item.get('id') or '未知'}〕"
            f"{(' 〔引用:' + item.get('quote') + '〕') if item.get('quote') else ''}"
            f"{(' 〔回应:' + item.get('reactions') + '〕') if item.get('reactions') else ''}"
            for item in recent
        )
        if self._reply_max and self._reply_min:
            length_line = (
                f"- 发言控制在 {self._reply_min} 到 {self._reply_max} 字之间\n"
            )
        elif self._reply_max:
            length_line = f"- 最多 {self._reply_max} 字\n"
        elif self._reply_min:
            length_line = f"- 发言至少 {self._reply_min} 字\n"
        else:
            length_line = ""
        if speaker.get("opening"):
            task = (
                "频道里最近没有新的用户消息。如果你有想主动分享的内容就发言，"
                "没有话题就选择 pass。\n"
            )
        elif speaker.get("must_reply"):
            task = "有人 @ 了你，请找到邀请你的消息并直接回应。\n"
        else:
            task = (
                "这是群聊。只有当你确实想补充、纠正、提问或表达情绪时才发言；"
                "没有新内容就选择 pass。\n"
            )
        stickers = (
            "、".join(f"{key}={label}" for key, label in self._stickers.items()) or "无"
        )
        user_request = f"本轮用户消息：{self._user_text}\n" if self._user_text else ""
        return (
            f"你是群聊频道「{self._channel_name}」的成员 {name}。\n"
            "下面是频道里最近的对话，按时间顺序排列：\n\n"
            f"{transcript}\n\n"
            f"{user_request}{task}"
            "要求：\n"
            f'- 以 {name} 的身份说话，只输出 JSON，不要加名字前缀。格式：{{"action":"send|pass|follow|react","text":"发言正文","sticker":"表情 id 或空","mentions":["要邀请的成员名"],"reply_to":"消息ID","emoji":"👍"}}\n'
            "- action=pass 表示这次保持安静，action=follow 表示引用并回复目标消息；需要引用时填对应消息ID，不要凭内容猜 ID\n"
            "- action=react 表示只给目标消息点一个 emoji 反应，必须同时填写 reply_to 和 emoji，不发送新文字\n"
            "- 如果需要另一位助手继续处理，在 mentions 里填他的名字，并在正文里自然地 @ 他\n"
            f"- 可选表情包：{stickers}。只有真的适合语气时才填写 sticker，一次最多一个，也可以只发图\n"
            "- 跟随对话使用的语言，像 IM 聊天一样用短句，可以适当用 emoji\n"
            f"{length_line}"
            "- 不要复述别人已经说过的内容，不要使用 Markdown 标题\n"
        )
