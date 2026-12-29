"""主题可读性回归。按 Qt 前端默认的不透明窗口、150/255 面板和透明助手正文验算。"""

from pathlib import Path

import pytest

yaml = pytest.importorskip("yaml")
THEMES = sorted((Path(__file__).parents[1] / "plugins").glob("*/themes/*/*.yaml"))


def rgba(value):
    if value.startswith("#"):
        return (*bytes.fromhex(value[1:]), 1.0)
    red, green, blue, alpha = map(float, value[5:-1].split(","))
    return red, green, blue, alpha / 255 if alpha > 1 else alpha


def blend(top, bottom, opacity=1):
    if isinstance(top, str):
        top = rgba(top)
    weight = opacity * (top[3] if len(top) == 4 else 1)
    return tuple(round(a * weight + b * (1 - weight)) for a, b in zip(top[:3], bottom))


def luminance(rgb):
    def linear(channel):
        v = channel / 255
        return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4

    return sum(coef * linear(v) for coef, v in zip((0.2126, 0.7152, 0.0722), rgb))


def ratio(foreground, background):
    dark, light = sorted(
        [luminance(blend(foreground, background)), luminance(background)]
    )
    return (light + 0.05) / (dark + 0.05)


def surfaces(theme):
    """用反色极值模拟壁纸像素。壁纸不取样，避免漏掉动画中途的亮帧。"""
    colors = theme["colors"]
    layers = theme.get("backgrounds", {})
    legacy = theme.get("background", {})
    window = (
        layers.get("window") or legacy.get("window_bg") or legacy.get("chat_list") or {}
    )
    pixel = (0, 0, 0) if theme["mode"] == "light" else (255, 255, 255)
    base = rgba(colors["content_bg"])[:3]
    if "color" in window:
        base = blend(window["color"], base)
    if "image" in window:
        base = blend(pixel, base, window.get("opacity", 1))
    if "animation" in window:
        base = blend(pixel, base, window["animation"].get("opacity", 1))

    panel = blend(rgba(colors["card_bg"])[:3], base, 150 / 255)
    sidebar = layers.get("sidebar", {})
    side = blend(sidebar["color"], panel) if "color" in sidebar else panel
    if "image" in sidebar:
        side = blend(pixel, side, sidebar.get("opacity", 1))

    scene = layers.get("chat", layers.get("scene", {}))
    opacity = scene.get("opacity", 1)
    chat = blend(scene["color"], panel, opacity) if "color" in scene else panel
    if "image" in scene:
        chat = blend(pixel, chat, opacity)
    if "dim" in scene:
        chat = blend(scene["dim"], chat, opacity)
    return chat, side


@pytest.mark.parametrize("path", THEMES, ids=lambda path: path.stem)
def test_theme_readability(path):
    theme = yaml.safe_load(path.read_text(encoding="utf-8"))
    colors = theme["colors"]
    chat, side = surfaces(theme)
    card = rgba(colors["card_bg"])[:3]
    content = rgba(colors["content_bg"])[:3]

    def check(keys, *backgrounds, minimum=4.5):
        for key in keys.split():
            for bg in backgrounds:
                score = ratio(colors[key], bg)
                assert score >= minimum, (key, bg, score)

    check("text_primary text_secondary text_muted accent", side, content, card)
    check("assistant_card_text assistant_card_muted assistant_card_accent", chat)
    check("tool_title tool_title_mcp tool_title_subagent search_highlight", card, chat)
    check("card_placeholder_text", card)
    check("agent_btn_text_active", blend(colors["agent_btn_bg_active"], card))
    check(
        "text_primary",
        blend(colors["selected_bg"], side),
        blend(colors["hover_bg"], side),
    )
    for edge in ("start", "end"):
        normal = blend(colors[f"input_bg_{edge}"], chat)
        focus = blend(colors[f"input_focus_bg_{edge}"], chat)
        check("input_text input_placeholder", normal)
        check("input_focus_text", focus)
        check("input_focus_border", normal, focus, minimum=3)
        for state in ("send_btn_", "send_btn_hover_"):
            check("button_text_on_accent", rgba(colors[state + edge])[:3])

    check("button_text_on_accent", rgba(colors["accent"])[:3])
    # 这些令牌同时作为 CSS 变量注入 Web 视图，整数 alpha 会被浏览器截断成不透明。
    for key in ("hover_bg", "selected_bg", "text_secondary"):
        if colors[key].startswith("rgba"):
            assert 0 < float(colors[key].split(",")[-1][:-1]) < 1

    hover = blend(colors["hover_bg"], card)
    selected = blend(colors["selected_bg"], card)
    assert ratio(hover, card) > 1.08
    assert ratio(selected, hover) > 1.12
    assert (
        ratio(colors["scrollbar_handle_hover_bg"], card)
        > ratio(colors["scrollbar_handle_bg"], card)
        > 1.8
    )
    assert "input_glow_preset" in colors or "input_glow_ambient_alpha" in colors
