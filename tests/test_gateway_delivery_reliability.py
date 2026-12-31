"""离线复现 IM 去重、游标提交、长正文及平台业务失败。"""

import asyncio
import sys
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, Mock

import pytest

from test_gateway_streaming_adapters import _SlClient, _WcWs, _load, _new


def run(method):
    def invoke(monkeypatch):
        asyncio.run(method(monkeypatch))

    invoke.__name__ = method.__name__
    return invoke


@run
async def test_wechat_in_order_cursor_and_server_message_id(monkeypatch):
    mod = _load("gateway-wechat", "reliable_wx")
    monkeypatch.setattr(mod, "MessageEvent", lambda **kw: NS(metadata={}, **kw))
    adapter = mod.WechatAdapter(lambda: {"bot_token": "local"})
    adapter.platform = "wechat"
    adapter._running = True
    adapter._message_handler = Mock()
    adapter._save_cursor = Mock()
    pending = []
    release = asyncio.Event()

    async def dispatch(event, items):
        pending.append(event)
        await release.wait()

    adapter._dispatch_with_media = dispatch
    msg = dict(from_user_id="demo", message_id=101, item_list=[dict(type=mod.ITEM_TEXT, text_item={"text": "a"})])
    adapter._api_post = AsyncMock(return_value=dict(get_updates_buf="first", msgs=[msg]))
    msgs, _, _ = await adapter._poll_once()
    adapter._dispatch_batch(msgs)
    adapter._get_updates_buf = "next"
    adapter._dispatch_batch([msg])
    await asyncio.sleep(0)
    assert [event.message_id for event in pending] == ["101", "101"]
    pending[1].metadata.pop("on_accepted")(True)
    adapter._save_cursor.assert_not_called()
    pending[0].metadata.pop("on_accepted")(True)
    adapter._save_cursor.assert_called_once_with("next")
    release.set()
    await asyncio.gather(*adapter._dispatch_tasks)
    await adapter._cleanup()
    adapter._save_cursor.assert_called_once()


@run
async def test_wechat_cursor_does_not_skip_rejected_batch(monkeypatch):
    mod = _load("gateway-wechat", "reliable_wx")
    adapter = mod.WechatAdapter(lambda: {"bot_token": "test"})
    adapter._get_updates_buf = "unconfirmed"
    adapter._save_cursor = Mock()
    adapter._handle_inbound = Mock(return_value=True)
    adapter._dispatch_batch([{}])
    adapter._handle_inbound.call_args.args[1](False)
    adapter._dispatch_batch([])
    await adapter._cleanup()
    adapter._save_cursor.assert_not_called()


@run
async def test_feishu_card_and_text_rejected_and_tail_preserved(monkeypatch):
    mod = _load("gateway-feishu", "reliable_fs")
    http = NS(post=AsyncMock(return_value=NS(status_code=200, json=lambda: {"code": 999})))
    adapter = _new(
        mod,
        "FeishuAdapter",
        _connected=True,
        _get_access_token=AsyncMock(return_value="local"),
        _http_client=http,
        _stream_states={"chat": {"card_id": "id"}},
        _api_request=AsyncMock(),
    )
    assert not (await adapter.send("chat", "reply")).success
    assert http.post.await_count == 2
    adapter.send = AsyncMock(return_value=NS(success=True))
    assert (await adapter.finish_stream("cardkit:id", "x" * 30000 + "END")).success
    adapter.send.assert_awaited_once_with("chat", "END")
    card = adapter._detect_command_card("📋 **本聊天的会话**\n#2 `abcdef000001` 默认项目 · wx")
    assert card["elements"][1]["actions"][0]["value"]["drifox_cmd"] == "/session abcdef000001"
    assert adapter._detect_command_card("🤖 **DriFox 网关命令**")


@run
async def test_wecom_second_part_failure_is_partial(monkeypatch):
    mod = _load("gateway-wecom", "reliable_wc")
    adapter = _new(mod, "WeComAdapter", _ws=_WcWs(), _reply_req_ids={"room": "r"}, _stream_states={})
    adapter._split_message = lambda text: ["first", "second"]
    key = await adapter.start_stream("room")
    adapter._send_request = AsyncMock(side_effect=[{"errcode": 0}, {"errcode": 9}])
    assert not (await adapter.send("room", "msg")).success
    adapter.send = AsyncMock(return_value=NS(success=False))
    result = await adapter.finish_stream(key, "msg")
    assert not result.success and result.message_id


@run
async def test_qq_final_prefix_error_and_sequence_after_partial_failure(monkeypatch):
    mod = _load("gateway-qq", "reliable_qq")
    good = NS(status_code=200, json=lambda: {"id": "ok"})
    bad = NS(status_code=400, json=lambda: {"code": 40007}, text="invalid")
    post = AsyncMock(side_effect=[bad, good, bad, good])
    st = mod._StreamState(msg_id="incoming", mode="replace", stream_msg_id="started")
    adapter = _new(
        mod,
        "QqAdapter",
        _streams={"dm:x": st},
        _http_client=NS(post=post),
        _msg_seq_counters={},
        _api_headers=lambda: {},
    )
    assert not await adapter._send_replace("dm:x", "x", st, "final", final=True)
    adapter.MAX_MESSAGE_LENGTH = 2
    assert not (await adapter._send_plain_chunks("x", "dm", "incoming", "abcd")).success
    assert (await adapter._send_plain_chunks("x", "dm", "incoming", "ef")).success
    assert [c.kwargs["json"]["msg_seq"] for c in post.await_args_list[1:]] == [1, 2, 3]


