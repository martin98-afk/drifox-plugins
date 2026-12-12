# -*- coding: utf-8 -*-
"""goal 插件 — 目标状态存取与三个模型工具

状态落在 ``<app_data>/plugin_data/goal/<session_key>.json``，一个会话一个文件。
hooks 侧有同构的一份读写实现（hooks/goal_continue.py）：hook 文件由宿主以
「单文件 exec 成模块」的方式加载，跨文件 import 插件根模块不可靠，故两处各留
一份，格式约定见下方 _EMPTY 注释，改动必须两边同步。
"""

import json
import time
from pathlib import Path
from typing import Any, Dict, Optional

from app.plugins.sdk import ToolResult, caps_for

GROUP_GOAL = "目标与长任务"
MAX_OBJECTIVE_CHARS = 6000

# 未完成状态：create_goal 遇到它们直接拒绝（对齐 codex：未完成目标存在时报错）
_OPEN_STATUS = ("active", "paused", "blocked")
_STATUS_HELP = {
    "active": "恢复推进（仅在用户明确要求恢复暂停/阻塞的目标时使用）",
    "paused": "用户明确要求暂停",
    "complete": "目标已达成且无剩余工作（必须通过完成审计）",
    "blocked": "同一阻塞连续 ≥3 轮且无法自行推进",
    "cleared": "用户明确要求放弃目标",
}

def _now() -> float:
    return time.time()

def _session_key(session_id: str) -> str:
    """会话 id → 文件名安全键；缺失时用 default（单窗口单会话的兜底）"""
    sid = (session_id or "").strip()
    if not sid:
        return "default"
    return "".join(c if (c.isalnum() or c in "._-") else "_" for c in sid)[:120]

def _data_dir(tool_ctx: Optional[Dict] = None) -> Optional[Path]:
    """插件数据根：优先 tool_ctx.env.app_data_dir，回退 storage.data_dir 能力"""
    env_dir = ((tool_ctx or {}).get("env") or {}).get("app_data_dir")
    if env_dir:
        return Path(str(env_dir))
    getter = caps_for("storage.data_dir")
    if getter is None:
        return None
    try:
        base = getter() if callable(getter) else getter
    except Exception:
        return None
    return Path(str(base)) if base else None

def _state_path(tool_ctx: Optional[Dict], session_id: str) -> Optional[Path]:
    base = _data_dir(tool_ctx)
    if base is None:
        return None
    return base / "plugin_data" / "goal" / f"{_session_key(session_id)}.json"

def _load(tool_ctx: Optional[Dict], session_id: str) -> Optional[Dict[str, Any]]:
    path = _state_path(tool_ctx, session_id)
    if path is None or not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None
    return data if isinstance(data, dict) else None

def _save(tool_ctx: Optional[Dict], session_id: str, state: Dict[str, Any]) -> bool:
    path = _state_path(tool_ctx, session_id)
    if path is None:
        return False
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(path)
        return True
    except Exception:
        return False

def _fmt_duration(seconds: float) -> str:
    total = int(max(0.0, seconds))
    hours, rem = divmod(total, 3600)
    minutes, secs = divmod(rem, 60)
    if hours:
        return f"{hours} 小时 {minutes} 分"
    if minutes:
        return f"{minutes} 分 {secs} 秒"
    return f"{secs} 秒"

def _objective_brief(objective: str, limit: int = 160) -> str:
    text = " ".join((objective or "").split())
    return text if len(text) <= limit else text[:limit] + "…"

def _status_line(state: Dict[str, Any]) -> str:
    status = str(state.get("status") or "")
    turns = int(state.get("turns") or 0)
    max_turns = int(state.get("max_turns") or 0)
    used = int(state.get("tokens_used") or 0)
    budget = state.get("token_budget")
    budget_part = f" / 预算 {int(budget)}" if budget else " / 预算 无上限"
    created = float(state.get("created_at") or 0)
    running = _fmt_duration(_now() - created) if created else "?"
    return (
        f"状态：{status}；轮次：{turns}/{max_turns}；"
        f"累计 token（估算）：{used}{budget_part}；已运行 {running}"
    )

# ────────────────────────── 工具实现 ──────────────────────────

def _create_impl(tool_ctx, **kwargs):
    objective = str(kwargs.get("objective") or "").strip()
    if not objective:
        return ToolResult(False, error="objective 不能为空")
    if len(objective) > MAX_OBJECTIVE_CHARS:
        return ToolResult(False, error=f"objective 过长（{len(objective)} 字符，上限 {MAX_OBJECTIVE_CHARS}）")

    budget_raw = kwargs.get("token_budget")
    budget = None
    if budget_raw not in (None, "", 0):
        try:
            budget = int(budget_raw)
        except (TypeError, ValueError):
            return ToolResult(False, error="token_budget 必须是正整数或省略")
        if budget <= 0:
            return ToolResult(False, error="token_budget 必须大于 0；不设预算请省略该参数")

    max_turns_raw = kwargs.get("max_turns")
    try:
        max_turns = int(max_turns_raw) if max_turns_raw not in (None, "") else 60
    except (TypeError, ValueError):
        max_turns = 60
    max_turns = max(3, min(500, max_turns))

    sid = str((tool_ctx or {}).get("session_id") or "")
    old = _load(tool_ctx, sid)
    if old and str(old.get("status") or "") in _OPEN_STATUS:
        return ToolResult(
            False,
            error=(
                f"当前会话已有未完成目标（{old.get('status')}）：{_objective_brief(old.get('objective') or '')}\n"
                "先调用 get_goal 查看，或用 update_goal 关闭它，不要直接覆盖。"
            ),
        )

    now = _now()
    state = {
        "session_id": sid,
        "objective": objective,
        "status": "active",
        "token_budget": budget,
        "tokens_used": 0,
        "turns": 0,
        "max_turns": max_turns,
        "created_at": now,
        "updated_at": now,
        "last_token_count": 0,
        "last_continue_ts": 0.0,
        "status_history": [{"status": "active", "ts": now}],
    }
    if not _save(tool_ctx, sid, state):
        return ToolResult(False, error="目标状态写入失败（插件数据目录不可用）")

    budget_line = f"token 预算 {budget}" if budget else "无 token 预算"
    return ToolResult(
        True,
        content=(
            f"目标已创建并开始推进（{budget_line}，轮次上限 {max_turns}）。\n"
            f"目标：{_objective_brief(objective, 400)}\n\n"
            "从现在起每轮回答结束后系统会自动续跑，直到你调用 update_goal 置为 complete/blocked，"
            "或达到预算上限。不要在目标未达成时停下来等我确认。"
        ),
        data={"status": "active", "max_turns": max_turns, "token_budget": budget},
    )

