# -*- coding: utf-8 -*-
"""用 CUA Driver SDK 提供完整的电脑控制 MCP 工具。"""

from __future__ import annotations
import atexit
import asyncio
import hashlib
import importlib.util
import json
import threading
import uuid
import logging
from collections import OrderedDict
from pathlib import Path

from app.tools.result import ToolResult


# 宿主按独立文件加载工具，设置页探测也不依赖插件目录进入 sys.path。
_spec = importlib.util.spec_from_file_location("_computer_use_dispatch", Path(__file__).parents[1] / "dispatch.py")
if _spec is None or _spec.loader is None:
    raise ImportError("电脑控制缺少调度模块")
_dispatch = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_dispatch)

_ACTIONS = {
    "discover": "",
    "describe": "",
    "get_window_state": "get_window_state",
    "get_window": "list_windows",
    "activate_window": "bring_to_front",
    "perform_secondary_action": "click",
    "zoom": "zoom",
    "parse_visual_regions": "parse_visual_regions",
    "get_browser_state": "get_browser_state",
    "browser_prepare": "browser_prepare",
    **{name: name for name in sorted(_dispatch.BROWSER)},
    "get_state": "get_window_state",
    "get_desktop_state": "get_desktop_state",
    "list_windows": "list_windows",
    "list_apps": "list_apps",
    "click": "click",
    "double_click": "double_click",
    "right_click": "right_click",
    "type_text": "type_text",
    "press_key": "press_key",
    "hotkey": "hotkey",
    "scroll": "scroll",
    "drag": "drag",
    "set_value": "set_value",
    "verify": "verify_state",
    "run_steps": "run_steps",
    "run_script": "run_script",
    "get_guide": "get_guide",
    "launch_app": "launch_app",
    "kill_app": "kill_app",
    "bring_to_front": "bring_to_front",
    "set_window_frame": "set_window_frame",
    "invoke_menu": "invoke_menu",
    "clipboard_read": "clipboard_read",
    "clipboard_write": "clipboard_write",
    "call": None,
}

