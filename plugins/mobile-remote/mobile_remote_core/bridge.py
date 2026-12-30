# -*- coding: utf-8 -*-
"""宿主能力桥接层。

只经能力池（``caps_for``）访问宿主，不 import 任何 ``app.core`` / ``app.widgets``。
会话读写经设置组件的 Qt 调度器在宿主主线程执行。

实测约束（打包版宿主 v0.7.11，2026-12-08）：
- 后台线程 ``caps_for(cap_id, surface="ui")`` 全部可取，无需 ctx。
- ``conversation.activity`` 回调在 MainThread，回调内禁止阻塞。
- ``stream.subscribe`` 能绑定 backend 信号但收不到回调，事件源以 activity 为准。
"""

from __future__ import annotations

import json
import re
import uuid
from typing import Any, Dict, List

PLUGIN_NAME = "mobile-remote"

# 会话快照默认只带最后 N 条消息，避免长会话把手机端拖死
DEFAULT_TAIL = 60


def _cap(cap_id: str) -> Any:
    """取能力对象；未声明、未注册或解析失败一律返回 None。

    不做缓存：``caps_for`` 每次重新解析宿主窗口，窗口重建后不会拿到过期引用。
    """
    try:
        from drifox_zero.sdk import caps_for

        return caps_for(cap_id, plugin=PLUGIN_NAME, surface="ui")
    except Exception:  # noqa: BLE001
        return None


# ──────────────────── 窗口与会话 ────────────────────


def _session_titles() -> Dict[str, str]:
    lister = _cap("session.list")
    if not callable(lister):
        return {}
    try:
        rows = lister() or []
    except Exception:  # noqa: BLE001
        return {}
    return {
        str(r.get("session_id") or ""): str(r.get("title") or "")
        for r in rows if isinstance(r, dict) and r.get("session_id")
    }

def windows() -> List[Dict[str, Any]]:
    """可切换的会话列表（含状态与待决授权/提问 id）。

    单窗口并发会话下 sessions() 只列当前会话；活动表 states() 与 session.list()
    补齐切走后仍在后台输出及其余打开的会话，同一窗口内按 session_id 区分。
    """
    act = _cap("conversation.activity")
    if not act:
        return []
    try:
        rows = act["sessions"]() or []
    except Exception:  # noqa: BLE001
        return []
    out: List[Dict[str, Any]] = []
    seen = set()
    for row in rows:
        if not isinstance(row, dict):
            continue
        item = {
            "window_id": str(row.get("window_id") or ""),
            "session_id": str(row.get("session_id") or ""),
            "title": str(row.get("title") or ""),
            "state": str(row.get("state") or ""),
            "question_id": str(row.get("question_id") or ""),
            "permission_id": str(row.get("permission_id") or ""),
        }
        out.append(item)
        seen.add(item["session_id"])
    states = act.get("states")
    if callable(states):
        try:
            active = states() or {}
        except Exception:  # noqa: BLE001
            active = {}
        titles = _session_titles()
        for item in out:
            if active.get(item["session_id"]) in ("streaming", "question", "error"):
                item["state"] = active[item["session_id"]]
        window_id = out[0]["window_id"] if out else current_window().get("window_id", "")
        for sid, state in active.items():
            sid = str(sid or "")
            if not sid or sid in seen:
                continue
            out.append({
                "window_id": window_id,
                "session_id": sid,
                "title": titles.get(sid) or sid[:8],
                "state": {"streaming": "streaming", "question": "question", "error": "error"}.get(
                    str(state or ""), str(state or "")),
                "question_id": "",
                "permission_id": "",
            })
            seen.add(sid)
        for sid, title in titles.items():
            if not sid or sid in seen:
                continue
            out.append({
                "window_id": window_id,
                "session_id": sid,
                "title": title or sid[:8],
                "state": "idle",
                "question_id": "",
                "permission_id": "",
            })
            seen.add(sid)
    return out


def current_window() -> Dict[str, str]:
    """只取窗口、会话与项目标识，宿主对象留在能力池内。"""
    cur = _cap("window.current")
    try:
        snap = cur() if cur else None
    except Exception:  # noqa: BLE001
        snap = None
    if isinstance(snap, dict):
        return {key: str(snap.get(key) or "") for key in ("window_id", "session_id", "project")}
    return {}


def active_window_id() -> str:
    return current_window().get("window_id", "")


