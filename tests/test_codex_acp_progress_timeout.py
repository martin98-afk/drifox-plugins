# -*- coding: utf-8 -*-
"""本地 ACP 助手回归测试：超时策略、进度透传与权限策略不回整轮取消。

使用本地 demo.mjs 和模拟本机命令，不调用任何真实模型。
"""

from __future__ import annotations

import asyncio
import json
import importlib.util
import shutil
import sys
import time
import types
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
PLUGIN_DIR = REPO_ROOT / "plugins" / "codex-acp"


class _FakeSignal:
    def __init__(self):
        self.events = []

    def emit(self, *args):
        self.events.append(args)


class _FakeExecutorBase:
    def __init__(self, **kwargs):
        self.executor_spec = kwargs.get("executor_spec", {})
        self.task_id = kwargs.get("task_id", "t-test")
        self._is_cancelled = False
        self._last_activity_time = 0.0
        self._tool_call_count = 0
        self.logs = []
        self.tool_call_started = _FakeSignal()
        self.tool_result_received = _FakeSignal()
        self.token_usage_updated = _FakeSignal()

    @property
    def cancelled(self):
        return self._is_cancelled

    @property
    def _logs(self):
        return self.logs

    @property
    def tool_call_count(self):
        return self._tool_call_count

    def _add_log(self, log_type, content, extra=None):
        entry = {"type": log_type, "content": content, "timestamp": 1.0}
        if extra:
            entry.update(extra)
        self.logs.append(entry)


@pytest.fixture
def mod(monkeypatch):
    app_mod = types.ModuleType("app")
    sdk_impl = types.ModuleType("app.plugins.sdk")
    plugins_pkg = types.ModuleType("app.plugins")
    sdk_impl.ExternalSubAgentExecutor = _FakeExecutorBase
    sdk_impl.caps_for = lambda *a, **kw: (lambda: {})
    sdk_impl.__file__ = "fake_sdk.py"
    monkeypatch.setitem(sys.modules, "app", app_mod)
    monkeypatch.setitem(sys.modules, "app.plugins", plugins_pkg)
    monkeypatch.setitem(sys.modules, "app.plugins.sdk", sdk_impl)

    zero_pkg = types.ModuleType("drifox_zero")
    zero_pkg.__path__ = []
    zero_sdk = types.ModuleType("drifox_zero.sdk")
    zero_sdk.ExternalSubAgentExecutor = _FakeExecutorBase
    zero_sdk.caps_for = sdk_impl.caps_for
    zero_sdk.__file__ = "fake_zero_sdk.py"
    monkeypatch.setitem(sys.modules, "drifox_zero", zero_pkg)
    monkeypatch.setitem(sys.modules, "drifox_zero.sdk", zero_sdk)

    spec = importlib.util.spec_from_file_location("codex_acp_under_test", PLUGIN_DIR / "subagent_executors" / "stdio.py")
    m = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, spec.name, m)
    spec.loader.exec_module(m)

    if not shutil.which("node"):
        pytest.skip("测试环境 PATH 缺少 node 可执行文件")
    return m


def _run_coro(coro):
    return asyncio.run(coro)


