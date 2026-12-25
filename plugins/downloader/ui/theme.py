# -*- coding: utf-8 -*-
"""downloader 设计语言：对齐 hana-card-style 的纸感体系。

口径：
- 纸白底 + 墨色字，边框极淡
- 状态色低饱和：成功橄榄、失败砖红、进行中灰青
- 圆角三档：5 / 8 / 12
- 进度条细（6px），轨道 = 文字色 12%
- QPainter 只吃 #AARRGGBB，绘制用 *_qcolor()
"""

from __future__ import annotations

from app.plugins.sdk import font_size_css, get_font_family_css

try:
    from app.plugins.sdk import isDarkTheme
except Exception:  # noqa: BLE001
    def isDarkTheme() -> bool:  # type: ignore[misc]
        return False


FONT_CSS = get_font_family_css()


def _dark() -> bool:
    try:
        return bool(isDarkTheme())
    except Exception:
        return False


def bg_card() -> str:
    return "#22252a" if _dark() else "#fffdfa"


def ink() -> str:
    return "#e8e6e1" if _dark() else "#2c302d"


def muted() -> str:
    return "#8b918a" if _dark() else "#747b73"


def faint() -> str:
    return "#6b716a" if _dark() else "#9aa09a"


def accent() -> str:
    return "#8fb3b0" if _dark() else "#557477"


def border() -> str:
    return "#33383d" if _dark() else "#e2e4de"


def hairline() -> str:
    return "#2c3035" if _dark() else "#eceae4"


def success() -> str:
    return "#9aa46b" if _dark() else "#6d7843"


def error() -> str:
    return "#c98077" if _dark() else "#b45f50"


def overlay_subtle() -> str:
    return "rgba(255,255,255,0.05)" if _dark() else "rgba(0,0,0,0.03)"


def track_qcolor() -> str:
    return "#1FEDEAE3" if _dark() else "#1F14171C"


def accent_qcolor() -> str:
    return "#FF8FB3B0" if _dark() else "#FF557477"


def success_qcolor() -> str:
    return "#FF9AA46B" if _dark() else "#FF6D7843"


def error_qcolor() -> str:
    return "#FFC98077" if _dark() else "#FFB45F50"


def css(size: int, color: str = "", weight: int = 0, letter_spacing: float = 0) -> str:
    parts = [f"color: {color or ink()};", FONT_CSS, font_size_css(size)]
    if weight:
        parts.append(f"font-weight: {weight};")
    if letter_spacing:
        parts.append(f"letter-spacing: {letter_spacing}px;")
    return " ".join(parts)


RADIUS_SMALL = 5
RADIUS_MEDIUM = 8
RADIUS_BUTTON = 12
