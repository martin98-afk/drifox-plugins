# -*- coding: utf-8 -*-
"""open_file 工具：打开多格式文件设计预览窗口。

工具通过 ui.card.show 投递到所属窗口，主线程直接调用，后台调用异步投递。
"""

from pathlib import Path

import importlib
import importlib.util

from drifox_zero.sdk import ToolResult


def _load_formats():
    """加载格式注册表 formats.py（tools/ui 共享契约）。

    本模块由 PluginToolLoader 以顶层模块身份 exec（无父包），不能用相对导入：
    优先复用 UI 侧已注册的 ui_plugin_file_designer.formats（单一状态源），
    UI 未加载时按路径 exec 独立副本兜底（formats 为模块级静态注册表，副本内容恒等）。
    """
    try:
        return importlib.import_module("ui_plugin_file_designer.formats")
    except Exception:
        pass
    path = Path(__file__).resolve().parent.parent / "ui" / "formats.py"
    spec = importlib.util.spec_from_file_location("_plugin_tool_file_designer_formats", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _open_file_impl(tool_ctx, **kwargs):
    formats = _load_formats()
    path = (kwargs.get("path") or "").strip()
    if not path:
        return ToolResult(False, content=f"缺少 path 参数（{formats.suffix_label()} 文件绝对路径）")
    p = Path(path).expanduser()
    if not p.is_file():
        return ToolResult(False, content=f"文件不存在: {path}")
    if p.suffix.lower() not in formats.SUPPORTED_SUFFIXES:
        return ToolResult(False, content=f"仅支持 {formats.suffix_label()}，收到: {p.suffix}")
    try:
        from drifox_zero.sdk import caps_for

        pool = tool_ctx.get("capabilities") or {}
        show = pool.get("ui.card.show") or caps_for("ui.card.show", plugin="file-designer", surface="tool")
        if not show:
            return ToolResult(False, content="预览窗口初始化失败")
        ok = show("file-designer", reveal=True, payload={"path": str(p)})
        if isinstance(ok, dict) and ok.get("submitted"):
            return ToolResult(True, content=f"已向当前窗口发送预览请求: {p.name}，预览后可点「拾取」回填锚点和截图。")
        if ok:
            return ToolResult(
                True,
                content=(
                    f"已打开预览: {p.name}\n"
                    "窗口内点「拾取」按钮后点击文档元素，锚点+文本+截图会回填到输入框。"
                ),
            )
        return ToolResult(False, content=f"解析失败: {p.name}")
    except Exception as e:
        return ToolResult(False, content=f"打开预览失败: {e}")

_SCHEMA = {
    "type": "function",
    "function": {
        "name": "open_file",
        "description": (
            "打开多格式文件设计预览窗口：解析 Word/PPT/Excel/CSV/XMind/Mermaid 并渲染可拾取预览，"
            "用户在窗口内点「拾取」后点击任意元素，"
            "元素的锚点+文本+截图会自动回填到输入框，供你针对精确元素做修改。"
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "支持格式的文件绝对路径"},
            },
            "required": ["path"],
        },
    },
}

def register(registry):
    """PluginToolLoader 注册入口。"""
    registry.register(
        "open_file", _SCHEMA, impl=_open_file_impl,
        danger="safe", cn_name="打开文件预览",
        group="文档", description="打开多格式文件设计预览窗口（可拾取元素回填）",
    )