# Keep the driver arguments visible to the model. A generic `arguments: object`
# hid every required field from tool planning and caused malformed calls.
_PROPERTIES = {
    "action": {
        "type": "string",
        "enum": list(_ACTIONS),
        "description": "通常先 list_windows，再用其 pid 和 window_id 调 get_state。",
    },
    "tool_name": {"type": "string", "description": "供 describe 查参数或 call 调用的原生工具名。"},
    "element_index": {"type": "integer", "minimum": 0, "description": "与最新 snapshot_id 一起使用的元素行号。"},
    "snapshot_id": {"type": "string", "description": "最新窗口树快照 ID，与 element_index 合成 element_token。"},
    "secondary_action": {"type": "string", "description": "perform_secondary_action 的元素操作，如 expand。"},
    "max_image_dimension": {"type": "integer", "minimum": 0, "description": "截图长边上限，0 为原始尺寸。"},
    **{k: {"type": "number", "description": "zoom 区域的左上角和右下角坐标。"} for k in ("x1", "y1", "x2", "y2")},
    "from_zoom": {"type": "boolean", "description": "点击或拖拽使用最近放大图的坐标。"},
    "duration_ms": {"type": "integer", "description": "拖动时长。"},
    "target_id": {"type": "string", "description": "get_browser_state 返回的浏览器目标标识。"},
    "tab_id": {"type": "string", "description": "同一目标下的标签标识。"},
    "url": {"type": "string", "description": "browser_navigate 的地址。"},
    "ref": {"type": "string", "description": "最新网页快照的元素引用，导航后重新获取。"},
    "scope_ref": {"type": "string", "description": "只读网页中该引用的子树。"},
    "continuation": {"type": "string", "description": "网页语义快照下一页。"},
    "include_snapshot": {"type": "boolean", "description": "网页是否读元素树，false 时须请求截图。"},
    "snapshot_format": {"type": "string", "enum": ["semantic_v2", "dom_refs_v1"]},
    "replace": {"type": "boolean", "description": "browser_type 替换原值，默认在光标处输入。"},
    "label": {"type": "string", "description": "browser_select 选项名称，与 value 二选一。"},
    "input_route": {"type": "string", "enum": ["trusted", "dom_event"], "description": "网页事件路径。"},
    "gesture": {"type": "string", "enum": ["hover", "right_click", "double_click", "scroll", "drag"]},
    "delta_x": {"type": "number"},
    "delta_y": {"type": "number"},
    "destination_ref": {"type": "string", "description": "网页拖放终点引用。"},
    "dialog_action": {"type": "string", "enum": ["inspect", "accept", "dismiss"]},
    "dialog_id": {"type": "string"},
    "prompt_text": {"type": "string"},
    "files": {"type": "array", "items": {"type": "string"}, "description": "用户指定上传的绝对路径。"},
    "destination_root": {"type": "string", "description": "用户批准的下载目录。"},
    "arguments": {"type": "object", "description": "可选原生参数对象，与下方同名参数合并。"},
    "app": {"type": "string", "description": "应用名、bundle id 或窗口标题片段。"},
    "bundle_id": {"type": "string", "description": "launch_app 的精确应用 bundle id。"},
    "name": {"type": "string", "description": "应用名或绝对 .app 路径。"},
    "pid": {"type": "integer", "description": "目标进程 ID。get_state 需要 pid 和 window_id。"},
    "window_id": {"type": "integer", "description": "list_windows 返回的目标窗口 ID。"},
    "window": {"type": "string", "description": "目标窗口标题片段。"},
    "on_screen_only": {"type": "boolean", "description": "list_windows 仅返当前屏幕内窗口。"},
    "element_token": {"type": "string", "description": "get_state 元素树中的完整 element_token。"},
    "x": {"type": "number", "description": "截图坐标 X；优先用 element_token。"},
    "y": {"type": "number", "description": "截图坐标 Y；优先用 element_token。"},
    "from_x": {"type": "number", "description": "drag 起点 X。"},
    "from_y": {"type": "number", "description": "drag 起点 Y。"},
    "to_x": {"type": "number", "description": "drag 终点 X。"},
    "to_y": {"type": "number", "description": "drag 终点 Y。"},
    "text": {"type": "string", "description": "type_text 要输入的内容。"},
    "key": {"type": "string", "description": "press_key 按键名，可用 Ctrl+S 形式。"},
    "keys": {"type": "array", "items": {"type": "string"}, "description": "hotkey 组合键，如 ['cmd','s']。"},
    "direction": {"type": "string", "enum": ["up", "down", "left", "right"], "description": "scroll 方向。"},
    "amount": {"type": "integer", "description": "滚轮刻度或键盘重复次数。"},
    "by": {"type": "string", "enum": ["line", "page"], "description": "scroll 的步进方式。"},
    "query": {"type": "string", "description": "筛选窗口元素树的关键词。"},
    "since": {"type": "string", "description": "重读传上次 snapshot_id 或 latest。"},
    "include_screenshot": {"type": "boolean", "description": "窗口默认带图，按 query 检索或网页读取默认无图。"},
    "include_accessibility_tree": {"type": "boolean", "description": "是否返回元素树，默认 true。"},
    "max_elements": {"type": "integer", "minimum": 1, "description": "元素树最大节点数。"},
    "max_depth": {"type": "integer", "minimum": 1, "description": "元素树最大深度。"},
    "tree_format": {"type": "string", "enum": ["markdown", "elements", "both"], "description": "元素树呈现格式。"},
    "capture_id": {"type": "string", "description": "click 使用原截图的一次性标识，或供 parse_visual_regions 解析。"},
    "ui_tree_revision": {"type": "integer", "description": "上次读界面的 ui_tree_revision，防过期元素。"},
    "delivery_mode": {
        "type": "string",
        "enum": ["background", "foreground"],
        "description": "默认后台。仅后台模式下禁止前台和自动回退。",
    },
    "path": {"type": "array", "items": {"type": "string"}, "description": "invoke_menu 的逐层菜单名。"},
    "scope": {"type": "string", "enum": ["window", "desktop"], "description": "坐标操作目标范围。"},
    "button": {"type": "string", "enum": ["left", "right", "middle"], "description": "click 或 drag 的鼠标键。"},
    "count": {"type": "integer", "description": "click 的点击次数。"},
    "modifier": {"type": "array", "items": {"type": "string"}, "description": "鼠标操作时按住的修饰键。"},
    "modifiers": {"type": "array", "items": {"type": "string"}, "description": "按键时的修饰键。"},
    "value": {"type": "string", "description": "set_value 写入的控件值。"},
    "steps": {
        "type": "array",
        "items": {"type": "object"},
        "description": "run_steps 每项含 tool 和 args，可加 wait_for、expect。也支持 {click:{role:'button',name:'确定'}}。",
    },
    "observe": {"type": "object", "description": "run_steps 后的读取参数，如 include_screenshot:true。"},
    "delay_ms": {"type": "integer", "description": "run_steps 动作间隔，毫秒。"},
    "foreground_fallback": {"type": "boolean", "description": "后台动作失败时允许前台重试。"},
    "expect": {"type": "array", "items": {"type": "object"}, "description": "verify_state 的结构化断言。"},
    "stable_samples": {"type": "integer", "description": "校验连续满足采样次数。"},
    "timeout_ms": {"type": "integer", "description": "有界等待的超时毫秒数。"},
    "script": {
        "type": "string",
        "description": "run_script 异步 JS 函数体，用 await cua.* 并 return。",
    },
    "max_calls": {"type": "integer", "description": "run_script 最大驱动调用数。"},
    "topic": {"type": "string", "description": "get_guide 的主题，如 overview、browser、batching、menus。"},
    "urls": {"type": "array", "items": {"type": "string"}, "description": "launch_app 打开时传入的 URL 或文件路径。"},
    "additional_arguments": {"type": "array", "items": {"type": "string"}, "description": "launch_app 的其他参数。"},
    "creates_new_application_instance": {"type": "boolean", "description": "要求应用启动独立实例。"},
    "width": {"type": "number", "description": "窗口新宽度。"},
    "height": {"type": "number", "description": "窗口新高度。"},
    "include_text": {"type": "boolean", "description": "clipboard_read 是否读取剪贴板文本。"},
    "file_path": {"type": "string", "description": "clipboard_write 要写入的绝对文件路径。"},
    "image_path": {"type": "string", "description": "clipboard_write 要写入的绝对图片路径。"},
}
_SCHEMA = {
    "type": "function",
    "function": {
        "name": "computer_use",
        "description": (
            "控制电脑。默认仅后台，禁止切前台、操作系统剪贴板、启动应用或运行脚本。discover 查当前限制。"
            "先 list_windows，再用明确 pid 和 window_id 调 get_state 和所有窗口输入。操作前确认目标。"
            "最小化窗口用控件树和 element_token；画布拖拽后核对截图，无变化时不要重复。"
            "文字定位用 query，重读 since='latest'。用最新 element_token 或 snapshot_id+element_index；"
            "像素点击用截图 x/y 和 capture_id，小目标先 zoom，再 from_zoom=true。"
            "连续动作优先 run_steps(pid,window_id,steps=[{tool,args,expect}],observe={})，失败先观察已执行步骤，勿重放。"
            "网页优先 get_browser_state(pid,window_id) 绑定，再传 target_id+tab_id 读页面，以 ref 操作并复查。"
            "describe(tool_name) 查平台原生参数，额外字段放 arguments；call 调原生工具。"
            "后台不可用时停止并说明，不自行改前台。kill_app 会丢失未保存内容。"
        ),
        "parameters": {
            "type": "object",
            "properties": _PROPERTIES,
            "required": ["action"],
            "additionalProperties": False,
        },
    },
}

