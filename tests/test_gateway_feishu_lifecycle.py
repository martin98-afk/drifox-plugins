# -*- coding: utf-8 -*-
"""gateway-feishu 适配器生命周期回归测试

背景（2026-08-20 连接泄漏 bug）：
- lark_oapi ws Client 无 stop()/close()/_running，start() 永久阻塞于
  run_until_complete(_select())，ping/receive 均为 while True，auto_reconnect
  默认无限重连
- 旧 disconnect() 靠 hasattr 探测 stop/close/_running 三分支全部落空 →
  连接/线程/loop 永生，每次 stop/热重载泄漏一条长连接 + "Event loop is
  closed" / "attached to a different loop" / 文件占用无法卸载

本测试绕过 connect() 的网络部分，直接布置"运行中"状态，验证 disconnect()
真正关闭：ws 线程退出、ws loop 停止、handler loop 停止、幂等可重入。
"""

import asyncio
import importlib.util
import sys
import threading
import time
import types
from enum import Enum
from pathlib import Path

_PLUGIN_DIR = Path(__file__).resolve().parent.parent / "plugins" / "gateway-feishu"


# 仅替换加载期间的 SDK 契约，不修改其他插件看到的模块。
def _gateway_sdk():
    base = types.ModuleType("drifox_zero.sdk")

    class Platform(str, Enum):
        FEISHU = "feishu"

    class MessageType:  # noqa: N801
        TEXT = 1
        FILE = 2

    class PlatformConfig:
        def __init__(self, enabled: bool = True, extra: dict | None = None):
            self.enabled = enabled
            self.extra = extra or {}

    class SendResult:  # noqa: N801
        pass

    class MessageEvent:  # noqa: N801
        def __init__(self, **kwargs):
            for k, v in kwargs.items():
                setattr(self, k, v)

    class BasePlatformAdapter:
        def __init__(self):
            self.name = "test"
            self._running = False
            self._connected = False
            self._last_error = None

        @property
        def is_connected(self):
            return self._connected

        async def start(self) -> bool:
            if self._running:
                return True
            self._running = True
            self._connected = True
            return True

        async def stop(self) -> None:
            self._running = False
            await self.disconnect()
            self._connected = False

        async def connect(self) -> bool:
            return True

        async def disconnect(self) -> None:
            pass

    base.Platform = Platform
    base.MessageType = MessageType
    base.PlatformConfig = PlatformConfig
    base.SendResult = SendResult
    base.MessageEvent = MessageEvent
    base.BasePlatformAdapter = BasePlatformAdapter

    return base


def _install_fake_lark_modules() -> None:
    """fake lark_oapi.ws.client：_run_feishu_client 运行时要设置其模块级 loop。
    本机无 lark SDK（不在 deps 的机器）也能测生命周期，FakeWSClient 模拟其行为面。
    """
    if "lark_oapi" in sys.modules:
        return
    lark = types.ModuleType("lark_oapi")
    ws = types.ModuleType("lark_oapi.ws")
    client = types.ModuleType("lark_oapi.ws.client")
    client.loop = None
    lark.ws = ws
    ws.client = client
    sys.modules["lark_oapi"] = lark
    sys.modules["lark_oapi.ws"] = ws
    sys.modules["lark_oapi.ws.client"] = client


# ── 从文件路径加载 feishu.py（与 conftest 的 ip-switcher 模式一致）──
def _load_feishu_module():
    _install_fake_lark_modules()
    name = "feishu_gateway_adapter_under_test"
    if name in sys.modules:
        return sys.modules[name]
    path = _PLUGIN_DIR / "services" / "feishu.py"
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    from unittest.mock import patch

    with patch.dict(sys.modules, {"drifox_zero.sdk": _gateway_sdk()}):
        spec.loader.exec_module(module)
    return module


feishu_gw = _load_feishu_module()
# 新契约：FeishuAdapter() 无参，内部走模块级 _config()；测试注入固定配置
feishu_gw._config = lambda: {
    "enabled": True,
    "app_id": "id",
    "app_secret": "secret",
    "encrypt_key": "",
    "verification_token": "",
    "require_mention": True,
}


class FakeWSClient:
    """模拟 lark_oapi ws Client 的可观察行为面：start() 永久阻塞 + _disconnect 协程"""

    def __init__(self):
        self._auto_reconnect = True
        self._disconnected = False
        self.start_entered = threading.Event()

    def start(self) -> None:
        # 模拟 SDK：run_until_complete(_select()) 永久阻塞
        self.start_entered.set()

        async def _select():
            while True:
                await asyncio.sleep(3600)

        asyncio.get_event_loop().run_until_complete(_select())

    async def _disconnect(self) -> None:
        self._disconnected = True


