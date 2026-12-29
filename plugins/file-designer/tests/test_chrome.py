# -*- coding: utf-8 -*-
"""chrome 外壳（顶栏 / 菜单 / 弹窗 / 状态条 / 空态）与标注定位纯函数单测。

Run: python -m pytest plugins/file-designer/tests/test_chrome.py -q --noconftest
"""
import importlib.util
import sys
from pathlib import Path

PLUGIN = Path(__file__).resolve().parents[1]


def _load(filename, mod_name):
    spec = importlib.util.spec_from_file_location(mod_name, PLUGIN / "ui" / filename)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[mod_name] = mod
    spec.loader.exec_module(mod)
    return mod


chrome = _load("chrome.py", "fd_probe_chrome")


def _page():
    return "<!DOCTYPE html><html><head></head><body><p>hi</p></body></html>"


def test_inject_page_adds_toolbar_and_script():
    html = chrome.inject_page(_page(), theme={"is_dark": True}, state={"ready": True})
    assert 'id="fd-bar"' in html
    for ident in ("fd-btn-open", "fd-btn-pick", "fd-btn-annotate", "fd-btn-more",
                  "fd-menu", "fd-modal", "fd-status", "fd-drop"):
        assert ('id="%s"' % ident) in html
    assert "window.__ui" in html and "fd-chrome-style" in html
    assert "--fd-accent" in html
    # 注入在 head/body 关闭标签之前
    assert html.index("fd-chrome-style") < html.index("</head>")
    assert html.index("fd-btn-open") < html.index("</body>")


def test_inject_page_is_idempotent():
    once = chrome.inject_page(_page(), theme={}, state={})
    twice = chrome.inject_page(once, theme={}, state={})
    assert twice == once
    assert once.count('id="fd-bar"') == 1


def test_inject_state_escapes_script_end():
    html = chrome.inject_page(
        _page(), theme={}, state={"doc": "</script><b>x</b>", "kind": "DOCX"}
    )
    assert "</script><b>x</b>" not in html
    assert "<\\/script>" in html


def test_css_vars_follow_theme():
    dark = chrome.css_vars({"is_dark": True, "accent": "#66c6ff",
                            "raised": "#1d2533", "surface": "#161e2d"})
    light = chrome.css_vars({"is_dark": False, "accent": "#0078d4",
                             "raised": "#f5f5f5", "surface": "#ffffff"})
    assert dark["--fd-bg"] == "#1d2533" and dark["--fd-bar"] == "#161e2d"
    assert light["--fd-bg"] == "#f5f5f5" and light["--fd-bar"] == "#ffffff"
    assert dark["--fd-accent-soft"].startswith("rgba(102,198,255")
    assert light["--fd-accent-soft"].startswith("rgba(0,120,212")


def test_empty_page_has_cta_and_formats():
    html = chrome.inject_page(
        chrome.empty_page(formats=["DOCX", "XLSX"]),
        theme={"is_dark": False}, state={"ready": False},
    )
    assert 'id="fd-empty-open"' in html
    assert "<span>DOCX</span>" in html and "<span>XLSX</span>" in html
    assert "文件设计" in html


def test_toolbar_js_calls_bridge_slots():
    js = chrome._JS
    for slot in ("ui_open", "ui_toggle_pick", "ui_toggle_annotate",
                 "ui_send_annotations", "ui_request_clear_annotations",
                 "ui_reload", "ui_open_external", "ui_zoom_in", "ui_zoom_out"):
        assert slot in js
    assert "confirmClear" in js
    assert js.count("(") == js.count(")") and js.count("{") == js.count("}")


def test_annotate_popup_follows_mouse_position():
    mod = _load("html_renderer.py", "fd_probe_html_renderer")
    assert "window.__openNote(el2, ev.clientX, ev.clientY)" in mod._PICK_JS
    assert "__openNoteMulti(hits, ev.clientX, ev.clientY)" in mod._MARQUEE_JS
    js = mod._ANNOTATE_JS
    assert "__openNoteMulti = function(els, px, py)" in js
    # 与内置浏览器 annot.js 一致：点击位置左侧弹出，放不下时改到右侧，再夹进视口
    assert "px - w - 16" in js and "x = px + 32" in js
    assert "Math.min(left + vw - w - 10, x)" in js and "Math.min(Math.max(low, y), high - h)" in js
    # 无坐标时使用目标几何中心，保留顶栏和提示条所占的区域。
    assert "rect.left + rect.width / 2" in js and "rect.top + rect.height / 2" in js
    assert "bar.getBoundingClientRect().bottom" in js and "status.getBoundingClientRect().top" in js
    assert "window.innerWidth - 300" not in js
    # Esc 取消、外部点击保存、Enter 提交
    assert "window.__noteOpen){ ev.preventDefault(); ev.stopPropagation();" in mod._PICK_JS
    assert "__closeNote(true); return;" in mod._PICK_JS
    assert "window.__closeNote(true); } });" in js

def test_annotate_marks_live_in_overlay_not_in_text_flow():
    """角标画在覆盖层，不往原文 DOM 插节点、不改背景。"""
    mod = _load("html_renderer.py", "fd_probe_html_renderer")
    js = mod._ANNOTATE_JS
    css = mod._ANNOTATE_CSS
    assert "note-layer" in css and ".nbadge" in css and ".nbox" in css
    assert "border-radius: 50% 50% 50% 4px" in css and "background: #2f80ed" in css
    assert "insertBefore" not in js and "amark" not in js
    assert "classList.add('annotated')" not in js
    assert "note-layer" in js and "nbadge" in js
    # 胶囊编辑弹窗与浏览器编辑器同款
    assert "border-radius: 23px" in css and "nb-input" in mod._NOTE_BOX
    assert "nb-del" in mod._NOTE_BOX and "nb-save" in mod._NOTE_BOX
    assert "textarea" not in mod._NOTE_BOX

def test_annotate_captures_styles_for_model():
    mod = _load("html_renderer.py", "fd_probe_html_renderer")
    js = mod._ANNOTATE_JS
    assert "window.__stylesOf" in js
    assert "window.__styleEl" in js
    assert "getComputedStyle(window.__styleEl(el))" in js
    assert "JSON.stringify(styles)" in js
    assert "annotate_added" in js


def _pkg_mods(*names):
    import types
    pkg = types.ModuleType("fd_probe2")
    pkg.__path__ = [str(PLUGIN / "ui")]
    sys.modules["fd_probe2"] = pkg
    out = []
    for name in names:
        spec = importlib.util.spec_from_file_location(
            "fd_probe2." + name, PLUGIN / "ui" / (name + ".py"))
        mod = importlib.util.module_from_spec(spec)
        sys.modules["fd_probe2." + name] = mod
        spec.loader.exec_module(mod)
        out.append(mod)
    return out

def test_all_renderers_use_shared_note_shell():
    """docx/pptx/generic 都走共享标注 CSS + 胶囊 note-box，无旧内联角标样式。"""
    html_mod, generic, pptx = _pkg_mods("html_renderer", "generic_renderer", "pptx_renderer")
    outputs = (
        html_mod.render_html([]),
        generic.wrap_html('<p data-anchor="0">x</p>'),
        pptx.render_pptx_html({"w_pt": 720, "h_pt": 540, "slides": []}),
    )
    for out in outputs:
        assert "note-layer" in out and "nb-input" in out
        assert "amark" not in out and "annotated" not in out
        assert "border-radius: 50% 50% 50% 4px" in out
