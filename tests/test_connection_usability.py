"""只操作临时数据。连接与登录使用本地替身，不调用真实账号。"""

import asyncio
import datetime
import importlib
import importlib.util
import json
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

ROOT = Path(__file__).resolve().parents[1] / "plugins"


def load(path):
    spec = importlib.util.spec_from_file_location("_connection_test", ROOT / path)
    module = importlib.util.module_from_spec(spec)
    with pytest.MonkeyPatch.context() as patch:
        patch.setitem(sys.modules, spec.name, module)
        patch.setattr(sys, "path", sys.path.copy())
        spec.loader.exec_module(module)
    return module


def test_history_rebuilds_projects_and_only_reloads_changes(tmp_path, monkeypatch):
    cls = load("jsonl-storage/storages/jsonl_storage.py").JsonlStorageEngine
    monkeypatch.setattr(cls, "_load_plugin_config", staticmethod(lambda: ("", "skip")))
    db = cls(str(tmp_path))
    for sid, project in (("a", "甲"), ("b", "乙"), ("c", "甲")):
        db.save({"session_id": sid, "project": project, "messages": [{}], "labels": ["工作"]})
    db.update_session_title("a", "活动记录")
    index = tmp_path / "projects.json"
    index.write_text('{"name":"甲"}\n{"name":"甲"}', encoding="utf-8")
    assert set(db.get_projects()) == {"乙", "甲"}
    assert sum(entry["session_count"] for entry in json.loads(index.read_bytes())) == 3
    read = MagicMock(wraps=db._read_jsonl)
    monkeypatch.setattr(db, "_read_jsonl", read)
    rows = db.get_sessions_lightweight(project="甲")
    assert len(rows) == 2 and rows[0]["message_count"] == 1
    assert "messages" not in rows[0]
    rows[0]["labels"].clear()
    assert db.get_sessions_lightweight(project="甲")[0]["labels"] == ["工作"]
    read.assert_not_called()
    file = db._session_path("c")
    file.write_bytes(b'null\n\xff\n' + file.read_bytes())
    db.get_sessions_lightweight(project="甲")
    read.assert_called_once_with(file)
    db.update_session_project("b", "甲")
    assert db.get_projects() == ["甲"]
    assert db.archive_sessions_by_project("甲") == 3
    assert db.get_projects() == ["默认项目"]


@pytest.fixture
def sdk(monkeypatch, tmp_path):
    pytest.importorskip("plugins.qt_frontend")
    from drifox_zero import sdk

    monkeypatch.setattr(sdk, "get_app_data_dir", lambda: tmp_path)
    monkeypatch.setenv("DRIFOX_NO_CODEBUDDY_REFRESH", "1")
    return sdk


def gateway(name):
    return load(f"gateway-{name}/services/{name}.py")


@pytest.mark.parametrize("name", ["feishu", "qq", "wechat", "dingtalk", "telegram", "wecom", "discord", "slack"])
def test_gateway_validation_names_failed_field(name, sdk):
    module = gateway(name)
    fields = json.loads((ROOT / f"gateway-{name}/.drifox-plugin/plugin.json").read_bytes())["config_schema"]["fields"]
    raw = {f["key"]: "  demo  " for f in fields if f["type"] in ("text", "password")}
    raw["websocket_url"] = "  "
    config = module._config(lambda: raw)
    assert module._validate(config) == (True, "")
    key = next(k for k in raw if k != "websocket_url")
    assert config[key] == "demo"
    raw[key] = "   "
    ok, reason = module._validate(module._config(lambda: raw))
    assert not ok and "缺少" in reason
    raw[key] = "two\nlines"
    ok, reason = module._validate(module._config(lambda: raw))
    assert not ok and "换行" in reason and "two" not in reason