_driver = None
_driver_tools = None
_lock = threading.RLock()
_sessions: OrderedDict[str, bool | None] = OrderedDict()
_MAX_SESSIONS = 128
# CUA Driver binds named sessions to the SDK transport that created them.
# Plugin hot reload creates a new transport while the daemon may retain old labels.
_TRANSPORT_GENERATION = uuid.uuid4().hex[:12]


def _config(ctx):
    read = (ctx.get("capabilities") or {}).get("plugin.config.read")
    try:
        value = read() if callable(read) else {}
    except Exception:  # noqa: BLE001
        value = {}
    return value if isinstance(value, dict) else {}


def _get_driver():
    global _driver
    if _driver is None:
        from cua_driver import CuaDriver

        _driver = CuaDriver.create()
    return _driver


def _run(factory):
    with _lock:
        return asyncio.run(factory(_get_driver()))


def _session_name(tool_ctx, capture_scope):
    raw = str(tool_ctx.get("session_id") or tool_ctx.get("call_id") or "default")
    source = json.dumps([_TRANSPORT_GENERATION, tool_ctx.get("window_id"), raw, capture_scope])
    digest = hashlib.sha256(source.encode("utf-8", errors="replace")).hexdigest()[:20]
    return f"dfx-{digest}"


def _publish(key, phase, **data):
    """只投递到插件自己的队列。无 UI、卸载及退出时不创建注册表或阻塞执行。"""
    if not key:
        return
    try:
        from app.plugins.registries.ui_plugin_registry import UIPluginRegistry

        registry = UIPluginRegistry._instance
        service = registry and registry.get_service("computer-use.progress")
        if service:
            service.updated.emit(key, phase, data)
    except Exception:
        logging.getLogger(__name__).debug("操作小窗不可用", exc_info=True)


