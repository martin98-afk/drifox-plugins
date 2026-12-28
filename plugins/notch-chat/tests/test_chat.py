"""对话控制器的状态与串行约束；不调用真实模型。"""

import time
from threading import Event

from ui.chat import Chat


class Result:
    def __init__(self, text="", error=None, cancelled=False, timed_out=False, messages=None):
        self.text = text
        self.error = error
        self.cancelled = cancelled
        self.timed_out = timed_out
        self.messages = messages or []

    @property
    def ok(self):
        return self.error is None and not self.cancelled and not self.timed_out


class FakeSession:
    def __init__(self, pieces, result=None, gate=None, late=""):
        self.pieces = list(pieces)
        self.result = result or Result(text="".join(pieces))
        self.gate = gate
        self.late = late
        self.calls = []
        self.cancelled = False
        self.cleaned = False

    def turn(self, messages, *, tools, timeout, callbacks):
        self.calls.append(messages)
        for piece in self.pieces:
            callbacks["content_received"](piece)
        if self.gate is not None:
            self.gate.wait(2)
        if self.late:
            callbacks["content_received"](self.late)
        return self.result

    def cancel(self):
        self.cancelled = True

    def cleanup(self):
        self.cleaned = True


def pump_until(qapp, predicate, timeout=3.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        qapp.processEvents()
        if predicate():
            return True
        time.sleep(0.01)
    return predicate()


def test_second_send_rejected_while_busy(qapp):
    sessions = []

    def create():
        session = FakeSession(["回答"], gate=Event())
        sessions.append(session)
        return session

    chat = Chat(create)
    assert chat.send("问一") is True
    assert chat.send("问二") is False
    assert len(sessions) == 1
    chat.stop()
    pump_until(qapp, lambda: chat.round is None)


def test_history_accumulates_across_rounds(qapp):
    sessions = []

    def create():
        session = FakeSession(["已回答"])
        sessions.append(session)
        return session

    chat = Chat(create)
    assert chat.send("问一")
    assert pump_until(qapp, lambda: chat.round is None)
    assert chat.send("问二")
    assert pump_until(qapp, lambda: chat.round is None)
    assert sessions[1].calls[0] == [
        {"role": "user", "content": "问一"},
        {"role": "assistant", "content": "已回答"},
        {"role": "user", "content": "问二"},
    ]
    assert sessions[0].cleaned and sessions[1].cleaned


def test_late_delta_after_stop_is_dropped(qapp):
    gate = Event()
    session = FakeSession(["首段"], gate=gate, late="迟到段")
    chat = Chat(lambda: session)
    received = []
    states = []
    chat.delta.connect(received.append)
    chat.state_changed.connect(states.append)
    assert chat.send("问")
    assert pump_until(qapp, lambda: received == ["首段"])
    chat.stop()
    gate.set()
    assert pump_until(qapp, lambda: chat.round is None)
    assert received == ["首段"]
    assert "迟到段" not in "".join(received)
    assert states[-1] == "stopped"
    assert chat.history == []


def test_failure_then_retry(qapp):
    attempts = []

    def create():
        attempts.append(1)
        if len(attempts) == 1:
            raise RuntimeError("没有模型")
        return FakeSession(["成功"])

    chat = Chat(create)
    errors = []
    chat.terminal.connect(lambda state, text: errors.append((state, text)))
    assert chat.send("问") is False
    assert chat.round is None
    assert errors and errors[0][0] == "failed"
    assert chat.send("再问") is True
    assert pump_until(qapp, lambda: chat.round is None)
    assert chat.history[-1] == {"role": "assistant", "content": "成功"}


def test_shutdown_cancels_running_round(qapp):
    gate = Event()
    session = FakeSession([], gate=gate)
    chat = Chat(lambda: session)
    assert chat.send("问")
    chat.shutdown()
    assert session.cancelled
    gate.set()


def test_tool_trace_preserved_to_model_but_clean_for_snapshot(qapp):
    round_one_trace = [
        {"role": "assistant", "content": "", "tool_calls": [
            {"id": "t1", "type": "function", "function": {"name": "read_file", "arguments": "{}"}}
        ]},
        {"role": "tool", "tool_call_id": "t1", "name": "read_file", "content": "/tmp/a.txt"},
        {"role": "assistant", "content": "文件里是蓝松塔"},
    ]
    s1 = FakeSession(["文件里是蓝松塔"], result=Result(text="文件里是蓝松塔", messages=round_one_trace))
    s2 = FakeSession(["记住了"])
    used = []

    def create():
        used.append(1)
        return s1 if len(used) == 1 else s2

    chat = Chat(create)
    assert chat.send("看看文件")
    assert pump_until(qapp, lambda: chat.round is None)
    # 窗内落库快照保持干净 user/assistant，主窗卡片不会遇到 tool 消息
    assert chat.history == [
        {"role": "user", "content": "看看文件"},
        {"role": "assistant", "content": "文件里是蓝松塔"},
    ]
    snap = chat.snapshot("测试")
    assert [m["role"] for m in snap["messages"]] == ["user", "assistant"]

    assert chat.send("校验词是什么")
    assert pump_until(qapp, lambda: chat.round is None)
    sent = s2.calls[0]
    assert [m["role"] for m in sent] == ["user", "assistant", "tool", "assistant", "user"]
    assert sent[1]["tool_calls"][0]["id"] == "t1"
    assert sent[2]["tool_call_id"] == "t1"
    assert sent[-1] == {"role": "user", "content": "校验词是什么"}


def test_hook_and_orphan_tool_messages_filtered_from_next_round(qapp):
    trace = [
        {"role": "assistant", "content": "前置说明"},
        {"role": "system", "_hook_event": "PreToolUse", "content": "hook 注入内容"},
        {"role": "tool", "tool_call_id": "unknown", "content": "无主结果"},
        {"role": "assistant", "content": "", "tool_calls": [{"id": "c1", "function": {"name": "ls", "arguments": "{}"}}]},
        # 上面 c1 未得到 tool 回复 → 半截降级为纯文本后与后续同一回答合并，保证相邻 assistant 不连发
        {"role": "assistant", "content": "最终答案"},
    ]
    s1_full = FakeSession(
        ["最终答案"],
        result=Result(text="最终答案", messages=[
            {"role": "user", "content": "先问"},
            *trace,
        ]),
    )
    s2 = FakeSession(["好"])
    seq = []

    def create():
        seq.append(1)
        return s1_full if len(seq) == 1 else s2

    chat = Chat(create)
    assert chat.send("先问")
    assert pump_until(qapp, lambda: chat.round is None)
    assert chat.send("再问")
    assert pump_until(qapp, lambda: chat.round is None)
    sent = s2.calls[0]
    roles = [m["role"] for m in sent]
    assert roles == ["user", "assistant", "user"]
    assert sent[0] == {"role": "user", "content": "先问"}
    assert sent[-1] == {"role": "user", "content": "再问"}
    assert "前置说明" in sent[1]["content"] and "最终答案" in sent[1]["content"]
    assert "hook 注入内容" not in str(sent)
    assert "无主结果" not in str(sent)


def test_model_error_detail_surfaced(qapp):
    gate = Event()
    # 故意用一个极小错误信息考验不崩溃，同时保留真实原因
    session = FakeSession([], result=Result(text="", error="Error code: 429 - GoUsageLimitError monthly limit"), gate=gate)
    gate.set()
    chat = Chat(lambda: session)
    errors = []
    chat.terminal.connect(lambda s, t: errors.append((s, t)))
    assert chat.send("问")
    assert pump_until(qapp, lambda: chat.round is None)
    assert errors[0][0] == "failed"
    assert "429" in errors[0][1] and "GoUsageLimitError" in errors[0][1]
