# -*- coding: utf-8 -*-
"""AutoLoop 仅通过 engine.stack 注入执行栈，测试无需宿主内部模块。"""

import ast
import importlib.util
import sys
from pathlib import Path
from unittest.mock import MagicMock

import pytest

_PLUGIN_ROOT = Path(__file__).resolve().parent.parent / "plugins" / "autoloop"
if str(_PLUGIN_ROOT) not in sys.path:
    sys.path.insert(0, str(_PLUGIN_ROOT))

pytest.importorskip("PyQt5")


# ---- 顺序：先加载 adapter.py（worker.py 顶层导入依赖），再加载 worker.py ----
_ADAPTER_PATH = _PLUGIN_ROOT / "autoloop_core" / "adapter.py"
_WORKER_PATH = _PLUGIN_ROOT / "autoloop_core" / "worker.py"


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


adapter_module = _load("autoloop_core.adapter", _ADAPTER_PATH)
worker_module = _load("autoloop_core.worker", _WORKER_PATH)

AutoLoopWorker = worker_module.AutoLoopWorker
AutoLoopConversationAdapter = adapter_module.AutoLoopConversationAdapter


def _make_worker_bare():
    """仅填 configure() 必需字段；不走 Qt 信号。"""
    worker = AutoLoopWorker.__new__(AutoLoopWorker)
    worker._config = MagicMock()
    worker._model_config_getter = lambda: {}
    worker._tool_executor = MagicMock()
    worker._tools_schema = []
    worker._all_tools_schema = []
    worker._agent_system_prompt_getter = lambda _n: ""
    return worker


def test_worker_uses_injected_stack():
    """configure 传入 stack → ConversationCore/Executor 由 stack 产出（非 deep import）"""
    worker = _make_worker_bare()
    fake_core = MagicMock()
    fake_executor = MagicMock()
    config = MagicMock()
    create_config = MagicMock(return_value=config)
    filter_tools = MagicMock(return_value=[])

    class _Stack:
        @staticmethod
        def create_core(get_model_config=None, agent_manager=None, backend=None, session_manager=None):
            return fake_core

        @staticmethod
        def create_executor(core, config=None, tool_executor=None, agent_manager=None):
            assert config is create_config.return_value
            return fake_executor

        @staticmethod
        def create_config(**kwargs):
            return create_config(**kwargs)

        @staticmethod
        def filter_tools(tools, **kwargs):
            return filter_tools(tools, **kwargs)

    worker.configure(
        config=worker._config,
        model_config_getter=worker._model_config_getter,
        tool_executor=worker._tool_executor,
        tools_schema=[],
        agent_system_prompt_getter=worker._agent_system_prompt_getter,
        agent_manager=None,
        conversation_stack=_Stack(),
    )
    assert worker._conversation_core is fake_core
    assert worker._conversation_executor is fake_executor
    create_config.assert_called_once_with(permission_strategy="auto_allow")
    tools = [{"function": {"name": "question"}}]
    assert worker._filter_tools(tools) == []
    filter_tools.assert_called_once_with(tools, permission_strategy="auto_allow")


def test_worker_missing_stack_stops_before_execution():
    """缺少宿主能力时明确失败，禁止回退到私有模块或绕过工具权限。"""
    import pytest

    worker = _make_worker_bare()
    with pytest.raises(RuntimeError, match="engine.stack"):
        worker.configure(
            config=worker._config,
            model_config_getter=worker._model_config_getter,
            tool_executor=worker._tool_executor,
            tools_schema=[],
            agent_system_prompt_getter=worker._agent_system_prompt_getter,
            agent_manager=None,
        )
    worker._conversation_stack = None
    with pytest.raises(RuntimeError, match="交互工具"):
        worker._filter_tools([{"function": {"name": "question"}}])


def test_worker_imports_no_conversation_core_module():
    """worker 模块级不再 from app.core.conversation.core import（deep import 撤除守卫）"""
    src = _WORKER_PATH.read_text(encoding="utf-8")
    tree = ast.parse(src)
    leaked = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            lineno = getattr(node, "lineno", 0)
            # executor deep import 只允许在函数内（lineno > 100 表示 configure 内）
            if "app.core.conversation.core" in mod and lineno < 50:
                leaked.append(f"模块级 core import 残留: line={lineno} {mod}")
            if "app.core.conversation.executor" in mod and lineno < 100:
                leaked.append(f"executor 不应模块级导入: line={lineno} {mod}")
    assert not leaked, "残留: " + "; ".join(leaked)


def test_worker_imports_no_conversation_executor_module():
    """worker 模块级不再 from app.core.conversation import ConversationExecutor（deep import 撤除守卫）"""
    src = _WORKER_PATH.read_text(encoding="utf-8")
    tree = ast.parse(src)
    leaked = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            if mod == "app.core.conversation":
                names = [n.name for n in node.names]
                if "ConversationExecutor" in names:
                    leaked.append(f"模块级 ConversationExecutor 残留: line={getattr(node, 'lineno', 0)}")
    assert not leaked, "残留: " + "; ".join(leaked)


def test_adapter_uses_object_base_no_module_dep():
    """adapter 无非 TYPE_CHECKING 守卫的 app.core import（deep import 撤除守卫）"""
    src = _ADAPTER_PATH.read_text(encoding="utf-8")
    tree = ast.parse(src)

    # 找出所有 if TYPE_CHECKING 块的范围（end_lineno），不在范围内的 ImportFrom 视为泄漏
    type_checking_ranges = []
    for node in ast.walk(tree):
        if isinstance(node, ast.If):
            test = node.test
            if isinstance(test, ast.Name) and test.id == "TYPE_CHECKING":
                type_checking_ranges.append((node.lineno, node.end_lineno or node.lineno))

    def _in_guarded(lineno: int) -> bool:
        return any(start <= lineno <= end for start, end in type_checking_ranges)

    leaked = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            lineno = getattr(node, "lineno", 0)
            if mod.startswith("app.core") and not _in_guarded(lineno):
                leaked.append(f"非守卫内 app.core import 残留: line={lineno} {mod}")
    assert not leaked, "残留: " + "; ".join(leaked)


def test_adapter_constructible_without_base_class():
    """adapter 实例化不抛（基类 object，不调用 super(core, executor)）"""
    core = MagicMock()
    executor = MagicMock()
    adapter = AutoLoopConversationAdapter(core=core, executor=executor)
    assert adapter._core is core
    assert adapter._executor is executor
    assert adapter._worker_done_event is not None