@pytest.mark.parametrize("name", ["feishu", "qq", "wechat", "dingtalk"])
def test_login_retry_and_cancel_during_poll(name, sdk, monkeypatch):
    from PyQt5.QtCore import Qt
    from PyQt5.QtTest import QTest
    from PyQt5.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(sys, "path", [*sys.path, str(ROOT)])
    mod = importlib.import_module(f"gateway-{name}.ui.config_card")
    poll = "poll_status" if name == "wechat" else "poll_once"
    saved = MagicMock()
    monkeypatch.setattr(mod, "save_bot_token" if name == "wechat" else "save_credentials", saved)
    waiting = threading.Event()
    release = threading.Event()

    def late_response(*args):
        waiting.set()
        release.wait(2)
        return dict(status="confirmed" if name == "wechat" else "success", bot_token="test",
                    client_id="id", client_secret="test", app_id="id", app_secret="test", appid="id", base_url="")

    def wait_for(predicate):
        for _ in range(100):
            QTest.qWait(10)
            if predicate():
                return
        pytest.fail("弹窗状态未按预期更新")

    qr = ("id", "url", b"test") if name in {"qq", "feishu"} else ("id", b"test")
    monkeypatch.setattr(mod, "fetch_qr", MagicMock(side_effect=[RuntimeError("测试失败"), qr]))
    monkeypatch.setattr(mod, poll, late_response)
    dialog = mod._LoginDialog()
    dialog.show()
    try:
        wait_for(dialog._retry.isVisible)
        QTest.mouseClick(dialog._retry, Qt.LeftButton)
        wait_for(waiting.is_set)
        assert not dialog._retry.isVisible()
        QTest.keyClick(dialog, Qt.Key_Escape)
        assert not dialog.isVisible()
    finally:
        release.set()
        wait_for(lambda: not mod._WORKERS)
        dialog.deleteLater()
        app.processEvents()
    saved.assert_not_called()


def test_discord_ready_is_enough_to_return(sdk, monkeypatch):
    mod = gateway("discord")
    client = SimpleNamespace(close=AsyncMock())
    client.event = lambda callback: setattr(client, callback.__name__, callback)

    async def start(_token):
        await client.on_ready()
        await asyncio.Event().wait()

    client.start = start
    fake = SimpleNamespace(Client=lambda **kwargs: client, Intents=SimpleNamespace(default=SimpleNamespace))
    monkeypatch.setitem(sys.modules, "discord", fake)
    adapter = mod.DiscordAdapter(lambda: {"token": "test", "require_mention": True})

    async def run():
        assert await asyncio.wait_for(adapter.start(), timeout=1)
        task = adapter._client_task
        assert adapter.is_connected and not task.done()
        await adapter.stop()
        assert task.done() and not adapter.is_connected
        client.close.assert_awaited_once()

    asyncio.run(run())


def test_telegram_rolls_back_after_polling_failure(sdk, monkeypatch):
    mod = gateway("telegram")
    app = MagicMock()
    for method in ("initialize", "start", "shutdown", "stop"):
        setattr(app, method, AsyncMock())
    app.updater.start_polling = AsyncMock(side_effect=RuntimeError("private"))
    app.updater.stop = AsyncMock()
    app.running = app.updater.running = True
    ext = MagicMock()
    ext.Application.builder.return_value.token.return_value.build.return_value = app
    monkeypatch.setitem(sys.modules, "telegram.ext", ext)
    monkeypatch.setattr(mod, "check_telegram_requirements", lambda: True)
    monkeypatch.setattr(mod, "Update", SimpleNamespace(ALL_TYPES=[]))
    adapter = mod.TelegramAdapter(lambda: {"token": "test", "require_mention": True})
    assert not asyncio.run(adapter.start())
    assert adapter._app is None and not adapter.is_connected
    assert "private" not in adapter.last_error
    app.updater.stop.assert_awaited_once()


def test_wechat_dispatches_handshake_messages(sdk, monkeypatch):
    import httpx

    adapter = gateway("wechat").WechatAdapter(lambda: {"bot_token": "demo"})
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kwargs: AsyncMock())
    adapter._load_cursor = adapter._save_cursor = lambda: None
    adapter._poll_once = AsyncMock(side_effect=[([{"first": True}], False, None), asyncio.CancelledError()])
    adapter._handle_inbound = MagicMock()

    async def run():
        assert await adapter.start()
        await adapter._poll_task
        adapter._handle_inbound.assert_called_once_with({"first": True})
        await adapter.stop()

    asyncio.run(run())


def test_wecom_reconnects_without_spawning_duplicate_tasks(sdk, monkeypatch):
    mod = gateway("wecom")
    monkeypatch.setattr(mod, "RECONNECT_BACKOFF", [0])
    adapter = mod.WeComAdapter()

    async def run():
        adapter._subscribe = AsyncMock(side_effect=[True, False, True])
        adapter._read_messages = AsyncMock(side_effect=[ConnectionError(), asyncio.CancelledError()])
        assert await adapter.start()
        task = adapter._listen_task
        await asyncio.wait_for(task, timeout=1)
        assert adapter._listen_task is task and adapter._subscribe.await_count == 3
        await adapter.stop()

    asyncio.run(run())


