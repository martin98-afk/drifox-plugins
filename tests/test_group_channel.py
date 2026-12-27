"""群聊发言调度、项目工具与 Qt 聊天页的回归测试。"""

import json
import threading
import time
from importlib import import_module
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

pytest.importorskip("PyQt5")
from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import QApplication, QLabel

# 宿主使用 plugins 包名，社区插件按独立的插件根目录加载。
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugins"))
try:
    card = import_module("group-channel.ui.card")
    channel_list = import_module("group-channel.ui.channel_list")
    conversation = import_module("group-channel.ui.conversation")
    store = import_module("group-channel.ui.store")
finally:
    sys.path.pop(0)
stickers = card.stickers


class Sessions:
    """记录宿主调用，由测试指定每次模型回复。"""

    def __init__(self, respond):
        self.respond = respond
        self.calls = []
        self.grants = []

    def create(self, engine_name, **options):
        def turn(**kwargs):
            self.calls.append((options, kwargs))
            return SimpleNamespace(text=self.respond(len(self.calls), kwargs))

        allowed = []
        self.grants.append(allowed)
        cache = SimpleNamespace(allow_session=allowed.append)
        return SimpleNamespace(
            turn=turn,
            cancel=lambda: None,
            cleanup=lambda: None,
            core=SimpleNamespace(permission_cache=cache),
        )


class ToolSessions:
    """模拟干活场景中的工具调用和成员复核。"""

    def __init__(self, root, replies):
        self.root = root
        self.replies = replies
        self.calls = []
        self.grants = []

    def create(self, engine_name, **options):
        def turn(**kwargs):
            self.calls.append((options, kwargs))
            tools = kwargs.get("tools") or []
            names = [
                (item.get("function") or item).get("name")
                for item in tools
                if isinstance(item, dict)
            ]
            # 只模拟宿主已经把 Write 工具交给执行成员的情况。
            if "Write" in names:
                (self.root / "README.md").write_text("执行成员完成修改\n", encoding="utf-8")
            return SimpleNamespace(text=self.replies[len(self.calls) - 1])

        allowed = []
        self.grants.append(allowed)
        cache = SimpleNamespace(allow_session=allowed.append)
        return SimpleNamespace(
            turn=turn,
            cancel=lambda: None,
            cleanup=lambda: None,
            core=SimpleNamespace(permission_cache=cache),
        )


def decision(action="send", **fields):
    return json.dumps({"action": action, **fields}, ensure_ascii=False)


def run_round(members, replies, *, user="", proactive=False, limit=3):
    sessions = Sessions(lambda n, _: replies[n - 1])
    speakers = [{"agent": name, "name": name} for name in members]
    runner = card.ChannelRunner(
        "测试",
        speakers,
        [],
        user,
        sessions.create,
        max_spoken=limit,
        proactive=proactive,
        stickers={"happy": "开心"},
    )
    messages = []
    runner.reply.connect(messages.append, Qt.DirectConnection)
    runner.run()
    assert all(not item["error"] for item in messages)
    return messages, [call["user"] for _, call in sessions.calls]


def test_round_invites_previous_speaker_and_quotes_sticker():
    replies = [
        decision(mentions=["乙"], text="来看看"),
        decision("follow", sticker="happy"),
        decision("follow", text="收到"),
    ]
    messages, prompts = run_round(["乙", "甲"], replies, user="@甲 开始吧")
    assert [m["name"] for m in messages] == ["甲", "乙", "甲"]
    assert messages[0]["text"] == "@乙 来看看"
    assert messages[1]["quote"] == "甲：@乙 来看看"
    assert messages[2]["quote"] == "乙：[开心]"
    assert "有人 @ 了你" in prompts[0] and "有人 @ 了你" in prompts[1]
    assert "[乙]: [开心]" in prompts[2]


def test_proactive_considers_later_members_and_revisits_pass():
    messages, prompts = run_round(
        ["甲", "乙", "丙"],
        ["[PASS]", "通过", "想分享一下", decision("follow", text="我也是")],
        limit=2,
        proactive=True,
    )
    assert [m["name"] for m in messages] == ["丙", "甲"]
    assert all("主动分享" in p for p in prompts[:3])
    assert "主动分享" not in prompts[3]


def test_mentions_only_invites_and_unknown_members_are_ignored():
    messages, _ = run_round(
        ["甲", "乙"], [decision(mentions=["外人"]), decision(mentions=["甲"]), "[PASS]"]
    )
    assert [message["text"] for message in messages] == ["@甲"]


def test_everyone_can_remain_silent():
    messages, prompts = run_round(["甲", "乙", "丙"], [decision("pass")] * 3)
    assert not messages and len(prompts) == 3