def _wait_until(predicate, timeout: float = 15.0) -> bool:
    # 首次 import deps/lark_oapi（protobuf 链）可能耗时数秒，窗口需充足
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.02)
    return False


def test_disconnect_stops_ws_thread_and_loops():
    """disconnect() 必须真正停掉 ws 线程/loop/handler loop（回归：旧实现全泄漏）"""
    adapter = feishu_gw.FeishuAdapter()
    fake = FakeWSClient()
    adapter._ws_client = fake
    adapter._running = True
    adapter._connected = True
    adapter._start_handler_loop()
    adapter._feishu_thread = threading.Thread(
        target=adapter._run_feishu_client, daemon=True
    )
    adapter._feishu_thread.start()

    # 等 ws 线程进入运行（loop 已建并跑起来）
    assert _wait_until(
        lambda: adapter._ws_loop is not None and adapter._ws_loop.is_running()
    ), "ws loop 未启动"
    assert fake.start_entered.wait(3), "FakeWSClient.start 未执行"
    ws_thread = adapter._feishu_thread
    handler_loop = adapter._handler_loop
    handler_thread = adapter._handler_loop_thread

    asyncio.run(adapter.disconnect())

    # 断连协议：禁自动重连 + 真正调用了 _disconnect
    assert fake._auto_reconnect is False, "必须禁用 SDK 自动重连"
    assert fake._disconnected is True, "必须经 ws loop 真正关闭连接"
    # ws 线程退出 + 引用清空
    assert not ws_thread.is_alive(), "ws 线程必须退出（旧实现泄漏点）"
    assert adapter._ws_client is None
    assert adapter._ws_loop is None
    # handler loop 停止 + 线程退出 + 引用清空
    assert not handler_loop.is_running(), "handler loop 必须停止"
    assert handler_loop.is_closed()
    assert not handler_thread.is_alive(), "handler 线程必须退出"
    assert adapter._handler_loop is None
    assert adapter._handler_loop_thread is None
    # 状态复位
    assert adapter._running is False and adapter._connected is False


def test_disconnect_is_idempotent():
    """disconnect 可重入（二次调用不抛异常、不残留）"""
    adapter = feishu_gw.FeishuAdapter()
    fake = FakeWSClient()
    adapter._ws_client = fake
    adapter._running = True
    adapter._connected = True
    adapter._start_handler_loop()
    adapter._feishu_thread = threading.Thread(
        target=adapter._run_feishu_client, daemon=True
    )
    adapter._feishu_thread.start()
    assert _wait_until(
        lambda: adapter._ws_loop is not None and adapter._ws_loop.is_running()
    )

    asyncio.run(adapter.disconnect())
    # 二次 disconnect：全空状态，静默通过
    asyncio.run(adapter.disconnect())
    assert adapter._feishu_thread is None


def test_connect_defensive_cleanup_when_thread_alive(monkeypatch):
    """connect() 重入防御：上一轮线程仍存活时先彻底断开再重连（防连接叠加）"""
    adapter = feishu_gw.FeishuAdapter()
    fake = FakeWSClient()
    adapter._ws_client = fake
    adapter._running = True
    adapter._connected = True
    adapter._start_handler_loop()
    stale_thread = threading.Thread(target=adapter._run_feishu_client, daemon=True)
    adapter._feishu_thread = stale_thread
    stale_thread.start()
    assert _wait_until(
        lambda: adapter._ws_loop is not None and adapter._ws_loop.is_running()
    )

    # 依赖检查置 False（直接替函数，避免 LARK_AVAILABLE 被 check 内部 import 回写），
    # 使 connect 在防御清理后走 early-return，不触网络
    monkeypatch.setattr(feishu_gw, "check_feishu_requirements", lambda: False)
    ok = asyncio.run(adapter.connect())
    assert ok is False
    # 关键断言：活线程已被 connect 开头的防御性 disconnect 清理
    assert not stale_thread.is_alive(), "connect 防御清理未生效（旧线程泄漏）"
    assert adapter._feishu_thread is None


