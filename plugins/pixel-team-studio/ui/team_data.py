# -*- coding: utf-8 -*-
"""团队数据访问层 — TeamManager / 窗口实例 / 模板 / 上下文快照

通过公开 SDK 延迟获取宿主能力。
所有函数均带 try/except 兜底，保证 UI 在任何异常下不崩溃。
"""

from typing import Any, Dict, List

from loguru import logger


# ── 主窗口定位 ───────────────────────────────────────────


def _main_window():
    """获取第一个存活的主窗口实例（团队操作以它为准）"""
    try:
        from drifox_zero.sdk import alive_window_instances

        wins = alive_window_instances()
        for win in wins:
            if win is not None and not getattr(win, "_is_destroyed", False):
                return win
    except Exception as e:  # noqa: BLE001
        logger.debug(f"[pixel-team-studio] 定位主窗口失败: {e}")
    return None


def _find_window(window_id: str):
    """按 window_id 查找存活窗口实例"""
    try:
        from drifox_zero.sdk import alive_window_instances

        for win in alive_window_instances():
            if win is not None and getattr(win, "_window_id", "") == window_id:
                return win
    except Exception:  # noqa: BLE001
        pass
    return None


def _team_manager():
    from drifox_zero.sdk import TeamManager

    return TeamManager.get_instance()


# ── 团队列表 ─────────────────────────────────────────────


def get_teams() -> List[Dict[str, Any]]:
    """获取全部团队（按 run_id 分组）+ 未分组团队

    返回：[{run_id, label, members: [member dict], is_active}]
    """
    try:
        tm = _team_manager()
        teams = []
        active_run = tm.get_team_run_id()
        for rid in tm.get_team_run_ids():
            members = tm.get_members(run_id=rid)
            label = tm.get_team_label_by_run(rid) or rid[:8]
            teams.append(
                {
                    "run_id": rid,
                    "label": label,
                    "members": members,
                    "is_active": rid == active_run,
                }
            )
        # 未归属成员（无 run_id）
        ungrouped = tm.get_members(run_id="")
        if ungrouped:
            teams.append({"run_id": "", "label": "未分组", "members": ungrouped, "is_active": False})
        return teams
    except Exception as e:  # noqa: BLE001
        logger.debug(f"[pixel-team-studio] get_teams 失败: {e}")
        return []


def get_active_run_id() -> str:
    """当前激活团队 run_id"""
    try:
        return _team_manager().get_team_run_id()
    except Exception:  # noqa: BLE001
        return ""


def get_active_team() -> Dict[str, Any]:
    """当前激活团队 {run_id, label}；无激活团队返回 {}"""
    try:
        tm = _team_manager()
        rid = tm.get_team_run_id() or ""
        if not rid:
            return {}
        label = tm.get_team_label_by_run(rid) or rid[:8]
        return {"run_id": rid, "label": label}
    except Exception:  # noqa: BLE001
        return {}


def _activity_feed():
    """conversation.activity 能力面（旧宿主没有该能力时返回 None）。"""
    try:
        from drifox_zero.sdk import caps_for

        return caps_for("conversation.activity", plugin="pixel-team-studio", surface="ui")
    except Exception:  # noqa: BLE001
        return None

def switch_to_window(window_id: str) -> bool:
    """切到指定成员会话（单窗口下成员身份即 session_id，旧宿主回退按窗口切标签）。"""
    try:
        from drifox_zero.sdk import TabManagerWindow

        tmw = TabManagerWindow.get_instance()
        if tmw is not None:
            activate = getattr(tmw, "activate_session_window", None)
            if callable(activate) and activate(window_id):
                return True
    except Exception as e:  # noqa: BLE001
        logger.debug(f"[pixel-team-studio] 切换成员会话失败({window_id}): {e}")
    win = _find_window(window_id)
    if win is None:
        return False
    try:
        from drifox_zero.sdk import TabManagerWindow

        tmw = TabManagerWindow.get_instance()
        if tmw is None:
            return False
        idx = tmw._window_to_index.get(id(win), -1)
        if idx < 0:
            return False
        tmw._tab_panel.set_active_index(idx)
        return True
    except Exception as e:  # noqa: BLE001
        logger.debug(f"[pixel-team-studio] 切换窗口失败({window_id}): {e}")
        return False


def send_member_message(window_id: str, text: str) -> bool:
    """直接给成员会话发消息（不切当前会话，复用团队邮件链路）

    当前会话走 _on_send_clicked(preserve_input=True)；后台成员会话经统一服务
    send_to_session 定向派发，与主程序 _process_team_task 同款入口。
    """
    text = (text or "").strip()
    if not text:
        return False
    win = _main_window()
    if win is None:
        return False
    try:
        current = str(getattr(win, "_current_session_id", "") or "")
        if current and current != window_id:
            sender = getattr(getattr(win, "backend", None), "send_to_session", None)
            if callable(sender):
                return bool(sender(window_id, text, hook_event="TeamMail"))
            return False
        win._on_send_clicked(text, hook_event="TeamMail", preserve_input=True)
        return True
    except Exception as e:  # noqa: BLE001
        logger.exception(f"[pixel-team-studio] 发送消息失败({window_id}): {e}")
        return False