class TestTimeoutModes:
    def test_timeout_in_minutes_units_and_zero(self, mod):
        ex = mod.StdioExecutor(executor_spec={"demo": True, "timeout_minutes": 2, "idle_timeout_minutes": 0})
        assert ex.timeout_max_secs == 120.0
        assert ex.timeout_idle_secs == 0.0

        default_ex = mod.StdioExecutor(executor_spec={"demo": True})
        assert default_ex.timeout_max_secs == 25 * 60
        assert default_ex.timeout_idle_secs == 15 * 60

    def test_offline_echo_still_works(self, mod):
        ex = mod.StdioExecutor(executor_spec={"demo": True}, thread_cwd=str(PLUGIN_DIR))
        reply = ex.execute_turn([{"role": "user", "content": "ping-codex-acp"}], "")
        assert "ACP 自检成功。" in reply
        assert "ping-codex-acp" in reply

    def test_tool_updates_recorded_into_host_metrics(self, mod):
        ex = mod.StdioExecutor(executor_spec={"demo": True}, thread_cwd=str(PLUGIN_DIR))
        reply = ex.execute_turn([{"role": "user", "content": "请执行 [demo-tool-progress]"}], "")

        assert "离线工具进度自检通过。" in reply
        assert ex.tool_call_count == 1
        tool_calls = [item for item in ex.logs if item["type"] == "tool_call"]
        tool_results = [item for item in ex.logs if item["type"] == "tool_result"]
        assert len(tool_calls) == 1
        assert tool_calls[0]["args"]["cmd"] == "echo offline-check"
        assert len(tool_results) == 1 and tool_results[0]["success"] is True
        assert "offline-check" in tool_results[0]["result"]
        # 信号也发过对应宿主信号
        assert len(ex.tool_call_started.events) == 1
        assert ex.tool_call_started.events[0][1] == "运行离线自检命令"
        assert len(ex.tool_result_received.events) == 1

    def test_idle_timeout_reports_partial_context_not_old_300s_message(self, mod):
        ex = mod.StdioExecutor(
            executor_spec={"demo": True, "timeout_minutes": 1, "idle_timeout_minutes": 1 / 6},
            thread_cwd=str(PLUGIN_DIR),
        )
        start = time.monotonic()
        with pytest.raises(RuntimeError) as err:
            ex.execute_turn([{"role": "user", "content": "[demo-silent-after-work]"}], "")
        elapsed = time.monotonic() - start
        msg = str(err.value)
        assert "空闲超时" in msg
        assert "第一步准备工作已完成" in msg
        assert "1 次工具调用" in msg
        # 1/6 分钟 = 10 秒空闲，应在 10~20 秒左右超时（远小于 300 秒）
        assert 9 <= elapsed <= 25, f"unexpected elapsed {elapsed}"

    def test_max_timeout_triggers_when_idle_timeout_is_disabled(self, mod):
        # idle=0 关闭空闲超时，max=1.5 秒；demo 静默哪怕已干了活也会因总时长到点退出
        ex = mod.StdioExecutor(
            executor_spec={"demo": True, "timeout_minutes": 0.025, "idle_timeout_minutes": 0},
            thread_cwd=str(PLUGIN_DIR),
        )
        with pytest.raises(RuntimeError) as err:
            ex.execute_turn([{"role": "user", "content": "[demo-silent-after-work]"}], "")
        assert "总时长到达上限" in err.value.__str__()
        assert "空闲超时" not in str(err.value)


class TestPermissionProtocol:
    @staticmethod
    def _extract_outcome(text):
        import json
        prefix = "PERMISSION_OUTCOME_JSON="
        idx = text.find(prefix)
        assert idx != -1, text
        return json.loads(text[idx + len(prefix):].strip())

    def test_permission_policy_reject_sends_selected_reject_once_not_cancelled(self, mod):
        ex = mod.StdioExecutor(
            executor_spec={"demo": True, "permission_policy": "reject"},
            thread_cwd=str(PLUGIN_DIR),
        )
        out = ex.execute_turn([{"role": "user", "content": "[demo-permission]"}], "")
        outcome = self._extract_outcome(out)
        assert outcome == {"outcome": "selected", "optionId": "opt-reject-once"}

    def test_permission_policy_allow_sends_allow_once(self, mod):
        ex = mod.StdioExecutor(
            executor_spec={"demo": True, "permission_policy": "allow"},
            thread_cwd=str(PLUGIN_DIR),
        )
        out = ex.execute_turn([{"role": "user", "content": "[demo-permission]"}], "")
        outcome = self._extract_outcome(out)
        assert outcome == {"outcome": "selected", "optionId": "opt-allow-once"}

    def test_permission_policy_cancel_preserves_legacy_cancel(self, mod):
        ex = mod.StdioExecutor(
            executor_spec={"demo": True, "permission_policy": "cancel"},
            thread_cwd=str(PLUGIN_DIR),
        )
        out = ex.execute_turn([{"role": "user", "content": "[demo-permission]"}], "")
        outcome = self._extract_outcome(out)
        assert outcome == {"outcome": "cancelled"}