def _get_impl(tool_ctx, **kwargs):
    sid = str((tool_ctx or {}).get("session_id") or "")
    state = _load(tool_ctx, sid)
    if not state:
        return ToolResult(True, content="当前会话没有目标。用户可用 /goal <目标> 建立。", data={"status": "none"})
    return ToolResult(
        True,
        content=(
            f"当前目标：{state.get('objective') or ''}\n"
            f"{_status_line(state)}\n"
            f"token 计量口径：上下文增量估算，非服务商账单值。"
        ),
        data=state,
    )

def _update_impl(tool_ctx, **kwargs):
    status = str(kwargs.get("status") or "").strip().lower()
    if status not in _STATUS_HELP:
        return ToolResult(False, error=f"status 必须是 {', '.join(_STATUS_HELP)} 之一")

    sid = str((tool_ctx or {}).get("session_id") or "")
    state = _load(tool_ctx, sid)
    if not state:
        return ToolResult(False, error="当前会话没有目标，无法更新状态")

    prev = str(state.get("status") or "")
    now = _now()
    state["status"] = status
    state["updated_at"] = now
    history = state.get("status_history")
    if not isinstance(history, list):
        history = []
    history.append({"status": status, "ts": now, "from": prev})
    state["status_history"] = history[-20:]
    # 恢复推进时清掉续跑冷却，避免刚恢复就被 30 秒冷却挡掉一轮
    if status == "active":
        state["last_continue_ts"] = 0.0
    if not _save(tool_ctx, sid, state):
        return ToolResult(False, error="目标状态写入失败（插件数据目录不可用）")

    if status == "active":
        content = "目标已恢复推进，本轮结束后会继续自动续跑。"
    elif status == "paused":
        content = "目标已暂停，不再自动续跑。需要继续时说 /goal resume。"
    elif status == "complete":
        used = int(state.get("tokens_used") or 0)
        turns = int(state.get("turns") or 0)
        content = f"目标已标记完成（{turns} 轮，累计 token 估算 {used}）。本轮结束后不再续跑。"
    elif status == "blocked":
        content = "目标已标记阻塞，不再自动续跑。解除后说 /goal resume 继续。"
    else:
        content = "目标已清除。"

    return ToolResult(True, content=content, data={"status": status, "from": prev})

# ────────────────────────── schema ──────────────────────────

_CREATE_SCHEMA = {
    "type": "function",
    "function": {
        "name": "create_goal",
        "description": (
            "为用户建立长期目标，建立后每轮回答结束自动续跑，直到目标达成或判定阻塞。"
            "仅当用户明确要求设定目标时调用，不要从普通任务里自行推断目标。"
            "目标必须包含可验证的终点（测试通过、构建成功、页面渲染正确等），否则先向用户确认。"
            "当前会话已有未完成目标时会失败，此时改用 get_goal / update_goal。"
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
                    "description": "可选的累计 token 预算（估算口径）。仅在用户明确要求预算时填写。",
                },
                "max_turns": {
                    "type": "integer",
                    "description": "可选的轮次上限，默认 60，范围 3-500。作为防止无限空转的硬闸。",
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
            "读取当前会话的目标：目标原文、状态、轮次、累计 token（估算）、剩余预算。"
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
            "更新目标状态：active / paused / complete / blocked / cleared。"
            "complete 只在目标真正达成且无剩余工作时使用，必须先完成逐条需求的证据审计；"
            "blocked 只在同一阻塞连续出现 ≥3 轮时使用；"
            "paused 与 cleared 只在用户明确要求时使用，不要自行暂停或放弃；"
            "active 用于用户要求恢复暂停/阻塞的目标。参数给错会被拒绝。"
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "status": {
                    "type": "string",
                    "enum": ["active", "paused", "complete", "blocked", "cleared"],
                    "description": (
                        "active=恢复推进；paused=用户要求暂停；"
                        "complete=已达成并通过完成审计；blocked=同一阻塞连续 ≥3 轮；"
                        "cleared=用户要求放弃目标"
                    ),
                }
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
        metadata={"no_prune": True},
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
        metadata={"no_prune": True},
    )
    registry.register(
        "update_goal",
        _UPDATE_SCHEMA,
        impl=_update_impl,
        danger="safe",
        icon="goal",
        cn_name="更新目标",
        group=GROUP_GOAL,
        description="更新目标状态（完成/阻塞/暂停/恢复/清除）",
        aliases=["更新目标", "update goal"],
        metadata={"no_prune": True},
    )
