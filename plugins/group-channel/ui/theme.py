# -*- coding: utf-8 -*-
"""上下文主题 → 颜色/QSS。

宿主通过 context_provider 注入 colors / font_family / font_size。
插件不猜主题（不用 isDarkTheme 决定文字色），但 ctx 缺失时按深浅主题兜底。
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict

_HEX_RE = re.compile(r"^#([0-9a-fA-F]{6})$")
_RGBA_RE = re.compile(
    r"^rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*(?:,\s*([0-9.]+)\s*)?\)$"
)


def parse_color(value: str, fallback: str = "#808080") -> tuple:
    """任意常见颜色串 → (r, g, b, a)。解析失败返回 fallback。"""
    text = (value or "").strip()
    match = _HEX_RE.match(text)
    if match:
        h = match.group(1)
        return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), 1.0)
    match = _RGBA_RE.match(text)
    if match:
        return (
            int(match.group(1)),
            int(match.group(2)),
            int(match.group(3)),
            float(match.group(4)) if match.group(4) is not None else 1.0,
        )
    if text.startswith("#") and len(text) == 9:
        try:
            return (
                int(text[1:3], 16),
                int(text[3:5], 16),
                int(text[5:7], 16),
                int(text[7:9], 16) / 255.0,
            )
        except ValueError:
            pass
    if text and text != fallback:
        return parse_color(fallback, "#808080")
    return (128, 128, 128, 1.0)


def rgba(value: str, alpha: float) -> str:
    r, g, b, _ = parse_color(value)
    return f"rgba({r},{g},{b},{max(0.0, min(1.0, alpha)):.3f})"


def mix(value: str, other: str, ratio: float) -> str:
    r1, g1, b1, _ = parse_color(value)
    r2, g2, b2, _ = parse_color(other)
    ratio = max(0.0, min(1.0, ratio))
    return "#{:02x}{:02x}{:02x}".format(
        int(r1 + (r2 - r1) * ratio),
        int(g1 + (g2 - g1) * ratio),
        int(b1 + (b2 - b1) * ratio),
    )


def contrast_text(bg: str) -> str:
    r, g, b, _ = parse_color(bg)
    luminance = (0.299 * r + 0.587 * g + 0.114 * b) / 255.0
    return "#1a1a1a" if luminance > 0.62 else "#ffffff"


@dataclass
class Theme:
    is_dark: bool
    text: str
    text_secondary: str
    border: str
    accent: str
    accent_text: str
    card_bg: str
    bubble: str
    bubble_user: str
    hover: str
    danger: str
    font_family: str
    font_size: int

    def style(self) -> str:
        ff = self.font_family.replace("'", "")
        fs = self.font_size
        panel_bg = "rgba(255,255,255,0.035)" if self.is_dark else "rgba(0,0,0,0.025)"
        check_icon = Path(__file__).with_name(
            "check_dark.svg"
            if contrast_text(self.accent) == "#1a1a1a"
            else "check_light.svg"
        ).as_posix()
        return f"""
