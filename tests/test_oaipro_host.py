"""在当前 DriFox 宿主环境验证 OAIPro 注册和协议选择，测试不请求网络。"""

import importlib
from pathlib import Path
from types import SimpleNamespace

import pytest


@pytest.mark.parametrize(
    ("url", "model", "transport"),
    [
        ("https://api.oaipro.com/v1", "claude-sonnet-4-5", "anthropic_messages"),
        ("https://OAIPRO.COM/v1", "gpt-5.3-codex", "openai_responses"),
        ("https://api.oaipro.com/v1", "gpt-5.4-mini", None),
        ("https://api.example/oaipro.com", "claude-sonnet-4-5", None),
        ("https://not-oaipro.com", "o3-pro", None),
        ("https://[bad", "o3-pro", None),
    ],
)
def test_oaipro_sdk_registration(monkeypatch, url, model, transport):
    pytest.importorskip("plugins.conversation_engine")
    from drifox_zero.sdk import ProtocolFlags, ProviderDef, QuotaField

    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "plugins"))
    entries = []
    registry = SimpleNamespace(register=entries.append)
    importlib.import_module("oaipro-provider.providers.oaipro").register(registry)
    importlib.import_module("oaipro-provider.model_adapters.oaipro_router").register(registry)
    provider, adapter = entries
    assert isinstance(provider, ProviderDef) and provider.name == "OAIPro"
    assert isinstance(provider.extra_quota_fields[0], QuotaField)
    config = {"API_URL": url, "模型名称": model}
    if transport is None:
        assert adapter.matches(config) == 0
    else:
        assert adapter.matches(config) > 0
        flags = adapter.protocol_flags(config)
        assert isinstance(flags, ProtocolFlags) and flags.extra["transport"] == transport