def _turn_event(event, ctx):
    if event == "start":
        ctx["local"]["turn"] = ctx["turn_id"]
    elif event in ("finish", "abort"):
        ctx["local"].pop("pixel_check", None)
        key = ctx["local"].pop("progress", None)
        _publish(key, "closed", failed=bool(ctx.get("error")), cancelled=event == "abort")


def _progress_key(ctx, config):
    local = ctx.get("turn_local")
    if not (local and local.get("turn") and ctx.get("window_id") and ctx.get("session_id")):
        return None
    if not config.get("show_progress", True):
        _publish(local.pop("progress", None), "hide")
        return None
    key = (ctx["window_id"], ctx["session_id"], local["turn"])
    local["progress"] = key
    return key


async def _cursor(driver, session, enabled):
    """沿用驱动的动效和减弱动态效果偏好。指示层不可用时不重放业务操作。"""
    try:
        from cua_driver import SetAgentCursorBadgeInput, SetAgentCursorEnabledInput

        result = await driver.set_agent_cursor_enabled(SetAgentCursorEnabledInput(session=session, enabled=enabled))
        if not result.is_error and enabled:
            result = await driver.set_agent_cursor_badge(
                SetAgentCursorBadgeInput(session=session, show_session_label=True)
            )
        if result.is_error:
            logging.getLogger(__name__).debug("驱动未启用光标提示")
    except Exception:
        logging.getLogger(__name__).debug("驱动不支持光标提示", exc_info=True)


def _run_in_session(tool_ctx, tool_name, arguments, capture_scope, show_cursor, protected):
    from cua_driver import CaptureScope, StartSessionInput

    session = _session_name(tool_ctx, capture_scope)
    driver_scope = CaptureScope.DESKTOP if capture_scope == "desktop" else CaptureScope.WINDOW

    async def invoke(driver):
        if protected and tool_name in _dispatch.BACKGROUND:
            catalog = await _load_catalog(driver)
            names = {tool_name}
            if tool_name == "run_steps":
                names.update(step["tool"] for step in arguments["steps"] if "tool" in step)
            for name in names:
                if not _supports_background(catalog, name):
                    raise ValueError(f"当前平台驱动未声明 {name} 支持后台投递，已停止。")
        if session not in _sessions:
            await driver.start_session(
                StartSessionInput(
                    session=session,
                    capture_scope=driver_scope,
                    cursor_theme=None,
                    cursor_motion=None,
                    cursor_badge=None,
                )
            )
            _sessions[session] = None
        if _sessions[session] != show_cursor:
            await _cursor(driver, session, show_cursor)
            _sessions[session] = show_cursor
        _sessions.move_to_end(session)
        while len(_sessions) > _MAX_SESSIONS:
            _sessions.popitem(last=False)
        if _cancelled(tool_ctx):
            raise InterruptedError("已取消")
        current = _config(tool_ctx)
        if (
            not current.get("enabled")
            or current.get("capture_scope", "window") != capture_scope
            or _dispatch.quiet(current) != protected
            or (tool_name == "run_steps" and len(arguments["steps"]) > _step_limit(current))
        ):
            raise ValueError("电脑控制设置已变更，操作未执行。")
        if protected:
            _dispatch.check_focus(tool_name, arguments)
        payload = dict(arguments)
        payload["session"] = session
        return await driver.call_tool(tool_name, json.dumps(payload, ensure_ascii=False))

    return asyncio.run(invoke(_get_driver()))


