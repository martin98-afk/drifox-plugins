"""目标的唯一写入点。用户命令、模型工具和计量使用同一会话事务。"""

from html import escape
import json
import logging
import re
import sqlite3
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

log = logging.getLogger(__name__)
_lock = threading.RLock()


def directory():
    from drifox_zero.sdk import caps_for

    getter = caps_for("storage.data_dir", "goal", surface="tool")
    base = getter() if callable(getter) else getter
    if not base:
        raise ValueError("插件数据目录不可用")
    return Path(base) / "plugin_data" / "goal"


def _legacy(root, sid):
    key = "".join(c if c.isalnum() or c in "._-" else "_" for c in sid)[:120]
    path = root / (key + ".json")
    if not path.is_file():
        return {}
    old = json.loads(path.read_text(encoding="utf-8"))
    if old.get("session_id") != sid or old.get("status") == "cleared":
        return {}
    # 旧估算不能冒充服务商用量；旧任务需用户确认后才按新口径继续。
    return dict(
        session_id=sid,
        goal_id=uuid4().hex,
        objective=old["objective"],
        status="paused" if old["status"] == "active" else old["status"],
        token_budget=old.get("token_budget"),
        time_used_seconds=0,
        tokens_used=0,
        legacy_estimate=old.get("tokens_used", 0),
        turns=old.get("turns", 0),
        created_at=old["created_at"],
        epoch=uuid4().hex,
        reason="旧版目标，历史估算单列，恢复后重新计量",
    )


@contextmanager
def transaction(sid):
    if not sid or not sid.strip():
        raise ValueError("缺少会话 ID")
    root = directory()
    with _lock:
        root.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(root / "goals.sqlite3", timeout=2)
        try:
            with db:
                db.execute("BEGIN IMMEDIATE")
                db.execute(
                    "CREATE TABLE IF NOT EXISTS goals (session TEXT PRIMARY KEY, state TEXT NOT NULL)"
                )
                row = db.execute(
                    "SELECT state FROM goals WHERE session=?", (sid,)
                ).fetchone()
                state = json.loads(row[0]) if row else _legacy(root, sid)
                before = state.copy()
                yield state
                if before != state or (not row and before):
                    if state:
                        state["updated_at"] = time.time()
                    # 空记录阻止下次打开时重新导入已清除的旧 JSON。
                    db.execute(
                        "INSERT OR REPLACE INTO goals VALUES (?,?)",
                        (sid, json.dumps(state, ensure_ascii=False)),
                    )
        finally:
            db.close()


def read(sid):
    if not sid or not directory().exists():
        return {}
    with transaction(sid) as state:
        return state


def active_epoch(sid):
    try:
        if sid:
            state = read(sid)
            if state.get("status") == "active":
                return state["epoch"]
    except Exception:
        log.exception("读取目标失败")
    return None


def _budget(value):
    if type(value) is not int or not 0 < value < 2**63:
        raise ValueError("预算必须是正整数")
    return value


def _parse_limit(text):
    """支持常用千分位格式，禁止错误分组或小数被悄悄放大。"""
    value = text.strip().replace("，", ",")
    if not re.fullmatch(r"(?:[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+(?:_[0-9]+)+)", value):
        raise ValueError("总预算须为正整数，例如 50000 或 50,000")
    digits = value.replace(",", "").replace("_", "").lstrip("0")
    if len(digits) > 19:
        raise ValueError("预算过大，请输入小于 2^63 的正整数")
    return _budget(int(digits or "0"))


def _create(state, sid, objective, budget):
    if state and state["status"] != "complete":
        raise ValueError("已有未完成目标，请先 /goal 查看或 /goal clear 清除")
    if not isinstance(objective, str) or not objective.strip():
        raise ValueError("目标不能为空")
    if budget is not None:
        _budget(budget)
    state.clear()
    state.update(
        session_id=sid,
        goal_id=uuid4().hex,
        epoch=uuid4().hex,
        objective=objective.strip(),
        status="active",
        token_budget=budget,
        time_used_seconds=0,
        tokens_used=0,
        turns=0,
        created_at=time.time(),
        empty=0,
    )


