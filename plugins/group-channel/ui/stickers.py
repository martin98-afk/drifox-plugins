"""群聊内置表情包。历史消息按固定编号加载图片，启用设置只影响新发言。"""

from pathlib import Path

LABELS = {
    "happy": "开心",
    "confused": "困惑",
    "surprised": "惊讶",
    "like": "喜欢",
    "meow": "卖萌",
    "sleep": "困了",
    "sad": "难过",
    "sigh": "无奈",
}
_DIRECTORY = Path(__file__).resolve().parent.parent / "stickers"


def available(config):
    return {
        key: label
        for key, label in LABELS.items()
        if config.get(f"sticker_{key}", True) and image_path(key).is_file()
    }


def image_path(key):
    if key in LABELS:
        return _DIRECTORY / f"{key}.png"
    return None


def summary(text, sticker):
    label = LABELS.get(sticker)
    return " ".join(filter(None, (text, f"[{label}]" if label else "")))