def test_slack_long_replies_are_threaded_and_nonblocking(sdk):
    adapter = gateway("slack").SlackAdapter(lambda: {"bot_token": "demo", "app_token": "test"})
    ui_thread = threading.get_ident()
    calls = []

    def post(**params):
        assert threading.get_ident() != ui_thread
        calls.append(params)
        return {"ts": "ok"}

    adapter._client = SimpleNamespace(chat_postMessage=post)
    payload = "长" * 9000
    assert asyncio.run(adapter.send("demo", payload, reply_to="abc")).success
    assert all(c["thread_ts"] == "abc" and len(c["text"]) <= 4000 for c in calls)
    assert "".join(c["text"] for c in calls) == payload


def test_usage_windows_do_not_turn_missing_values_into_zero(sdk, monkeypatch):
    mod = load("command-code/providers/command_code.py")
    assert mod._window({"x": {"cap": 100}}, "x", 1) is None
    assert mod._window({"x": {"cap": 100, "used": "nan"}}, "x", 1) is None
    assert mod._window({"x": {"cap": 100, "used": 0}}, "x", 1)["percent"] == 0
    assert mod._credit_total({"credits": {"freeCredits": "bad", "monthlyCredits": 1}}) is None
    assert mod._credit_total({"credits": {"monthlyCredits": 5, "freeCredits": 2}}) == 7


def test_openai_usage_uses_calendar_month(sdk, monkeypatch):
    mod = load("openai/providers/openai.py")
    now = datetime.datetime(2024, 2, 29, 0, 0, tzinfo=datetime.timezone.utc)
    monkeypatch.setattr(mod, "time", SimpleNamespace(time=now.timestamp))
    response = MagicMock()
    response.__enter__.return_value.headers.get_content_charset.return_value = "utf-8"
    response.__enter__.return_value.read.side_effect = [b'{"hard_limit_usd": "10"}', b'{"total_usage": "245"}']
    opener = MagicMock(return_value=response)
    monkeypatch.setattr(mod.urllib.request, "urlopen", opener)
    data = mod._fetch_openai_coding_plan({"API_KEY": "test"})
    assert data["monthly"] == {"percent": 24, "reset_sec": 86400}
    assert "start_date=2024-02-01&end_date=2024-03-01" in opener.call_args.args[0].full_url
    assert mod._amount({}, "total_usage") is None


@pytest.mark.parametrize("plugin,filename,model", [
    ("ollama", "ollama", "qwen-vl:7b"), ("linksapi", "linksapi", "gpt-4o"),
    ("tencent-hunyuan", "tencent_hunyuan", "hy3"), ("rjfw-provider", "rjfw", "gpt-4o"),
])
def test_model_catalogue_tolerates_duplicates_and_whitespace(plugin, filename, model, sdk, monkeypatch):
    requests = pytest.importorskip("requests")
    module = load(f"{plugin}/providers/{filename}.py")
    response = MagicMock(status_code=200)
    response.json.return_value = {"data": [{"id": f" {model} "}, None, model, {"id": ""}]}
    fetch = MagicMock(return_value=response)
    monkeypatch.setattr(requests, "get", fetch)
    assert module._fetch_models({"API_URL": "https://example.invalid/v1/", "API_KEY": "test"}) == [model]
    assert fetch.call_args.args[0].endswith("/v1/models")
    if plugin == "rjfw-provider":
        assert module._fetch_rjfw_balance({"API_KEY": "test"})["hide"]


def test_multimodal_catalogue_filters_by_capability(sdk, monkeypatch):
    requests = pytest.importorskip("requests")
    mod = load("multimodal-providers/providers/openai_multimodal.py")
    providers = []
    mod.register(SimpleNamespace(register=providers.append))
    get = MagicMock()
    get.return_value.json.return_value = {"data": ["tts-1", "gpt-image-2", "gpt-4o"]}
    monkeypatch.setattr(requests, "get", get)
    for provider in providers:
        hook = provider.capabilities["models_hook"]
        models = hook({"API_URL": provider.api_url, "API_KEY": "test"})
        assert models == (["tts-1"] if provider.capability_type == "speech_generation" else ["gpt-image-2"])
        assert get.call_args.args[0] == "https://api.openai.com/v1/models"


def test_oaipro_missing_quota_is_not_zero(sdk, monkeypatch):
    requests = pytest.importorskip("requests")
    mod = load("oaipro-provider/providers/oaipro.py")
    response = MagicMock(status_code=200)
    response.json.return_value = {"success": True, "data": {}}
    monkeypatch.setattr(requests, "get", MagicMock(return_value=response))
    assert mod._fetch_oaipro_balance({"cookie": "test"})["hide"]


