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
    assert "Math.min(ax + 12" in js and "Math.min(ay + 14" in js
    # 定位不再以元素 bbox 的左上角决定弹窗位置
    assert "window.innerWidth - 300" not in js