def command(sid, args):
    text = args.strip()
    with transaction(sid) as state:
        if not text:
            return state, False
        if text == "clear":
            state.clear()
            return state, False
        parts = text.split(None, 1)
        verb, arg = parts[0], parts[1] if len(parts) == 2 else ""
        if verb in ("pause", "clear") and arg:
            raise ValueError(f"用法：/goal {verb}（无需附加参数）")
        if verb == "edit":
            if not arg.strip() or not state or state["status"] == "complete":
                raise ValueError("用法：/goal edit 新目标原文，需要未完成目标")
            state.update(
                objective=arg.strip(),
                revision=state.get("revision", 0) + 1,
                empty=0,
                failures=0,
            )
            state.pop("ticket", None)
            return state, state["status"] == "active"
        if text == "pause" or verb in ("resume", "budget"):
            if not state or state["status"] == "complete":
                raise ValueError("没有可操作的未完成目标")
            if text == "pause":
                if state["status"] != "active":
                    raise ValueError("目标不在运行中")
                state.update(status="paused", reason="用户暂停")
                return state, False
            if verb == "budget" or arg:
                arg = arg.strip()
                limit = None if arg == "none" else _parse_limit(arg)
                if (
                    verb == "resume"
                    and limit is not None
                    and limit <= state["tokens_used"]
                ):
                    raise ValueError(f"新总预算必须大于已用量 {state['tokens_used']}，请调整后重试")
                state["token_budget"] = limit
                if verb == "budget":
                    if (
                        state["status"] == "active"
                        and limit
                        and state["tokens_used"] >= limit
                    ):
                        _limit(state)
                    state.pop("ticket", None)
                    return state, False
            if state["status"] == "active":
                return state, True
            if state["token_budget"] and state["tokens_used"] >= state["token_budget"]:
                raise ValueError(
                    "预算已耗尽，请用 /goal resume 新总预算 或 /goal resume none"
                )
            state.update(
                status="active",
                epoch=uuid4().hex,
                empty=0,
                failures=0,
                reason="",
                reported=False,
                limit_notified=False,
                ticket=None,
                turn_id=None,
            )
        else:
            match = re.fullmatch(r"--budget(?:\s*=\s*|\s+)(\S+)\s+(.+)", text, re.S)
            if (verb == "--budget" or text.startswith("--budget=")) and not match:
                raise ValueError("用法：/goal --budget=正整数 目标")
            _create(
                state,
                sid,
                match[2] if match else text,
                _parse_limit(match[1]) if match else None,
            )
        return state, True


def goal_tool(local, sid, action, *, objective=None, token_budget=None, status=None):
    if (
        not local
        or local.get("child")
        or local.get("closed")
        or not sid
        or local.get("sid") != sid
    ):
        raise ValueError("仅主会话能使用目标工具")
    with transaction(sid) as state:
        if action == "get":
            if _owns(state, local) and state["status"] == "active":
                _tick(state, local)
            return state
        if action == "create":
            if local["epoch"] or (
                "turn_id" in local and _roots.get(sid) != local["turn_id"]
            ):
                raise ValueError("本轮已关联目标，不能覆盖")
            _create(state, sid, objective, token_budget)
            _bind(state, local)
        elif action == "update" and status in ("complete", "paused", "blocked"):
            if not _owns(state, local) or state["status"] not in (
                "active",
                "budget_limited",
            ):
                raise ValueError("目标已变化或已停止，拒绝旧轮次更新")
            _tick(state, local)
            if state["status"] == "budget_limited" and status != "complete":
                return state
            if local.get("revision", 0) != state.get("revision", 0):
                raise ValueError("目标已变化或已停止，拒绝旧轮次更新")
            state.update(status=status, reason="")
            local["settled"] = True
        else:
            raise ValueError("模型只可标记 complete、blocked 或用户要求的 paused")
        return state


def describe(state):
    if not state:
        return "当前会话没有目标。用 /goal 目标 建立。"
    used = state["tokens_used"]
    limit = state["token_budget"]
    budget = (
        f"{used}/{limit}，剩余 {max(0, limit - used)}" if limit else f"{used}，无上限"
    )
    note = state.get("reason", "")
    if state.get("missing_usage"):
        note += f"；{state['missing_usage']} 次请求未返回用量"
    if state["status"] in ("paused", "blocked", "usage_limited", "budget_limited"):
        if limit and used >= limit:
            note += f"\n恢复时总预算须大于 {used}。使用 /goal resume 新总预算"
        else:
            note += "\n确认可以继续后输入 /goal resume"
    if state.get("turns"):
        try:
            from drifox_zero.sdk import caps_for

            read = caps_for("service.fox-runtime:summary", plugin="goal", surface="ui")
            row = read(state["session_id"]) if callable(read) else None
            if row:
                note += (
                    f"\n本会话最近一次 Fox 运行 · {int(row['verified'])} 条核验回执"
                    f" · {int(row['missing'])} 类待核验 · {int(row['corrections'])} 次纠正事件"
                )
        except Exception:
            pass
    return f"{state['status']} · 续跑 {state['turns']} 轮 · {state.get('time_used_seconds', 0)} 秒 · token {budget}\n{state['objective']}\n{note}".strip()


