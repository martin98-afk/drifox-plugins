"""只向当前窗口投递编辑请求，发送和写文件均由用户操作。"""

from drifox_zero.sdk import ToolResult, caps_for

NAME = "open_gradio_space"
DESCRIPTION = "打开 Gradio Spaces，预填目标应用、接口和参数交用户确认。空参打开应用库。不会替用户上传或提交任务。"
SCHEMA = {
    "type": "function",
    "function": {
        "name": NAME,
        "description": DESCRIPTION,
        "parameters": {
            "type": "object",
            "properties": {
                "space": {
                    "type": "string",
                    "description": "可选。公开的 作者/应用名，或者用户指定的 Gradio 根地址",
                },
                "endpoint": {"type": "string", "description": "可选。命名接口，如 /predict"},
                "values": {"type": "object", "description": "按接口参数名填写，文件由用户手动选择"},
            },
            "additionalProperties": False,
        },
    },
}


def _open(tool_ctx, **kwargs):
    show = ((tool_ctx or {}).get("capabilities") or {}).get("ui.card.show") or caps_for(
        "ui.card.show", plugin="gradio-spaces", surface="tool"
    )
    if not show:
        return ToolResult(False, error="当前窗口未提供打开插件工作页的权限。")
    try:
        submitted = show("gradio-spaces:web", reveal=True, payload=kwargs)
    except RuntimeError:
        submitted = False
    if isinstance(submitted, dict):
        submitted = submitted.get("submitted")
    if not submitted:
        return ToolResult(False, error="请确认 Gradio Spaces 界面组件已启用。")
    return ToolResult(True, content="已请求打开 Gradio Spaces，等待用户操作。")


def register(registry):
    registry.register(
        NAME,
        SCHEMA,
        impl=_open,
        danger="safe",
        cn_name="打开 Gradio Spaces",
        group="工作台",
        description=DESCRIPTION,
    )
