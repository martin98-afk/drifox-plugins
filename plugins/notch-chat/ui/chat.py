"""隔离对话：公开宿主契约、真实增量与串行状态。"""

import uuid
from datetime import datetime
from queue import Empty, SimpleQueue
from threading import Event, Lock, Thread
from time import monotonic

from PyQt5.QtCore import QObject, QTimer, pyqtSignal

_TOOL_WINDOW_ROUNDS = 6


def _sanitize_messages(messages, *, include_system=False):
    """清洗为合法消息序列：system 去重置首、assistant 的 tool_calls 与 tool 结果严格配对。"""
    out = []
    system_kept = False
    pending = None  # 未闭合的工具组：[未回答 id 集合, 该组消息列表]

    def flush_pending():
        nonlocal pending
        if pending is None:
            return
        remaining_ids, group = pending
        if not remaining_ids:
            out.extend(group)
        else:
            # 未得到工具响应的半截 tool_calls 退化为纯文本，避免下一轮接口报配对错误
            text = str(group[0].get("content") or "").strip()
            if text:
                out.append({"role": "assistant", "content": text})
        pending = None

    for m in messages or []:
        if not isinstance(m, dict):
            continue
        role = m.get("role")
        if role == "system":
            flush_pending()
            if include_system and not system_kept and m.get("content"):
                out.append({"role": "system", "content": str(m["content"])})
                system_kept = True
            continue
        if role not in ("user", "assistant", "tool"):
            continue
        content = m.get("content", "")
        if not isinstance(content, (str, list)):
            content = "" if content is None else str(content)
        item = {"role": role, "content": content}
        if m.get("name") and role == "assistant":
            item["name"] = str(m["name"])
        if m.get("reasoning_content"):
            item["reasoning_content"] = m["reasoning_content"]
        if role == "assistant":
            flush_pending()
            tcs = [dict(tc) for tc in (m.get("tool_calls") or []) if isinstance(tc, dict) and tc.get("id")]
            ids = [tc["id"] for tc in tcs]
            if tcs and len(set(ids)) == len(ids):
                item["tool_calls"] = tcs
                pending = [set(ids), [item]]
            else:
                if item["content"] or item.get("reasoning_content"):
                    out.append(item)
        elif role == "tool":
            tcid = m.get("tool_call_id")
            if pending is None or not tcid or tcid not in pending[0]:
                continue
            item["tool_call_id"] = tcid
            if m.get("name"):
                item["name"] = str(m["name"])
            pending[1].append(item)
            pending[0].discard(tcid)
            if not pending[0]:
                flush_pending()
        else:
            flush_pending()
            out.append(item)
    flush_pending()
    merged = []
    for item in out:
        if (
            item["role"] == "assistant" and not item.get("tool_calls")
            and merged and merged[-1]["role"] == "assistant" and not merged[-1].get("tool_calls")
            and isinstance(item["content"], str) and isinstance(merged[-1]["content"], str)
        ):
            prev = merged[-1]
            prev["content"] = f"{prev['content']}\n{item['content']}" if prev["content"] and item["content"] else (prev["content"] or item["content"])
            if item.get("reasoning_content"):
                prev["reasoning_content"] = f"{prev.get('reasoning_content') or ''}{item['reasoning_content']}"
        else:
            merged.append(item)
    return merged


def merge_round_history(request_messages, round_messages, answer_text):
    """把一轮完整结果合并成下一轮要送给模型的上下文。

    宿主 ``finished_with_messages`` 上送的 ``result.messages`` 只包含本轮新增部分
    （内部隔离 session 的上下文 + 模型助理/工具轮次），不含本轮入口 user，也可能混有
    hook 注入消息。这里滤掉注入项并去掉已知的输入前缀，把提问、工具调用、工具结果与
    最终回答按序拼合。
    """
    full = [m for m in (round_messages or []) if isinstance(m, dict)]
    req_prefix = list(request_messages)
    if len(full) >= len(req_prefix) and full[: len(req_prefix)] == req_prefix:
        full = full[len(req_prefix) :]
    produced = [
        m for m in full
        if not m.get("_hook_event") and not m.get("_subagent_mail") and m.get("role") in ("assistant", "tool")
    ]
    combined = _sanitize_messages([*request_messages, *base_tail_produced(produced)])
    if answer_text.strip():
        if combined and combined[-1]["role"] == "assistant" and not combined[-1].get("tool_calls"):
            if not combined[-1].get("content"):
                combined[-1]["content"] = answer_text
        else:
            combined.append({"role": "assistant", "content": answer_text})
    return combined


def base_tail_produced(produced):
    """剥掉产生于本轮入口之前的残留（如开头无主 tool），只保留从 assistant 起的模型输出链。"""
    while produced and produced[0]["role"] != "assistant":
        produced = produced[1:]
    return produced


def _model_history(working_history):
    """送给模型的历史：最近若干轮保留完整工具调用轨迹，更早轮次收敛为纯问答防止上下文膨胀。"""
    clean = _sanitize_messages(working_history)
    blocks = []
    cur = []
    for m in clean:
        if m["role"] == "user" and cur:
            blocks.append(cur)
            cur = []
        cur.append(m)
    if cur:
        blocks.append(cur)
    out = []
    start_full = max(0, len(blocks) - _TOOL_WINDOW_ROUNDS)
    for i, block in enumerate(blocks):
        if i >= start_full:
            out.extend(_sanitize_messages(block))
        else:
            for m in block:
                if m["role"] in ("user", "assistant") and m.get("content"):
                    out.append({"role": m["role"], "content": m["content"]})
    return _sanitize_messages(out)


