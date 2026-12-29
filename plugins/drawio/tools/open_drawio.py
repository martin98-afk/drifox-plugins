"""只向当前窗口投递编辑请求，发送和写文件均由用户操作。"""

from drifox_zero.sdk import ToolResult, caps_for

NAME = "open_drawio"
DESCRIPTION = (
    "打开 draw.io 编辑器。可以提供完整图表 XML 供用户确认导入，也可以空参打开。编辑器在线加载，禁止传入凭据。"
)
SCHEMA = {
    "type": "function",
    "function": {
        "name": NAME,
        "description": DESCRIPTION,
        "parameters": {
            "type": "object",
            "properties": {
                "xml": {
                    "type": "string",
                    "description": "可选的 mxGraphModel 或 mxfile XML。要改已有图，请保留元素 ID、布局及其他页面。",
                }
            },
            "additionalProperties": False,
        },
    },
}


def _open(tool_ctx, **kwargs):
    show = ((tool_ctx or {}).get("capabilities") or {}).get("ui.card.show") or caps_for(
        "ui.card.show", plugin="drawio", surface="tool"
    )
    if not show:
        return ToolResult(False, error="当前窗口未提供打开插件工作页的权限。")
    try:
        submitted = show("drawio:web", reveal=True, payload=kwargs)
    except RuntimeError:
        submitted = False
    if isinstance(submitted, dict):
        submitted = submitted.get("submitted")
    if not submitted:
        return ToolResult(False, error="请确认 draw.io 界面组件已启用。")
    return ToolResult(True, content="已请求打开 draw.io，等待用户操作。")


def register(registry):
    registry.register(
        NAME, SCHEMA, impl=_open, danger="safe", cn_name="打开 draw.io", group="工作台", description=DESCRIPTION
    )
