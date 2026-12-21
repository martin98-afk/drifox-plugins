# -*- coding: utf-8 -*-
"""通用格式 HTML 骨架（纯函数，无 Qt 依赖）。

所有新格式 renderer 共用：qrc qwebchannel.js + _BOOT_JS/_ANNOTATE_JS/_PICK_JS
+ window.__restored + note-box DOM + 拾取/标注 hover 样式。
"""

import json
from html import escape

from .html_renderer import _ANNOTATE_CSS, _ANNOTATE_JS, _BOOT_JS, _MARQUEE_JS, _NOTE_BOX, _PICK_JS

_BASE_CSS = (
    ":root { --accent: %(accent)s; } "
    "* { box-sizing: border-box; } "
    "html, body { margin: 0; padding: 0; } "
    "body { background: %(outer)s; color: #1a1a1a; "
    "font-family: 'Microsoft YaHei', sans-serif; font-size: 14px; } "
    "body.pick [data-anchor] { cursor: crosshair; } "
    "body.pick [data-anchor]:hover { outline: 2px solid var(--accent); outline-offset: 1px; } "
)

def wrap_html(body_html, *, outer="#1d2533", accent="#66c6ff", restored=None,
              extra_css="", extra_js="", head_html=""):
    """拼装完整 HTML。extra_css / extra_js / head_html 原样写入，百分号无需转义。

    head_html 插在 _BOOT_JS 之后（保证 window.onerror 先注册），用于内联大体积库。
    """
    css = _BASE_CSS % {"accent": accent, "outer": outer} + _ANNOTATE_CSS + extra_css
    restored_json = json.dumps(restored or [], ensure_ascii=False)
    return (
        '<!DOCTYPE html><html><head><meta charset="utf-8">'
        f"<style>{css}</style>"
        '<script src="qrc:///qtwebchannel/qwebchannel.js"></script>'
        f"<script>{_BOOT_JS}</script>"
        f"{head_html}"
        f"<script>window.__restored = {restored_json};</script>"
        "</head><body>"
        f"{body_html}"
        f"{_NOTE_BOX}"
        f"<script>{extra_js}</script>"
        f"<script>{_ANNOTATE_JS}</script>"
        f"<script>{_MARQUEE_JS}</script>"
        f"<script>{_PICK_JS}</script></body></html>"
    )


def e(s):
    return escape(str(s if s is not None else ""), quote=True)


def ink_for(bg, dark="#d7e2f0", light="#3d4d63"):
    """按背景亮度选前景色；解析失败按深色处理（沿用旧默认）。"""
    h = str(bg or "").strip()
    if h.startswith("#") and len(h) == 7:
        try:
            r, g, b = int(h[1:3], 16), int(h[3:5], 16), int(h[5:7], 16)
        except ValueError:
            return dark
        return dark if (r * 299 + g * 587 + b * 114) // 1000 < 128 else light
    return dark

# 视图工具：滚动容器按住拖拽平移（拾取/标注态自动让位，不干扰点击语义）
_VIEW_JS = (
    "window.__enableDrag = function(el){"
    " if (!el || el.__dragOn) return;"
    " el.__dragOn = true;"
    " var down = false, sx = 0, sy = 0, sl = 0, st = 0, moved = false;"
    " el.addEventListener('mousedown', function(ev){"
    "  if (ev.button !== 0) return;"
    "  if (document.body.classList.contains('pick') ||"
    "      document.body.classList.contains('annotate')) return;"
    "  if (ev.target.closest && ev.target.closest('#note-box')) return;"
    "  down = true; moved = false;"
    "  sx = ev.clientX; sy = ev.clientY; sl = el.scrollLeft; st = el.scrollTop; });"
    " window.addEventListener('mousemove', function(ev){"
    "  if (!down) return;"
    "  var dx = ev.clientX - sx, dy = ev.clientY - sy;"
    "  if (!moved && Math.abs(dx) + Math.abs(dy) > 4){"
    "   moved = true; el.style.cursor = 'grabbing';"
    "   var sel = window.getSelection && window.getSelection();"
    "   if (sel && sel.removeAllRanges) sel.removeAllRanges(); }"
    "  if (moved){ el.scrollLeft = sl - dx; el.scrollTop = st - dy; } });"
    " window.addEventListener('mouseup', function(){"
    "  if (down){ down = false; el.style.cursor = 'grab'; } });"
    " el.style.cursor = 'grab'; };"
)