# ── 成员状态与上下文 ─────────────────────────────────────


def get_member_state(member: Dict[str, Any]) -> str:
    """成员工作状态：活动表（含后台会话）优先，其次窗口实时 AI 状态，最后团队 busy/idle"""
    wid = str(member.get("window_id", "") or "")
    feed = _activity_feed()
    if feed:
        try:
            states = feed.get("states")
            state = (states() or {}).get(wid) if callable(states) else None
            if state in ("streaming", "question", "error"):
                return state
            sessions = feed.get("sessions")
            for row in (sessions() if callable(sessions) else []) or []:
                if row.get("session_id") == wid and row.get("state") in (
                    "streaming", "thinking", "question", "error"
                ):
                    return row["state"]
        except Exception:  # noqa: BLE001
            pass
    win = _find_window(wid)
    if win is not None:
        ai = getattr(win, "_ai_state", "") or ""
        if ai in ("streaming", "thinking", "question", "error"):
            return ai
    try:
        return _team_manager().get_member_busy_status(wid)
    except Exception:  # noqa: BLE001
        return "idle"


def get_member_context(member: Dict[str, Any]) -> Dict[str, float]:
    """成员上下文负荷快照：{used, budget, percent}（按成员会话取，含后台会话）

    与主程序上下文圆环同源（backend.get_context_usage_snapshot），
    快照内部有 30s 工具 schema 缓存，5s 轮询开销可控。
    """
    wid = str(member.get("window_id", "") or "")
    win = _main_window()
    if win is None:
        return {"used": 0, "budget": 0, "percent": 0}
    try:
        backend = getattr(win, "backend", None)
        lookup = getattr(backend, "_session_by_id", None)
        session = lookup(wid) if callable(lookup) else None
        if session is None:
            session = win.session_manager.get_current_session()
            if session is None or str(getattr(session, "session_id", "") or "") != wid:
                return {"used": 0, "budget": 0, "percent": 0}
        getter = getattr(backend, "_session_model_config_getter", None)
        cfg = getter(wid)() if callable(getter) else win._get_current_model_config()
        snap = backend.get_context_usage_snapshot(session, cfg)
        return {
            "used": snap.get("used_tokens", 0) or 0,
            "budget": snap.get("budget_tokens", 0) or 0,
            "percent": snap.get("percent", 0) or 0,
        }
    except Exception as e:  # noqa: BLE001
        logger.debug(f"[pixel-team-studio] 上下文快照失败({wid}): {e}")
        return {"used": 0, "budget": 0, "percent": 0}


def get_member_task_count(member: Dict[str, Any]) -> int:
    """成员未完成任务数（pending/running 邮件）"""
    wid = member.get("window_id", "")
    try:
        return len(_team_manager().get_pending_tasks(wid)) + len(
            _team_manager().get_running_tasks(wid)
        )
    except Exception:  # noqa: BLE001
        return 0


# ── 智能体库 ─────────────────────────────────────────────


def list_agents() -> List[Dict[str, str]]:
    """所有可组建团队的 @智能体角色：[{name, description, mode}]"""
    try:
        from drifox_zero.sdk import caps_for

        am = caps_for("agent.read", plugin="pixel-team-studio", surface="ui")
        if am is None:
            return []
        agents = []
        for a in am.list_agents(include_hidden=False):
            if getattr(a, "mode", "subagent") in ("subagent", "all"):
                agents.append(
                    {
                        "name": a.name,
                        "description": getattr(a, "description", "") or "",
                        "mode": getattr(a, "mode", ""),
                    }
                )
        # 稳定排序：leader/plan/build 优先，其余按名
        priority = {"leader": 0, "plan": 1, "build": 2, "review": 3, "code-reviewer": 4, "explore": 5}
        agents.sort(key=lambda x: (priority.get(x["name"], 9), x["name"]))
        return agents
    except Exception as e:  # noqa: BLE001
        logger.debug(f"[pixel-team-studio] list_agents 失败: {e}")
        return []


# ── 团队模板 ─────────────────────────────────────────────


def list_templates() -> List[Dict[str, Any]]:
    """可用团队模板：[{name, description, agent_count, agent_names, source}]"""
    try:
        from drifox_zero.sdk import TemplateManager

        return TemplateManager.get_instance().list_templates()
    except Exception as e:  # noqa: BLE001
        logger.debug(f"[pixel-team-studio] list_templates 失败: {e}")
        return []


# ── 团队操作 ─────────────────────────────────────────────