#gcPage {{
    background: { '#1b1b1b' if self.is_dark else '#f6f7f8' };
    font-family: '{ff}';
    font-size: {fs}px;
}}
#gcPage QLabel, #gcPage QPushButton, #gcPage QPlainTextEdit, #gcPage QSpinBox {{
    font-family: '{ff}';
}}
#gcPage QScrollArea {{
    background: transparent;
    border: none;
}}
#gcPage QScrollArea > QWidget > QWidget {{
    background: transparent;
}}
#gcHeader {{
    background: {self.border};
    border: none;
}}
#gcChannelName {{
    color: {self.text};
    font-size: {fs + 6}px;
    font-weight: 700;
}}
#gcChannelHash {{
    color: {self.accent};
    background: {rgba(self.accent, 0.12)};
    border-radius: 10px;
    padding: 4px 10px;
    font-size: {fs + 6}px;
    font-weight: 600;
}}
#gcMemberCount {{
    color: {self.text_secondary};
    font-size: {fs - 2}px;
}}
#gcInfoBtn {{
    background: {self.card_bg};
    border: 1px solid {self.border};
    border-radius: 8px;
    color: {self.text};
    padding: 6px 14px;
    font-family: '{ff}';
    font-size: {fs}px;
}}
#gcInfoBtn:hover {{
    background: {self.hover};
    border-color: {self.accent};
    color: {self.text};
}}
#gcTime {{
    color: {self.text_secondary};
    font-size: {fs - 2}px;
}}
#gcBubbleAgent {{
    background: {self.bubble if self.is_dark else '#ffffff'};
    border: 1px solid {self.border};
    border-radius: 14px;
}}
#gcBubbleUser {{
    background: {self.accent};
    border: none;
    border-radius: 14px;
}}
#gcBubbleUser QLabel {{
    color: {self.accent_text};
}}
#gcBubbleError {{
    background: {rgba(self.danger, 0.10)};
    border: 1px solid {rgba(self.danger, 0.45)};
    border-radius: 14px;
}}
#gcMsgName {{
    color: {self.text_secondary};
    font-size: {fs - 1}px;
    font-weight: 600;
}}
#gcMsgMore {{
    border: none;
    border-radius: 5px;
    padding: 0 5px;
    color: {self.text_secondary};
    background: transparent;
    font-size: {fs}px;
}}
#gcMsgMore::menu-indicator {{ image: none; }}
#gcMsgMore:hover {{ background: {self.hover}; }}
#gcQuotedText, #gcQuoteBar {{
    border-left: 3px solid {self.accent};
    background: {rgba(self.accent, 0.09)};
    padding: 4px 7px;
    color: {self.text_secondary};
    font-size: {fs - 1}px;
}}
#gcReaction {{
    border-radius: 8px;
    padding: 2px 6px;
    background: {rgba(self.accent, 0.12)};
    color: {self.text};
    font-size: {fs - 1}px;
}}
#gcBubbleUser QLabel, #gcBubbleUser #gcMsgMore {{ color: {self.accent_text}; }}
#gcBubbleUser #gcQuotedText, #gcBubbleUser #gcReaction {{
    background: {rgba(self.accent_text, 0.14)};
    border-color: {rgba(self.accent_text, 0.65)};
}}
#gcMsgText {{
    color: {self.text};
    font-size: {fs}px;
}}
#gcMsgTextError {{
    color: {self.danger};
    font-size: {fs}px;
}}
#gcTyping {{
    color: {self.text_secondary};
    font-size: {fs + 2}px;
}}
#gcInputBar {{
    background: {self.card_bg if self.is_dark else '#ffffff'};
    border: 1px solid {self.border};
    border-radius: 20px;
}}
#gcInput {{
    background: transparent;
    border: none;
    color: {self.text};
    font-size: {fs}px;
    selection-background-color: {self.accent};
    selection-color: {self.accent_text};
}}
#gcSendRound {{
    background: {self.accent};
    color: {self.accent_text};
    border: none;
    border-radius: 18px;
    font-size: {fs + 5}px;
    font-weight: 700;
}}
#gcSendRound:hover {{
    background: {mix(self.accent, "#ffffff", 0.12)};
}}
#gcSendRound:disabled {{
    background: {rgba(self.accent, 0.30)};
    color: {rgba(self.accent_text, 0.55)};
}}
#gcEmojiToggle {{
    background: transparent;
    border: none;
    color: {self.text_secondary};
    font-size: {fs + 6}px;
    border-radius: 17px;
}}
#gcEmojiToggle:hover {{
    background: {self.hover};
    color: {self.text};
}}
#gcHint {{
    color: {self.text_secondary};
    font-size: {fs - 3}px;
}}
#gcEmptyTitle {{
    color: {self.text};
    font-size: {fs + 3}px;
    font-weight: 600;
}}
#gcEmptyText {{
    color: {self.text_secondary};
    font-size: {fs}px;
}}
#gcSend {{
    background: {self.accent};
    color: {self.accent_text};
    border: none;
    border-radius: 8px;
    padding: 7px 18px;
    font-family: '{ff}';
    font-size: {fs}px;
    font-weight: 600;
}}
#gcSend:hover {{
    background: {mix(self.accent, "#ffffff", 0.12)};
}}
#gcGhost {{
    background: transparent;
    border: 1px solid {self.border};
    border-radius: 7px;
    color: {self.text};
    padding: 5px 12px;
    font-family: '{ff}';
    font-size: {fs}px;
}}
#gcGhost:hover {{
    background: {self.hover};
}}
#gcDanger {{
    background: transparent;
    border: 1px solid {rgba(self.danger, 0.55)};
    border-radius: 7px;
    color: {self.danger};
    padding: 5px 12px;
    font-family: '{ff}';
    font-size: {fs}px;
}}
#gcDanger:hover {{
    background: {rgba(self.danger, 0.12)};
}}
#gcInfoPanel {{
    background: {panel_bg};
    border-left: 1px solid {self.border};
    font-family: '{ff}';
    font-size: {fs}px;
}}
#gcInfoScroll, #gcInfoBody, #gcInfoScroll > QWidget {{ background: transparent; border: none; }}
#gcInfoPanel QLabel, #gcInfoPanel QPushButton {{ font-family: '{ff}'; }}
#gcSettingsGroup {{
    background: {self.card_bg};
    border: 1px solid {self.border};
    border-radius: 12px;
}}
#gcPanelSection {{
    color: {self.text};
    font-size: {fs + 1}px;
    font-weight: 600;
}}
#gcPanelLabel {{
    color: {self.text_secondary};
    font-size: {fs - 1}px;
}}
#gcPanelValue {{
    color: {self.text};
    font-size: {fs}px;
}}
#gcMemberLine {{
    background: transparent;
    border-radius: 7px;
}}
#gcMemberLine:hover {{
    background: {self.hover};
}}
#gcMemberLineName {{
    color: {self.text};
    font-size: {fs}px;
    font-weight: 600;
}}
#gcMemberLineModel {{
    background: transparent;
    border: none;
    color: {self.text_secondary};
    font-size: {max(11, int(fs * 0.82))}px;
    padding: 0;
    text-align: left;
}}
#gcMemberLineModel:hover {{
    color: {self.accent};
}}
#gcMemberRemove {{
    background: transparent;
    border: none;
    color: {self.text_secondary};
    font-size: {fs + 2}px;
    border-radius: {max(11, int(fs * 0.8))}px;
}}
#gcMemberRemove:hover {{
    background: {rgba(self.danger, 0.14)};
    color: {self.danger};
}}
#gcAddMember {{
    background: transparent;
    border: 1px dashed {self.border};
    border-radius: 7px;
    color: {self.text_secondary};
    padding: 7px 10px;
    font-family: '{ff}';
    font-size: {fs - 1}px;
}}
#gcAddMember:hover {{
    border-color: {self.accent};
    color: {self.accent};
}}
#gcSegBtn {{
    background: transparent;
    border: 1px solid {self.border};
    color: {self.text_secondary};
    padding: 5px 10px;
    font-family: '{ff}';
    font-size: {fs - 1}px;
}}
#gcSegBtn:hover {{
    background: {self.hover};
}}
#gcSegBtn:checked {{
    background: {self.accent};
    border-color: {self.accent};
    color: {self.accent_text};
}}
#gcSpin {{
    background: {self.card_bg};
    border: 1px solid {self.border};
    border-radius: 6px;
    color: {self.text};
    padding: 3px 6px;
    min-height: 24px;
    font-family: '{ff}';
    font-size: {fs}px;
}}
#gcSpin:focus {{
    border-color: {self.accent};
}}
#gcPathEdit {{
    background: {self.card_bg};
    border: 1px solid {self.border};
    border-radius: 6px;
    color: {self.text};
    padding: 5px 7px;
    font-family: '{ff}';
    font-size: {max(11, fs - 1)}px;
}}
#gcPathEdit:focus {{
    border-color: {self.accent};
}}
#gcPathBrowse {{
    background: transparent;
    border: 1px solid {self.border};
    border-radius: 6px;
    color: {self.text_secondary};
    padding: 5px 7px;
    font-family: '{ff}';
    font-size: {max(11, fs - 1)}px;
}}
#gcPathBrowse:hover {{
    background: {self.hover};
    color: {self.text};
}}
#gcCheck {{
    color: {self.text_secondary};
    font-family: '{ff}';
    font-size: {fs - 1}px;
    spacing: 6px;
}}
#gcCheck::indicator {{
    width: {max(16, int(fs * 0.8))}px;
    height: {max(16, int(fs * 0.8))}px;
    border: 1px solid {rgba(self.text, 0.42)};
    border-radius: 4px;
    background: transparent;
}}
#gcCheck::indicator:checked {{
    background: {self.accent};
    border-color: {self.accent};
    image: url("{check_icon}");
}}
#gcDivider {{
    background: {self.border};
    max-height: 1px;
    border: none;
}}
QScrollBar:vertical {{
    background: transparent;
    width: 8px;
    margin: 0;
}}
QScrollBar::handle:vertical {{
    background: {rgba(self.text, 0.18)};
    border-radius: 4px;
    min-height: 28px;
}}
QScrollBar::handle:vertical:hover {{
    background: {rgba(self.text, 0.30)};
}}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0;
    background: transparent;
}}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{
    background: transparent;
}}
QScrollBar:horizontal {{
    background: transparent;
    height: 8px;
    margin: 0;
}}
QScrollBar::handle:horizontal {{
    background: {rgba(self.text, 0.18)};
    border-radius: 4px;
    min-width: 28px;
}}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{
    width: 0;
    background: transparent;
}}
QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {{
    background: transparent;
}}
"""


def mention_qss(theme: Theme) -> str:
    """输入框 @ 成员弹层（输入条内嵌，不继承卡片样式，需单独注入）。"""
    popup_bg = "#2a2a2a" if theme.is_dark else "#ffffff"
    return f"""