def _shutdown():
    global _driver, _driver_tools
    with _lock:
        current, _driver = _driver, None
        _sessions.clear()
        _driver_tools = None
        if current is not None:
            try:
                asyncio.run(current.shutdown())
            except Exception:  # noqa: BLE001
                pass


atexit.register(_shutdown)


async def _load_catalog(driver):
    global _driver_tools
    if _driver_tools is None:
        catalog = json.loads(await driver.list_tools_json())
        entries = catalog.get("tools", []) if isinstance(catalog, dict) else catalog
        _driver_tools = {row["name"]: row for row in entries}
    return _driver_tools


def _supports_background(catalog, name):
    props = catalog.get(name, {}).get("inputSchema", {}).get("properties", {})
    return "background" in props.get("delivery_mode", {}).get("enum", [])


def _catalog():
    return _run(_load_catalog)


def check_runtime():
    """检查 SDK 工具清单，不采集屏幕或执行输入。"""
    try:
        tools = _catalog()
        if not tools:
            return False, "驱动已启动，但没有可用工具。"
        return True, f"驱动正常，检测到 {len(tools)} 项操作。"
    except Exception as exc:  # noqa: BLE001
        return False, f"驱动检查失败：{str(exc)[:240]}"


def _compact(name, text, payload):
    # 仅对已知成功结果消除重复表示。保留校验信息、坐标映射和完整元素文本。
    if name in ("list_apps", "list_windows"):
        field = "apps" if name == "list_apps" else "windows"
        rows = payload.get(field)
        if isinstance(rows, list) and all(isinstance(row, dict) for row in rows):
            keys = (
                ("name", "bundle_id", "pid", "active", "running", "kind", "launch_path")
                if field == "apps"
                else (
                    "app_name",
                    "pid",
                    "window_id",
                    "title",
                    "bounds",
                    "is_on_screen",
                    "minimized",
                    "on_current_space",
                    "z_index",
                )
            )
            if not rows:
                return text
            payload[field] = [{k: row[k] for k in keys if k in row} for row in rows]
            return text.splitlines()[0] if text.startswith(("✅ Found", "Found ")) else text
    state = _state(payload)
    tree = state.get("tree_markdown")
    if name in ("get_window_state", "run_steps") and isinstance(tree, str) and tree and tree in text:
        del state["tree_markdown"]
    if name == "set_window_frame" and payload.get("effect") == "unverifiable":
        text += "\n尺寸未确认。若允许切到前台，优先 bring_to_front 后读取目标窗口，不要重复调整。"
    return text


def _state(payload):
    observation = payload.get("observation")
    state = observation.get("state") if isinstance(observation, dict) else None
    return state if isinstance(state, dict) else payload


def _payload(output):
    try:
        value = json.loads(getattr(output, "structured_json", None) or "{}")
        return value if isinstance(value, dict) else {}
    except ValueError, TypeError, RecursionError:
        return {}


def _result(output, name="", payload=None, raw=False):
    images = [
        {"mime": item.mime_type, "data": item.data_base64}
        for item in (getattr(output, "images", None) or [])
        if getattr(item, "data_base64", "")
    ]
    text = str(getattr(output, "text", "") or "")
    structured = getattr(output, "structured_json", None)
    payload = _payload(output) if payload is None else payload
    failed = (
        bool(getattr(output, "is_error", False))
        or payload.get("ok") is False
        or payload.get("effect") in ("refused", "suspected_noop", "partial")
        or (name == "verify_state" and payload.get("status") in ("unsatisfied", "unknown"))
    )
    if structured:
        if (
            payload
            and not raw
            and name in {"list_apps", "list_windows", "run_steps", "get_window_state", "set_window_frame"}
            and not failed
            and payload.get("ok") is not False
        ):
            text = _compact(name, text, payload)
            structured = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
        text = f"{text}\n\n{structured}".strip()
    if not raw and (payload.get("effect") in ("unverifiable", "partial") or payload.get("committed") == "unproven"):
        text += "\n动作效果尚未确认。请重新观察或 verify，切勿直接重复输入。"
    return ToolResult(
        not failed, content=text if not failed else None, error=text if failed else None, image_data=images or None
    )


def _allowed(name, config):
    if name in _dispatch.SESSION_CONTROL or (name == "get_desktop_state" and config.get("capture_scope") != "desktop"):
        return False
    return not _dispatch.quiet(config) or name in _dispatch.QUIET


