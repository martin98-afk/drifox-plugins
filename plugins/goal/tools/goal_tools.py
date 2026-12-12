"""工具与事件回调共享同一份插件运行时。"""

import importlib.util
import json
from pathlib import Path
from app.plugins.sdk import ToolResult

GROUP_GOAL = "目标与长任务"
_spec = importlib.util.spec_from_file_location(
    "goal_runtime", Path(__file__).resolve().parents[1] / "runtime.py"
)
runtime = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(runtime)


def _call(tool_ctx, action, **kwargs):
    try:
        state = runtime.goal_tool(
            tool_ctx.get("turn_local"), tool_ctx.get("session_id"), action, **kwargs
        )
        data = runtime.response(
            state, action == "update" and kwargs.get("status") == "complete"
        )
        text = json.dumps(data, ensure_ascii=False)
    except (ValueError, TypeError) as exc:
        return ToolResult(False, error=str(exc))
    if action == "create":
        text += "\n立即推进，逐项用当前证据核验后再标记完成。"
    return ToolResult(True, content=text, data=data)


def _create_impl(tool_ctx, **kwargs):
    return _call(tool_ctx, "create", **kwargs)


def _get_impl(tool_ctx, **kwargs):
    return _call(tool_ctx, "get")


def _update_impl(tool_ctx, **kwargs):
    return _call(tool_ctx, "update", **kwargs)


_CREATE_SCHEMA = {
    "type": "function",
    "function": {
        "name": "create_goal",
        "description": (
            "为用户建立长期目标，建立后每轮回答结束自动续跑，直到目标达成或判定阻塞。"
            "仅当用户明确要求设定目标时调用，不要从普通任务里自行推断目标。"
            "目标必须包含可验证的终点（测试通过、构建成功、页面渲染正确等），否则先向用户确认。"
            "当前会话已有未完成目标时会失败，此时改用 get_goal；请用户用 /goal 控制目标。"
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "objective": {
                    "type": "string",
                    "description": "目标的完整描述，含验收标准。保留用户原话里的约束与范围，不要改写得更小。",
                },
                "token_budget": {
                    "type": "integer",
                    "description": "可选的累计 token 预算（非缓存输入加输出）。仅在用户明确要求预算时填写。",
                },
            },
            "required": ["objective"],
        },
    },
}

_GET_SCHEMA = {
    "type": "function",
    "function": {
        "name": "get_goal",
        "description": (
            "读取当前会话的目标：目标原文、状态、轮次、已计量 token、剩余预算。"
            "不确定当前是否有目标、目标是否被截断、或需要向用户汇报进度时调用。"
        ),
        "parameters": {"type": "object", "properties": {}},
    },
}

_UPDATE_SCHEMA = {
    "type": "function",
    "function": {
        "name": "update_goal",
        "description": (
            "逐项完成证据审计后才可标记 complete，同一阻塞连续至少三轮且无法继续时标记 blocked，"
            "或用户明确要求暂停时标记 paused。恢复与清除仅由用户控制。"
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "status": {"type": "string", "enum": ["complete", "blocked", "paused"]}
            },
            "required": ["status"],
        },
    },
}


def register(registry):
    registry.register(
        "create_goal",
        _CREATE_SCHEMA,
        impl=_create_impl,
        danger="safe",
        icon="goal",
        cn_name="建立目标",
        group=GROUP_GOAL,
        description="建立长期目标并开启自动续跑",
        aliases=["目标", "设定目标", "set goal"],
        metadata={
            "no_prune": True,
            "session_commands": ["goal"],
            "session_event": runtime.session_event,
            "on_plugin_unload": runtime.on_plugin_unload,
        },
    )
    registry.register(
        "get_goal",
        _GET_SCHEMA,
        impl=_get_impl,
        danger="safe",
        icon="goal",
        cn_name="查看目标",
        group=GROUP_GOAL,
        description="读取当前目标状态与用量",
        aliases=["查看目标", "get goal"],
        metadata={
            "no_prune": True,
            "session_commands": ["goal"],
            "session_event": runtime.session_event,
            "on_plugin_unload": runtime.on_plugin_unload,
        },
    )
    registry.register(
        "update_goal",
        _UPDATE_SCHEMA,
        impl=_update_impl,
        danger="safe",
        icon="goal",
        cn_name="更新目标",
        group=GROUP_GOAL,
        description="更新目标状态（完成/阻塞/暂停）",
        aliases=["更新目标", "update goal"],
        metadata={
            "no_prune": True,
            "session_commands": ["goal"],
            "session_event": runtime.session_event,
            "on_plugin_unload": runtime.on_plugin_unload,
        },
    )
