"""面板交互：收起不打断、Esc、输入法回车和停止按钮。"""

import time

from PyQt5.QtCore import QEvent, Qt
from PyQt5.QtGui import QKeyEvent

from ui.panel import Panel, markdown_html

from test_chat import FakeSession


def key(kind, code, modifiers=Qt.NoModifier):
    return QKeyEvent(kind, code, modifiers)


def create_session():
    return FakeSession(["回答"], gate=__import__("threading").Event())


def test_collapse_keeps_round_running(qapp):
    panel = Panel(create_session)
    panel.expand()
    qapp.processEvents()
    panel.input.setPlainText("问题")
    panel.submit()
    assert panel.chat.round is not None
    panel.collapse()
    assert panel.chat.round is not None
    assert panel.capsule.isVisible()
    assert not panel.card.isVisible()
    assert "等待回复" in panel.capsule.text()
    panel.chat.shutdown()
    panel.close()


def test_escape_collapses_without_sending(qapp):
    panel = Panel(create_session)
    panel.expand()
    qapp.processEvents()
    panel.input.setPlainText("草稿")
    panel.input.keyPressEvent(key(QEvent.KeyPress, Qt.Key_Escape))
    assert not panel.expanded
    assert panel.input.toPlainText() == "草稿"
    assert panel.chat.round is None
    panel.close()


def test_ime_enter_does_not_send(qapp):
    panel = Panel(create_session)
    panel.expand()
    panel.input.setPlainText("拼音")
    panel.input.composing = True
    panel.input.keyPressEvent(key(QEvent.KeyPress, Qt.Key_Return))
    assert panel.chat.round is None
    panel.input.composing = False
    panel.input.keyPressEvent(key(QEvent.KeyPress, Qt.Key_Return))
    assert panel.chat.round is not None
    panel.chat.shutdown()
    panel.close()


def test_send_becomes_stop_while_busy(qapp):
    panel = Panel(create_session)
    panel.expand()
    panel.input.setPlainText("问题")
    panel.submit()
    assert panel.send.text().startswith("停止")
    panel.send.click()
    assert panel.chat.round is not None
    deadline = time.monotonic() + 3
    while time.monotonic() < deadline and panel.chat.round is not None:
        qapp.processEvents()
        time.sleep(0.01)
    assert panel.chat.round is None
    assert panel.state == "stopped"
    panel.close()


def test_markdown_renders_without_escaping_html(qapp):
    html = markdown_html("### 标题\n- **粗体**与 `code`\n\n<script>x</script>")
    assert "<b>标题</b>" in html
    assert "• <b>粗体</b>与 <code>code</code>" in html
    assert "<script>" not in html and "&lt;script&gt;" in html


def test_empty_input_does_not_send(qapp):
    panel = Panel(create_session)
    panel.expand()
    panel.submit()
    assert panel.chat.round is None
    panel.close()


def test_open_in_main_does_not_interrupt_main_and_verifies_view(qapp, monkeypatch):
    import sys
    import types

    interrupted = []
    saved = []
    view_sid = {"v": "main-1"}

    def persist(snapshot):
        saved.append(snapshot)
        return True

    def read_current(*args, **kwargs):
        # 传 session_id 时能查到后台记录，只有无参读当前视图才暴露未切到目标
        if kwargs.get("session_id"):
            return {"session_id": kwargs["session_id"]}
        return {"session_id": view_sid["v"]}

    timers = []

    def fake_select(sid):
        view_sid["v"] = sid  # 同步生效
        return True

    caps = {
        "session.persist": persist,
        "session.history": {"session": lambda sid: {"messages": saved[0]["messages"] if saved else []}},
        "session.manage": {"select": fake_select},
        "session.read": read_current,
        "session.interrupt": lambda: interrupted.append(1),
    }

    import ui.panel as panel_mod
    monkeypatch.setitem(sys.modules, "drifox_zero.sdk", types.SimpleNamespace(pool_for=lambda **kw: caps))
    monkeypatch.setattr(
        panel_mod.QTimer, "singleShot",
        staticmethod(lambda ms, cb: (timers.append(ms), cb())[0]),
    )

    panel = Panel(create_session)
    panel.chat.history = [
        {"role": "user", "content": "记住 42"},
        {"role": "assistant", "content": "好的"},
    ]
    panel.open_in_main()

    assert interrupted == []
    assert saved and len(saved[0]["messages"]) == 2
    assert timers == [800]  # 800ms 内确认生效，不等 3+1.2 秒
    assert panel.hints.text() == "已在主窗口打开"
    panel.close()


def test_open_in_main_uses_immediate_select_and_retries_when_delayed(qapp, monkeypatch):
    import sys
    import types

    selected = []
    view_sid = {"v": "other"}
    attempts = {"n": 0}
    timers = []

    def select_fn(sid):
        attempts["n"] += 1
        selected.append(sid)
        # 第二次才真正切过去（模拟索引/异步延迟）
        if attempts["n"] >= 2:
            view_sid["v"] = sid

    caps = {
        "session.persist": lambda snap: True,
        "session.history": {"session": lambda sid: {"messages": [1, 2]}},
        "session.manage": {"select": select_fn},
        "session.read": lambda *a, **kw: {"session_id": view_sid["v"]},
    }
    import ui.panel as panel_mod
    monkeypatch.setitem(sys.modules, "drifox_zero.sdk", types.SimpleNamespace(pool_for=lambda **kw: caps))
    monkeypatch.setattr(
        panel_mod.QTimer, "singleShot",
        staticmethod(lambda ms, cb: (timers.append((ms, cb)), cb())[0]),
    )

    panel = Panel(create_session)
    panel.chat.history = [
        {"role": "user", "content": "hi"},
        {"role": "assistant", "content": "hello"},
    ]
    panel.open_in_main()
    assert selected and attempts["n"] >= 2
    assert all(ms == 800 for ms, _ in timers), timers  # 不再盲等 3000ms
    assert panel.hints.text() == "已在主窗口打开"
    panel.close()
