"""针对 Zero 迁移后容易静默失效的投递和生成路径。"""

import importlib.util
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _load(monkeypatch, path):
    spec = importlib.util.spec_from_file_location(f"_check_{path.stem}", path)
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, spec.name, module)
    spec.loader.exec_module(module)
    return module


def test_audit_rejects_private_and_unresolved_imports(tmp_path, monkeypatch, capsys):
    audit = _load(monkeypatch, ROOT / "tools/audit_zero.py")
    path = tmp_path / "demo"
    (path / ".drifox-plugin").mkdir(parents=True)
    (path / ".drifox-plugin/plugin.json").touch()
    source = path / "tool.py"
    source.write_bytes(b"from drifox_zero.sdk import caps_for\nraise ValueError('must not execute')\n")
    sdk = SimpleNamespace(__all__=["caps_for"], caps_for=object())
    assert audit.audit(tmp_path, sdk, None) == 0
    source.write_bytes(b"from app.plugins.sdk import caps_for\nfrom drifox_zero.sdk import absent\n")
    assert audit.audit(tmp_path, sdk, None) == 1
    err = capsys.readouterr().err
    assert "app.plugins.sdk.caps_for" in err and "drifox_zero.sdk.absent" in err
    source.write_bytes(b"ctx.get('services')\npool.legacy('old', 'new')\nold = ctx['services']\n")
    assert audit.audit(tmp_path, sdk) == 1
    err = capsys.readouterr().err
    assert "pool.legacy" in err and err.count("旧 services 字典") == 2


def test_scaffold_generates_valid_zero_imports(tmp_path, monkeypatch):
    pytest.importorskip("plugins.extension_host")
    tools = ROOT / "plugins/self-evolver/tools"
    scaffold = _load(monkeypatch, tools / "scaffold_plugin.py")
    validator = _load(monkeypatch, tools / "validate_plugin.py")
    components = ["tools", "providers", "hook_policies", "storages"]
    paths = scaffold._write_components(tmp_path, "hello-zero", "测试", components)
    assert len(paths) == len(components)
    for name in paths:
        path = tmp_path / name
        assert "from app." not in path.read_text(encoding="utf-8")
        assert callable(_load(monkeypatch, path).register)
    monkeypatch.setattr(validator, "_python_exe", lambda: [sys.executable])
    assert "app.tools" not in validator._DEEP_RUNNER
    assert '"capabilities": {}' in validator._DEEP_RUNNER
    errors, results = validator._run_deep_tools(tmp_path, "hello-zero")
    assert not errors and any("register OK / impl OK" in row for row in results), results


def test_speak_up_skips_busy_and_never_credits_another_session(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "plugins/speak-up"))
    from speakup_core import runner

    session = {"session_id": "original", "messages": []}
    states = {}
    send = Mock(return_value=True)
    caps = {"session.read": lambda: session, "session.send": send}
    worker = runner.SpeakUpRunner(caps.get, runner.SpeakUpConfig)
    assert not worker.roll(mode="真发")["ok"]
    caps["conversation.activity"] = {"states": lambda: states}
    for state in ("streaming", "thinking", "question", "permission", "running"):
        states["original"] = state
        assert not worker.roll(mode="真发")["ok"]
    send.assert_not_called()
    states.clear()
    watch = Mock()
    monkeypatch.setattr(runner, "threading", SimpleNamespace(Thread=watch))
    monkeypatch.setattr(worker._stop, "wait", lambda *_: False)
    assert worker.roll(mode="真发")["ok"]
    assert send.call_args.kwargs == {"expected_session_id": "original"}
    session.update(session_id="other", messages=[{"role": "assistant", "content": "另一会话的回复"}])
    watch.call_args.kwargs["target"]()
    assert not worker._state.last_self_spoke
    session.update(session_id="original")
    watch.call_args.kwargs["target"]()
    assert worker._state.last_self_spoke > 0


def _package(monkeypatch, path):
    key = f"_zero_{path.parent.name.replace('-', '_')}_{path.name}"
    spec = importlib.util.spec_from_file_location(key, path / "__init__.py", submodule_search_locations=[str(path)])
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, key, module)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def zero_host(monkeypatch):
    pytest.importorskip("plugins.qt_frontend")
    from drifox_zero.capabilities.pool import CapabilityPool
    from drifox_zero.capabilities.registry import CapabilityRegistry
    from plugins.extension_host.loaders import legacy_sdk
    from PyQt5.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    reg = CapabilityRegistry()
    monkeypatch.setattr(CapabilityRegistry, "_instance", reg)
    monkeypatch.setattr(legacy_sdk, "_bind", lambda *args: None)
    monkeypatch.setattr(CapabilityPool, "legacy", lambda *args: pytest.fail("不应调用旧能力接口"))
    yield reg
    reg.clear()
    app.processEvents()


def _pool(reg, name):
    import json

    manifest = json.loads((ROOT / "plugins" / name / ".drifox-plugin/plugin.json").read_bytes())
    assert tuple(map(int, manifest["min_host_version"].split("."))) >= (0, 8, 0)
    return reg.build_pool(plugin=name, host=None, surface="ui", declared=manifest["capabilities"])