def test_disabled_sticker_cannot_appear_in_fenced_or_partial_reply():
    fenced = chr(96) * 3
    parsed = conversation.parse_reply(
        f"{fenced}json\n{decision(text='你好', sticker='happy')}\n{fenced}", {}
    )
    assert parsed["text"] == "你好" and not parsed["sticker"]
    assert conversation.parse_reply('{"action":"send","text":', {})["pass"]


def test_mentions_require_real_members():
    speakers = [
        {"name": "A", "agent": "a"},
        {"name": "Alice", "agent": "b", "ref": "bot"},
    ]
    assert conversation.invited(
        speakers, "foo@A.com @Alice @Alice2 @自己 @bot", []
    ) == ["b"]


def test_sticker_settings_and_old_messages():
    enabled = stickers.available({"sticker_happy": False})
    assert set(enabled) == set(stickers.LABELS) - {"happy"}
    for key in ("happy", "../../icon", None):
        assert conversation.parse_reply(decision(sticker=key), enabled)["pass"]
    parsed = conversation.parse_reply("有新的进展", enabled)
    assert parsed["text"] == "有新的进展" and not parsed["pass"]
    old = store._message_from_dict({"text": "旧消息", "name": "花子"})
    assert (old.sticker, old.quote, old.text) == ("", "", "旧消息")


def test_reply_ids_and_reactions_survive_store_roundtrip(tmp_path):
    path = tmp_path / "channels.json"
    first = store.ChannelStore(path)
    channel = first.create_channel("讨论", [store.Member("A")])
    original = first.append_message(
        channel.id, store.Message(role="user", name="我", text="原消息")
    )
    first.append_message(
        channel.id,
        store.Message(
            role="agent",
            agent="A",
            name="A",
            text="回复",
            reply_to=original.id,
            quote="我：原消息",
        ),
    )
    assert first.set_reaction(channel.id, original.id, "👍", "user", "我")
    second = store.ChannelStore(path)
    loaded = second.messages(channel.id)
    assert loaded[1].reply_to == original.id
    assert loaded[0].reactions == {"👍": {"user": "我"}}
    assert second.set_reaction(channel.id, original.id, "👍", "user", "我")
    assert second.message(channel.id, original.id).reactions == {}


def test_model_can_send_reaction_without_empty_message():
    parsed = conversation.parse_reply(
        decision("react", reply_to="m1", emoji="👍"), {}
    )
    assert parsed["react"] and not parsed["pass"] and not parsed["text"]


def test_full_im_script_supports_quote_reaction_and_member_follow_up():
    original = {"id": "u1", "name": "我", "text": "请看看这个方案"}
    replies = [
        decision("follow", reply_to="u1", text="我先看一眼"),
        decision("react", reply_to="u1", emoji="👍"),
        decision("send", mentions=["乙"], text="你补充一下"),
        decision("follow", reply_to="", text="收到，我补充两点"),
    ]
    sessions = Sessions(lambda n, _: replies[n - 1])
    runner = card.ChannelRunner(
        "方案讨论",
        [{"agent": "a", "name": "甲"}, {"agent": "b", "name": "乙"}],
        [original],
        "请看看这个方案",
        sessions.create,
        max_spoken=3,
        stickers={},
    )
    events = []
    runner.reply.connect(events.append, Qt.DirectConnection)
    runner.run()
    assert [(item.get("name"), item.get("react", False)) for item in events] == [
        ("甲", False),
        ("乙", True),
        ("甲", False),
        ("乙", False),
    ]
    assert events[0]["reply_to"] == "u1"
    assert events[1]["message_id"] == "u1"
    assert events[2]["text"].startswith("@乙")
    assert events[3]["quote"] == "甲：@乙 你补充一下"
    assert "回应:👍×1" in sessions.calls[2][1]["user"]
    assert "引用:我：请看看这个方案" in sessions.calls[1][1]["user"]


def test_workflow_shared_workspace_write_then_read_only_review(tmp_path):
    sessions = ToolSessions(
        tmp_path,
        [
            decision("send", mentions=["审查"], text="已读取并完成修改"),
            decision("follow", text="我已复核刚才的修改"),
        ],
    )
    read = {"function": {"name": "Read"}}
    write = {"function": {"name": "Write"}}
    runner = card.ChannelRunner(
        "项目执行",
        [
            {
                "agent": "implementer",
                "name": "执行",
                "system": f"项目目录：{tmp_path}",
                "tools": [read, write],
            },
            {
                "agent": "reviewer",
                "name": "审查",
                "system": f"只读复核项目：{tmp_path}",
                "tools": [read],
            },
        ],
        [{"id": "u1", "name": "我", "text": "请修改 README 并复核"}],
        "请修改 README 并复核",
        sessions.create,
        max_spoken=2,
    )
    events = []
    runner.reply.connect(events.append, Qt.DirectConnection)
    runner.run()

    assert (tmp_path / "README.md").read_text(encoding="utf-8") == "执行成员完成修改\n"
    assert [item["name"] for item in events] == ["执行", "审查"]
    assert [
        [tool["function"]["name"] for tool in call[1]["tools"]]
        for call in sessions.calls
    ] == [["Read", "Write"], ["Read"]]
    assert sessions.grants == [["Read", "Write"], ["Read"]]
    assert "@审查" in events[0]["text"]
    assert "执行成员完成修改" not in sessions.calls[1][1]["user"]
    assert "@审查 已读取并完成修改" in sessions.calls[1][1]["user"]


