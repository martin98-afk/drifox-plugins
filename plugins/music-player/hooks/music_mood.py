"""经典播放器在工作区打开时，复用上游的心情、时段和冷却规则。"""

import sys
from pathlib import Path

plugin_dir = str(Path(__file__).resolve().parents[1])
if plugin_dir not in sys.path:
    sys.path.insert(0, plugin_dir)

from music_core import library, player_bridge


def music_context(event, context):
    message = (context or {}).get("message")
    if not isinstance(message, str) or not message.strip():
        return ""
    try:
        root = library.data_root()
        ep = player_bridge.active(root) if root else {}
        if ep.get("id") != player_bridge.IDS["classic"]:
            return ""
        result = player_bridge.request(ep, "/host/suggest", {"text": message[:2000]})
        return result.get("prompt", "")
    except (ValueError, OSError):
        return ""

