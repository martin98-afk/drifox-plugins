# -*- coding: utf-8 -*-
"""goal 插件 — 续跑 hook

挂点与分工：
- ``PostToolUse`` / ``track``：累计 token 用量估算，不注入任何内容。
- ``Stop`` / ``hook``：本轮自然结束时决定「续跑」还是「放行」。
  - 目标 active 且未超预算 → 用 ``session.send(ephemeral=True)`` 排一轮，
    返回空串。返回空串是关键：宿主只在 Stop hook 有注入时才触发「单次续命」，
    这里要走的是「开新 turn」而不是复用单次续命（后者只能续一次）。
  - 预算/轮次耗尽 → 置 budget_limited，返回一段收尾提示，交给宿主那一次
    续命让模型自己报告停止原因。

状态文件格式与 tools/goal_tools.py 完全一致（两处各留一份读写实现，原因见
该文件头部注释）。

定向：hook 内 ``caps_for`` 没有调用上下文，host 会回落到「用户当前选中的窗口」，
因此 session.send 必须显式带 window_id，否则后台窗口的目标会把续跑发进前台窗口。
"""

import json
import time
from pathlib import Path
from typing import Any, Dict, Optional

# 同一会话两次续跑的最小间隔：Stop 在某些路径上可能连续触发，冷却防连发
_CONTINUE_COOLDOWN_S = 30.0

_STOP_HINT = (
    "【目标停止】当前目标已停止自动续跑：{reason}。\n"
    "现在只做一件事：向用户说明目标进行到哪一步、还剩什么、为什么停下，"
    "不要再发起新的工具调用。用户可用 /goal 查看状态，或 /goal resume 重新推进。"
)

def _now() -> float:
    return time.time()

def _session_key(session_id: str) -> str:
    sid = (session_id or "").strip()
    if not sid:
        return "default"
    return "".join(c if (c.isalnum() or c in "._-") else "_" for c in sid)[:120]

def _state_path(session_id: str) -> Optional[Path]:
    from app.plugins.sdk import caps_for

    getter = caps_for("storage.data_dir")
    if getter is None:
        return None
    try:
        base = getter() if callable(getter) else getter
    except Exception:
        return None
    if not base:
        return None
    return Path(str(base)) / "plugin_data" / "goal" / f"{_session_key(session_id)}.json"

def _load(session_id: str) -> Optional[Dict[str, Any]]:
    path = _state_path(session_id)
    if path is None or not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None
    return data if isinstance(data, dict) else None

def _save(session_id: str, state: Dict[str, Any]) -> bool:
    path = _state_path(session_id)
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

def _skip(context: Dict[str, Any]) -> bool:
    """子智能体与异常轮不参与：目标是会话级动作"""
    if str(context.get("current_role") or "") == "subagent":
        return True
    if context.get("is_subagent_call"):
        return True
    return not str(context.get("session_id") or "").strip()

def _accumulate_tokens(state: Dict[str, Any], token_count: int) -> None:
    """按上下文 token 增量累加（估算口径）；压缩导致回落时不倒扣"""
    if token_count <= 0:
        return
    last = int(state.get("last_token_count") or 0)
    if token_count > last:
        state["tokens_used"] = int(state.get("tokens_used") or 0) + (token_count - last)
    state["last_token_count"] = token_count

