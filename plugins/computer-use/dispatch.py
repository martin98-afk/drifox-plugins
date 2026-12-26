"""电脑控制的参数归一化与后台操作边界。普通调用、原生调用与批量步骤共用。"""

from __future__ import annotations

import sys

INPUTS = frozenset("click double_click right_click type_text press_key hotkey scroll drag set_value".split())
BROWSER = frozenset(
    "browser_navigate browser_click browser_type browser_select browser_dialog browser_pointer "
    "browser_set_input_files browser_download browser_motion_policy".split()
)
BACKGROUND = INPUTS | {"invoke_menu", "run_steps", "browser_click", "browser_pointer", "browser_dialog"}
READS = frozenset(
    "list_apps list_windows get_window_state get_desktop_state get_browser_state verify_state "
    "get_guide zoom parse_visual_regions get_screen_size get_session get_agent_cursor_state".split()
)
QUIET = READS | INPUTS | BROWSER | {"invoke_menu", "run_steps"}
SESSION_CONTROL = {"start_session", "end_session", "list_sessions"}
_CHECKS = {"wait_for", "expect", "timeout_ms"}


def quiet(config):
    # 只有设置页明确关闭保护才放开前台能力。
    return config.get("background_only") is not False


def _positive(value):
    return type(value) is int and value > 0


def _window(args):
    target = args.pop("target", None)
    if target is not None:
        if not isinstance(target, dict) or target.get("kind") != "window":
            raise ValueError("需要精确窗口 target。")
        for key in ("pid", "window_id"):
            if key in args and args[key] != target.get(key):
                raise ValueError("窗口目标冲突。")
            args[key] = target.get(key)
    if not all(_positive(args.get(key)) for key in ("pid", "window_id")) or "app" in args or "window" in args:
        raise ValueError("后台操作需要明确的 pid 和 window_id，请先 list_windows。")


def _guard(args, desktop, protected):
    if "session" in args:
        raise ValueError("会话由插件管理。")
    target = args.get("target")
    if args.get("scope", "window") != "window" or (isinstance(target, dict) and target.get("kind") != "window"):
        if protected or not desktop:
            raise ValueError("当前仅允许窗口输入。")
    if protected:
        if (
            args.get("delivery_mode", "background") != "background"
            or args.get("foreground_fallback", False) is not False
        ):
            raise ValueError(
                "仅后台模式禁止前台输入和前台重试。请改用控件或网页元素；若画布无响应，请停止并说明需要用户还原窗口或允许前台操作。"
            )
        if "screenshot_out_file" in args:
            raise ValueError("仅后台模式不写出截图文件。")


def _element(args):
    if "element_index" not in args and "snapshot_id" not in args:
        return
    index, snapshot = args.pop("element_index", None), args.pop("snapshot_id", None)
    if not isinstance(snapshot, str) or not snapshot or type(index) is not int or index < 0:
        raise ValueError("请同时提供最新 snapshot_id 和非负 element_index。")
    token = f"{snapshot}:{index}"
    if args.get("element_token", token) != token:
        raise ValueError("element_token 与索引冲突，请重新读取窗口。")
    args["element_token"] = token


def _protect_input(name, args):
    _window(args)
    if name in {"press_key", "hotkey"}:
        keys = args.get("keys") if name == "hotkey" else [*(args.get("modifiers") or []), args.get("key")]
        if not isinstance(keys, list) or not all(isinstance(k, str) for k in keys):
            raise ValueError("按键需要字符串。")
        chord = {part.strip().lower() for key in keys for part in key.split("+")}
        if (chord & {"ctrl", "control", "cmd", "command", "meta"} and chord & {"c", "x", "v", "insert"}) or (
            "shift" in chord and chord & {"insert", "delete"}
        ):
            raise ValueError("仅后台模式禁止常用剪贴板快捷键，请直接读取元素或填写内容。")
    if name == "click" and "action" in args and args["action"] != "expand":
        raise ValueError("仅支持 expand 辅助操作。")


def _step(step):
    if not isinstance(step, dict) or not step:
        raise ValueError("每一步都需要动作或检查条件。")
    meta = {k: v for k, v in step.items() if k in _CHECKS}
    body = {k: v for k, v in step.items() if k not in _CHECKS}
    if not body and ("expect" in meta or "wait_for" in meta):
        return None, {}, meta
    if "tool" in body:
        name = body.pop("tool")
        if "args" in body and len(body) != 1:
            raise ValueError("请把步骤参数全部放到 args 内。")
        args = body.get("args", body)
    elif len(body) == 1:
        name, args = next(iter(body.items()))
    else:
        raise ValueError("批量步骤请使用 {tool, args}。")
    if not isinstance(name, str) or not name or not isinstance(args, dict):
        raise ValueError("步骤需要工具名和参数对象。")
    return name, dict(args), meta