def _reader():
    """只借用已连接的窗口，不创建运行时、不切换电脑上的会话。"""
    active = _cap("window.active")
    if not callable(active) or not _cap("session.read"):
        return None
    try:
        return getattr(active(), "backend", None)
    except (AttributeError, RuntimeError):
        return None


def runtime_states(rows, chosen):
    """活动表不区分提问与授权。按会话核对真实挂起类型，不对外返回原始事件。"""
    backend = _reader()
    read = getattr(backend, "session_snapshot", None)
    if not callable(read):
        return
    for row in rows:
        sid = row["session_id"]
        if sid != chosen and row.get("state") in ("", "idle") and not (row["permission_id"] or row["question_id"]):
            continue
        try:
            snap = read(sid) or {}
        except Exception:
            continue
        if snap.get("session_id") != sid:
            continue
        pending = snap.get("pending") or {}
        kind = pending.get("type")
        cid = str(pending.get("call_id") or "")
        if snap.get("queued"):
            row["queued"] = snap["queued"]
        if snap.get("running"):
            row["request_id"] = str(snap.get("request_id") or "")
            if row.get("state") not in ("thinking", "tool_running", "question"):
                row["state"] = "streaming"
        if cid and kind in ("permission_requested", "question_requested"):
            row["state"] = "question"
            row["permission_id"] = cid if kind == "permission_requested" else ""
            row["question_id"] = cid if kind == "question_requested" else ""


def live_text(session_ids):
    """新版窗口通过 active_view 投影在途正文，旧版后端可读各会话前端快照。"""
    backend = _reader()
    if not backend or not _cap("stream.subscribe"):
        return {}
    read = getattr(backend, "active_view", None)
    if not callable(read):
        try:
            read = backend.bind_service().frontend_snapshot
        except (AttributeError, RuntimeError):
            return {}
    output = {}
    for sid in session_ids:
        try:
            snap = read(sid) or {}
        except Exception:
            # 未聚焦的会话可能无权借阅，仍然可以同步持久化消息。
            continue
        if snap.get("session_id") != sid or not snap.get("running"):
            continue
        text = str((snap.get("stream") or {}).get("text") or "")
        output[sid] = (str(snap.get("request_id") or sid), text)
    return output


def history_projects(session_ids: set[str]) -> Dict[str, str]:
    """为未聚焦的窗口查已保存会话的项目，只读取历史索引。"""
    hist = _cap("session.history")
    try:
        rows = hist["list"](None) if hist else []
        return {r["session_id"]: str(r.get("project") or "") for r in rows
                if isinstance(r, dict) and r.get("session_id") in session_ids}
    except Exception:  # noqa: BLE001
        return {}


_HOOK_BLOCK = re.compile(r"<system-reminder>\s*<([a-z0-9-]+-hook)>.*?</\1>\s*</system-reminder>", re.DOTALL)


def _visible_message(message: Any) -> bool:
    """与桌面一致，独立用户轮次和普通任务邮件保留，内部 hook 通知隐藏。"""
    if not isinstance(message, dict):
        return True
    if message.get("role") == "user" and isinstance(message.get("_turn_id"), str) and message["_turn_id"]:
        return True
    event = message.get("_hook_event")
    if event == "MobileSteer" and message.get("role") == "user":
        return True
    if event and event != "TeamMail":
        return False
    content = message.get("content")
    if isinstance(content, list):
        texts = (b.get("text") for b in content if isinstance(b, dict) and b.get("type") == "text")
    else:
        texts = (content,)
    for text in texts:
        if isinstance(text, str) and "<" in text:
            if "<team-mail-hook>" in text.lower() or (not event and _HOOK_BLOCK.search(text)):
                return False
    return True