def test_disconnect_retires_reader_before_closing_and_yields_gateway_loop():
    events = []
    ready = threading.Event()

    class Client(FakeWSClient):
        def start(self):
            loop = asyncio.get_event_loop()
            self.closed = asyncio.Event()

            async def _receive_message_loop():
                ready.set()
                try:
                    await self.closed.wait()
                    events.append("closed while receiving")
                finally:
                    events.append("reader stopped")

            loop.create_task(_receive_message_loop())
            super().start()

        async def _disconnect(self):
            events.append("close")
            self.closed.set()
            await asyncio.sleep(0.08)
            events.append("closed")

    adapter = feishu_gw.FeishuAdapter()
    adapter._ws_client = Client()
    adapter._running = True
    adapter._spawn_ws_thread()
    assert ready.wait(3)
    thread = adapter._feishu_thread

    async def stop():
        asyncio.get_running_loop().call_later(0.01, events.append, "gateway tick")
        await adapter.disconnect()
        await asyncio.sleep(0.02)

    asyncio.run(stop())
    assert not thread.is_alive()
    assert events.index("reader stopped") < events.index("close")
    assert events.index("gateway tick") < events.index("closed")
    assert "closed while receiving" not in events


def test_connection_urls_redacted_before_any_handler(caplog):
    import logging

    feishu_gw._bridge_lark_logging()
    sdk = logging.getLogger("Lark")
    with caplog.at_level(logging.WARNING, logger="Lark"):
        sdk.warning("disconnected to %s [conn_id=123]", "wss://example.test/ws/v2?access_key=hidden&other=secret")
        sdk.warning("connected to wss://example.test/ws/v2?private=hidden [conn_id=456]")
        sdk.warning("connect failed, err: timeout")
    assert "hidden" not in caplog.text and "secret" not in caplog.text
    assert "example.test/ws/v2" in caplog.text
    assert "[conn_id=123]" in caplog.text and "[conn_id=456]" in caplog.text
    assert "connect failed, err: timeout" in caplog.text


def test_disconnect_retires_only_its_own_sdk_cache():
    async def run():
        adapter = feishu_gw.FeishuAdapter()
        own = asyncio.create_task(asyncio.sleep(600))
        other = asyncio.create_task(asyncio.sleep(600))
        await asyncio.sleep(0)
        adapter._ws_client = types.SimpleNamespace(_cache=types.SimpleNamespace(_cron=own))
        await adapter.disconnect()
        assert own.cancelled()
        assert not other.done()

    asyncio.run(run())


def test_reenable_resets_passive_reconnect(monkeypatch):
    adapter = feishu_gw.FeishuAdapter()
    asyncio.run(adapter.disconnect())
    assert adapter._stop_event.is_set()
    monkeypatch.setattr(feishu_gw, "check_feishu_requirements", lambda: True)
    monkeypatch.setattr(adapter, "_read_config", lambda: dict(app_id="app", app_secret="test", encrypt_key="", verification_token=""))
    monkeypatch.setattr(feishu_gw, "_patch_lark_ws_connect", lambda: None)
    monkeypatch.setattr(adapter, "_spawn_ws_thread", lambda: None)
    monkeypatch.setattr(adapter, "_start_handler_loop", lambda: None)
    builder = types.SimpleNamespace()
    builder.register_p2_im_message_receive_v1 = lambda cb: builder
    builder.register_p2_card_action_trigger = lambda cb: builder
    builder.build = lambda: None
    monkeypatch.setitem(sys.modules, "lark_oapi.core.const", types.SimpleNamespace(FEISHU_DOMAIN="test"))
    monkeypatch.setitem(sys.modules, "lark_oapi.event.dispatcher_handler", types.SimpleNamespace(
        EventDispatcherHandler=types.SimpleNamespace(builder=lambda *args: builder)
    ))
    monkeypatch.setattr(sys.modules["lark_oapi.ws"], "Client", lambda **kwargs: FakeWSClient(), raising=False)
    monkeypatch.setattr(sys.modules["lark_oapi"], "LogLevel", types.SimpleNamespace(DEBUG=0), raising=False)
    assert asyncio.run(adapter.connect())
    assert not adapter._stop_event.is_set()
    asyncio.run(adapter.disconnect())


def test_disconnect_before_ws_loop_starts():
    entered = threading.Event()
    release = threading.Event()

    class Client(FakeWSClient):
        def start(self):
            entered.set()
            release.wait(2)
            super().start()

    adapter = feishu_gw.FeishuAdapter()
    adapter._ws_client = Client()
    adapter._running = True
    adapter._spawn_ws_thread()
    assert entered.wait(3)
    thread = adapter._feishu_thread
    loop = adapter._ws_loop

    async def stop():
        asyncio.get_running_loop().call_later(0.05, release.set)
        try:
            await asyncio.wait_for(adapter.disconnect(), timeout=1.5)
            assert not thread.is_alive()
        finally:
            release.set()
            if loop.is_running():
                loop.call_soon_threadsafe(loop.stop)
            await asyncio.to_thread(thread.join, timeout=2)

    asyncio.run(stop())
