# -*- coding: utf-8 -*-
"""宿主能力适配：智能体枚举、提示词、模型解析、工具 schema、配置读取。

全部走 SDK / 能力池，不直连主程序内部模块；任何一步失败都降级为空结果，
由调用方决定提示文案，避免插件因为某个可选能力缺失整体不可用。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional

from loguru import logger

PLUGIN_NAME = "group-channel"
INFO_CARD_ID = "group-channel-info"

# 群聊里没有落点或会阻塞在无人值守场景的交互类工具
_BLOCKED_TOOLS = {
    "question",
    "ask_user",
    "askuserquestion",
    "request_permission",
    "tool_execute",
    "subagent_para",
    "subagent_status",
    "subagent",
    "todowrite",
    "update_handoff",
}

# 「只读」工具权限只放行这些只读语义的工具，未知工具一律不放行
_READONLY_TOOLS = {
    "read",
    "read_file",
    "list_dir",
    "list_files",
    "list",
    "get_diagnostics",
    "glob",
    "grep",
    "search",
    "websearch",
    "webfetch",
    "fetch",
    "fetch_url",
    "read_pdf",
    "read_docx",
    "read_excel",
    "screenshot",
    "capture_screen",
    "get_current_time",
    "todo_read",
}


def _caps(name: str) -> Any:
    try:
        from app.plugins.sdk import caps_for

        return caps_for(name, plugin=PLUGIN_NAME, surface="ui")
    except Exception as e:  # noqa: BLE001
        logger.debug(f"[{PLUGIN_NAME}] 取能力 {name} 失败: {e}")
        return None


def context_service(ctx, capability, legacy):
    pool = ctx.get("capabilities") or {}
    if capability in pool:
        return pool[capability]
    return (ctx.get("services") or {}).get(legacy) or _caps(capability)


def project_directory(ctx) -> str:
    get_workdir = context_service(ctx, "workdir.read", "get_workdir")
    try:
        path = get_workdir() if callable(get_workdir) else ""
        return str(path) if path and Path(path).is_absolute() else ""
    except Exception as e:  # noqa: BLE001
        logger.debug(f"[{PLUGIN_NAME}] 取当前项目目录失败: {e}")
        return ""


def _agent_manager():
    """SDK 工厂优先，回退 agent.read 能力返回的管理器对象。"""
    try:
        from app.plugins.sdk import create_agent_manager

        mgr = create_agent_manager()
        if mgr is not None:
            return mgr
    except Exception as e:  # noqa: BLE001 - 老宿主没有该工厂
        logger.debug(f"[{PLUGIN_NAME}] create_agent_manager 不可用: {e}")
    mgr = _caps("agent.read")
    if mgr is not None and hasattr(mgr, "get_agent"):
        return mgr
    raise RuntimeError("宿主未提供智能体管理器")


def _agent_view(agent: Any, kind: str) -> Optional[Dict[str, str]]:
    name = str(getattr(agent, "name", "") or "").strip()
    if not name:
        return None
    return {
        "name": name,
        "agent": name,
        "source": "agent",
        "ref": name,
        "display_name": str(getattr(agent, "display_name", "") or name),
        "description": str(getattr(agent, "description", "") or ""),
        "model": str(getattr(agent, "model", "") or ""),
        "avatar": "",
        "kind": kind,
    }


def list_agents() -> List[Dict[str, str]]:
    """可加入频道的成员：assistant_hub 助手 → 主智能体 → 子代理 → 助手子代理。"""
    out: List[Dict[str, str]] = []
    seen = set()

    def _add(view: Optional[Dict[str, str]]) -> None:
        if view is None:
            return
        key = view.get("agent") or view.get("name")
        if key in seen:
            return
        seen.add(key)
        out.append(view)

    for assistant in list_assistants():
        _add(assistant)

    try:
        mgr = _agent_manager()
    except Exception as e:  # noqa: BLE001
        logger.warning(f"[{PLUGIN_NAME}] 取智能体管理器失败: {e}")
        mgr = None
    if mgr is not None:
        for attr, kind in (("list_primary_agents", "primary"), ("list_subagents", "subagent")):
            fn = getattr(mgr, attr, None)
            if not callable(fn):
                continue
            try:
                items = fn() or []
            except Exception as e:  # noqa: BLE001
                logger.warning(f"[{PLUGIN_NAME}] {attr} 失败: {e}")
                continue
            for agent in items:
                _add(_agent_view(agent, kind))

    for subagent in list_hub_subagents():
        _add(subagent)
    return out


def _assistant_manager():
    """assistant_hub 的共享单例（模块名固定 assistant_hub_manager）。"""
    try:
        from assistant_hub_manager import AssistantManager

        return AssistantManager.get_instance()
    except Exception as e:  # noqa: BLE001 - 插件未启用/未加载
        logger.debug(f"[{PLUGIN_NAME}] assistant_hub_manager 不可用: {e}")
        return None


def _subagent_store():
    mgr = _assistant_manager()
    if mgr is None:
        return None
    try:
        result = mgr.subagent_store()
        return result[0] if isinstance(result, tuple) else result
    except Exception as e:  # noqa: BLE001
        logger.debug(f"[{PLUGIN_NAME}] 取助手子代理库失败: {e}")
        return None


def _hub_root() -> Optional[Path]:
    root = _caps("storage.data_dir")
    if not root:
        return None
    return Path(str(root)) / "assistant_hub"


def _read_yaml(path: Path) -> Dict[str, Any]:
    try:
        import yaml

        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception as e:  # noqa: BLE001
        logger.debug(f"[{PLUGIN_NAME}] 读取 {path} 失败: {e}")
        return {}


def list_assistants() -> List[Dict[str, str]]:
    """assistant_hub 助手；单例优先，失败时读 assistant_hub/<id>/assistant.yaml。"""
    out: List[Dict[str, str]] = []
    mgr = _assistant_manager()
    if mgr is not None:
        try:
            items = mgr.list_assistants_sorted_by_stable()
        except Exception as e:  # noqa: BLE001
            logger.warning(f"[{PLUGIN_NAME}] 列助手失败: {e}")
            items = []
        for a in items:
            aid = str(getattr(a, "id", "") or "")
            if not aid:
                continue
            avatar = ""
            try:
                path = mgr.assistant_avatar_path(aid)
                avatar = str(path) if path else ""
            except Exception:  # noqa: BLE001
                pass
            out.append(
                {
                    "name": f"assistant:{aid}",
                    "agent": f"assistant:{aid}",
                    "source": "assistant",
                    "ref": aid,
                    "display_name": str(getattr(a, "name", "") or aid),
                    "description": str(getattr(a, "public_description", "") or ""),
                    "model": str(getattr(a, "model", "") or ""),
                    "avatar": avatar,
                    "kind": "assistant",
                }
            )
        if out:
            return out

    root = _hub_root()
    if root is None or not root.is_dir():
        return []
    for child in sorted(root.iterdir()):
        yaml_path = child / "assistant.yaml"
        if not child.is_dir() or not yaml_path.is_file():
            continue
        data = _read_yaml(yaml_path)
        aid = str(data.get("id") or child.name)
        out.append(
            {
                "name": f"assistant:{aid}",
                "agent": f"assistant:{aid}",
                "source": "assistant",
                "ref": aid,
                "display_name": str(data.get("name") or aid),
                "description": str(data.get("public_description") or ""),
                "model": str(data.get("model") or ""),
                "avatar": "",
                "kind": "assistant",
            }
        )
    return out


def list_hub_subagents() -> List[Dict[str, str]]:
    """assistant_hub 的子代理实体（assistant_hub/subagents/<id>/agent.yaml）。"""
    out: List[Dict[str, str]] = []
    store = _subagent_store()
    if store is not None:
        try:
            items = store.list()
        except Exception as e:  # noqa: BLE001
            logger.warning(f"[{PLUGIN_NAME}] 列助手子代理失败: {e}")
            items = []
        for sa in items:
            sid = str(getattr(sa, "id", "") or "")
            if not sid:
                continue
            avatar = ""
            try:
                path = store.avatar_path(sid)
                avatar = str(path) if path else ""
            except Exception:  # noqa: BLE001
                pass
            out.append(
                {
                    "name": f"asub:{sid}",
                    "agent": f"asub:{sid}",
                    "source": "assistant_subagent",
                    "ref": sid,
                    "display_name": str(getattr(sa, "name", "") or sid),
                    "description": str(getattr(sa, "description", "") or ""),
                    "model": str(getattr(sa, "model", "") or ""),
                    "avatar": avatar,
                    "kind": "assistant_subagent",
                }
            )
        if out:
            return out

    root = _hub_root()
    if root is None:
        return []
    base = root / "subagents"
    if not base.is_dir():
        return []
    for child in sorted(base.iterdir()):
        yaml_path = child / "agent.yaml"
        if not child.is_dir() or not yaml_path.is_file():
            continue
        data = _read_yaml(yaml_path)
        sid = str(data.get("id") or child.name)
        out.append(
            {
                "name": f"asub:{sid}",
                "agent": f"asub:{sid}",
                "source": "assistant_subagent",
                "ref": sid,
                "display_name": str(data.get("name") or sid),
                "description": str(data.get("description") or ""),
                "model": str(data.get("model") or ""),
                "avatar": "",
                "kind": "assistant_subagent",
            }
        )
    return out


def agent_exists(name: str) -> bool:
    if not name:
        return False
    try:
        return _agent_manager().get_agent(name) is not None
    except Exception:  # noqa: BLE001
        return False


def _first_primary_agent() -> str:
    try:
        for agent in _agent_manager().list_primary_agents() or []:
            name = str(getattr(agent, "name", "") or "")
            if name:
                return name
    except Exception:  # noqa: BLE001
        pass
    return ""


def agent_model(name: str) -> str:
    """智能体预设的模型（可能是模型名或档位）；取不到返回空串。"""
    if not name:
        return ""
    try:
        agent = _agent_manager().get_agent(name)
    except Exception:  # noqa: BLE001
        return ""
    return str(getattr(agent, "model", "") or "").strip() if agent is not None else ""


def agent_prompt(
    name: str,
    display_name: str = "",
    description: str = "",
    services: Optional[Dict[str, Any]] = None,
) -> str:
    """智能体的系统提示词；取不到时按名称与描述拼一个最小人格。

    优先走宿主 services 的 ``get_agent_prompt``（cron-tasks 同款稳定入口），
    再回退 AgentManager，避免第三方插件直连内部 API 的版本漂移。
    """
    prompt = ""
    get_prompt = (services or {}).get("get_agent_prompt")
    if callable(get_prompt):
        try:
            prompt = str(get_prompt(name) or "").strip()
        except Exception as e:  # noqa: BLE001
            logger.debug(f"[{PLUGIN_NAME}] services.get_agent_prompt({name}) 失败: {e}")
    if not prompt and name:
        try:
            prompt = (_agent_manager().get_agent_system_prompt(name) or "").strip()
        except Exception as e:  # noqa: BLE001
            logger.debug(f"[{PLUGIN_NAME}] 取 {name} 提示词失败: {e}")
    if prompt:
        return prompt
    label = display_name or name or "成员"
    tail = f"\n{description}" if description else ""
    return f"你是 {label}。{tail}".strip()


def tool_schema(
    name: str,
    services: Optional[Dict[str, Any]] = None,
    mode: str = "write",
) -> List[Dict[str, Any]]:
    """指定智能体的工具 schema。mode=off 返回 []，read 只放行只读白名单。"""
    if mode == "off" or not name:
        return []
    services = services or {}
    try:
        # 当前窗口决定可用工具，智能体管理器再按成员自己的权限裁剪。
        schema = services.get("get_tools_schema")
        get_manager = services.get("get_agent_manager")
        manager = get_manager() if callable(get_manager) else _agent_manager()
        member_schema = getattr(manager, "get_agent_tools_schema", None)
        if callable(member_schema):
            tools = member_schema(name) or []
            if callable(schema) and tools:
                allowed = {_tool_name(tool) for tool in tools}
                tools = [tool for tool in schema(name) or [] if _tool_name(tool) in allowed]
        else:
            tools = (schema(name) or []) if callable(schema) else []
    except Exception as e:  # noqa: BLE001
        logger.debug(f"[{PLUGIN_NAME}] 取 {name} 工具失败: {e}")
        return []

    out = []
    for tool in tools:
        if not isinstance(tool, dict):
            continue
        fn_info = tool.get("function") if isinstance(tool.get("function"), dict) else tool
        tool_name = str(fn_info.get("name") or "").strip()
        key = tool_name.lower()
        if not key or key in _BLOCKED_TOOLS:
            continue
        if mode == "read" and key not in _READONLY_TOOLS:
            continue
        out.append(tool)
    return out


def resolve_model_config(spec: str) -> Dict[str, Any]:
    """``配置ID`` / ``配置ID:模型名`` → 可执行的模型配置；解析不了返回 {}。"""
    spec = (spec or "").strip()
    if not spec:
        return {}
    fn = _caps("model.config_for")
    if not callable(fn):
        logger.warning(f"[{PLUGIN_NAME}] 宿主未提供 model.config_for，无法指定模型")
        return {}
    try:
        cfg = fn(spec) or {}
    except Exception as e:  # noqa: BLE001
        logger.warning(f"[{PLUGIN_NAME}] 解析模型 {spec} 失败: {e}")
        return {}
    return cfg if isinstance(cfg, dict) else {}


def provider_tree() -> List[Dict[str, Any]]:
    """两级模型选择器的数据：[{id, name, capability_type, models: [name]}]。"""
    providers = _caps("provider.list")
    if not callable(providers):
        return []
    try:
        items = providers() or []
    except Exception as e:  # noqa: BLE001
        logger.warning(f"[{PLUGIN_NAME}] provider.list 失败: {e}")
        return []

    enumerate_models = _caps("model.enumerate")
    out: List[Dict[str, Any]] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        config_id = str(item.get("id") or "").strip()
        if not config_id:
            continue
        name = str(item.get("display_name") or item.get("provider_name") or config_id)
        cap_type = str(item.get("capability_type") or "")
        if cap_type and cap_type not in ("chat", "llm", "text"):
            continue
        models: List[str] = []
        if callable(enumerate_models):
            try:
                models = [
                    str(model.get("name") or "").strip()
                    for model in enumerate_models(config_id) or []
                    if isinstance(model, dict) and str(model.get("name") or "").strip()
                ]
            except Exception as e:  # noqa: BLE001
                logger.debug(f"[{PLUGIN_NAME}] 枚举 {config_id} 模型失败: {e}")
        out.append(
            {
                "id": config_id,
                "name": name,
                "capability_type": cap_type,
                "models": models,
            }
        )
    return out


def model_options() -> List[Dict[str, str]]:
    """平铺的模型选项（兼容旧调用）：[{value, label, capability_type}]。"""
    out: List[Dict[str, str]] = []
    for provider in provider_tree():
        config_id = provider["id"]
        name = provider["name"]
        cap_type = provider.get("capability_type") or ""
        out.append(
            {
                "value": config_id,
                "label": f"{name}（实例默认模型）",
                "capability_type": cap_type,
            }
        )
        for model_name in provider.get("models") or []:
            out.append(
                {
                    "value": f"{config_id}:{model_name}",
                    "label": f"{name} · {model_name}",
                    "capability_type": cap_type,
                }
            )
    return out


def plugin_config(key: str, default: Any = None) -> Any:
    fn = _caps("plugin.config.read")
    if not callable(fn):
        return default
    try:
        value = fn(key, default)
    except TypeError:
        try:
            value = fn(key)
        except Exception:  # noqa: BLE001
            return default
    except Exception:  # noqa: BLE001
        return default
    return default if value is None else value


def allow_tools() -> bool:
    return bool(plugin_config("allow_tools", False))


def default_model() -> str:
    return str(plugin_config("default_model", "") or "").strip()


# ── 工作台右侧卡开关（register_ui 注入 registry）────────────────

_host_registry: Any = None


def set_host_registry(registry: Any) -> None:
    global _host_registry
    _host_registry = registry


def toggle_floating_card(card_id: str, main_widget: Any = None) -> bool:
    """切换工作台右侧动态卡；宿主不支持时返回 False。"""
    registry = _host_registry
    toggler = getattr(registry, "toggle_floating_card", None) if registry is not None else None
    if not callable(toggler):
        return False
    try:
        toggler(card_id, main_widget=main_widget)
        return True
    except Exception as e:  # noqa: BLE001
        logger.debug(f"[{PLUGIN_NAME}] 切换工作台卡片 {card_id} 失败: {e}")
        return False


# ── 频道成员（智能体 / assistant_hub 助手 / 助手子代理）──────────

_SEARCH_TOOLS = {
    "search",
    "websearch",
    "webfetch",
    "fetch",
    "fetch_url",
    "grep",
    "glob",
    "list_dir",
    "read",
    "read_file",
}


def _tool_name(tool: Any) -> str:
    if not isinstance(tool, dict):
        return ""
    fn_info = tool.get("function") if isinstance(tool.get("function"), dict) else tool
    return str(fn_info.get("name") or "").strip().lower()


def _filter_access(tools: List[Dict[str, Any]], access: str) -> List[Dict[str, Any]]:
    access = (access or "full").lower()
    if access == "full":
        return tools
    allowed = {
        "readonly": _READONLY_TOOLS,
        "search": _SEARCH_TOOLS,
        "minimal": {"bash", "write", "edit"},
        "coding": {"read", "grep", "glob", "list", "write", "edit", "multi_edit", "bash"},
    }.get(access, set())
    return [tool for tool in tools if _tool_name(tool) in allowed]


def member_exists(member: Any) -> bool:
    source = str(getattr(member, "source", "agent") or "agent")
    ref = str(getattr(member, "ref", "") or getattr(member, "agent", "") or "")
    if source == "assistant":
        mgr = _assistant_manager()
        return mgr is not None and bool(ref) and mgr.get(ref) is not None
    if source == "assistant_subagent":
        store = _subagent_store()
        return store is not None and bool(ref) and store.get(ref) is not None
    return agent_exists(ref)


def member_profile(
    member: Any,
    services: Optional[Dict[str, Any]] = None,
    tool_mode: str = "off",
) -> Optional[Dict[str, Any]]:
    """统一的成员执行资料：system / model / tools / avatar。

    智能体走 AgentManager；assistant_hub 助手走 AssistantManager 的人格与
    tool_access；助手子代理走 SubAgentStore 的描述与人格。
    """
    source = str(getattr(member, "source", "agent") or "agent")
    ref = str(getattr(member, "ref", "") or getattr(member, "agent", "") or "")
    display = str(getattr(member, "name", "") or ref)

    if source == "assistant":
        mgr = _assistant_manager()
        if mgr is None:
            return None
        try:
            assistant = mgr.get(ref)
        except Exception:  # noqa: BLE001
            assistant = None
        if assistant is None:
            return None
        system = ""
        try:
            system = str(mgr.identity_block(ref) or "").strip()
        except Exception as e:  # noqa: BLE001
            logger.debug(f"[{PLUGIN_NAME}] 取助手人格失败: {e}")
        if not system:
            description = str(getattr(assistant, "public_description", "") or "")
            system = f"你是 {display}。{description}".strip()
        access = str(getattr(assistant, "tool_access", "full") or "full")
        # 助手的 yuan 是 persona id，不一定是智能体名；工具基线取主智能体
        tool_agent = str(getattr(assistant, "yuan", "") or "")
        if not agent_exists(tool_agent):
            tool_agent = "build" if agent_exists("build") else _first_primary_agent()
        tools = _filter_access(
            tool_schema(tool_agent, services, tool_mode), access
        )
        avatar = ""
        try:
            path = mgr.assistant_avatar_path(ref)
            avatar = str(path) if path else ""
        except Exception:  # noqa: BLE001
            pass
        return {
            "system": system,
            "model": str(getattr(assistant, "model", "") or ""),
            "tools": tools,
            "avatar": avatar or str(getattr(member, "avatar", "") or ""),
        }

    if source == "assistant_subagent":
        store = _subagent_store()
        mgr = _assistant_manager()
        try:
            subagent = store.get(ref) if store is not None else None
        except Exception:  # noqa: BLE001
            subagent = None
        if subagent is None:
            return None
        system = str(getattr(subagent, "description", "") or f"你是 {display}。").strip()
        yuan = str(getattr(subagent, "yuan", "none") or "none")
        if yuan != "none" and mgr is not None:
            try:
                persona = mgr.persona_registry().get(yuan)
                if persona is not None and persona.prompt:
                    system += "\n\n" + str(persona.prompt)
            except Exception as e:  # noqa: BLE001
                logger.debug(f"[{PLUGIN_NAME}] 取子代理人格失败: {e}")
        baseline = ref if agent_exists(ref) else _first_primary_agent()
        tools = tool_schema(baseline, services, tool_mode) if baseline else []
        permission = getattr(subagent, "permission", {}) or {}
        if permission:
            default = permission.get("*", "allow")
            tools = [tool for tool in tools
                     if permission.get(_tool_name(tool), default) in ("allow", True)]
        avatar = ""
        try:
            path = store.avatar_path(ref) if store is not None else None
            avatar = str(path) if path else ""
        except Exception:  # noqa: BLE001
            pass
        return {
            "system": system,
            "model": str(getattr(subagent, "model", "") or ""),
            "tools": tools,
            "avatar": avatar or str(getattr(member, "avatar", "") or ""),
        }

    if not agent_exists(ref):
        return None
    return {
        "system": agent_prompt(ref, display, services=services),
        "model": agent_model(ref),
        "tools": tool_schema(ref, services, tool_mode),
        "avatar": str(getattr(member, "avatar", "") or ""),
    }


# 工作台页只能常驻，没有临时页 API；频道设置改用卡片内按需抽屉。
