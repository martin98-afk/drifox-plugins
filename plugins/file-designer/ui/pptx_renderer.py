# -*- coding: utf-8 -*-
"""pptx 中间结构 → HTML（固定画布绝对定位，拾取/标注 JS 复用 docx 实现）。"""

import json
import math
from html import escape

from .html_renderer import _ANNOTATE_JS, _BOOT_JS, _PICK_JS

_CSS = (
    ":root { --accent: %(accent)s; } "
    "* { box-sizing: border-box; } "
    "html, body { margin: 0; padding: 0; } "
    "body { background: %(outer)s; font-family: 'Microsoft YaHei', sans-serif; } "
    ".deck { padding: 22px 0 48px; zoom: 1; } "
    ".slide { position: relative; margin: 18px auto; overflow: hidden; border-radius: 4px; "
    "box-shadow: 0 1px 2px rgba(0,0,0,0.16), 0 14px 36px rgba(0,0,0,0.30); } "
    ".shp { position: absolute; overflow: hidden; } "
    ".shp.tbl { overflow: visible; } "
    "svg.lines { position: absolute; left: 0; top: 0; width: 100%%; height: 100%%; "
    "overflow: visible; pointer-events: none; } "
    ".shp.txt { display: flex; flex-direction: column; padding: 3.6pt 7.2pt; } "
    ".shp.txt > p { margin: 0; } "
    ".shp img { width: 100%%; height: 100%%; object-fit: contain; } "
    ".shp table { border-collapse: collapse; table-layout: fixed; width: 100%%; height: 100%%; } "
    ".shp td { border: 1px solid #8a8a8a; padding: 2pt 4pt; vertical-align: top; "
    "font-size: 12pt; color: #1a1a1a; overflow: hidden; } "
    ".unsupported { display: flex; align-items: center; justify-content: center; "
    "border: 1px dashed #b8860b; background: #fffbe6; color: #8a6d3b; font-size: 12pt; } "
    "body.pick [data-anchor] { cursor: crosshair; } "
    "body.pick [data-anchor]:hover { outline: 2px solid var(--accent); outline-offset: 1px; } "
    "body.annotate [data-anchor] { cursor: text; } "
    "body.annotate [data-anchor]:hover { outline: 2px dashed #e6a23c; outline-offset: 1px; } "
    "[data-anchor].annotated { outline: 2px solid rgba(230,162,60,0.55); } "
    ".amark { position: absolute; left: 0; top: 0; z-index: 5; display: inline-block; "
    "min-width: 1.35em; padding: 0 0.28em; border-radius: 4px; background: #e6a23c; "
    "color: #fff; font-size: 10pt; text-align: center; font-weight: bold; } "
    "#note-box { position: fixed; z-index: 99; background: #fffdf2; border: 1px solid #e6c27a; "
    "border-radius: 10px; padding: 10px; box-shadow: 0 8px 28px rgba(0,0,0,0.28); width: 292px; } "
    "#note-box textarea { width: 100%%; height: 60px; box-sizing: border-box; background: #ffffff; "
    "border: 1px solid #d8d2c0; border-radius: 7px; color: #1f2430; font-family: inherit; "
    "font-size: 12.5px; padding: 6px 8px; resize: vertical; } "
    "#note-box .nbtns { margin-top: 8px; text-align: right; } "
    "#note-box button { border: 1px solid #d8d2c0; background: #ffffff; color: #333333; "
    "border-radius: 6px; padding: 4px 12px; margin-left: 6px; cursor: pointer; font-size: 12px; } "
    "#note-box button.primary { background: #e6a23c; color: #fff; border-color: #e6a23c; "
    "font-weight: 600; } "
    "#note-box button.danger { background: #d9534f; color: #fff; border-color: #d9534f; display: none; } "
)


