# -*- coding: utf-8 -*-
"""computer.py — 单一电脑控制门面工具（照 HanaAgent 的 computer 设计）。

## 为什么只有一个工具

驱动的 63 个原子工具全暴露会让模型在近义工具间反复挑选（click / click_point /
double_click / browser_click），选错率高且吃上下文。HanaAgent 的做法是收成
一个 `computer`，用 `action` 枚举表达意图，参数按 action 解释。本工具照此设计，
action 映射到驱动原生工具，不另造语义。

## action → 驱动工具

    list_windows     list_windows            列出可操作窗口
    get_state        get_window_state        读元素树 + 截图（支持 query 定向读）
    click            click                   按 element_token 或坐标点击
    double_click     double_click            双击
    right_click      right_click             右键
    drag             drag                    拖拽
    type_text        type_text               输入文本
    press_key        press_key               按键
    hotkey           hotkey                  组合键
    scroll           scroll                  滚动
    set_value        set_value               直接写值（ValuePattern，不模拟键盘）
    launch_app       launch_app              启动应用
    kill_app         kill_app                结束进程
    bring_to_front   bring_to_front          前置窗口
    set_window_frame set_window_frame        调整窗口位置尺寸（把窗口移回屏内）
    verify           verify_state            结构化校验（检查点用）

## 官方工作循环（写在工具描述里，模型直接能看到）

定向读 → 按 element_token 操作 → run_steps 批量 + observe → 检查点校验。
"""

from __future__ import annotations

import json
import os
import re
import sys
from typing import Any, Dict, Optional

from app.tools.registry import make_summarize_from_preview
from app.tools.result import ToolResult

# 加载器以 `_plugin_tool_<plugin>_<stem>` 为名动态加载工具文件，没有包上下文，
# 相对导入（from .cua import）会失败。把本目录加入 sys.path 后按裸名导入。
import os
import sys

_TOOLS_DIR = os.path.dirname(os.path.abspath(__file__))
if _TOOLS_DIR not in sys.path:
    sys.path.insert(0, _TOOLS_DIR)

from cua import ACTIONS, get_computer, unavailable_reason  # noqa: E402

GROUP_DESKTOP = "桌面控制"

_DESC = (
    "操作桌面应用：列出/读取窗口、按元素点击输入、按键滚动拖拽、启停应用、校验界面状态。"
    "工作方式是「先读后动」：get_state 拿到元素树和 element_token，再按 token 点击或输入，"
    "比按坐标稳。已知的连续动作放一次 run_steps 里发完（本工具的 steps 参数），"
    "不要一个动作读一次。"
    "读窗口尽量给 query（如 query='保存'）做定向读，返回约 2K 字符；"
    "全量快照可达 42K，只在找不到目标时放宽。"
    "第一步通常是 list_windows 选窗口，或 launch_app 打开应用。"
)

_SCHEMA = {
    "type": "function",
    "function": {
        "name": "computer",
        "description": _DESC,
        "parameters": {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": list(ACTIONS),
                    "description": "要执行的动作。",
                },
                "app": {
                    "type": "string",
                    "description": "窗口标题或进程名片段，用于 list_windows 后选定目标，或 launch_app 的应用路径/名。",
                },
                "pid": {"type": "integer", "description": "目标进程 ID（比 app 精确）。"},
                "window_id": {"type": "integer", "description": "目标窗口 ID（list_windows 返回）。"},
                "element_token": {
                    "type": "string",
                    "description": (
                        "元素句柄，get_state 返回的行号 [N] 即 token（可只写序号 N，"
                        "本工具会补全成 <snapshot_id>:N）。优先用它而不是坐标。"
                    ),
                },
                "x": {"type": "integer", "description": "坐标模式下的横坐标（窗口内像素）。"},
                "y": {"type": "integer", "description": "坐标模式下的纵坐标（窗口内像素）。"},
                "to_x": {"type": "integer", "description": "drag 终点横坐标。"},
                "to_y": {"type": "integer", "description": "drag 终点纵坐标。"},
                "text": {"type": "string", "description": "type_text / set_value 的文本。"},
                "key": {"type": "string", "description": "press_key 的键名，如 Return、Escape、Tab、Down。"},
                "keys": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "hotkey 的组合键，如 ['ctrl','s']。",
                },
                "direction": {
                    "type": "string",
                    "enum": ["up", "down", "left", "right"],
                    "description": "scroll 方向。",
                },
                "amount": {"type": "integer", "description": "scroll 幅度，默认 3。"},
                "query": {
                    "type": "string",
                    "description": "get_state 的定向过滤词（元素标签/角色片段），大幅缩小返回体。",
                },
                "since": {
                    "type": "string",
                    "description": "get_state 传 'latest' 只拿自上次读以来的变化。",
                },
                "max_elements": {"type": "integer", "description": "get_state 元素数上限（默认由驱动决定）。"},
                "include_screenshot": {
                    "type": "boolean",
                    "description": "get_state 是否带截图（默认 true）。看结构时可关掉省 token。",
                },
                "steps": {
                    "type": "array",
                    "description": (
                        "批量动作：[{tool:'click', args:{element_token:'3'}}, ...]。"
                        "tool 用驱动工具名（click/type_text/press_key/set_value/scroll/drag/hotkey），"
                        "args 与单动作参数同名。给了 steps 就忽略 action。"
                    ),
                    "items": {"type": "object"},
                },
                "delivery_mode": {
                    "type": "string",
                    "enum": ["background", "foreground"],
                    "description": (
                        "输入投递方式。默认 background（不抢焦点、可操作后台窗口）。"
                        "只有驱动返回 background_unavailable，或目标明显是 "
                        "Chromium/WinUI/Electron 且后台输入无效时，才用 foreground"
                        "（会短暂切换前台，窗口必须在该屏可见区域内）。"
                    ),
                },
                "foreground_fallback": {
                    "type": "boolean",
                    "description": "run_steps 时允许驱动自动对拒绝后台输入的目标重试一次前台。",
                },
                "expect": {
                    "type": "object",
                    "description": "verify 的结构化断言，如 {'window_title_contains':'保存'}。",
                },
                "timeout_ms": {"type": "integer", "description": "verify 的等待上限。"},
            },
            "required": ["action"],
        },
    },
}