@pytest.mark.parametrize("pid", "wechat dingtalk feishu qq wecom discord slack telegram".split())
def test_platform_binding_without_legacy_registration(monkeypatch, zero_host, pid):
    reg = zero_host
    name = f"gateway-{pid}"
    entry = _package(monkeypatch, ROOT / "plugins" / name / "services")
    values = {"enabled": False}
    reg.register("plugin.config.read", lambda _: lambda: dict(values), surface="ui")
    reg.register("plugin.config.write", lambda _: lambda k, v: values.update({k: v}) or True, surface="ui")
    capture = "service.system-im:capture_group"
    im = reg.build_pool(plugin="system-im", host=None, surface="ui", declared={entry.REGISTER, capture})
    active = {}

    def add(owner, item):
        assert owner == name
        assert item.platform_id == pid and pid not in active
        active[pid] = item
        return lambda: active.pop(pid)

    entry.register_services(_pool(reg, name))
    assert not active
    stop = im.provide(entry.REGISTER, add)
    item = active[pid]
    assert not item.is_enabled()
    item.set_enabled(True)
    assert item.is_enabled() and values["enabled"]
    assert item.adapter_factory().platform_id == pid
    if hasattr(entry, "CAPTURE"):
        record = Mock()
        remove = im.provide(capture, record)
        active[pid].adapter_factory()._capture(pid, "room", text="test")
        record.assert_called_once_with(pid, "room", text="test")
        remove()
        assert active[pid].adapter_factory()._capture is None
    stop()
    assert not active
    im.provide(entry.REGISTER, add)
    assert active[pid] is not item
    reg.release_plugin(name)
    assert not active


@pytest.mark.parametrize("pid", ["wechat", "dingtalk", "feishu", "qq"])
def test_login_batch_and_cancel(monkeypatch, zero_host, pid):
    from drifox_zero import sdk

    name = f"gateway-{pid}"
    login = _load(monkeypatch, ROOT / "plugins" / name / "ui/login.py")
    write = Mock(return_value=True)
    state = {"running": True, "connected": False}
    actions = {"plugin.config.write": write, "plugin.config.read": lambda key: True, "platform.status": lambda: state}

    def capability(key, *, plugin, surface):
        assert (plugin, surface) == (name, "ui")
        return actions[key]

    monkeypatch.setattr(sdk, "caps_for", capability)
    if pid == "wechat":
        login.save_bot_token("example")
    else:
        login.save_credentials("sample", "example")
    write.assert_called_once()
    assert "example" in write.call_args.args[0].values()
    assert not login.wait_gateway_connected(cancel_check=lambda: True)
    state["connected"] = True
    assert login.wait_gateway_connected()


def test_voice_service_keeps_credentials_and_releases_access(monkeypatch, zero_host, tmp_path):
    from drifox_zero import sdk
    from plugins.qt_frontend.ui_plugin_registry import UIPluginRegistry

    reg = zero_host
    from plugins.foundation.capabilities import ui_core
    from plugins.qt_frontend.capabilities.ui_entry import UIEntry

    monkeypatch.setattr(ui_core, "_plugin_config_read", lambda _: {"siliconflow_api_key": "example"}.get)
    ui = UIPluginRegistry()
    monkeypatch.setattr(UIPluginRegistry, "_instance", ui)
    monkeypatch.setattr(sdk, "pool_for", lambda plugin, surface: _pool(reg, plugin))
    voice = _package(monkeypatch, ROOT / "plugins/voice-input/ui")
    voice.register_ui(UIEntry(ui, "voice-input"))
    assert [button.button_id for button in ui.get_input_buttons()] == ["voice-input"]
    notes = _package(monkeypatch, ROOT / "plugins/meeting-notes/ui")
    config = importlib.import_module(f"{notes.__name__}.config")
    asr = importlib.import_module(f"{notes.__name__}.asr")
    cloud = importlib.import_module(f"{voice.__name__}.cloud_recognizer")
    post = Mock(return_value={"text": "发言", "segments": [{"start": 0, "end": 1, "speaker": "1", "text": "发言"}]})
    monkeypatch.setattr(cloud, "request_transcript", post)
    consumer = _pool(reg, "meeting-notes")
    monkeypatch.setattr(sdk, "caps_for", lambda key, **kwargs: consumer[key])
    assert config.resolve_asr_access({"reuse_voice_input_key": False}) == ""
    assert config.resolve_asr_access({"siliconflow_api_key": "own"}) == "own"
    access = config.resolve_asr_access({})
    assert callable(access)
    with pytest.raises(AttributeError):
        access("_read")
    with pytest.raises(ValueError):
        access("transcribe", b"invalid", "model")
    wav = tmp_path / "input.wav"
    wav.write_bytes(b"RIFF0000WAVEdata")
    result = asr.transcribe("ignored", "model", access, str(wav), 40)
    assert result["segments"][0]["speaker"] == "1"
    post.assert_called_once_with(voice._SILICONFLOW_URL, "model", "example", wav.read_bytes(), 40)
    ui.unload_plugin("voice-input")
    with pytest.raises(PermissionError):
        access("available")
    assert config.resolve_asr_access({}) == ""