def snapshot(window_id: str = "", tail: int = DEFAULT_TAIL, before: int | None = None,
             session_id: str = "") -> Dict[str, Any]:
    """会话快照：消息列表按 tail 截断，保留 total/offset 供前端对齐。

    单窗口并发会话下按 session_id 定向读目标会话（含后台会话）；session_id 为空时
    读窗口当前会话。``session.read`` 定向失败时回退 ``session.history`` 持久化记录。
    """
    empty = {"session_id": "", "name": "", "total": 0, "offset": 0, "messages": []}
    read = _cap("session.read")
    snap: Any = None
    if read:
        try:
            if session_id:
                try:
                    snap = read(window_id, session_id) if window_id else read("", session_id)
                except TypeError:
                    snap = read(window_id) if window_id else read()
            else:
                snap = read(window_id) if window_id else read()
        except Exception:  # noqa: BLE001
            snap = None
    if session_id and isinstance(snap, dict) and snap.get("session_id") != session_id:
        snap = None
    if not isinstance(snap, dict) or not str(snap.get("session_id") or ""):
        fallback = _snapshot_from_history(session_id or _window_session_id(window_id))
        if fallback:
            snap = fallback
    if not isinstance(snap, dict):
        return empty

    raw = [m for m in (snap.get("messages") or []) if _visible_message(m)]
    total = len(raw)
    limit = tail if tail and tail > 0 else total
    end = total if before is None else min(total, max(0, before))
    offset = max(0, end - limit)
    sliced = raw[offset:end]
    return {
        "session_id": str(snap.get("session_id") or ""),
        "name": str(snap.get("name") or ""),
        "project": str(snap.get("project") or ""),
        "total": total,
        "offset": offset,
        "messages": [_normalize_message(m, offset + i) for i, m in enumerate(sliced)],
    }


def _window_session_id(window_id: str) -> str:
    for row in windows():
        if row["window_id"] == window_id:
            return row["session_id"]
    return ""


def _snapshot_from_history(session_id: str) -> Dict[str, Any]:
    """按会话 id 读持久化记录（``session.read`` 定向失败时的回退）。"""
    if not session_id:
        return {}
    hist = _cap("session.history")
    if not hist:
        return {}
    try:
        record = hist["session"](session_id)
    except Exception:  # noqa: BLE001
        return {}
    if not isinstance(record, dict):
        return {}
    return {
        "session_id": session_id,
        "name": str(record.get("title") or record.get("name") or ""),
        "project": str(record.get("project") or ""),
        "messages": list(record.get("messages") or []),
    }


def model_choices(window_id: str, session_id: str, provider: str) -> Dict[str, Any]:
    """只返回聊天模型的显示字段；非当前桌面窗口不猜测当前模型。"""
    if not session_id or _window_session_id(window_id) != session_id:
        return {"ok": False, "error": "窗口已切换会话，请重新打开模型选择器"}
    providers_fn = _cap("provider.list")
    models_fn = _cap("model.enumerate")
    if not providers_fn or not models_fn or not _cap("model.set"):
        return {"ok": False, "error": "宿主未提供模型切换能力，请在桌面会话中选择模型"}
    rows = [p for p in providers_fn() if p.get("id") and p.get("capability_type", "chat") == "chat"]
    providers = [{"id": p["id"], "label": p.get("display_name") or p["id"]} for p in rows]
    active = window_id == active_window_id()
    current = next((p["id"] for p in rows if active and p.get("is_current")), "")
    if provider and not any(p["id"] == provider for p in rows):
        return {"ok": False, "error": "服务商已不可用，请重新打开模型选择器"}
    selected = provider or current or (providers[0]["id"] if providers else "")
    models = models_fn(selected) if selected else []
    return {
        "ok": True, "providers": providers, "provider": selected,
        "models": [m["name"] for m in models if m.get("name")],
        "current": next((m["name"] for m in models if m.get("name") and m.get("is_current")
                         and current == selected), ""),
    }


def change_model(window_id: str, session_id: str, provider: str, model: str) -> Dict[str, Any]:
    choices = model_choices(window_id, session_id, provider)
    if not choices["ok"]:
        return choices
    if not provider or model not in choices["models"]:
        return {"ok": False, "error": "请选择该服务商下可用的聊天模型"}
    result = _cap("model.set")(model=model, config_id=provider, window_id=window_id)
    if not result or not result.get("ok"):
        return {"ok": False, "error": "桌面无法为该窗口切换模型，请确认窗口仍在标签栏中"}
    return {"ok": True, "model": result["model"]}


def projects() -> List[str]:
    hist = _cap("session.history")
    return list(hist["projects"]()) if hist and hist.get("projects") else []