@pytest.fixture
def page(tmp_path, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    store.set_data_root(tmp_path)
    channel = store.get_store().create_channel(
        "讨论", [store.Member("A"), store.Member("B")]
    )
    monkeypatch.setattr(
        card.runtime,
        "plugin_config",
        lambda key, default=None: (
            {"allow_tools": True, "sticker_sad": False}
            if not key
            else key == "allow_tools"
        ),
    )
    monkeypatch.setattr(card.runtime, "default_model", lambda: "")
    monkeypatch.setattr(card.runtime, "agent_exists", lambda _: True)
    monkeypatch.setattr(card.runtime, "agent_model", lambda _: "")
    widget = card.ChannelPage()
    widget.select_channel(channel.id)
    caps = {
        "workdir.read": lambda: str(tmp_path),
        "model.schema": lambda _: [
            {"function": {"name": n}} for n in ("Read", "Write", "question")
        ],
    }
    monkeypatch.setattr(
        card.runtime,
        "_agent_manager",
        lambda: SimpleNamespace(get_agent_tools_schema=caps["model.schema"], get_agent=lambda n: SimpleNamespace(prompt=n)),
    )
    caps["agent.read"] = card.runtime._agent_manager()
    widget.set_context_provider(lambda: {"capabilities": caps})
    yield app, widget, channel, caps
    widget.close()
    card.state.set_current_channel("")
    widget.deleteLater()
    app.processEvents()
    store.set_data_root(None)


def wait_until(app, predicate):
    deadline = time.monotonic() + 4
    while time.monotonic() < deadline:
        app.processEvents()
        if predicate():
            return
        time.sleep(0.005)
    pytest.fail("等待频道事件超时")


def send(widget, text):
    widget._input.edit.setPlainText(text)
    widget._input.send_btn.click()
    # 发送窗口会短暂聚合连续消息，测试等待首轮真正启动再继续断言。
    app = QApplication.instance()
    deadline = time.monotonic() + 1
    while widget._runner is None and widget._message_merge_timer.isActive():
        app.processEvents()
        if time.monotonic() >= deadline:
            break
        time.sleep(0.005)


def send_without_wait(widget, text):
    widget._input.edit.setPlainText(text)
    widget._input.send_btn.click()


@pytest.mark.parametrize(
    ("mode", "global_on", "has_project", "expected"),
    [
        ("write", True, True, ["Read", "Write"]),
        ("read", True, True, ["Read"]),
        ("off", True, True, []),
        ("write", False, True, []),
        ("write", True, False, []),
    ],
)
def test_chat_page_and_project_tools(
    page, tmp_path, monkeypatch, mode, global_on, has_project, expected
):
    app, widget, channel, caps = page
    monkeypatch.setattr(card.runtime, "allow_tools", lambda: global_on)
    caps["workdir.read"] = lambda: str(tmp_path) if has_project else ""
    sessions = Sessions(lambda *_: decision("follow", sticker="happy"))
    caps["engine.session"] = sessions.create
    widget._store.update_channel(channel.id, tool_mode=mode, max_rounds=1)
    send(widget, "@A 最近怎么样")
    wait_until(app, lambda: widget._runner is None)
    options, call = sessions.calls[0]
    assert [t["function"]["name"] for t in call["tools"]] == expected
    assert options["permission_strategy"] == "auto_deny"
    assert sessions.grants == [expected]
    if expected:
        assert str(tmp_path) in call["system"]
    assert "sad=难过" not in call["user"]
    last = store.ChannelStore().last_message(channel.id)
    assert (last.name, last.sticker, last.text, last.quote) == (
        "A",
        "happy",
        "",
        "我：@A 最近怎么样",
    )
    assert channel_list._summary(channel) == "A：[开心]"
    bubble = widget._bubble_for(last)
    assert any(
        label.accessibleName() == "开心" and not label.pixmap().isNull()
        for label in bubble.findChildren(QLabel)
    )


def test_tool_schema_intersects_host_and_member_permissions():
    tools = [{"function": {"name": n}} for n in ("read", "write", "edit")]
    manager = SimpleNamespace(get_agent_tools_schema=lambda _: tools[:2])
    services = {
        "agent.read": manager,
        "model.schema": lambda _: tools[1:],
    }
    assert card.runtime.tool_schema("A", services) == tools[1:2]
    services["model.schema"] = lambda _: []
    assert card.runtime.tool_schema("A", services) == []
    assert card.runtime._filter_access(tools, "minimal") == tools[1:]


def test_interjection_waits_for_current_member(page):
    app, widget, channel, caps = page
    started, release = threading.Event(), threading.Event()

    def respond(n, _):
        if n == 1:
            started.set()
            release.wait(2)
        return decision(text=f"第{n}次回复")

    sessions = Sessions(respond)
    caps["engine.session"] = sessions.create
    widget._store.update_channel(channel.id, max_rounds=3)
    send(widget, "@A 先看这里")
    wait_until(app, started.is_set)
    send(widget, "@B 还有这个")
    widget._store.update_channel(channel.id, max_rounds=1)
    release.set()
    wait_until(app, lambda: widget._runner is None)
    assert [m.speaker() for m in widget._store.messages(channel.id)] == [
        "我",
        "我",
        "A",
        "B",
    ]
    assert "本轮用户消息：@B 还有这个" in sessions.calls[1][1]["user"]


def test_fast_user_messages_are_merged_into_one_round(page):
    app, widget, channel, caps = page
    sessions = Sessions(lambda *_: decision("pass"))
    caps["engine.session"] = sessions.create
    widget._store.update_channel(channel.id, max_rounds=1)
    send_without_wait(widget, "第一条")
    send_without_wait(widget, "第二条")
    wait_until(app, lambda: widget._runner is not None)
    wait_until(app, lambda: widget._runner is None)
    assert len(sessions.calls) == 2  # 同一轮里两个成员各有一次判断机会
    prompt = sessions.calls[0][1]["user"]
    assert "本轮用户消息：第一条\n第二条" in prompt
    assert [item.text for item in widget._store.messages(channel.id)[:2]] == [
        "第一条",
        "第二条",
    ]


def test_user_quote_and_reaction_use_the_selected_message(page):
    app, widget, channel, caps = page
    sessions = Sessions(lambda *_: decision("pass"))
    caps["engine.session"] = sessions.create
    original = widget._store.append_message(
        channel.id, store.Message(role="agent", agent="A", name="A", text="原消息")
    )
    widget._render_messages()
    widget._on_quote_requested(original.id)
    assert widget._quote_message.id == original.id
    send_without_wait(widget, "我的回复")
    saved = widget._store.messages(channel.id)[-1]
    assert saved.reply_to == original.id and saved.quote == "A：原消息"
    widget._on_reaction_requested(original.id, "👍")
    assert widget._store.message(channel.id, original.id).reactions == {
        "👍": {"user": "我"}
    }
    widget._stop_runner()
    app.processEvents()


def test_switch_drops_old_runner_signals(page):
    app, widget, channel, caps = page
    caps["engine.session"] = Sessions(lambda *_: decision(text="旧频道的回复")).create
    send(widget, "发言")
    assert widget._runner.wait(2000)
    other = widget._store.create_channel("新频道", [store.Member("A")])
    widget.select_channel(other.id)
    send(widget, "新话题")
    wait_until(app, lambda: widget._runner is None)
    assert len(widget._store.messages(other.id)) == 2
    assert widget._store.messages(other.id)[0].text == "新话题"
    assert len(widget._store.messages(channel.id)) == 1


def test_new_message_postpones_proactive_check(page):
    _, widget, channel, caps = page
    sessions = Sessions(lambda *_: decision("pass"))
    caps["engine.session"] = sessions.create
    widget._store.update_channel(
        channel.id, proactive_enabled=True, next_proactive_at=""
    )
    widget._store.append_message(channel.id, store.Message(text="我正准备发下一条"))
    widget._check_proactive()
    assert channel.next_proactive_at and widget._runner is None and not sessions.calls


def test_proactive_page_uses_read_tools_and_schedules_next_check(page):
    app, widget, channel, caps = page
    sessions = Sessions(lambda *_: decision("pass"))
    caps["engine.session"] = sessions.create
    widget._store.update_channel(channel.id, proactive_enabled=True, tool_mode="write")
    widget._check_proactive()
    wait_until(app, lambda: widget._runner is None)
    widget._check_proactive()
    assert widget._runner is None and channel.next_proactive_at
    assert len(sessions.calls) == 2
    assert all(
        call["tools"] == [{"function": {"name": "Read"}}] for _, call in sessions.calls
    )
    assert not widget._store.messages(channel.id)
