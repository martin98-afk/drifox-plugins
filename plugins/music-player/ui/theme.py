# -*- coding: utf-8 -*-
"""music-player 设计语言：对齐 hanako-simple-player 的 veil 体系。

口径（来自 ui/style.css 的 --hk-* / --veil-* token）：
- 纸面 #FCFAF5、墨色 #14171C
- accent 低饱和灰青 #557477；当前歌词 = accent 58% + 墨色
- 圆角三档：5 / 8 / 10
- 进度轨道 = 文字色 15%
- QPainter 只吃 #AARRGGBB，绘制用 *_qcolor()
"""

from __future__ import annotations

from app.plugins.sdk import font_size_css, get_font_family_css

try:
    from qfluentwidgets import isDarkTheme
except Exception:  # noqa: BLE001
    def isDarkTheme() -> bool:  # type: ignore[misc]
        return False


FONT_CSS = get_font_family_css()

RADIUS_S = 5
RADIUS_M = 8
RADIUS_L = 10


def _dark() -> bool:
    try:
        return bool(isDarkTheme())
    except Exception:
        return False


# ── 纸面 / 墨色 ─────────────────────────────────────────

def paper() -> str:
    return "#1C1F24" if _dark() else "#FCFAF5"


def surface() -> str:
    return "#20242A" if _dark() else "#FFFFFF"


def ink() -> str:
    return "#EDEAE3" if _dark() else "#14171C"


def muted() -> str:
    return "#9BA1A9" if _dark() else "#6B7280"


def faint() -> str:
    return "#7A8087" if _dark() else "#9AA0A6"


def accent() -> str:
    return "#8FB3B0" if _dark() else "#557477"


def accent_soft() -> str:
    return "rgba(143,179,176,0.14)" if _dark() else "rgba(85,116,119,0.12)"


def hairline() -> str:
    return "#2C3036" if _dark() else "#E8E6E0"


def hover() -> str:
    return "rgba(237,234,227,0.07)" if _dark() else "rgba(20,23,28,0.05)"


def track() -> str:
    return "rgba(237,234,227,0.16)" if _dark() else "rgba(20,23,28,0.14)"


def heart() -> str:
    return "#E06C75" if _dark() else "#D9534F"


# ── 歌词层级 ────────────────────────────────────────────

def lyric_current() -> str:
    return "#B6D4D1" if _dark() else "#33565A"


def lyric_near() -> str:
    return "rgba(237,234,227,0.78)" if _dark() else "rgba(20,23,28,0.66)"


def lyric_far() -> str:
    return "rgba(237,234,227,0.45)" if _dark() else "rgba(20,23,28,0.34)"


# ── QPainter 专用 ───────────────────────────────────────

def paper_qcolor() -> str:
    return "#FF1C1F24" if _dark() else "#FFFCFAF5"


def ink_qcolor() -> str:
    return "#FFEDEAE3" if _dark() else "#FF14171C"


def accent_qcolor() -> str:
    return "#FF8FB3B0" if _dark() else "#FF557477"


def track_qcolor() -> str:
    return "#29EDEAE3" if _dark() else "#2414171C"


def hairline_qcolor() -> str:
    return "#FF2C3036" if _dark() else "#FFE8E6E0"


# ── 字体串 ──────────────────────────────────────────────

def css(size: int, color: str = "", weight: int = 0,
        letter_spacing: float = 0, line_height: float = 0) -> str:
    parts = [f"color: {color or ink()};", FONT_CSS, font_size_css(size)]
    if weight:
        parts.append(f"font-weight: {weight};")
    if letter_spacing:
        parts.append(f"letter-spacing: {letter_spacing}px;")
    if line_height:
        parts.append(f"line-height: {line_height};")
    return " ".join(parts)