def render_pptx_html(model, *, outer="#1d2533", accent="#66c6ff", restored=None):
    w, h = model.get("w_pt"), model.get("h_pt")
    slides = "".join(_render_slide(s, w, h) for s in model.get("slides") or [])
    css_vars = {"accent": accent, "outer": outer}
    restored_json = json.dumps(restored or [], ensure_ascii=False)
    assets_json = json.dumps(model.get("assets") or {})
    return (
        '<!DOCTYPE html><html><head><meta charset="utf-8">'
        f"<style>{_CSS % css_vars}</style>"
        '<script src="qrc:///qtwebchannel/qwebchannel.js"></script>'
        f"<script>{_BOOT_JS}</script>"
        f"<script>window.__restored = {restored_json};</script>"
        f"<script>window.__assets = {assets_json};</script>"
        "</head><body>"
        f'<div class="deck" id="deck">{slides}</div>'
        '<div id="note-box" style="display:none">'
        '<textarea placeholder="输入对选中元素的注释…"></textarea>'
        '<div class="nbtns"><button class="danger" onclick="window.__deleteNote()">删除</button>'
        '<button onclick="window.__closeNote(false)">取消</button>'
        '<button class="primary" onclick="window.__closeNote(true)">保存注释</button></div></div>'
        f"<script>{_ASSETS_JS}</script>"
        f"<script>{_ANNOTATE_JS}</script>"
        f"<script>{_PICK_JS}</script></body></html>"
    )

_ASSETS_JS = (
    "(function(){var A=window.__assets||{};"
    "document.querySelectorAll('img[data-asset]').forEach(function(im){"
    " var d=A[im.getAttribute('data-asset')]; if(d) im.src=d; });"
    "document.querySelectorAll('[data-bg-asset]').forEach(function(el){"
    " var d=A[el.getAttribute('data-bg-asset')]; if(d) el.style.backgroundImage='url(\"'+d+'\")'; });"
    "})();"
)


def _render_slide(slide, w, h):
    w = w or 0
    h = h or 0
    bg = slide.get("bg") or "#ffffff"
    bg_attr = ""
    if slide.get("bg_asset"):
        bg_attr = f' data-bg-asset="{escape(slide["bg_asset"], quote=True)}"'
    shapes_all = slide.get("shapes") or []
    lines = [sh for sh in shapes_all if sh.get("kind") == "line"]
    others = [sh for sh in shapes_all if sh.get("kind") != "line"]
    shapes = _render_lines_svg(lines) + "".join(_render_shape(sh) for sh in others)
    return (
        f'<section class="slide" style="width:{w}pt;height:{h}pt;background:{bg}"{bg_attr}>'
        f"{shapes}</section>"
    )

_DASH_GAP = {"dashed": "6,4", "dotted": "1.5,3"}

def _render_lines_svg(lines):
    if not lines:
        return ""
    body = "".join(_line_svg(sh) for sh in lines)
    return f'<svg class="lines">{body}</svg>'

def _line_svg(sh):
    x1, y1, x2, y2 = sh["x1"], sh["y1"], sh["x2"], sh["y2"]
    color = escape(str(sh.get("color") or "#333333"), quote=True)
    wpt = max(float(sh.get("width_pt") or 0.75), 0.5)
    dash = _DASH_GAP.get(sh.get("dash") or "")
    da = f' stroke-dasharray="{dash}"' if dash else ""
    seg = f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{color}" stroke-width="{wpt:g}"{da}/>'
    arrow = ""
    if sh.get("tail"):
        x2, y2, poly = _arrow_at(x1, y1, x2, y2, color)
        arrow += poly
    if sh.get("head"):
        x1, y1, poly2 = _arrow_at(x2, y2, x1, y1, color)
        arrow += poly2
    if arrow:
        seg = f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{color}" stroke-width="{wpt:g}"{da}/>'
    return seg + arrow

def _arrow_at(fx, fy, tx, ty, color):
    """在 t 端画实心三角箭头（方向 f→t），返回缩短后的 (tx,ty) 与 polygon。"""
    dx, dy = tx - fx, ty - fy
    ln = math.hypot(dx, dy) or 1.0
    ux, uy = dx / ln, dy / ln
    bx, by = tx - ux * 7.0, ty - uy * 7.0
    nx, ny = -uy, ux
    pts = (f"{tx:.2f},{ty:.2f} {bx + nx * 2.6:.2f},{by + ny * 2.6:.2f} "
           f"{bx - nx * 2.6:.2f},{by - ny * 2.6:.2f}")
    return round(bx, 2), round(by, 2), f'<polygon points="{pts}" fill="{color}"/>'