#gcMentionPopup {{
    background: {popup_bg};
    border: 1px solid {theme.border};
    border-radius: 12px;
}}
QListWidget#gcMentionList {{
    background: transparent;
    border: none;
    outline: none;
    padding: 4px;
}}
QListWidget#gcMentionList::item {{
    border-radius: 7px;
    padding: 0;
}}
QListWidget#gcMentionList::item:selected,
QListWidget#gcMentionList::item:selected:active,
QListWidget#gcMentionList::item:selected:!active {{
    background: {theme.accent};
    color: {theme.accent_text};
}}
QListWidget#gcMentionList QScrollBar:vertical {{
    background: transparent;
    width: 6px;
    margin: 0;
}}
QListWidget#gcMentionList QScrollBar::handle:vertical {{
    background: {rgba(theme.text, 0.18)};
    border-radius: 3px;
    min-height: 20px;
}}
QListWidget#gcMentionList QScrollBar::add-line:vertical,
QListWidget#gcMentionList QScrollBar::sub-line:vertical {{
    height: 0;
    background: transparent;
}}
"""


def emoji_qss(theme: Theme) -> str:
    """输入框 emoji 面板（输入条内嵌）。"""
    popup_bg = "#262626" if theme.is_dark else "#ffffff"
    return f"""