def usage_delta(usage, stats=None):
    if not usage:
        return None
    data = usage if isinstance(usage, dict) else vars(usage)
    prompt = data.get("prompt_tokens", data.get("input_tokens"))
    output = data.get("completion_tokens", data.get("output_tokens"))
    if prompt is None and output is None:
        return None
    prompt = int(prompt or 0)
    details = (
        data.get("prompt_tokens_details") or data.get("input_tokens_details") or {}
    )
    if not isinstance(details, dict):
        details = vars(details)
    cached = details.get(
        "cached_tokens",
        data.get(
            "cached_input_tokens",
            data.get("cache_read_tokens", data.get("prompt_cache_hit_tokens", 0)),
        ),
    )
    if (
        stats
        and stats.prompt_tokens == prompt
        and (stats.cache_read_tokens or not stats.input_includes_cache)
    ):
        uncached = stats.uncached_input_tokens
    elif data.get("input_includes_cache") is False or "cache_read_input_tokens" in data:
        uncached = prompt + int(data.get("cache_creation_input_tokens") or 0)
    else:
        uncached = prompt - int(cached or 0)
    return max(0, uncached) + max(0, int(output or 0))


# 会话内存只保存活跃 worker 身份；重载后不恢复旧请求和进程时钟。
_roots = {}


def on_plugin_unload():
    with _lock:
        _roots.clear()


def _bind(state, local):
    local.update(
        epoch=state["epoch"],
        goal_id=state["goal_id"],
        revision=state.get("revision", 0),
        clock=time.monotonic(),
    )
    if not local.get("child"):
        state.update(turn_id=local.get("turn_id"), ticket=None)


def _owns(state, local):
    return bool(
        state
        and local.get("epoch") == state["epoch"]
        and local.get("goal_id", state["goal_id"]) == state["goal_id"]
        and (local.get("child") or local.get("turn_id") == state.get("turn_id"))
    )


def _tick(state, local):
    if local.get("child") or "clock" not in local or local.get("settled"):
        return
    delta = max(0, int(time.monotonic() - local["clock"]))
    local["clock"] += delta
    state["time_used_seconds"] = state.get("time_used_seconds", 0) + delta


def _limit(state):
    state.update(
        status="budget_limited",
        reason="预算已用完，/goal resume 新总预算 可恢复",
        ticket=None,
    )


def _account(state, usage, stats):
    delta = usage_delta(usage, stats)
    if delta is None:
        state["missing_usage"] = state.get("missing_usage", 0) + 1
    else:
        state["tokens_used"] += delta
    if state["token_budget"] and state["tokens_used"] >= state["token_budget"]:
        _limit(state)
        return True
    return False


def charge(sid, epoch, usage, stats=None):
    with transaction(sid) as state:
        if not epoch or state.get("epoch") != epoch or state["status"] != "active":
            return False
        return _account(state, usage, stats)


def _finish(state, error, empty, failed=False):
    state["empty"] = state.get("empty", 0) + 1 if empty else 0
    state["failures"] = state.get("failures", 0) + 1 if failed else 0
    if error is not None:
        limited = re.search(
            "usage_limit|insufficient_quota|quota exceeded|usage limit|配额不足|额度耗尽|用量上限",
            str(error),
            re.I,
        )
        state.update(
            status="usage_limited" if limited else "blocked",
            reason="服务商额度受限" if limited else "本轮执行失败",
        )
    elif state["empty"] >= 3 or state["failures"] >= 3:
        state.update(
            status="blocked", reason="连续空响应" if empty else "连续无法执行命令"
        )


def finish(sid, epoch, *, error=None, empty=False):
    with transaction(sid) as state:
        if epoch and state.get("epoch") == epoch and state["status"] == "active":
            _finish(state, error, empty)


def render(state, name):
    template = Path(__file__).with_name(name + ".md").read_text(encoding="utf8")
    budget = state["token_budget"]
    values = dict(
        objective=escape(state["objective"], quote=False),
        time_used_seconds=state.get("time_used_seconds", 0),
        tokens_used=state["tokens_used"],
        token_budget=budget or "none",
        remaining_tokens=max(0, budget - state["tokens_used"])
        if budget
        else "unbounded",
    )
    # 一次替换，目标文本中的模板表达式绝不二次解释。
    return re.sub(r"{{ (\w+) }}", lambda m: str(values[m[1]]), template)