def _continue_prompt(state: Dict[str, Any]) -> str:
    objective = str(state.get("objective") or "")
    turns = int(state.get("turns") or 0)
    max_turns = int(state.get("max_turns") or 60)
    used = int(state.get("tokens_used") or 0)
    budget = state.get("token_budget")
    if budget:
        budget_lines = (
            f"- 累计 token（估算）：{used}\n"
            f"- token 预算：{int(budget)}\n"
            f"- 剩余预算：{max(0, int(budget) - used)}"
        )
    else:
        budget_lines = f"- 累计 token（估算）：{used}\n- token 预算：无上限"

    return (
        "<goal_continuation>\n"
        "继续推进当前线程目标。本轮的结束不等于目标的结束。\n\n"
        f"目标（原文，不得改写）：\n{objective}\n\n"
        f"进度：第 {turns}/{max_turns} 轮\n{budget_lines}\n\n"
        "进度判定（每轮先做）：\n"
        "- 把上一轮归类为「有进展 / 有效等待 / 无进展」。有进展必须改变过权威状态（文件、命令输出、"
        "测试结果、渲染产物）或产出改变下一步动作的新证据；复述计划、重复结论都不算。\n"
        "- 有效等待必须是在轮询一个此刻确认存在的进程、会话或句柄；一次观察超时不等于终止，"
        "重新轮询或改看其它权威状态，不要因为「看不到输出」就重启或放弃。\n"
        "- 无进展且同一阻塞仍在 → 说明阻塞，保持目标 active，去做下一个可推进的动作。\n\n"
        "保真：\n"
        "- 每轮都为「用户要的终态」推进，不为「最容易通过的最小改动」推进。\n"
        "- 不许把目标改写成更小、更安全、更容易测的版本。看起来有用但保留了另一个终态的改动算偏离。\n\n"
        "完成审计（判完成之前逐条做）：\n"
        "- 从目标与相关文件/规格里拆出具体要求，逐条找当前状态中的权威证据。\n"
        "- 证据不确定、间接、只是「与完成一致」→ 判未完成，继续做。\n"
        "- 不许用意图、部分进展、记忆里的旧结果当完成证明；测试绿也要先确认它覆盖了该需求。\n"
        "- 审计通过后调用 update_goal(status=\"complete\")。\n\n"
        "阻塞审计：\n"
        "- 第一次遇到阻塞不要调 blocked；同一阻塞连续 ≥3 轮、确实无法自行推进时才调用。\n"
        "- 任务难、慢、不确定、需要澄清，都不是 blocked 的理由。\n\n"
        "只在完成或阻塞审计通过后更新状态；用户明确要求暂停时才用 paused 并停下。\n"
        "</goal_continuation>"
    )

def track(event: str, context: dict) -> str:
    """PostToolUse：累计 token 估算，不注入内容"""
    context = context or {}
    if _skip(context):
        return ""
    sid = str(context.get("session_id") or "")
    state = _load(sid)
    if not state or str(state.get("status") or "") != "active":
        return ""
    try:
        token_count = int(context.get("token_count") or 0)
    except (TypeError, ValueError):
        return ""
    _accumulate_tokens(state, token_count)
    state["updated_at"] = _now()
    _save(sid, state)
    return ""

def hook(event: str, context: dict) -> str:
    """Stop：目标 active 时排下一轮；预算耗尽时收尾"""
    if event != "Stop":
        return ""
    context = context or {}
    if _skip(context):
        return ""
    # 取消/出错轮不续跑；用户主动打断就该停下
    if str(context.get("reason") or "completed") != "completed":
        return ""
    # 宿主单次续命轮不再叠加
    if context.get("stop_hook_active"):
        return ""

    sid = str(context.get("session_id") or "")
    state = _load(sid)
    if not state:
        return ""
    if str(state.get("status") or "") != "active":
        return ""

    try:
        _accumulate_tokens(state, int(context.get("token_count") or 0))
    except (TypeError, ValueError):
        pass

    now = _now()
    turns = int(state.get("turns") or 0)
    max_turns = int(state.get("max_turns") or 60)
    used = int(state.get("tokens_used") or 0)
    budget = state.get("token_budget")

    reason = ""
    if turns >= max_turns:
        reason = f"轮次已达上限 {max_turns}"
    elif budget and used >= int(budget):
        reason = f"token 预算耗尽（估算已用 {used} / {int(budget)}）"

    if reason:
        state["status"] = "budget_limited"
        state["updated_at"] = now
        history = state.get("status_history")
        if not isinstance(history, list):
            history = []
        history.append({"status": "budget_limited", "ts": now, "from": "active", "reason": reason})
        state["status_history"] = history[-20:]
        _save(sid, state)
        return _STOP_HINT.format(reason=reason)

    # 冷却：同一会话短时间内不重复排下一轮
    if now - float(state.get("last_continue_ts") or 0.0) < _CONTINUE_COOLDOWN_S:
        return ""

    wid = str(context.get("window_id") or "").strip()
    if not wid:
        return ""

    from app.plugins.sdk import caps_for

    send = caps_for("session.send")
    if send is None:
        return ""

    state["turns"] = turns + 1
    state["last_continue_ts"] = now
    state["updated_at"] = now
    if not _save(sid, state):
        return ""

    try:
        ok = send(_continue_prompt(state), ephemeral=True, window_id=wid)
    except Exception:
        ok = False
    if not ok:
        # 入队失败：撤回轮次与冷却，下一轮重试，避免静默停摆
        state["turns"] = turns
        state["last_continue_ts"] = 0.0
        _save(sid, state)
        return ""
    return ""
