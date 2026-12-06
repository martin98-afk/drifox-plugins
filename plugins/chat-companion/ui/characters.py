"""内置伙伴和 Codex 兼容的本地角色目录。"""

import json
import os
from pathlib import Path

from PySide6.QtGui import QImageReader, QPixmap

ASSETS = Path(__file__).resolve().parent.parent / "assets"
BUILTINS = {
    "null-signal": "Null Signal", "codex": "Codex", "dewey": "Dewey",
    "fireball": "Fireball", "hoots": "Hoots", "rocky": "Rocky",
    "seedy": "Seedy", "stacky": "Stacky", "bsod": "BSOD",
    "deepseek-whale": "DeepSeek 鲸鱼娘", "luffy": "路飞", "hollow-knight": "空洞骑士",
}
DEFAULT = ASSETS / "null-signal-spritesheet.webp"


def libraries():
    return (Path.home() / ".drifox" / "pets",
            Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex") / "pets")


def character(value):
    """返回显示名、图集路径、声明行数。直接选择图片时按尺寸识别版本。"""
    if not value or value.startswith("preset:"):
        slug = value.removeprefix("preset:") if value else "null-signal"
        # 内置角色会随版本替换：旧配置里的 slug 可能已下线，静默退回默认形象，
        # 否则每次启动都会弹一条「伙伴加载失败」。
        if slug not in BUILTINS:
            slug = "null-signal"
        # 内置素材既有 9 行的 1536 × 1872，也有带注视的 11 行 1536 × 2288，
        # 交给 load_character 按尺寸判定，别再假定固定行数。
        return BUILTINS[slug], ASSETS / f"{slug}-spritesheet.webp", None
    path = Path(value).expanduser()
    if not path.is_absolute():
        raise ValueError("请选择本地绝对路径")
    if path.suffix.lower() != ".json":
        return path.stem, path, None
    if path.stat().st_size > 65536:
        raise ValueError("伙伴清单过大")
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict):
        raise ValueError("伙伴清单必须是对象")
    sheet = (path.parent / data.get("spritesheetPath", "spritesheet.webp")).resolve()
    if not sheet.is_relative_to(path.parent.resolve()):
        raise ValueError("图集必须在伙伴目录中")
    rows = {1: 9, 2: 11}[data.get("spriteVersionNumber", 1)]
    return str(data.get("displayName") or path.parent.name), sheet, rows


def load_character(value):
    title, path, rows = character(value)
    reader = QImageReader(str(path))
    size = reader.size()
    if size.width() != 1536 or size.height() not in ((208 * rows,) if rows else (1872, 2288)):
        raise ValueError("图集应为 1536 × 1872 或 1536 × 2288，且与清单版本一致")
    image = reader.read()
    if image.isNull() or not image.hasAlphaChannel():
        raise ValueError("需要带透明通道的 PNG 或 WebP 图集")
    return title, QPixmap.fromImage(image)