def _describe(tool_name, config):
    catalog = _catalog()
    available = {
        n
        for n in catalog
        if _allowed(n, config)
        and (not _dispatch.quiet(config) or n not in _dispatch.BACKGROUND or _supports_background(catalog, n))
    }
    if not tool_name:
        data = {"tools": sorted(available)}
    elif tool_name not in available:
        return ToolResult(False, error="该平台或当前设置不支持此原生工具。用 describe 查看可用工具。")
    else:
        schema = catalog[tool_name]["inputSchema"]
        props = {k: v for k, v in schema.get("properties", {}).items() if k != "session"}
        if _dispatch.quiet(config):
            if "delivery_mode" in props:
                props["delivery_mode"] = {"const": "background"}
            if "foreground_fallback" in props:
                props["foreground_fallback"] = {"const": False}
            props.pop("screenshot_out_file", None)
        data = {
            "tool_name": tool_name,
            "background_only": _dispatch.quiet(config),
            "required": [k for k in schema.get("required", []) if k != "session"],
            "properties": props,
        }
    return ToolResult(True, content=json.dumps(data, ensure_ascii=False, separators=(",", ":")))


def _discovery_summary(config):
    return json.dumps(
        {
            "access_scope": config.get("capture_scope", "window"),
            "desktop_capture_available": config.get("capture_scope") == "desktop",
            "background_only": _dispatch.quiet(config),
            "max_steps": _step_limit(config),
            "actions": sorted(k for k, name in _ACTIONS.items() if not name or _allowed(name, config)),
            "workflow": [
                "list_windows → get_state(pid,window_id)。仅后台输入须明确传同一对 ID；Windows 当前前台窗口暂停输入。",
                "Windows 最小化时自动读取控件树，优先用 element_token、set_value、快捷键或已连接的网页标签。",
                "优先用最新 element_token 或 snapshot_id + element_index。小目标 zoom 后传 from_zoom=true。",
                "连续动作 run_steps(pid,window_id,steps=[{tool,args,wait_for,expect}],observe={})，按条件等待并读变化。",
                "网页先 get_browser_state(pid,window_id)，再传 target_id 和 tab_id 读取语义快照。导航后重读 ref。",
                "使用 browser_click、browser_type、browser_select、browser_pointer(gesture) 或 browser_dialog(dialog_action)。",
                "describe 列出平台可用原生工具，describe(tool_name) 查参数。权限不足或后台拒绝时停止，不自动重试。",
            ],
        },
        ensure_ascii=False,
    )


def _cancelled(ctx):
    check = ctx.get("is_cancelled")
    return callable(check) and check()


def _preview_target(name, args):
    if name in _dispatch.BROWSER or name == "get_browser_state":
        if args.get("target_id") and args.get("tab_id"):
            return ("tab", args["target_id"], args["tab_id"])
    elif name in _dispatch.INPUTS | {"run_steps", "invoke_menu", "get_window_state", "verify_state", "zoom"}:
        pair = (args.get("pid"), args.get("window_id"))
        if all(type(i) is int and i > 0 for i in pair):
            return pair
    return (None, None)


def _tab_preview(ctx, key, target, protected):
    """仅在驱动空闲时读该标签的缩略图，不更改模型的网页引用或原动作结果。"""
    if not _lock.acquire(blocking=False):
        return
    try:
        config = _config(ctx)
        if (
            _cancelled(ctx)
            or (ctx.get("turn_local") or {}).get("progress") != key
            or not config.get("show_preview")
            or not config.get("show_progress", True)
            or config.get("capture_scope", "window") != "window"
            or not config.get("enabled")
            or protected != _dispatch.quiet(config)
        ):
            return
        args = dict(
            target_id=target[1],
            tab_id=target[2],
            include_snapshot=False,
            include_screenshot=True,
            max_image_dimension=1080,
        )
        out = _run_in_session(ctx, "get_browser_state", args, "window", bool(config.get("show_cursor")), protected)
        if not out.is_error and out.images and not _cancelled(ctx) and _config(ctx).get("show_preview"):
            _publish(key, "frame", target=target, frame=out.images[-1].data_base64)
    except Exception:
        logging.getLogger(__name__).debug("网页预览不可用", exc_info=True)
    finally:
        _lock.release()