#: 需要 element_token 或坐标的动作
_NEED_TARGET = {"click", "double_click", "right_click", "drag"}
#: 需要文本的动作
_NEED_TEXT = {"type_text"}


def _build_args(kwargs: dict) -> Dict[str, Any]:
    """把工具参数转成驱动工具参数（去掉 None 与工具层专有键）。"""
    args: Dict[str, Any] = {}
    mapping = {
        "element_token": "element_token",
        "x": "x",
        "y": "y",
        "to_x": "toX",
        "to_y": "toY",
        "text": "text",
        "key": "key",
        "keys": "keys",
        "direction": "direction",
        "amount": "amount",
        "query": "query",
        "since": "since",
        "max_elements": "max_elements",
        "include_screenshot": "include_screenshot",
        "delivery_mode": "delivery_mode",
        "expect": "expect",
        "timeout_ms": "timeout_ms",
    }
    for src, dst in mapping.items():
        val = kwargs.get(src)
        if val is not None and val != "":
            args[dst] = val
    return args


def _impl(tool_ctx, **kwargs):
    reason = unavailable_reason()
    if reason:
        return ToolResult(False, error=reason)

    action = str(kwargs.get("action") or "").strip()
    pid = kwargs.get("pid")
    window_id = kwargs.get("window_id")
    cu = get_computer()

    try:
        # 批量执行优先
        steps = kwargs.get("steps")
        if isinstance(steps, list) and steps:
            normalized = []
            for step in steps:
                if not isinstance(step, dict):
                    continue
                tool = str(step.get("tool") or "").strip()
                sargs = step.get("args") or {}
                if "element_token" in sargs:
                    sargs["element_token"] = cu.resolve_token(sargs["element_token"])
                normalized.append({"tool": tool, "args": sargs})
            extra = {}
            if kwargs.get("delivery_mode"):
                extra["delivery_mode"] = kwargs["delivery_mode"]
            if kwargs.get("foreground_fallback"):
                extra["foreground_fallback"] = True
            ok, text, imgs = cu.run_steps(normalized, **extra)
            return ToolResult(ok, content=text, error=None if ok else text,
                              image_data=imgs or None)

        if action == "list_windows":
            ok, text, _ = cu.split(cu.call("list_windows", {}))
            if ok and kwargs.get("app"):
                bound_ok, bound_msg = cu.select_window(str(kwargs["app"]))
                text = f"{text}\n\n{bound_msg}"
                ok = bound_ok
            return ToolResult(ok, content=text, error=None if ok else text)

        if action == "get_state":
            ok, text, imgs = cu.state(
                query=str(kwargs.get("query") or ""),
                include_screenshot=kwargs.get("include_screenshot", True) is not False,
                since=str(kwargs.get("since") or ""),
                max_elements=int(kwargs.get("max_elements") or 0),
                pid=pid,
                window_id=window_id,
            )
            return ToolResult(ok, content=text, error=None if ok else text,
                              image_data=imgs or None)

        if action == "launch_app":
            target = str(kwargs.get("app") or "").strip()
            if not target:
                return ToolResult(False, error="launch_app 需要 app（应用路径或名称）")
            before = cu.window_keys()
            ok, text, _ = cu.split(cu.call("launch_app", {"path": target}, timeout=180))
            if ok:
                # 启动返回里带 pid，按 pid 绑定最可靠：新窗口标题往往与可执行名无关
                # （如「无标题 - 记事本」对 notepad.exe），按名字匹配会失败。
                m = re.search(r"pid[: ]+(\d+)", text)
                w = re.search(r"window_id[: ]+(\d+)", text)
                if m:
                    pid_new = int(m.group(1))
                    wid_new = int(w.group(1)) if w else None
                    cu.bind(pid_new, wid_new, target)
                    text = f"{text}\n目标窗口：pid {pid_new}" + (f", window_id {wid_new}" if wid_new else "")
                else:
                    bound_ok, bound_msg = cu.select_window("", exclude=before)
                    text = f"{text}\n{bound_msg}" if bound_ok else text
            return ToolResult(ok, content=text, error=None if ok else text)

        if action == "kill_app":
            target_pid = pid or cu.target.get("pid")
            if not target_pid:
                return ToolResult(False, error="kill_app 需要 pid，或先选定窗口")
            ok, text, _ = cu.split(cu.call("kill_app", {"pid": int(target_pid)}))
            cu.reset()
            return ToolResult(ok, content=text, error=None if ok else text)

        if action == "verify":
            expect = kwargs.get("expect")
            if not isinstance(expect, dict) or not expect:
                return ToolResult(False, error="verify 需要 expect（结构化断言对象）")
            args = _build_args(kwargs)
            ok, text, imgs = cu.act("verify_state", args, pid=pid, window_id=window_id, timeout=300)
            return ToolResult(ok, content=text, error=None if ok else text,
                              image_data=imgs or None)

        if action in _NEED_TARGET:
            if not kwargs.get("element_token") and kwargs.get("x") is None:
                return ToolResult(
                    False,
                    error=f"{action} 需要 element_token（推荐）或 x/y 坐标。先 get_state 取元素。",
                )
        if action in _NEED_TEXT and not kwargs.get("text"):
            return ToolResult(False, error=f"{action} 需要 text")

        # 其余动作 1:1 透传给驱动
        driver_tool = {
            "click": "click",
            "double_click": "double_click",
            "right_click": "right_click",
            "drag": "drag",
            "type_text": "type_text",
            "press_key": "press_key",
            "hotkey": "hotkey",
            "scroll": "scroll",
            "set_value": "set_value",
            "bring_to_front": "bring_to_front",
            "set_window_frame": "set_window_frame",
        }.get(action)
        if not driver_tool:
            if action == "scroll":
                driver_tool = "scroll"
            else:
                return ToolResult(False, error=f"未知 action：{action}")

        args = _build_args(kwargs)
        ok, text, imgs = cu.act(driver_tool, args, pid=pid, window_id=window_id)

        # 驱动明确说后台投递不可用时，按它自己的建议升前台重试一次。
        # 官方文档要求「background 是强制首尝试，只在驱动说不行时才升前台」，
        # 这里把这条规则落成代码，省得模型每次自己判断、也避免它预判性上前台。
        if not ok and "background_unavailable" in text and kwargs.get("delivery_mode") != "foreground":
            retry = dict(args)
            retry["delivery_mode"] = "foreground"
            ok2, text2, imgs2 = cu.act(driver_tool, retry, pid=pid, window_id=window_id)
            if ok2:
                return ToolResult(True, content=f"{text2}\n（后台投递不可用，已自动改为前台投递）",
                                  image_data=imgs2 or None)
            text = f"{text}\n前台重试也失败：{text2}"

        return ToolResult(ok, content=text, error=None if ok else text, image_data=imgs or None)

    except Exception as e:  # noqa: BLE001
        return ToolResult(False, error=f"电脑控制失败：{type(e).__name__}: {e}")