def _spawn_members_keep_focus(win, agent_names: List[str], run_id: str, team_label: str, team_name: str) -> int:
    """调用主窗口 _spawn_team_members 并保持当前 tab 焦点不打断

    优先传 keep_current_active=True（主程序支持时：抑制逐窗激活 +
    结束后恢复原激活 tab，全程零跳动）；旧版主程序无此参数时 TypeError
    回退不传（行为退化但不报错）。
    """
    try:
        return win._spawn_team_members(
            agent_names,
            run_id=run_id,
            team_label=team_label,
            team_name=team_name,
            keep_current_active=True,
        )
    except TypeError:
        return win._spawn_team_members(
            agent_names,
            run_id=run_id,
            team_label=team_label,
            team_name=team_name,
        )


def create_team_from_template(template_name: str) -> int:
    """从模板一键创建团队：新 run_id + 为每个角色新建成员窗口

    复用主窗口 _spawn_team_members（与 /team --load 同链路，无确认弹窗）。
    返回成功创建窗口数；失败返回 -1。
    """
    try:
        from drifox_zero.sdk import TemplateManager

        template = TemplateManager.get_instance().load(template_name)
    except Exception as e:  # noqa: BLE001
        logger.warning(f"[pixel-team-studio] 模板加载失败: {e}")
        return -1

    win = _main_window()
    if win is None:
        return -1

    try:
        tm = _team_manager()
        new_run_id = tm.start_team_run(force=True)
        tm.set_template(
            {
                "name": template.template_name,
                "description": template.description,
                "agents": [
                    {"agent_name": a.agent_name, "description": a.description}
                    for a in template.agents
                ],
            }
        )
        count = _spawn_members_keep_focus(
            win,
            [a.agent_name for a in template.agents],
            run_id=new_run_id,
            team_label=template.template_name,
            team_name=template.template_name,
        )
        return count
    except Exception as e:  # noqa: BLE001
        logger.exception(f"[pixel-team-studio] 创建团队失败: {e}")
        return -1


def create_team_with_label(agent_name: str, label: str) -> str:
    """空白区拖拽建团：新 run_id + 团队名 + 添加首个成员

    返回 run_id；失败返回空串。
    """
    label = (label or "").strip() or "新团队"
    win = _main_window()
    if win is None:
        return ""
    try:
        tm = _team_manager()
        run_id = tm.start_team_run(force=True)
        if add_member(agent_name, run_id, label):
            return run_id
        return ""
    except Exception as e:  # noqa: BLE001
        logger.exception(f"[pixel-team-studio] 拖拽建团失败({agent_name}): {e}")
        return ""


def broadcast_to_team(run_id: str, text: str) -> int:
    """向指定团队所有成员广播消息；返回成功送达数"""
    text = (text or "").strip()
    if not text:
        return 0
    ok = 0
    for team in get_teams():
        if team.get("run_id", "") != run_id:
            continue
        for m in team.get("members", []):
            wid = m.get("window_id", "")
            if wid and send_member_message(wid, text):
                ok += 1
    return ok


def dissolve_team(run_id: str) -> int:
    """解散指定团队：逐成员移除（窗口保留）。返回成功移除数"""
    ok = 0
    for team in get_teams():
        if team.get("run_id", "") != run_id:
            continue
        for m in team.get("members", []):
            wid = m.get("window_id", "")
            if wid and remove_member(wid):
                ok += 1
    return ok


def add_member(agent_name: str, run_id: str, team_label: str) -> bool:
    """拖拽添加成员：为角色新建成员窗口并加入指定团队"""
    win = _main_window()
    if win is None:
        return False
    try:
        count = _spawn_members_keep_focus(
            win,
            [agent_name],
            run_id=run_id or "",
            team_label=team_label or "",
            team_name=team_label or "",
        )
        return count > 0
    except Exception as e:  # noqa: BLE001
        logger.exception(f"[pixel-team-studio] 添加成员失败({agent_name}): {e}")
        return False


def remove_member(window_id: str) -> bool:
    """移除成员：离开团队；单窗口下成员是会话，离队后会话保留为普通对话。"""
    win = _main_window()
    if win is not None:
        current = str(getattr(win, "_current_session_id", "") or "")
        if current and current == window_id:
            try:
                win._handle_team_leave()
                return True
            except Exception as e:  # noqa: BLE001
                logger.exception(f"[pixel-team-studio] 成员离开团队失败({window_id}): {e}")
        else:
            try:
                _team_manager().leave_team(window_id)
                return True
            except Exception as e:  # noqa: BLE001
                logger.debug(f"[pixel-team-studio] 清理成员失败({window_id}): {e}")
    try:
        _team_manager().leave_team(window_id)
        return True
    except Exception as e:  # noqa: BLE001
        logger.debug(f"[pixel-team-studio] 清理失效成员失败({window_id}): {e}")
        return False