class TestLeanPackagingAndReuse:
    def test_manifest_depends_on_node_runtime(self):
        mf = json.loads((PLUGIN_DIR / ".drifox-plugin" / "plugin.json").read_text(encoding="utf-8"))
        assert mf["version"].startswith("0.3.")
        deps_plugins = mf["dependencies"]["plugins"]
        assert "node-runtime" in deps_plugins
        assert "storage.data_dir" in mf["capabilities"]

    def test_codex_path_resolution_order_custom_then_path(self, mod, monkeypatch):
        node = shutil.which("node")
        custom_exe = node  # 用存在的真实可执行文件冒充指定自定义路径
        resolved_custom = mod.resolve_codex_binary({"codex_path": custom_exe}, node)
        assert Path(resolved_custom).is_file()

        # custody: 无自定义 codex_path 时，优先命中 PATH 里的 codex
        # 用 monkeypatch.setattr(shutil, "which", ...) 干净定制 PATH 查找行为，不写入磁盘假文件
        real_which = mod.harness.locate

        def fake_which(cmd, *a, **kw):
            if cmd == "codex":
                return str(__import__("sys").executable)
            return real_which(cmd, *a, **kw)

        monkeypatch.setattr(mod.harness, "locate", fake_which)
        hit_system = mod.resolve_codex_binary({}, node)
        assert Path(hit_system).resolve() == Path(sys.executable).resolve()

    def test_stale_deps_platform_node_is_never_considered(self, mod):
        # 核对纯 JS 适配目录入口指向 deps/adapter/node_modules 或 plugin_data_dir/adapter/node_modules，
        # 运行时 Node 入口必须是 PATH 上找到的那个 node 可执行文件
        node = mod.find_node_binary()
        assert node == shutil.which("node")