def _render_shape(sh):
    st = (f"left:{sh['left']}pt;top:{sh['top']}pt;"
          f"width:{sh['width']}pt;height:{sh['height']}pt;")
    anchor = escape(sh["anchor"], quote=True)
    kind = sh.get("kind")
    if kind == "text":
        inner = _render_paras(sh.get("paras") or [])
        st += f"justify-content:{_valign(sh.get('valign'))};"
        if sh.get("fill"):
            st += f"background:{sh['fill']};"
        if sh.get("line"):
            st += f"border:1pt solid {sh['line']};"
        klass = "shp txt"
    elif kind == "image":
        if sh.get("src"):
            inner = f'<img src="{sh["src"]}" alt="">'
        else:
            inner = f'<img data-asset="{escape(sh.get("asset") or "", quote=True)}" alt="">'
        klass = "shp img"
    elif kind == "table":
        inner = _render_table(sh)
        klass = "shp tbl"
    elif kind == "shape":
        if sh.get("fill"):
            st += f"background:{sh['fill']};"
        if sh.get("line"):
            st += f"border:1pt solid {sh['line']};"
        inner = ""
        klass = "shp shp-solid"
    else:
        inner = f'<div class="unsupported">{escape(sh.get("label") or "不支持")}</div>'
        klass = "shp unsupported-box"
    return f'<div class="{klass}" data-anchor="{anchor}" style="{st}">{inner}</div>'


def _valign(value):
    if value == "middle":
        return "center"
    if value == "bottom":
        return "flex-end"
    return "flex-start"


def _render_paras(paras):
    out = []
    for p in paras:
        style = []
        if p.get("align"):
            style.append(f"text-align:{p['align']}")
        if p.get("space_before_pt"):
            style.append(f"margin-top:{p['space_before_pt']}pt")
        if p.get("space_after_pt"):
            style.append(f"margin-bottom:{p['space_after_pt']}pt")
        if p.get("line"):
            style.append(f"line-height:{p['line']}")
        elif p.get("line_pt"):
            style.append(f"line-height:{p['line_pt']}pt")
        if p.get("level"):
            style.append(f"margin-left:{p['level'] * 18}pt")
        st = f' style="{";".join(style)}"' if style else ""
        inner = "".join(_render_run(r) for r in p.get("runs") or [])
        out.append(f"<p{st}>{inner}</p>")
    return "".join(out)


def _render_run(run):
    text = escape(run.get("text") or "")
    if not text:
        return ""
    style = []
    if run.get("size_pt"):
        style.append(f"font-size:{run['size_pt']:g}pt")
    if run.get("color"):
        style.append(f"color:{run['color']}")
    if run.get("font"):
        style.append(f"font-family:'{escape(str(run['font']).replace(chr(39), ''), quote=True)}'")
    if run.get("bold"):
        text = f"<strong>{text}</strong>"
    if run.get("italic"):
        text = f"<em>{text}</em>"
    if run.get("underline"):
        text = f"<u>{text}</u>"
    if style:
        text = f'<span style="{escape(";".join(style), quote=True)}">{text}</span>'
    return text


def _render_table(sh):
    widths = sh.get("col_widths") or []
    total = sum(w for w in widths if w)
    parts = []
    if total > 0:
        cols = "".join(
            f'<col style="width:{round(w * 100.0 / total, 1)}%">' if w else "<col>"
            for w in widths
        )
        parts.append(f"<colgroup>{cols}</colgroup>")
    for row in sh.get("rows") or []:
        parts.append("<tr>")
        for cell in row:
            span = ""
            if cell.get("colspan"):
                span += f' colspan="{cell["colspan"]}"'
            if cell.get("rowspan"):
                span += f' rowspan="{cell["rowspan"]}"'
            parts.append(f"<td{span}>{escape(cell.get('text') or '')}</td>")
        parts.append("</tr>")
    return "<table>" + "".join(parts) + "</table>"