def _preview(tool_args: dict) -> str:
    action = tool_args.get("action") or ""
    if action == "launch_app":
        return f"启动 {tool_args.get('app', '')}"
    if action == "list_windows":
        return "列出窗口"
    if action == "get_state":
        q = tool_args.get("query")
        return f"读取界面{tool_args.get('app') or ''}" + (f"（{q}）" if q else "")
    if action in ("click", "double_click", "right_click"):
        tok = tool_args.get("element_token")
        return f"点击 {tok}" if tok else f"点击 ({tool_args.get('x')},{tool_args.get('y')})"
    if action == "type_text":
        t = str(tool_args.get("text") or "")
        return f'输入 "{t[:28]}{"…" if len(t) > 28 else ""}"'
    if action == "press_key":
        return f"按键 {tool_args.get('key', '')}"
    if action == "hotkey":
        return f"热键 {'+'.join(tool_args.get('keys') or [])}"
    if action == "scroll":
        return f"滚动 {tool_args.get('direction', '')}"
    if action == "set_value":
        return f"写入 {tool_args.get('element_token', '')}"
    if action == "verify":
        return "校验界面状态"
    if tool_args.get("steps"):
        return f"批量 {len(tool_args['steps'])} 步"
    return f"电脑控制 {action}"


def register(registry):
    registry.register(
        "computer",
        _SCHEMA,
        impl=_impl,
        danger="dangerous",
        icon="裁剪",
        cn_name="电脑控制",
        group=GROUP_DESKTOP,
        description="操作桌面应用（读界面元素、点击输入、启停应用、校验状态）",
        aliases=["Computer", "ComputerUse"],
        render_mode="expand",
        preview=_preview,
        summarize=make_summarize_from_preview(_preview),
        metadata={"provides_image": True},
    )