def _clean_qa(working_history):
    from_rounds = _sanitize_messages(working_history)
    return [
        {"role": m["role"], "content": m["content"]}
        for m in from_rounds
        if m["role"] in ("user", "assistant") and isinstance(m.get("content"), str) and m["content"].strip()
        and not (m.get("tool_calls"))
    ]


def _compact_error(text):
    """把异常或接口报错压成单行可读提示。"""
    if not text:
        return ""
    return " ".join(str(text).split())[:240]


class Round:
    def __init__(self, session, messages, tools=None):
        self.session = session
        self.messages = messages
        self.tools = list(tools or [])
        self.events = SimpleQueue()
        self.stopping = Event()
        self.finished = Event()
        self.lock = Lock()
        self.deadline = monotonic() + 330
        self.thread = Thread(target=self.run, name="notch-chat-turn", daemon=True)

    def run(self):
        state, answer, detail, round_msgs = "failed", "模型请求失败。请检查当前模型配置后重试。", "", []
        try:
            result = self.session.turn(
                messages=self.messages, tools=self.tools, timeout=300,
                callbacks={"content_received": self.on_delta},
            )
            round_msgs = getattr(result, "messages", None) or []
            if result.cancelled:
                state, answer = "stopped", ""
            elif result.timed_out:
                detail = _compact_error(getattr(result, "error", ""))
                answer = f"模型回复超时：{detail}" if detail else "模型回复超时，可以重试。"
            elif result.ok and result.text.strip():
                state, answer = "done", result.text
            elif result.error:
                detail = _compact_error(result.error)
                answer = f"模型请求失败：{detail}" if detail else "模型返回了空内容。"
        except Exception as exc:
            detail = _compact_error(f"{type(exc).__name__}: {exc}")
            answer = f"模型请求失败：{detail}" if detail else "模型请求失败。"
        finally:
            with self.lock:
                try:
                    self.session.cleanup()
                except Exception:
                    pass
                self.finished.set()
                self.events.put((state, answer, detail, round_msgs))

    def on_delta(self, piece):
        if isinstance(piece, str) and piece and not self.stopping.is_set() and not self.finished.is_set():
            self.events.put(("chunk", piece))

    def cancel(self):
        if self.stopping.is_set() or self.finished.is_set():
            return
        self.stopping.set()

        def cancel_worker():
            with self.lock:
                if not self.finished.is_set():
                    try:
                        self.session.cancel()
                    except Exception:
                        pass

        Thread(target=cancel_worker, name="notch-chat-cancel", daemon=True).start()


class Chat(QObject):
    state_changed = pyqtSignal(str)
    delta = pyqtSignal(str)
    terminal = pyqtSignal(str, str)

    def __init__(self, create, parent=None):
        super().__init__(parent)
        self.create = create
        # working_history 保留工具调用链供模型多轮上下文用；
        # history 只保留干净 user/assistant 问答，供「在主窗打开」落库与卡片渲染使用。
        self.working_history = []
        self.history = []
        self.last_error = ""
        self.round = None
        self.timer = QTimer(self)
        self.timer.setInterval(30)
        self.timer.timeout.connect(self.drain)

    def send(self, text, tools=None):
        text = text.strip()
        if self.round is not None or not text:
            return False
        self.last_error = ""
        try:
            session = self.create()
        except Exception as exc:
            self.last_error = _compact_error(str(exc))
            self.state_changed.emit("failed")
            message = f"无法启动对话：{self.last_error}" if self.last_error else "无法启动对话。请在主窗口选择可用模型后重试。"
            self.terminal.emit("failed", message)
            return False
        base = _model_history(self.working_history)
        if not base and self.history:
            base = [dict(m) for m in self.history]
        messages = [*base, {"role": "user", "content": text}]
        self.round = Round(session, messages, tools)
        self.state_changed.emit("waiting")
        self.timer.start()
        self.round.thread.start()
        return True

    def stop(self):
        if self.round is not None:
            self.round.cancel()
            self.state_changed.emit("stopping")

    def drain(self):
        turn = self.round
        if turn is None:
            return
        while True:
            try:
                evt = turn.events.get_nowait()
            except Empty:
                if monotonic() >= turn.deadline:
                    turn.cancel()
                    self.finish("failed", "模型未及时结束，请重试。")
                return
            state, text = evt[0], evt[1]
            detail = evt[2] if len(evt) > 2 else ""
            round_msgs = evt[3] if len(evt) > 3 else []
            if state == "chunk":
                if not turn.stopping.is_set():
                    self.state_changed.emit("streaming")
                    self.delta.emit(text)
                continue
            if turn.stopping.is_set():
                state, text = "stopped", ""
            elif state == "done":
                self.working_history = merge_round_history(turn.messages, round_msgs, text)
                self.history = _clean_qa(self.working_history)
                self.last_error = ""
            if state == "failed":
                self.last_error = detail
            self.finish(state, text)
            return

    def finish(self, state, text):
        self.timer.stop()
        self.round = None
        self.state_changed.emit(state)
        self.terminal.emit(state, text)

    def snapshot(self, title):
        """把干净问答整理成宿主可落库的会话快照。"""
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        messages = [dict(m) for m in self.history]
        return {
            "session_id": str(uuid.uuid4()),
            "name": title,
            "messages": messages,
            "topic_summary": "",
            "created_at": now,
            "last_updated": now,
            "message_count": len(messages),
            "system_prompt": "",
            "metadata": {},
            "user_edited_title": True,
            "originating_project": "",
            "is_temp": False,
        }

    def shutdown(self):
        self.timer.stop()
        if self.round is not None:
            self.round.cancel()
            self.round = None