def response(state, complete=False):
    goal = None
    remaining = report = None
    if state:
        budget = state["token_budget"]
        if budget:
            remaining = max(0, budget - state["tokens_used"])
        goal = dict(
            threadId=state["session_id"],
            objective=state["objective"],
            status=state["status"],
            tokenBudget=budget,
            tokensUsed=state["tokens_used"],
            timeUsedSeconds=state.get("time_used_seconds", 0),
            createdAt=int(state["created_at"]),
            updatedAt=int(state["updated_at"]),
        )
        if complete and (budget or goal["timeUsedSeconds"]):
            report = "按返回字段汇报目标最终用量，设置预算时报告已用与总量，耗时大于零时报告耗时。"
    return dict(goal=goal, remainingTokens=remaining, completionBudgetReport=report)


def _key(state):
    return (
        state["goal_id"],
        state["epoch"],
        state["turns"],
        state.get("revision", 0),
        state.get("turn_id"),
        state["token_budget"],
    )


def _turn(event, ctx, state):
    sid = ctx["session_id"]
    local = ctx["local"]
    if event == "start":
        child = ctx.get("child", False)
        key = ctx.get("key")
        if key is not None and (
            state.get("status") != "active" or state.get("ticket") != list(key)
        ):
            return {"stop": "内部请求已过期"}
        local.update(
            sid=sid,
            epoch=None,
            child=child,
            turn_id=ctx.get("turn_id") or uuid4().hex,
            automatic=key is not None,
        )
        if not child:
            _roots[sid] = local["turn_id"]
        if state.get("status") == "active":
            _bind(state, local)
        return
    if local.get("closed"):
        return
    if event in ("finish", "abort"):
        local["closed"] = True
        if _roots.get(sid) == local.get("turn_id"):
            _roots.pop(sid, None)
        if local["child"] or not _owns(state, local) or state["status"] != "active":
            return
        _tick(state, local)
        empty = (
            local["automatic"]
            and not local.get("activity")
            and (ctx.get("empty") or ctx.get("reason") == "interrupted")
        )
        _finish(
            state,
            ctx.get("error"),
            empty,
            local.get("failed") and not local.get("success"),
        )
        return
    if not local.get("epoch") or local.get("settled"):
        return
    if not _owns(state, local) or state["status"] not in ("active", "budget_limited"):
        return (
            {"stop": "当前目标已停止或更换。"}
            if local["automatic"] or local["child"]
            else None
        )
    if event == "tool":
        local["activity"] = True
        if ctx.get("success"):
            local["success"] = True
        elif ctx.get("handler_failed") and ctx.get("name") in ("bash", "powershell"):
            local["failed"] = True
        return
    if event == "usage" and state["status"] == "active":
        seq = ctx.get("sequence", local.get("sequence", 0) + 1)
        if seq <= local.get("sequence", 0):
            return
        _tick(state, local)
        _account(state, ctx.get("usage"), ctx.get("stats"))
        local["sequence"] = seq
    if state["status"] == "budget_limited":
        if (
            not local["child"]
            and not state.get("reported")
            and event in ("usage", "before_request")
            and (ctx.get("has_tools") or event == "before_request")
        ):
            state["reported"] = True
            return {
                "steer": render(state, "budget_limit"),
                "allowed_tools": ["update_goal", "get_goal"],
            }
        return {"stop": "目标预算已耗尽。"}
    if not local["child"] and local["revision"] != state.get("revision", 0):
        local["revision"] = state["revision"]
        return {"steer": render(state, "objective_updated")}


def session_event(event, ctx):
    sid = ctx["session_id"]
    if event == "command":
        try:
            state, wake = command(sid, ctx["args"])
            text = "目标已清除" if ctx["args"].strip() == "clear" else describe(state)
            return dict(handled=True, wake=wake, notice=text)
        except (ValueError, OSError, sqlite3.Error) as exc:
            return dict(handled=True, notice=str(exc))
    if not sid:
        return
    with transaction(sid) as state:
        if "local" in ctx:
            return _turn(event, ctx, state)
        active = state.get("status") == "active"
        if event == "pending":
            if active and sid not in _roots:
                return {"key": _key(state)}
            if state.get("status") in (
                "blocked",
                "budget_limited",
                "usage_limited",
            ) and not state.get("limit_notified"):
                state["limit_notified"] = True
                return {"notice": describe(state)}
        elif event == "validate":
            return {
                "valid": active
                and (
                    _key(state) == ctx["key"] or state.get("ticket") == list(ctx["key"])
                )
            }
        elif event == "idle" and active and _key(state) == ctx["key"]:
            state["turns"] += 1
            state["ticket"] = list(ctx["key"])
            return {
                "text": render(state, "continuation"),
                "untrusted": {"goal_objective": state["objective"]},
            }
        elif event == "rejected" and active and state.get("ticket") == list(ctx["key"]):
            state.pop("ticket")
            _finish(state, "无法启动续跑", False)