@run
async def test_dingtalk_rejected_webhook_and_expiry(monkeypatch):
    mod = _load("gateway-dingtalk", "reliable_dt")
    post = AsyncMock(return_value=NS(status_code=200, json=lambda: {"errcode": 40001}))
    adapter = _new(mod, "DingTalkAdapter", _http_client=NS(post=post), _session_webhooks={"room": ("url", 0)})
    assert not (await adapter.send("room", "test")).success
    adapter._session_webhooks["room"] = ("url", 1234567890000)
    assert not (await adapter.send("room", "test")).success
    post.assert_awaited_once()
    assert not (await adapter.send_file("room", "missing.txt")).success


@run
async def test_discord_long_single_line_and_stale_stream(monkeypatch):
    mod = _load("gateway-discord", "reliable_dc")
    channel = NS(send=AsyncMock(return_value=NS(id=55)))
    adapter = _new(
        mod, "DiscordAdapter", _client=NS(get_channel=lambda _: channel), _stream_states={"42": {"message": NS(id=55)}}
    )
    text = "a" * 4999 + "END"
    assert (await adapter.send("42", text)).success
    parts = [c.kwargs["content"] for c in channel.send.await_args_list]
    assert "".join(parts) == text and max(map(len, parts)) <= adapter.MAX_MESSAGE_LENGTH
    assert adapter._stream_state("dc:42:44") is None


@run
async def test_telegram_retry_only_on_parse_rejection(monkeypatch):
    mod = _load("gateway-telegram", "reliable_tg")
    send = AsyncMock(side_effect=[ValueError("cannot parse entities"), NS(message_id=7), TimeoutError()])
    adapter = _new(mod, "TelegramAdapter", _bot=NS(send_message=send))
    args = dict(chat_id=9, text="<b>hello", parse_mode="HTML", message_thread_id=8)
    assert (await adapter._send_text_part("hello", args)).message_id == 7
    assert send.await_args_list[1].kwargs == dict(chat_id=9, message_thread_id=8, text="hello")
    with pytest.raises(TimeoutError):
        await adapter._send_text_part("hello", args)
    assert send.await_count == 3


@run
async def test_slack_socket_inbound_thread_incremental_and_disconnect(monkeypatch):
    mod = _load("gateway-slack", "reliable_sl")
    monkeypatch.setattr(mod, "MessageEvent", NS)
    client = _SlClient()
    client.auth_test = Mock(return_value={"user_id": "bot"})
    socket = NS(connect=Mock(), close=Mock(), socket_mode_request_listeners=[], send_socket_mode_response=Mock())
    monkeypatch.setitem(sys.modules, "slack_sdk", NS(WebClient=lambda **kw: client))
    monkeypatch.setitem(sys.modules, "slack_sdk.socket_mode", NS(SocketModeClient=lambda **kw: socket))
    monkeypatch.setitem(sys.modules, "slack_sdk.socket_mode.response", NS(SocketModeResponse=NS))
    adapter = mod.SlackAdapter(lambda: dict(bot_token="local", app_token="app"))
    completed = asyncio.Event()

    async def handle(event):
        assert event.message_id == "event-1" and event.text == "/status" and event.chat_type == "group"
        key = await adapter.start_stream(event.chat_id)
        adapter._STREAM_EDIT_INTERVAL = 0
        await adapter.update_stream(key, "abc")
        await adapter.update_stream(key, "abcdef")
        assert (await adapter.finish_stream(key, "abcdefghi")).success
        completed.set()

    adapter.handle_message = handle
    assert await adapter.connect()
    event = dict(channel="chat", ts="123", type="app_mention", user="me", text="<@bot> /status")
    request = NS(type="events_api", envelope_id="env", payload={"event_id": "event-1", "event": event})
    await asyncio.to_thread(socket.socket_mode_request_listeners[0], socket, request)
    await asyncio.wait_for(completed.wait(), 2)
    assert client.calls[0][1]["thread_ts"] == "123"
    assert [params["markdown_text"] for _, params in client.calls[1:]] == ["abc", "def", "ghi"]
    socket.send_socket_mode_response.assert_called_once()
    await adapter.disconnect()
    socket.close.assert_called_once()
    assert not adapter._incoming and not adapter._client


@pytest.mark.parametrize(
    "platform,cls,field",
    [
        ("wechat", "WechatAdapter", "_bot_token"),
        ("slack", "SlackAdapter", "_bot_token"),
        ("feishu", "FeishuAdapter", "_app_id"),
        ("qq", "QqAdapter", "_appid"),
        ("dingtalk", "DingTalkAdapter", "_client_id"),
        ("wecom", "WeComAdapter", "_bot_id"),
        ("discord", "DiscordAdapter", "_token"),
        ("telegram", "TelegramAdapter", "_token"),
    ],
)
def test_account_scope(platform, cls, field):
    mod = _load("gateway-" + platform, "scope_" + platform)
    adapter = getattr(mod, cls).__new__(getattr(mod, cls))
    setattr(adapter, field, "")
    assert not adapter.account_key
    setattr(adapter, field, "first-credential")
    first = adapter.account_key
    assert len(first) == 64 and first == adapter.account_key and "credential" not in first
    setattr(adapter, field, "other-credential")
    assert adapter.account_key != first