def _pixels_unchanged(ctx, target, name, args, result):
    """只比对本轮同一窗口已有的完整画面；相同只能说明尚无可见变化。"""
    local = ctx.get("turn_local")
    if not local or not result.success or len(target) != 2 or None in target or name == "zoom":
        if local:
            local.pop("pixel_check", None)
        return False
    previous, digest, pending = local.pop("pixel_check", (None, None, False))
    if previous != target:
        digest, pending = None, False
    if name == "run_steps":
        pending |= any(_dispatch.uses_pixels(step.get("tool"), step.get("args", {})) for step in args["steps"])
    else:
        pending |= _dispatch.uses_pixels(name, args)
    if not result.image_data:
        if digest:
            local["pixel_check"] = (target, digest, pending)
        return False
    current = hashlib.blake2s(result.image_data[-1]["data"].encode("ascii"), digest_size=16).digest()
    local["pixel_check"] = (target, current, False)
    return pending and digest == current


def _execute(ctx, config, name, args, action):
    raw = action == "call"
    protected = _dispatch.quiet(config)
    lookup = None
    if action == "get_window":
        lookup = args.pop("window_id", None)
        if type(lookup) is not int or lookup <= 0:
            return ToolResult(False, error="get_window 需要 window_id。")
    _dispatch.prepare(name, args, config, raw)
    key = _progress_key(ctx, config)
    scope = config.get("capture_scope", "window")
    steps = args.get("steps") if name == "run_steps" else []
    # 不向 UI 传递输入内容、脚本、剪贴板或完整参数。
    info = dict(
        action=name,
        target=_preview_target(name, args),
        steps=[s.get("tool") for s in steps if isinstance(s, dict)],
    )
    capture_tab = False
    queued = not _lock.acquire(blocking=False)
    if queued:
        _publish(key, "queued", **info)
        while not _lock.acquire(timeout=0.1):
            if _cancelled(ctx):
                _publish(key, "hide")
                return ToolResult(False, error="排队操作已取消")
    try:
        # 排队期间用户可能关闭控制或缩小范围。
        if queued:
            config = _config(ctx)
        if (
            _cancelled(ctx)
            or not config.get("enabled")
            or scope != config.get("capture_scope", "window")
            or protected != _dispatch.quiet(config)
            or len(steps) > _step_limit(config)
        ):
            _publish(key, "hide")
            return ToolResult(False, error="操作已取消或设置已更改，请重新检查目标")
        if not config.get("show_progress", True):
            _publish(key, "hide")
            key = None
        minimized = _dispatch.adapt_minimized(name, args)
        _publish(key, "running", minimized=minimized, **info)
        output = _run_in_session(ctx, name, args, scope, bool(config.get("show_cursor", False)), protected)
        payload = _payload(output)
        result = _result(output, name, payload, raw)
        if protected and not raw and not result.success and "background_unavailable" in (result.error or ""):
            result.error += (
                "\n仅后台模式不会切到前台。请检查遮挡，优先使用控件或网页引用。自绘画布可能需要前台输入，勿自行重试。"
            )
        if lookup is not None and result.success:
            matches = [
                w
                for w in payload.get("windows", [])
                if w.get("window_id") == lookup and ("pid" not in args or args["pid"] == w.get("pid"))
            ]
            if len(matches) == 1:
                result = ToolResult(True, content=json.dumps(matches[0], ensure_ascii=False))
            else:
                result = ToolResult(False, error="没有唯一匹配的窗口，请重新 list_windows。")
        state = _state(payload)
        target = info["target"]
        unchanged = _pixels_unchanged(ctx, target, name, args, result)
        if not raw and result.success:
            if minimized:
                result.content += "\n窗口已最小化，当前使用控件模式。优先用 element_token、set_value 或定向按键。"
            if unchanged:
                result.content += (
                    "\n坐标操作前后截图相同，未确认生效。先检查目标和遮挡，勿重复输入。"
                    "画布可能不接受后台输入，仅后台模式下请停止并向用户说明。"
                )
        preview = bool(
            key
            and result.success
            and config.get("show_preview")
            and scope == "window"
            and target[0] is not None
            and not _cancelled(ctx)
        )
        frame = result.image_data[-1]["data"] if preview and result.image_data else None
        capture_tab = preview and target[0] == "tab" and not frame
        _publish(
            key,
            "waiting",
            failed=not result.success or payload.get("ok") is False,
            uncertain=unchanged or payload.get("effect") == "unverifiable",
            minimized=minimized,
            executed=payload.get("executed"),
            app=state.get("app_name"),
            preview=preview,
            frame=frame,
        )
        return result
    except Exception:
        _publish(key, "waiting", failed=True)
        raise
    finally:
        _lock.release()
        if capture_tab:
            try:
                threading.Thread(target=_tab_preview, args=(ctx, key, target, protected), daemon=True).start()
            except RuntimeError:
                logging.getLogger(__name__).debug("网页预览线程不可用")