def history_page(project: str, search: str, offset: int) -> Dict[str, Any]:
    """按项目和标题筛选元数据，再分页；保留宿主的最近使用顺序。"""
    hist = _cap("session.history")
    if not hist:
        raise RuntimeError("桌面历史服务尚未就绪")
    rows = hist["list"](project or None) or []
    search = search.strip().casefold()
    rows = [r for r in rows if isinstance(r, dict) and r.get("session_id")
            and search in str(r.get("title") or r.get("name") or "").casefold()]
    page = rows[offset:offset + 30]
    out: List[Dict[str, Any]] = []
    for row in page:
        out.append(
            {
                "session_id": str(row.get("session_id") or ""),
                "title": str(row.get("title") or row.get("name") or ""),
                "updated_at": row.get("updated_at") or row.get("last_time") or row.get("timestamp") or "",
                "project": str(row.get("project") or ""),
            }
        )
    return {"sessions": out, "more": offset + len(page) < len(rows)}


# ──────────────────── 对话动作 ────────────────────


def send(window_id: str, session_id: str, text: str, attachments: List[str] | None = None) -> bool:
    """发消息驱动一轮对话。必须带 window_id + expected_session_id 定向。"""
    fn = _cap("session.send")
    if not fn or not (str(text or "").strip() or attachments):
        return False
    try:
        return bool(
            fn(
                text,
                mode="queue",
                window_id=window_id,
                expected_session_id=session_id,
                **({"attachments": attachments} if attachments else {}),
            )
        )
    except Exception:  # noqa: BLE001
        return False


def steer(window_id: str, session_id: str, text: str, request_id: str = "") -> bool:
    """只投递给仍在处理的指定会话，不降级到当前窗口或自动开启下一轮。"""
    send_fn = _cap("session.send")
    if not send_fn or not text.strip():
        return False
    row = next((r for r in windows() if r["window_id"] == window_id and r["session_id"] == session_id), None)
    if not row:
        return False
    runtime_states([row], session_id)
    if request_id and row.get("request_id") != request_id:
        return False
    if row["state"] not in ("streaming", "thinking", "tool_running"):
        return False
    if row["permission_id"] or row["question_id"]:
        return False
    try:
        return bool(send_fn(text, mode="hook", hook_event="MobileSteer", event_id="mobile-" + uuid.uuid4().hex,
                            window_id=window_id, expected_session_id=session_id))
    except Exception:
        return False


def interrupt(window_id: str, session_id: str) -> bool:
    """停止当前流式输出。"""
    fn = _cap("session.interrupt")
    if not fn:
        return False
    try:
        return bool(fn(window_id=window_id, expected_session_id=session_id))
    except Exception:  # noqa: BLE001
        return False


def new_session(window_id: str, session_id: str, title: str = "") -> bool:
    """在指定窗口新建空会话。"""
    fn = _cap("session.new")
    if not fn:
        return False
    try:
        return bool(fn(title, window_id=window_id, expected_session_id=session_id))
    except Exception:  # noqa: BLE001
        return False


def new_project_session(window_id: str, session_id: str, project: str) -> bool:
    """切换项目由宿主创建新会话，先确认操作目标仍为手机看到的窗口。"""
    if project not in projects() or _window_session_id(window_id) != session_id:
        return False
    if window_id != active_window_id():
        focus = _cap("session.focus")
        if not focus or not focus(window_id, session_id):
            return False
    if window_id != active_window_id():
        return False
    manage = _cap("project.write")
    return bool(manage and manage["switch"](project))


def select_session(window_id: str, session_id: str) -> bool:
    """优先聚焦已打开的会话，历史记录由宿主恢复到新标签。"""
    if not window_id or not session_id:
        return False
    focus = _cap("session.focus")
    if focus:
        return bool(focus(window_id, session_id, reopen=True))
    if window_id != active_window_id():
        return False
    manage = _cap("session.manage")
    if not manage:
        return False
    try:
        return bool(manage["select"](session_id))
    except Exception:  # noqa: BLE001
        return False


# ──────────────────── 授权与提问卡 ────────────────────


def permission_snapshot(window_id: str, session_id: str, call_id: str) -> Dict[str, Any]:
    ctrl = _cap("permission.control")
    if not ctrl or not call_id:
        return {}
    try:
        return dict(ctrl["snapshot"](window_id, session_id, call_id) or {})
    except Exception:  # noqa: BLE001
        return {}