def _batch(args, desktop, protected):
    if protected:
        _window(args)
        args["foreground_fallback"] = False
    steps = []
    for step in args["steps"]:
        name, values, meta = _step(step)
        if protected:
            for field in ("wait_for", "expect"):
                checks = meta.get(field, [])
                for check in checks if isinstance(checks, list) else [checks]:
                    if not isinstance(check, dict) or {"pid", "window_id", "target", "app", "window"} & check.keys():
                        raise ValueError("后台批量条件必须使用本批窗口。")
        if name is None:
            steps.append(meta)
            continue
        if name not in INPUTS | {"move_cursor", "get_window_state", "zoom"} or (protected and name not in INPUTS):
            raise ValueError(f"当前模式不允许批量步骤 {name}。")
        _guard(values, desktop, protected)
        _element(values)
        if protected:
            for key in ("pid", "window_id"):
                if key in values and values[key] != args[key]:
                    raise ValueError("仅后台批量操作必须绑定同一窗口。")
                values[key] = args[key]
            _protect_input(name, values)
            values["delivery_mode"] = "background"
        steps.append({"tool": name, "args": values, **meta})
    args["steps"] = steps
    if "observe" in args:
        observe = args["observe"]
        if not isinstance(observe, dict):
            raise ValueError("observe 应为窗口读取参数对象。")
        _guard(observe, desktop, protected)
        if protected and (
            {"target", "app", "window"} & observe.keys()
            or any(k in observe and observe[k] != args.get(k) for k in ("pid", "window_id"))
        ):
            raise ValueError("仅后台模式只能观察本批目标窗口。")


def prepare(name, args, config, raw=False):
    protected = quiet(config)
    desktop = config.get("capture_scope") == "desktop"
    if name in SESSION_CONTROL:
        raise ValueError("驱动会话由插件管理。")
    if name == "get_desktop_state" and not desktop:
        raise ValueError("当前截图范围仅允许指定应用窗口，请改用 get_state。")
    if protected and name not in QUIET:
        raise ValueError(f"仅后台模式禁止 {name}，未执行。请使用已打开的窗口或已连接的浏览器标签。")
    _guard(args, desktop, protected)
    if name == "run_steps":
        _batch(args, desktop, protected)
    if name in INPUTS:
        _element(args)
    if protected:
        if name in INPUTS or name == "invoke_menu":
            _protect_input(name, args)
        if name in BACKGROUND:
            args["delivery_mode"] = "background"
    if name in BROWSER or (name == "get_browser_state" and ("target_id" in args or "tab_id" in args)):
        if not all(isinstance(args.get(k), str) and args[k].strip() for k in ("target_id", "tab_id")):
            raise ValueError("请从 get_browser_state 取得配对的 target_id 和 tab_id。")
        if name == "get_browser_state" and not raw and args.get("include_snapshot", True):
            args.setdefault("snapshot_format", "semantic_v2")
    elif name == "get_browser_state":
        _window(args)
    if name == "get_window_state" and not raw and args.get("query") and args.get("include_accessibility_tree", True):
        args.setdefault("include_screenshot", False)


def foreground_window():
    if sys.platform == "win32":
        import ctypes

        current = ctypes.WinDLL("user32").GetForegroundWindow
        current.restype = ctypes.c_void_p
        return current()
    return None


def check_focus(name, args):
    # 在 SDK 会话、光标初始化后再查，避免排队期间用户已回到目标窗口。
    if name in INPUTS | {"run_steps", "invoke_menu"} and sys.platform == "win32":
        active = foreground_window()
        if not active or args["window_id"] == active:
            raise ValueError("目标正处于前台或无法确认焦点，已暂停输入。请等待用户离开该窗口后重新观察。")


def is_minimized(pid, hwnd):
    if sys.platform != "win32" or not _positive(pid) or not _positive(hwnd):
        return False
    import ctypes
    from ctypes import wintypes

    owner = wintypes.DWORD()
    handle = wintypes.HWND(hwnd)
    user = ctypes.windll.user32
    return bool(
        user.GetWindowThreadProcessId(handle, ctypes.byref(owner)) and owner.value == pid and user.IsIconic(handle)
    )


def uses_pixels(name, args):
    return name in {"drag", "zoom"} or (name in INPUTS and ("x" in args or "y" in args))


def _tree_only(args):
    if args.get("display_only") or args.get("screenshot_out_file"):
        raise ValueError("窗口已最小化，无法获取当前像素。请改用 get_state 读取控件。")
    args.update(include_screenshot=False, include_accessibility_tree=True)


def adapt_minimized(name, args):
    """锁内识别目标。最小化后保留 UIA 与定向按键，不使用旧像素或擅自还原。"""
    if name not in INPUTS | {"get_window_state", "verify_state", "run_steps", "zoom", "invoke_menu"}:
        return False
    if args.get("delivery_mode") == "foreground" or not is_minimized(args.get("pid"), args.get("window_id")):
        return False
    if name == "get_window_state":
        _tree_only(args)
    elif name == "verify_state":
        args["include_screenshot"] = False
    elif name == "run_steps":
        if any(
            step.get("args", {}).get("delivery_mode") == "foreground"
            or any(step.get("args", {}).get(k, args[k]) != args[k] for k in ("pid", "window_id"))
            for step in args["steps"]
        ):
            return False
        if "observe" in args:
            args["observe"] = dict(args["observe"])
            _tree_only(args["observe"])
    actions = args["steps"] if name == "run_steps" else [{"tool": name, "args": args}]
    for step in actions:
        kind, values = step.get("tool"), step.get("args", {})
        if kind == "get_window_state":
            _tree_only(values)
        if uses_pixels(kind, values):
            raise ValueError(
                "窗口已最小化，本次未发送输入。请用 get_state 读取控件，再用 element_token 或 run_steps 的 role/name 操作。"
                "无控件的画布需用户还原并保持可见，勿重试旧坐标。"
            )
    return True