def test_magpie_reports_invalid_gateway_without_leaking_payload(sdk, monkeypatch):
    mod = load("magpie/providers/magpie.py")
    monkeypatch.setattr(mod, "_open_json", lambda *a, **k: {"name": "unrelated", "content": "private"})
    with pytest.raises(RuntimeError, match="端口") as exc:
        mod._fetch_models({"API_URL": "http://localhost:3425/v1/models"})
    assert "private" not in str(exc.value)


def test_codebuddy_filters_unavailable_slots(sdk, monkeypatch):
    mod = load("codebuddy-intl/providers/codebuddy_intl.py")
    cfg = {"agents": [{"name": "craft", "models": ["fast-model", "fast-model", "auto-chat"]}],
           "models": [{"id": "fast-model"}, {"id": "auto-chat"}]}
    monkeypatch.setattr(mod, "_load_auth_module", lambda: SimpleNamespace(fetch_config=lambda token: cfg))
    monkeypatch.setattr(mod, "_exchange_access_token", lambda token: "mock")
    assert mod._fetch_models({"API_KEY": "test"}) == ["fast-model"]


def test_grok_refresh_serializes_same_account(sdk, monkeypatch):
    mod = load("grok-oauth/providers/grok_oauth.py")
    mod._CACHE["test"] = {"refresh_token": "rotated"}
    refresh = MagicMock(return_value={"refresh_token": "new", "access_token": "ok", "expires_in": 3600})
    monkeypatch.setattr(mod, "_load_auth_module", lambda: SimpleNamespace(refresh_tokens=refresh))
    with ThreadPoolExecutor(max_workers=4) as executor:
        entries = list(executor.map(mod._exchange_access_token, ["test"] * 4))
    refresh.assert_called_once_with("rotated")
    assert all(e["access_token"] == "ok" for e in entries)


@pytest.mark.parametrize("plugin,filename", [
    ("linksapi", "linksapi"), ("tencent-hunyuan", "tencent_hunyuan"), ("ollama", "ollama"),
])
def test_model_catalogue_rejects_bad_ports_locally(plugin, filename, sdk, monkeypatch):
    requests = pytest.importorskip("requests")
    module = load(f"{plugin}/providers/{filename}.py")
    get = MagicMock()
    monkeypatch.setattr(requests, "get", get)
    with pytest.raises(RuntimeError, match="地址无效"):
        module._fetch_models({"API_URL": "https://example.invalid:bad/v1", "API_KEY": "offline"})
    get.assert_not_called()


@pytest.mark.parametrize("plugin,filename", [("linksapi", "linksapi"), ("tencent-hunyuan", "tencent_hunyuan")])
def test_model_catalogue_retries_root_404(plugin, filename, sdk, monkeypatch):
    requests = pytest.importorskip("requests")
    module = load(f"{plugin}/providers/{filename}.py")
    ok = MagicMock(status_code=200)
    ok.json.return_value = {"data": ["hy3"]}
    get = MagicMock(side_effect=[MagicMock(status_code=404), ok])
    monkeypatch.setattr(requests, "get", get)
    assert module._fetch_models({"API_URL": "https://example.invalid/", "API_KEY": "offline"}) == ["hy3"]
    assert [call.args[0] for call in get.call_args_list] == [
        "https://example.invalid/models", "https://example.invalid/v1/models",
    ]


def test_speakup_records_post_message_from_host(sdk, monkeypatch, tmp_path):
    """单独注册临时钩子，校验事件真正更新计时，不能只检查回调未抛异常。"""
    import shutil
    import time

    from plugins.conversation_engine.core.hooks.hook_manager import HookManager

    root = ROOT / "speak-up"
    monkeypatch.syspath_prepend(str(root))
    runtime = importlib.import_module("speakup_core.runtime")
    runner = runtime.SpeakUpRunner(get_caps=lambda _: None, get_config=runtime.load_config)
    monkeypatch.setattr(runtime, "_runner", runner)
    hooks = tmp_path / "hooks"
    shutil.copytree(root / "hooks", hooks)
    config = hooks / "hooks.json"
    hm = HookManager()
    name = "test-speak-up"
    try:
        assert hm.register_hooks_from_json(name, str(hooks), json.loads(config.read_bytes()), str(config)) == 1
        before = time.time()
        results = hm.trigger_event("PostUserMessage", context={"message": "测试"}, trigger_async=False)
        assert results and all(r.success for r in results)
        assert before <= runner._state.last_user_at <= time.time()
        assert not runner.is_running()
    finally:
        hm.unregister_skill_hooks(name)