def _step_limit(config):
    try:
        return max(1, min(30, int(config.get("max_steps", 12))))
    except ValueError, TypeError:
        return 12


def _impl(tool_ctx, **kwargs):
    config = _config(tool_ctx)
    if not config.get("enabled", False):
        return ToolResult(False, error="电脑控制当前已关闭，请在系统设置 → 电脑控制中启用。")
    action = str(kwargs.get("action") or "")
    if action not in _ACTIONS:
        return ToolResult(False, error="不支持的 action，请先调用 discover 查看用法。")
    nested_args = kwargs.get("arguments")
    args = dict(nested_args) if isinstance(nested_args, dict) else {}
    args.update({key: value for key, value in kwargs.items() if key not in {"action", "tool_name", "arguments"}})
    name = _ACTIONS[action]
    if action == "call":
        name = str(kwargs.get("tool_name") or "").strip()
        if not name:
            return ToolResult(False, error="action='call' 需要 tool_name。")
    if nested_args is not None and not isinstance(nested_args, dict):
        return ToolResult(False, error="arguments 必须是对象。")
    alias = {
        "perform_secondary_action": "secondary_action",
        "browser_dialog": "dialog_action",
        "browser_pointer": "gesture",
    }.get(action)
    if alias:
        value = args.pop(alias, args.get("action"))
        if not isinstance(value, str) or not value or args.get("action", value) != value:
            return ToolResult(False, error=f"请提供明确的 {alias}。")
        args["action"] = value.lower()
    if action == "perform_secondary_action" and not ("element_token" in args or "element_index" in args):
        return ToolResult(False, error="辅助操作需要元素标识。")
    if action == "press_key" and isinstance(args.get("key"), str) and "+" in args["key"]:
        keys = [part.strip().lower() for part in args["key"].split("+")]
        if all(keys) and "modifiers" not in args:
            name = "hotkey"
            args.pop("key")
            args["keys"] = keys
    if name == "run_steps":
        steps = args.get("steps")
        limit = _step_limit(config)
        if not isinstance(steps, list) or not steps:
            return ToolResult(False, error="run_steps 需要非空 steps 数组。")
        if len(steps) > limit:
            return ToolResult(False, error=f"本批有 {len(steps)} 个动作，超过设置的 {limit} 步上限。")
    try:
        if action == "discover":
            return ToolResult(True, content=_discovery_summary(config))
        if action == "describe":
            return _describe(str(kwargs.get("tool_name") or "").strip(), config)
        return _execute(tool_ctx, config, name, args, action)
    except (ValueError, InterruptedError) as exc:
        return ToolResult(False, error=str(exc)[:500])
    except ModuleNotFoundError as exc:
        if exc.name == "cua_driver":
            return ToolResult(
                False, error="当前运行环境没有可用的 CUA Driver。请在插件市场重新安装或更新「电脑控制」插件后重启应用。"
            )
        return ToolResult(False, error=f"电脑控制依赖加载失败：{str(exc)[:500]}")
    except OSError as exc:
        return ToolResult(False, error=f"电脑控制原生驱动加载失败：{str(exc)[:500]}")
    except Exception as exc:  # noqa: BLE001
        return ToolResult(False, error=f"电脑控制失败：{str(exc)[:500]}")


def register(registry):
    registry.register(
        "computer_use",
        _SCHEMA,
        impl=_impl,
        danger="dangerous",
        icon="computer",
        cn_name="电脑控制",
        group="电脑控制",
        description="读取应用窗口和屏幕，并执行电脑操作",
        preview=lambda args: f"电脑控制 · {args.get('action', '')}",
        render_mode="expand",
        metadata={"provides_image": True, "ordered_calls": True, "session_event": _turn_event, "cancellable": True},
    )