class TestLocalHarnesses:
    @pytest.mark.parametrize(
        ("key", "binary", "flag"),
        [
            ("gemini", "gemini", "--acp"),
            ("opencode", "opencode", "acp"),
            ("copilot", "copilot", "--acp"),
            ("qwen", "qwen", "--acp"),
            ("kimi", "kimi", "acp"),
            ("cursor", "cursor-agent", "acp"),
            ("kiro", "kiro-cli", "acp"),
            ("goose", "goose", "acp"),
            ("pi", "pi-acp", ""),
            ("cline", "cline", "--acp"),
            ("kilo", "kilo", "acp"),
            ("auggie", "auggie", "--acp"),
            ("codebuddy", "codebuddy", "--acp"),
        ],
    )
    def test_native_argv_does_not_need_node_or_npm(self, mod, monkeypatch, tmp_path, key, binary, flag):
        path = str(tmp_path / "with spaces" / binary)
        monkeypatch.setattr(mod.harness, "locate", lambda name, *a: path if name == binary else None)
        monkeypatch.setattr(mod, "find_node_binary", lambda: pytest.fail("原生入口不应启动 Node"))
        available = mod.harness.discover()
        assert mod.harness.choose({}, {}, available) == key
        argv, env = mod._launch(key, {"command": "ignored", "args": "[bad"}, available)
        assert argv == ([path, flag] if flag else [path])
        assert "CODEX_PATH" not in env and "CLAUDE_CODE_EXECUTABLE" not in env

    def test_finder_launch_uses_bundled_cli_without_exposing_app_path(self, mod, monkeypatch, tmp_path):
        monkeypatch.setattr(mod.harness.sys, "platform", "darwin")
        monkeypatch.setattr(mod.harness, "search_dirs", lambda: (tmp_path,))
        app = "/Applications/ChatGPT.app/Contents/Resources/codex-cli/CodexCLI.app/Contents/MacOS/codex"
        monkeypatch.setattr(mod.shutil, "which", lambda path: path if path == app else None)
        assert mod.harness.discover() == {"codex": app}
        assert mod.harness.locate("claude") is None
        monkeypatch.setattr(mod, "find_node_binary", lambda: "/usr/bin/node")
        monkeypatch.setattr(mod, "_existing_acp_entry", lambda relative: tmp_path / relative)
        _, env = mod._launch("codex", {}, {"codex": app}, check=True)
        assert env["CODEX_PATH"] == app
        assert env["PATH"] == str(tmp_path)
        local = str(tmp_path / "codex")
        monkeypatch.setattr(mod.shutil, "which", lambda path: path if path in (local, app) else None)
        assert mod.harness.discover() == {"codex": local}

    def test_old_settings_and_explicit_choice(self, mod, tmp_path):
        installed = {"gemini": "/bin/gemini", "opencode": "/bin/opencode"}
        choose = mod.harness.choose
        assert choose({}, {}, installed) == "gemini"
        assert choose({"harness": "opencode"}, {}, installed) == "opencode"
        assert choose({"harness": "opencode"}, {"legacy_codex": True}, installed) == "codex"
        assert choose({"command": sys.executable}, {}, installed) == "custom"
        assert choose({"harness": "gemini"}, {"harness": "kimi"}, installed) == "kimi"
        with pytest.raises(ValueError, match="Kimi"):
            mod._launch("kimi", {}, installed)
        with pytest.raises(ValueError, match="未知"):
            choose({}, {"harness": "shell --run"}, installed)
        with pytest.raises(ValueError, match="还没找到"):
            choose({}, {}, {})
        path = str(tmp_path / "a b.js")
        for args in [f"--file\n{path}", json.dumps(["--file", path]), ["--file", path]]:
            argv, _ = mod._launch("custom", {"command": sys.executable, "args": args}, installed)
            assert argv == [sys.executable, "--file", path]
        with pytest.raises(ValueError, match="行第"):
            mod._launch("custom", {"command": sys.executable, "args": "[bad"}, installed)

    def test_no_project_path_or_placeholder(self, mod, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        monkeypatch.setenv("PATH", "." + mod.os.pathsep + str(tmp_path))
        assert tmp_path not in mod.harness.search_dirs()
        assert all(p.is_absolute() for p in mod.harness.search_dirs())
        stub = tmp_path / "claude"
        stub.write_bytes(b'echo "Error: claude native binary not installed."')
        stub.chmod(0o755)
        monkeypatch.setattr(mod.shutil, "which", lambda _: str(stub))
        assert mod.harness.locate("claude", [tmp_path]) is None

    @pytest.mark.parametrize(("key", "adapter", "env"), [
        ("codex", "codex-acp", "CODEX_PATH"),
        ("claude", "claude-agent-acp", "CLAUDE_CODE_EXECUTABLE"),
    ])
    def test_adapter_reuses_local_cli(self, mod, monkeypatch, tmp_path, key, adapter, env):
        entry = tmp_path / adapter / "dist/index.js"
        monkeypatch.setattr(mod, "ensure_acp_entry", lambda node, relative: tmp_path / relative)
        argv, extra = mod._launch(key, {}, {key: str(tmp_path / key)})
        assert Path(argv[1]).parts[-3:] == entry.parts[-3:]
        assert extra[env] == str(tmp_path / key)
        argv, _ = mod._launch(key, {}, {key: str(tmp_path / adapter)})
        assert argv == [str(tmp_path / adapter)]

    def test_settings_and_presets_match_registry(self, mod):
        manifest = json.loads((PLUGIN_DIR / ".drifox-plugin/plugin.json").read_bytes())
        select, *advanced = manifest["config_schema"]["fields"]
        assert select["default"] == "auto"
        assert [opt["value"] for opt in select["options"]] == ["auto", *mod.harness.HARNESS, "custom"]
        assert {field["collapsed_group"] for field in advanced} == {"高级设置"}
        assert not any(field.get("required") for field in manifest["config_schema"]["fields"])

    def test_explicit_name_only_for_new_preset_and_no_fallback(self, mod):
        pick = mod.harness.select_for_task
        auto = {"named_task": True}
        found = {"codex": "/bin/codex", "gemini": "/bin/gemini"}
        assert pick({}, auto, found, "@Gemini 检查代码") == "gemini"
        assert pick({}, auto, found, "检查 @gemini 的输出") == "codex"
        assert pick({}, {}, found, "@gemini 检查代码") == "codex"
        assert pick({}, auto, found, "") == "codex"
        with pytest.raises(ValueError, match="未找到"):
            pick({}, auto, found, "@opencode 解释代码")
        with pytest.raises(ValueError, match="没有这个"):
            pick({}, auto, found, "@custom 检查代码")
        with pytest.raises(ValueError, match="已固定"):
            pick({"harness": "codex"}, auto, found, "@gemini 检查代码")
        with pytest.raises(ValueError, match="已固定"):
            pick({"command": "/my/program"}, auto, found, "@gemini 检查代码")

    def test_check_does_not_send_prompt(self, mod, monkeypatch):
        config = {"harness": "custom", "command": shutil.which("node"), "args": str(PLUGIN_DIR / "demo.mjs")}
        monkeypatch.setattr(mod, "caps_for", lambda *a, **kw: lambda: config)
        monkeypatch.setattr(mod, "_available", lambda: {})
        seen = []
        request = mod.Connection.request

        async def record(self, method, **kwargs):
            seen.append(method)
            return await request(self, method, **kwargs)

        monkeypatch.setattr(mod.Connection, "request", record)
        ex = mod.StdioExecutor(executor_spec={"check_only": True})
        assert "已通过" in ex.execute_turn([{"role": "user", "content": "private"}], "")
        assert seen == ["initialize"]

    def test_other_provider_does_not_inherit_codex_permissions(self, mod, monkeypatch):
        config = {"harness": "custom", "command": shutil.which("node"), "args": str(PLUGIN_DIR / "demo.mjs"),
                  "permission_mode": "agent-full-access", "permission_policy": "allow"}
        monkeypatch.setattr(mod, "caps_for", lambda *a, **kw: lambda: config)
        monkeypatch.setattr(mod, "_available", lambda: {})
        ex = mod.StdioExecutor(executor_spec={})
        reply = ex.execute_turn([{"role": "user", "content": "[demo-permission]"}], "")
        assert "opt-reject-once" in reply and not ex.permission_mode

    def test_reject_permission_from_other_session(self, mod):
        from unittest.mock import AsyncMock, Mock

        frames = [
            {"jsonrpc":"2.0","id":3,"method":"session/request_permission","params":{
                "sessionId":"other","options":[{"optionId":"yes","kind":"allow_once"}]}},
            {"jsonrpc":"2.0","id":1,"result":{"stopReason":"end_turn"}},
        ]
        proc = types.SimpleNamespace(
            stdin=types.SimpleNamespace(write=Mock(),drain=AsyncMock()),
            stdout=types.SimpleNamespace(readline=AsyncMock(side_effect=[json.dumps(f).encode() for f in frames])),
        )
        conn=mod.Connection(proc,lambda:False,permission_policy="allow")
        conn.session="current"
        asyncio.run(conn.request("session/prompt"))
        assert json.loads(proc.stdin.write.call_args.args[0])["result"]["outcome"]["outcome"]=="cancelled"

    def test_adapter_install_is_atomic_and_shared(self, mod, monkeypatch, tmp_path):
        from concurrent.futures import ThreadPoolExecutor

        monkeypatch.setattr(mod, "ROOT", tmp_path / "source")
        shutil.copytree(PLUGIN_DIR / "adapter", mod.ROOT / "adapter")
        monkeypatch.setattr(mod, "plugin_data_dir", lambda: tmp_path / "data")
        entries = [Path("@agentclientprotocol") / name / "dist/index.js" for name in ("codex-acp", "claude-agent-acp")]
        installs = []

        def install(node, args, cwd, timeout):
            installs.append(cwd)
            assert "--ignore-scripts" in args
            for entry in entries[:len(installs)]:
                file = cwd / "node_modules" / entry
                file.parent.mkdir(parents=True)
                file.touch()
                assert mod._existing_acp_entry(entry) is None
            return types.SimpleNamespace(returncode=0)

        monkeypatch.setattr(mod, "_run_npm_sync", install)
        with pytest.raises(FileNotFoundError, match="claude-agent-acp"):
            mod.ensure_acp_entry("node", entries[0])
        assert not mod._adapter_cache().exists()
        with ThreadPoolExecutor(max_workers=2) as pool:
            result = list(pool.map(lambda ent: mod.ensure_acp_entry("node", ent), entries))
        assert all(path.is_file() for path in result)
        assert len(installs) == 2
        assert mod._existing_acp_entry(entries[0]) == result[0]


def test_backend_executor_entry(mod):
    registered = []
    mod.register({"runtime.executor.register": registered.append})
    assert registered == [mod.StdioExecutor]
    assert registered[0].id == "codex-acp"


@pytest.mark.parametrize("platform", ["darwin", "linux", "win32"])
def test_market_bundle_uses_current_platform_before_shared_adapter(mod, monkeypatch, tmp_path, platform):
    monkeypatch.setattr(mod, "ROOT", tmp_path)
    monkeypatch.setattr(sys, "platform", platform)
    monkeypatch.setattr(mod, "_adapter_cache", lambda: pytest.fail("市场包不应访问下载缓存"))
    for spec in ("codex-acp", "claude-agent-acp"):
        relative = Path("@agentclientprotocol") / spec / "dist/index.js"
        shared = tmp_path / "deps/adapter/node_modules" / relative
        bundled = tmp_path / "deps" / platform / "adapter/node_modules" / relative
        for file in (shared, bundled):
            file.parent.mkdir(parents=True)
            file.touch()
        assert mod.ensure_acp_entry("node", relative) == bundled
        bundled.unlink()
        assert mod.ensure_acp_entry("node", relative) == shared