def _pending_matches(window_id, session_id, call_id, field, request_id):
    """在 Qt 线程提交前再次核对目标，过期按钮不操作后续请求。"""
    if not call_id:
        return False
    row = next((r for r in windows() if r["window_id"] == window_id and r["session_id"] == session_id), None)
    if not row:
        return False
    runtime_states([row], session_id)
    if request_id and request_id != row.get("request_id"):
        return False
    if field == "question_id" and not row[field]:
        row[field] = question_snapshot(window_id, session_id).get("tool_call_id")
    return row[field] == call_id


def permission_answer(window_id: str, session_id: str, call_id: str, decision: str, request_id: str = "") -> bool:
    """代用户提交工具授权决定（allow / deny）。"""
    ctrl = _cap("permission.control")
    if not ctrl or decision not in ("allow", "deny"):
        return False
    try:
        if not _pending_matches(window_id, session_id, call_id, "permission_id", request_id):
            return False
        if not ctrl["snapshot"](window_id, session_id, call_id):
            return False
        return bool(ctrl["answer"](window_id, session_id, call_id, decision))
    except Exception:  # noqa: BLE001
        return False


def question_snapshot(window_id: str = "", session_id: str = "") -> Dict[str, Any]:
    ctrl = _cap("question.control")
    if not ctrl:
        return {}
    try:
        return dict(ctrl["snapshot"](window_id, session_id) or {})
    except Exception:  # noqa: BLE001
        return {}


def question_answer(window_id: str, session_id: str, call_id: str, text: str, request_id: str = "") -> bool:
    """代用户回答提问卡。"""
    ctrl = _cap("question.control")
    if not ctrl:
        return False
    try:
        if not _pending_matches(window_id, session_id, call_id, "question_id", request_id):
            return False
        snapshot = ctrl["snapshot"](window_id, session_id) or {}
        if not snapshot or str(snapshot.get("tool_call_id") or snapshot.get("call_id") or call_id) != call_id:
            return False
        return bool(
            ctrl["answer"](str(text or ""), window_id=window_id, session_id=session_id, call_id=call_id)
        )
    except Exception:  # noqa: BLE001
        return False


# ──────────────────── 事件订阅 ────────────────────


def subscribe_activity(callback):
    """订阅跨窗口对话活动。回调在 MainThread，禁止阻塞。"""
    act = _cap("conversation.activity")
    if not act:
        return False
    try:
        return act["subscribe"](callback)
    except Exception:  # noqa: BLE001
        return False


def activity_snapshot(limit: int = 20) -> List[Dict[str, Any]]:
    act = _cap("conversation.activity")
    if not act:
        return []
    try:
        return list(act["snapshot"](limit) or [])
    except Exception:  # noqa: BLE001
        return []


# ──────────────────── 消息规范化 ────────────────────


def _content_to_text(content: Any) -> str:
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: List[str] = []
        for block in content:
            if isinstance(block, str):
                parts.append(block)
            elif isinstance(block, dict):
                text = block.get("text") or block.get("content") or ""
                if isinstance(text, str) and text:
                    parts.append(text)
        return "\n".join(parts)
    if isinstance(content, dict):
        text = content.get("text") or content.get("content")
        return text if isinstance(text, str) else str(content)
    return str(content)


def _tool_calls(message: Dict[str, Any]) -> List[Dict[str, Any]]:
    raw = message.get("tool_calls")
    if not raw:
        params = message.get("params")
        if isinstance(params, dict):
            raw = params.get("tool_calls")
    out: List[Dict[str, Any]] = []
    for call in raw or []:
        if not isinstance(call, dict):
            continue
        fn = call.get("function") if isinstance(call.get("function"), dict) else {}
        args = fn.get("arguments") or call.get("arguments") or ""
        if not isinstance(args, str):
            args = json.dumps(args, ensure_ascii=False, default=str)
        out.append(
            {
                "id": str(call.get("id") or ""),
                "name": str(fn.get("name") or call.get("name") or ""),
                "arguments": args[:2000],
                "truncated": len(args) > 2000,
            }
        )
    return out


def _normalize_message(message: Any, index: int) -> Dict[str, Any]:
    if not isinstance(message, dict):
        return {"index": index, "role": "unknown", "content": str(message)[:4000]}
    return {
        "index": index,
        "role": str(message.get("role") or ""),
        "content": _content_to_text(message.get("content")),
        "name": str(message.get("name") or ""),
        "tool_call_id": str(message.get("tool_call_id") or ""),
        "tool_calls": _tool_calls(message),
        "ts_ms": message.get("ts_ms") or message.get("timestamp") or 0,
    }
