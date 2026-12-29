"""读取用户收藏的应用与已查看的接口定义，不访问网络或运行任务。"""

import json
from pathlib import Path

from drifox_zero.sdk import ToolResult, caps_for

NAME = "gradio_catalog"
DESCRIPTION = (
    "查看 Gradio 收藏。指定已收藏的 space 可查询上次在界面读取的接口及参数，再用 open_gradio_space 预填表单。"
)
SCHEMA = {
    "type": "function",
    "function": {
        "name": NAME,
        "description": DESCRIPTION,
        "parameters": {
            "type": "object",
            "properties": {
                "space": {"type": "string", "description": "收藏中的应用名或根地址，省略时列出收藏。"},
            },
            "additionalProperties": False,
        },
    },
}


def _catalog(tool_ctx, space="", **_):
    root = ((tool_ctx or {}).get("capabilities") or {}).get("storage.data_dir") or caps_for(
        "storage.data_dir", plugin="gradio-spaces", surface="tool"
    )
    if callable(root):
        root = root()
    if not root:
        return ToolResult(False, error="未取得插件数据目录权限。")
    folder = Path(root) / "plugin_data/gradio-spaces"
    try:
        index = folder / "favorites.json"
        favorites = json.loads(index.read_text(encoding="utf-8")) if index.is_file() else []
        if not space:
            return ToolResult(True, content=json.dumps(favorites, ensure_ascii=False))
        if space not in favorites:
            return ToolResult(False, error="请先在应用库收藏此应用。")
        file = folder / "interfaces.json"
        spec = json.loads(file.read_text(encoding="utf-8")).get(space) if file.is_file() else None
        if not spec:
            return ToolResult(False, error="尚无接口记录，请在该应用点「调用接口」。")
        return ToolResult(True, content=json.dumps(spec, ensure_ascii=False))
    except (OSError, ValueError, TypeError, AttributeError):
        return ToolResult(False, error="读取应用目录失败，请在应用库重新收藏。")


def register(registry):
    registry.register(
        NAME,
        SCHEMA,
        impl=_catalog,
        danger="safe",
        cn_name="查询 Gradio 收藏",
        group="工作台",
        description=DESCRIPTION,
    )