#gcEmojiPopup {{
    background: {popup_bg};
    border: 1px solid {theme.border};
    border-radius: 10px;
}}
QPushButton#gcEmojiBtn {{
    background: transparent;
    border: none;
    border-radius: 6px;
    font-size: 18px;
}}
QPushButton#gcEmojiBtn:hover {{
    background: {rgba(theme.accent, 0.18)};
}}
"""


def dialog_qss(theme: Theme) -> str:
    """新建/编辑频道、模型选择、添加成员对话框样式。"""
    ff = theme.font_family.replace("'", "")
    fs = theme.font_size
    window_bg = "#1f1f1f" if theme.is_dark else "#ffffff"
    popup_bg = "#262626" if theme.is_dark else "#ffffff"
    check_icon = Path(__file__).with_name(
        "check_dark.svg"
        if contrast_text(theme.accent) == "#1a1a1a"
        else "check_light.svg"
    ).as_posix()
    return f"""
QDialog, QDialog#gcInlineForm {{ background: {window_bg}; }}
QLabel {{ color: {theme.text}; font-family: '{ff}'; font-size: {fs}px; }}
QLabel#gcDialogTitle {{ font-size: {fs + 3}px; font-weight: 600; }}
QLabel#gcDialogLabel {{ color: {theme.text_secondary}; font-size: {fs - 1}px; }}
QLabel#gcDialogDesc {{ color: {theme.text_secondary}; font-size: {fs - 2}px; }}
QLabel#gcDialogWarn {{ color: {theme.danger}; font-size: {fs - 2}px; }}
QLineEdit, QComboBox {{
    background: {theme.card_bg};
    border: 1px solid {theme.border};
    border-radius: 6px;
    color: {theme.text};
    padding: 5px 8px;
    min-height: 24px;
    font-family: '{ff}';
    font-size: {fs}px;
}}
QLineEdit:focus, QComboBox:focus {{ border: 1px solid {theme.accent}; }}
QComboBox QAbstractItemView {{
    background: {popup_bg};
    color: {theme.text};
    border: 1px solid {theme.border};
    selection-background-color: {theme.accent};
    selection-color: {theme.accent_text};
    outline: none;
}}
QCheckBox {{ color: {theme.text}; font-family: '{ff}'; font-size: {fs}px; spacing: 8px; }}
QCheckBox::indicator {{
    width: 16px;
    height: 16px;
    border: 1px solid {rgba(theme.text, 0.42)};
    border-radius: 4px;
    background: transparent;
}}
QCheckBox::indicator:hover {{ border-color: {rgba(theme.accent, 0.75)}; }}
QCheckBox::indicator:checked {{
    background: {theme.accent};
    border-color: {theme.accent};
    image: url("{check_icon}");
}}
QPushButton {{
    background: {theme.hover};
    border: 1px solid {theme.border};
    border-radius: 6px;
    color: {theme.text};
    padding: 6px 16px;
    min-width: 70px;
    font-family: '{ff}';
    font-size: {fs}px;
}}
QPushButton:hover {{ background: {rgba(theme.accent, 0.18)}; }}
QPushButton:default {{ background: {theme.accent}; color: {theme.accent_text}; border: none; }}
QScrollArea {{ background: transparent; border: none; }}
QScrollArea > QWidget > QWidget {{ background: transparent; }}
QFrame#gcDialogLine {{ color: {theme.border}; max-height: 1px; }}
QFrame#gcMemberRow {{
    background: {theme.card_bg};
    border: 1px solid {theme.border};
    border-radius: 9px;
}}
QLabel#gcMemberName {{ color: {theme.text}; font-weight: 600; }}
QLabel#gcMemberDesc {{ color: {theme.text_secondary}; }}
QPushButton#gcModelBtn {{
    background: transparent;
    border: 1px solid {theme.border};
    border-radius: 6px;
    color: {theme.text_secondary};
    padding: 4px 8px;
    text-align: left;
}}
QPushButton#gcModelBtn:hover {{ border-color: {theme.accent}; color: {theme.text}; }}
QListWidget#gcPickerList {{
    background: {theme.card_bg};
    border: 1px solid {theme.border};
    border-radius: 8px;
    color: {theme.text};
    outline: none;
    padding: 4px;
    font-family: '{ff}';
    font-size: {fs}px;
}}
QListWidget#gcPickerList::item {{
    padding: 7px 8px;
    border-radius: 5px;
    border-bottom: 1px solid {theme.border};
}}
QListWidget#gcPickerList::item:selected {{
    background: {theme.accent};
    color: {theme.accent_text};
}}
QSpinBox {{
    background: {theme.card_bg};
    border: 1px solid {theme.border};
    border-radius: 6px;
    color: {theme.text};
    padding: 3px 6px;
    min-height: 22px;
    font-family: '{ff}';
    font-size: {fs}px;
}}
"""


def from_ctx(ctx: Dict[str, Any]) -> Theme:
    colors = (ctx or {}).get("colors") or {}
    is_dark = bool((ctx or {}).get("is_dark", True))
    text = colors.get("text_primary") or ("#f2f2f2" if is_dark else "#1f1f1f")
    secondary = colors.get("text_secondary") or (
        "rgba(255,255,255,0.62)" if is_dark else "rgba(0,0,0,0.55)"
    )
    border = colors.get("border") or (
        "rgba(255,255,255,0.14)" if is_dark else "rgba(0,0,0,0.12)"
    )
    accent = colors.get("accent") or ("#4c9aff" if is_dark else "#2878dc")
    card_bg = colors.get("card_bg") or (
        "rgba(255,255,255,0.06)" if is_dark else "rgba(0,0,0,0.035)"
    )
    return Theme(
        is_dark=is_dark,
        text=text,
        text_secondary=secondary,
        border=border,
        accent=accent,
        accent_text=contrast_text(accent),
        card_bg=card_bg,
        bubble="rgba(255,255,255,0.075)" if is_dark else "rgba(0,0,0,0.045)",
        bubble_user=rgba(accent, 0.20),
        hover="rgba(255,255,255,0.08)" if is_dark else "rgba(0,0,0,0.05)",
        danger=colors.get("danger") or ("#ff6b6b" if is_dark else "#d64545"),
        font_family=str(ctx.get("font_family") or "Microsoft YaHei"),
        font_size=int(ctx.get("font_size") or 14),
    )


_AVATAR_PALETTE = [
    "#4c9aff",
    "#22b8a6",
    "#f0a020",
    "#b06bff",
    "#e0568c",
    "#3fbf6f",
    "#d97757",
    "#6d8cff",
]


def avatar_color(name: str) -> str:
    total = sum(ord(ch) for ch in (name or "?"))
    return _AVATAR_PALETTE[total % len(_AVATAR_PALETTE)]
