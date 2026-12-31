"""仅在网页预览工具可用、用户允许视觉提示时提醒主助手。"""

import re
from threading import Lock

_GUIDE = (
    "交付复杂独立网页或用户要求实拍时，可用 capture_preview 预览本地 HTML，缺少定义时通过 tool_search 查询。"
    "静态页和仅入场动效用 image，演示持续运动用 video，优先 H.264 MP4。"
    "简单 UI 方案按 visualization 行内展示即可。已有预览无需重复，不录桌面，遵守用户指定格式与权限决定。"
)


def _available():
    from drifox_zero.sdk import caps_for

    read = caps_for("config.read", surface="ui")
    if callable(read) and not read("llm_visual_preference", True):
        return False
    tools = caps_for("tool.read", surface="ui")
    if not callable(tools):
        return False
    has = tools()["has"]
    return has("capture_preview") and has("bash")


_SKIP = re.compile(
    r"纯文[字本]|只用文字|只[要需].{0,6}文字|不[要用]?(?:附|展示|放|加|带|插入|输出)(?:图|链接|文件|视频)"
    r"|(?:禁止|不要|不用|请勿|无需)(?:截图|录屏|落盘|生成文件)|(?:只|仅|严格|格式).{0,16}json"
    r"|(?:行内|内联)(?:输出|展示|预览|显示|渲染|给出)"
    r"|(?:text only|plain text|no images|no screenshots|no recording|json only)",
    re.I,
)
_notified: dict[str, None] = {}
_lock = Lock()


def hook(event: str, context: dict) -> str:
    session = str(context.get("session_id") or "")
    if event == "PreUserMessage":
        with _lock:
            _notified.pop(session, None)
        return ""
    if context.get("current_role") != "primary" or context.get("is_subagent_call"):
        return ""
    if event == "BuildSystemPrompt":
        return _GUIDE if _available() else ""
    if event != "PostToolUse" or not (context.get("tool_result") or {}).get("success"):
        return ""
    tool = context.get("tool_name_native")
    ready = tool in ("capture_preview", "show_artifacts")
    if not ready and (
        tool != "write"
        or not str(context.get("file") or "").lower().endswith((".htm", ".html"))
        or _SKIP.search(context.get("message") or "")
        or not _available()
    ):
        return ""
    if session:
        with _lock:
            if session in _notified:
                return ""
            _notified[session] = None
            if len(_notified) > 1024:
                _notified.pop(next(iter(_notified)))
    return "" if ready else _GUIDE
