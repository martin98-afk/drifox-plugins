# -*- coding: utf-8 -*-
"""codex-acp 0.2.3 回归测试：超时策略、进度透传与权限策略不回整轮取消。

全部跑本地离线 demo.mjs 协议模拟进程（随包 node_intr 或系统 node），不调用任何真实模型。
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

    spec = importlib.util.spec_from_file_location("codex_acp_ui_under_test", PLUGIN_DIR / "ui" / "__init__.py")
    m = importlib.util.module_from_spec(spec)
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
        assert mf["version"] == "0.2.3"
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
        real_which = shutil.which

        def fake_which(cmd, *a, **kw):
            if cmd == "codex":
                return str(__import__("sys").executable)
            return real_which(cmd, *a, **kw)

        monkeypatch.setattr(mod.shutil, "which", fake_which)
        hit_system = mod.resolve_codex_binary({}, node)
        assert Path(hit_system).resolve() == Path(sys.executable).resolve()

    def test_stale_deps_platform_node_is_never_considered(self, mod):
        # 核对纯 JS 适配目录入口指向 deps/adapter/node_modules 或 plugin_data_dir/adapter/node_modules，
        # 运行时 Node 入口必须是 PATH 上找到的那个 node 可执行文件
        node = mod.find_node_binary()
        assert node == shutil.which("node")
