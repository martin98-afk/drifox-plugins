# -*- coding: utf-8 -*-
"""预览页外壳：主题变量 + 顶栏 / 菜单 / 确认弹窗 / 状态条 / 空态（纯函数，无 Qt 依赖）。

工具栏、菜单、确认框、状态栏全部是页面内 HTML/CSS/JS（不再用 Qt 控件），
交互经 QWebChannel 桥 docxbridge 回到 DocxWindowCard。
各渲染器只负责内容 HTML，_load_html 统一用 inject_page 包上这份外壳。
"""

import json
from html import escape

# 文档扩展名 → 顶栏类型徽标文字
KIND_LABELS = {
    ".docx": "DOCX",
    ".pptx": "PPTX",
    ".xlsx": "XLSX",
    ".xlsm": "XLSX",
    ".csv": "CSV",
    ".xmind": "XMIND",
    ".mmd": "MERMAID",
    ".mermaid": "MERMAID",
}

# 空态展示的支持格式顺序（由 DocxWindowCard 按实际注册表过滤后传入）
EMPTY_FORMAT_ORDER = (".docx", ".pptx", ".xlsx", ".xlsm", ".csv", ".xmind", ".mmd", ".mermaid")

_BOOT_JS = (
    "window.onerror = function(msg){ document.title = 'JS错误: ' + msg;"
    " if (window.__bridge && window.__bridge.report_error)"
    " window.__bridge.report_error(String(msg)); return false; };"
    "if (window.qt && qt.webChannelTransport) {"
    " new QWebChannel(qt.webChannelTransport, function(ch) {"
    " window.__bridge = ch.objects.docxbridge; }); }"
)


def js_json(value):
    """JSON 字面量安全内联进 HTML <script> / runJavaScript 源码。"""
    return json.dumps(value, ensure_ascii=False).replace("</", "<\\/")


def _rgba(color, alpha, fallback):
    s = str(color or "").strip()
    if s.startswith("#") and len(s) == 7:
        try:
            r, g, b = int(s[1:3], 16), int(s[3:5], 16), int(s[5:7], 16)
            return "rgba(%d,%d,%d,%s)" % (r, g, b, alpha)
        except ValueError:
            pass
    return fallback


def _font_stack(ff):
    name = str(ff or "Microsoft YaHei").replace("'", "").replace('"', "").strip()
    return "'%s', -apple-system, 'Segoe UI', 'PingFang SC', sans-serif" % name


def css_vars(theme=None):
    """theme_colors() 输出 → 外壳 CSS 自定义属性（--fd-*）。"""
    t = theme or {}
    dark = bool(t.get("is_dark", True))
    accent = t.get("accent") or ("#66c6ff" if dark else "#0078d4")
    shadow = (
        "0 1px 2px rgba(0,0,0,.40), 0 14px 36px rgba(0,0,0,.45)" if dark
        else "0 1px 2px rgba(0,0,0,.08), 0 12px 30px rgba(0,0,0,.16)"
    )
    return {
        "--fd-font": _font_stack(t.get("ff")),
        "--fd-text": t.get("text") or ("rgba(255,255,255,0.90)" if dark else "rgba(0,0,0,0.85)"),
        "--fd-text2": t.get("secondary") or ("rgba(255,255,255,0.58)" if dark else "rgba(0,0,0,0.55)"),
        "--fd-muted": t.get("muted") or ("#8b98ad" if dark else "#666666"),
        "--fd-bg": t.get("raised") or ("#1d2533" if dark else "#f5f5f5"),
        "--fd-bar": t.get("surface") or ("#161e2d" if dark else "#ffffff"),
        "--fd-surface": t.get("surface") or ("#161e2d" if dark else "#ffffff"),
        "--fd-border": t.get("border") or ("rgba(128,128,128,0.25)" if dark else "rgba(0,0,0,0.18)"),
        "--fd-hover": t.get("hover") or ("rgba(255,255,255,0.10)" if dark else "rgba(0,0,0,0.08)"),
        "--fd-accent": accent,
        "--fd-accent-soft": _rgba(accent, ".16", "rgba(102,198,255,.16)"),
        "--fd-accent-ink": "#10202e" if dark else "#ffffff",
        "--fd-danger": "#d9534f",
        "--fd-shadow": shadow,
        "--fd-bar-h": "48px",
    }


def _svg(paths):
    return (
        '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7"'
        ' stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' + paths + "</svg>"
    )


_ICON_OPEN = _svg(
    '<path d="M3 7.5V6a1 1 0 0 1 1-1h4.2l1.8 2H19a1 1 0 0 1 1 1v1.5"/>'
    '<path d="M3.2 9.5h18.1l-2.1 8.6a1.4 1.4 0 0 1-1.4 1.1H5.4a1.4 1.4 0 0 1-1.4-1.1z"/>'
)
_ICON_PICK = _svg('<path d="M5 3l6.2 16 2.2-6.6L20 10.2z"/>')
_ICON_PENCIL = _svg(
    '<path d="M4 20h4L19.2 8.8a1.5 1.5 0 0 0 0-2.1l-1.9-1.9a1.5 1.5 0 0 0-2.1 0L4 16z"/>'
    '<path d="M13.5 6.5l4 4"/>'
)
_ICON_MORE = _svg(
    '<circle cx="5" cy="12" r="1.5" fill="currentColor" stroke="none"/>'
    '<circle cx="12" cy="12" r="1.5" fill="currentColor" stroke="none"/>'
    '<circle cx="19" cy="12" r="1.5" fill="currentColor" stroke="none"/>'
)
_ICON_SEND = _svg('<path d="M21 3L10 14"/><path d="M21 3l-6.5 18-4.5-7-7-4.5z"/>')
_ICON_TRASH = _svg(
    '<path d="M4 7h16"/><path d="M9 7V5h6v2"/>'
    '<path d="M6.5 7l.8 12.2a1 1 0 0 0 1 .8h7.4a1 1 0 0 0 1-.8L17.5 7"/>'
)
_ICON_REFRESH = _svg('<path d="M20 11a8 8 0 1 0-2.3 6.3"/><path d="M20 4v7h-7"/>')
_ICON_EXTERNAL = _svg(
    '<path d="M14 4h6v6"/><path d="M20 4l-9 9"/>'
    '<path d="M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5"/>'
)
_ICON_ZOOM_IN = _svg(
    '<circle cx="11" cy="11" r="6.5"/><path d="M16 16l4.5 4.5"/>'
    '<path d="M11 8v6"/><path d="M8 11h6"/>'
)
_ICON_ZOOM_OUT = _svg('<circle cx="11" cy="11" r="6.5"/><path d="M16 16l4.5 4.5"/><path d="M8 11h6"/>')
_ICON_FILE = _svg(
    '<path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z"/>'
    '<path d="M14 3v5h5"/>'
)

_CSS = """
:root { __VARS__ }
* { box-sizing: border-box; }
html { height: 100%; }
body {
  margin: 0;
  padding-top: var(--fd-bar-h);
  min-height: 100%;
  background: var(--fd-bg);
  color: var(--fd-text);
  font-family: var(--fd-font);
  -webkit-font-smoothing: antialiased;
}

/* ── 顶栏 ── */
#fd-bar {
  position: fixed; top: 0; left: 0; right: 0; z-index: 200;
  height: var(--fd-bar-h);
  display: flex; align-items: center; gap: 10px;
  padding: 0 10px 0 12px;
  background: var(--fd-bar);
  border-bottom: 1px solid var(--fd-border);
  user-select: none;
}
#fd-bar .fd-doc { display: flex; align-items: center; gap: 8px; min-width: 0; flex: 1 1 auto; }
#fd-kind {
  flex: 0 0 auto;
  display: inline-flex; align-items: center; justify-content: center;
  min-width: 38px; height: 22px; padding: 0 6px;
  border-radius: 6px;
  background: var(--fd-accent-soft);
  color: var(--fd-accent);
  font-size: 10px; font-weight: 700; letter-spacing: .04em;
}
#fd-name {
  min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
  font-size: 13px; font-weight: 600; color: var(--fd-text);
}
#fd-bar .fd-actions { display: flex; align-items: center; gap: 4px; flex: 0 0 auto; }

.fd-btn {
  display: inline-flex; align-items: center; justify-content: center; gap: 5px;
  height: 30px; padding: 0 9px;
  border: 1px solid transparent; border-radius: 7px;
  background: transparent; color: var(--fd-text2);
  font-family: inherit; font-size: 12.5px; font-weight: 500;
  line-height: 1; cursor: pointer; white-space: nowrap;
  transition: background .12s, color .12s, border-color .12s;
}
.fd-btn:hover { background: var(--fd-hover); color: var(--fd-text); }
.fd-btn:focus { outline: none; }
.fd-btn:focus-visible { outline: 2px solid var(--fd-accent); outline-offset: -2px; }
.fd-btn svg { width: 15px; height: 15px; flex: 0 0 auto; }
/* Servo 切换深浅色时给 SVG 图元显式指定颜色。 */
.fd-btn svg path, .fd-mi svg path { stroke: var(--fd-text2); }
.fd-btn.primary svg path, .fd-btn:hover svg path, .fd-mi:hover svg path { stroke: var(--fd-text); }
.fd-btn.on svg path { stroke: var(--fd-accent); }
#fd-btn-retry svg path { stroke: var(--fd-danger); }
#fd-btn-send svg path { stroke: var(--fd-accent-ink); }
#fd-btn-more svg circle { fill: var(--fd-text2); }
.fd-btn.on {
  background: var(--fd-accent-soft); color: var(--fd-accent);
  border-color: var(--fd-accent-soft);
}
.fd-btn.primary { border-color: var(--fd-border); background: var(--fd-surface); color: var(--fd-text); }
.fd-btn.primary:hover { background: var(--fd-hover); }
#fd-btn-send { background: var(--fd-accent); color: var(--fd-accent-ink); font-weight: 600; }
#fd-btn-retry { color: var(--fd-danger); border-color: var(--fd-danger); }
#fd-btn-send:hover, #fd-btn-retry:hover { opacity: .84; }
#fd-bar .fd-btn[hidden] { display: none; }
@media (max-width: 700px) {
  #fd-btn-open span, #fd-btn-pick span, #fd-btn-annotate span:first-of-type { display: none; }
  #fd-bar .fd-actions { gap: 2px; }
}
@media (max-width: 500px) {
  #fd-bar { padding-inline: 6px; gap: 4px; }
  #fd-bar .fd-btn { padding-inline: 6px; gap: 3px; }
  #fd-bar .fd-doc { gap: 4px; }
}
@media (max-width: 380px) {
  #fd-bar #fd-kind, #fd-bar #fd-btn-send span, #fd-bar #fd-btn-retry span { display: none; }
  #fd-bar .fd-btn { padding-inline: 4px; }
}
.fd-btn.icon { width: 30px; padding: 0; }
.fd-btn[disabled] { opacity: .38; pointer-events: none; }

.fd-badge {
  display: inline-flex; align-items: center; justify-content: center;
  min-width: 16px; height: 16px; padding: 0 4px;
  border-radius: 999px;
  background: var(--fd-accent); color: var(--fd-accent-ink);
  font-size: 10px; font-weight: 700;
}

/* ── 更多菜单 ── */
#fd-menu {
  position: fixed; top: calc(var(--fd-bar-h) - 4px); right: 8px; z-index: 230;
  display: none; min-width: 208px; padding: 5px;
  background: var(--fd-surface);
  border: 1px solid var(--fd-border);
  border-radius: 10px;
  box-shadow: var(--fd-shadow);
}
#fd-menu.on { display: block; }
.fd-mi {
  display: flex; align-items: center; gap: 8px; width: 100%;
  padding: 7px 9px; border: 0; border-radius: 6px;
  background: transparent; color: var(--fd-text);
  font-family: inherit; font-size: 12.5px; text-align: left; cursor: pointer;
}
.fd-mi:hover { background: var(--fd-hover); }
.fd-mi svg { width: 14px; height: 14px; flex: 0 0 auto; color: var(--fd-text2); }
.fd-mi .k { margin-left: auto; color: var(--fd-muted); font-size: 11px; }
.fd-mi[disabled] { opacity: .38; pointer-events: none; }
.fd-sep { height: 1px; margin: 4px 6px; background: var(--fd-border); }

/* ── 状态条 ── */
#fd-status {
  position: fixed; left: 50%; bottom: 16px; z-index: 215;
  transform: translate(-50%, 6px);
  max-width: 86%; padding: 7px 14px;
  border-radius: 999px;
  background: var(--fd-surface);
  border: 1px solid var(--fd-border);
  box-shadow: var(--fd-shadow);
  color: var(--fd-text2); font-size: 12px; line-height: 1.35;
  white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
  opacity: 0; pointer-events: none;
  transition: opacity .18s ease, transform .18s ease;
}
#fd-status.on { opacity: 1; transform: translate(-50%, 0); }

/* ── 确认弹窗 ── */
#fd-modal {
  position: fixed; top: 0; right: 0; bottom: 0; left: 0; z-index: 300;
  display: none; align-items: center; justify-content: center;
  background: rgba(0, 0, 0, 0.46);
}
#fd-modal.on { display: flex; }
.fd-dialog {
  width: 86%; max-width: 330px; padding: 16px 16px 14px;
  background: var(--fd-surface);
  border: 1px solid var(--fd-border);
  border-radius: 12px;
  box-shadow: var(--fd-shadow);
}
.fd-dlg-title { font-size: 14px; font-weight: 600; color: var(--fd-text); margin-bottom: 6px; }
.fd-dlg-text { font-size: 12.5px; line-height: 1.55; color: var(--fd-text2); margin-bottom: 14px; }
.fd-dlg-actions { display: flex; justify-content: flex-end; gap: 8px; }
.fd-dlg-actions .fd-btn { height: 30px; padding: 0 14px; border-color: var(--fd-border); }
.fd-dlg-actions .fd-btn.ghost { background: transparent; color: var(--fd-text2); }
.fd-dlg-actions .fd-btn.danger { background: var(--fd-danger); border-color: var(--fd-danger); color: #ffffff; }

/* ── 拖放遮罩 ── */
#fd-drop {
  position: fixed; top: 0; right: 0; bottom: 0; left: 0; z-index: 400;
  display: none; align-items: center; justify-content: center;
  background: var(--fd-accent-soft);
}
#fd-drop.on { display: flex; }
.fd-drop-card {
  padding: 14px 24px; border-radius: 12px;
  background: var(--fd-surface); border: 1px solid var(--fd-accent);
  color: var(--fd-text); font-size: 14px; font-weight: 600;
  box-shadow: var(--fd-shadow);
}

/* ── 空态 ── */
.fd-empty {
  min-height: calc(100vh - var(--fd-bar-h));
  display: flex; flex-direction: column; align-items: center; justify-content: center;
  padding: 28px 24px 48px; text-align: center;
}
.fd-empty-icon {
  width: 64px; height: 64px; border-radius: 18px;
  display: flex; align-items: center; justify-content: center;
  background: var(--fd-accent-soft); color: var(--fd-accent);
  margin-bottom: 16px;
}
.fd-empty-icon svg { width: 30px; height: 30px; }
.fd-empty h1 { margin: 0 0 6px; font-size: 20px; font-weight: 600; color: var(--fd-text); }
.fd-empty-sub { margin: 0 0 18px; font-size: 13px; color: var(--fd-text2); }
.fd-cta {
  display: inline-flex; align-items: center; justify-content: center; gap: 6px;
  height: 36px; padding: 0 20px; border-radius: 9px; border: 0;
  background: var(--fd-accent); color: var(--fd-accent-ink);
  font-family: inherit; font-size: 13px; font-weight: 600; cursor: pointer;
}
.fd-cta:hover { opacity: .9; }
.fd-cta svg { width: 15px; height: 15px; }
.fd-formats { display: flex; flex-wrap: wrap; gap: 6px; justify-content: center; margin: 20px 0 0; }
.fd-formats span {
  padding: 3px 8px; border-radius: 6px;
  background: var(--fd-hover); color: var(--fd-muted);
  font-size: 10.5px; font-weight: 600; letter-spacing: .05em;
}
.fd-tips { list-style: none; margin: 22px 0 0; padding: 0; display: flex; flex-direction: column; gap: 6px; }
.fd-tips li { font-size: 12px; color: var(--fd-muted); }
.fd-tips b { color: var(--fd-text2); font-weight: 600; margin-right: 4px; }
"""


def _toolbar_html():
    return (
        '<div id="fd-bar">'
        '<div class="fd-doc">'
        '<span id="fd-kind" style="display:none"></span>'
        '<span id="fd-name">未打开文档</span>'
        '</div>'
        '<div class="fd-actions">'
        '<button type="button" id="fd-btn-open" class="fd-btn primary" title="打开文件">'
        + _ICON_OPEN + "<span>打开</span></button>"
        '<button type="button" id="fd-btn-pick" class="fd-btn" disabled'
        ' title="拾取元素：点击回填锚点、上下文与截图（Esc 退出）">'
        + _ICON_PICK + "<span>拾取</span></button>"
        '<button type="button" id="fd-btn-annotate" class="fd-btn" disabled'
        ' title="标注：点击元素写注释，可批量发送给模型（Esc 退出）">'
        + _ICON_PENCIL + '<span>标注</span>'
        '<span id="fd-ann-count" class="fd-badge" style="display:none">0</span></button>'
        '<button type="button" id="fd-btn-retry" class="fd-btn" hidden title="草稿仅保留在当前窗口">'
        + _ICON_REFRESH + "<span>重试保存</span></button>"
        '<button type="button" id="fd-btn-send" class="fd-btn" hidden title="将标注引用放进对话输入框">'
        + _ICON_SEND + "<span>发送标注</span></button>"
        '<button type="button" id="fd-btn-more" class="fd-btn icon" title="更多">'
        + _ICON_MORE + "</button>"
        "</div>"
        "</div>"
    )


def _menu_item(mid, icon, label):
    return (
        '<button type="button" id="%s" class="fd-mi" role="menuitem">%s<span>%s</span>'
        '<span class="k"></span></button>' % (mid, icon, label)
    )


def _menu_html():
    return (
        '<div id="fd-menu" role="menu">'
        + _menu_item("fd-mi-send", _ICON_SEND, "发送标注")
        + _menu_item("fd-mi-clear", _ICON_TRASH, "清空标注")
        + _menu_item("fd-mi-reload", _ICON_REFRESH, "重新加载文档")
        + _menu_item("fd-mi-external", _ICON_EXTERNAL, "用系统程序打开")
        + '<div class="fd-sep"></div>'
        + _menu_item("fd-mi-zoom-in", _ICON_ZOOM_IN, "增大字号")
        + _menu_item("fd-mi-zoom-out", _ICON_ZOOM_OUT, "减小字号")
        + "</div>"
    )


def _overlays_html():
    return (
        '<div id="fd-modal" role="presentation">'
        '<div class="fd-dialog" role="dialog" aria-modal="true">'
        '<div class="fd-dlg-title" id="fd-dlg-title"></div>'
        '<div class="fd-dlg-text" id="fd-dlg-text"></div>'
        '<div class="fd-dlg-actions">'
        '<button type="button" class="fd-btn ghost" id="fd-dlg-cancel">取消</button>'
        '<button type="button" class="fd-btn danger" id="fd-dlg-ok"></button>'
        "</div>"
        "</div>"
        "</div>"
        '<div id="fd-status" role="status"></div>'
        '<div id="fd-drop"><div class="fd-drop-card">松开以打开文件</div></div>'
    )


_JS = r"""
(function () {
  var S = { ready: false, count: 0 };
  var statusTimer = null;
  var pendingOk = null;

  function $(id) { return document.getElementById(id); }
  function call(name) {
    var b = window.__bridge;
    if (b && b[name]) { try { b[name](); } catch (e) {} }
  }

  /* Python 通过 runJavaScript 调用的状态口：按钮态、body 类、标题、badge 全由 Python 驱动 */
  window.__ui = {
    setState: function (p) {
      if (!p) return;
      if ('doc' in p) {
        var nm = $('fd-name');
        nm.textContent = p.doc || '未打开文档';
        nm.title = p.doc || '';
      }
      if ('kind' in p) {
        var kd = $('fd-kind');
        kd.textContent = p.kind || '';
        kd.style.display = p.kind ? '' : 'none';
      }
      if ('ready' in p) S.ready = !!p.ready;
      if ('pick' in p) {
        $('fd-btn-pick').classList.toggle('on', !!p.pick);
        document.body.classList.toggle('pick', !!p.pick);
      }
      if ('annotate' in p) {
        $('fd-btn-annotate').classList.toggle('on', !!p.annotate);
        document.body.classList.toggle('annotate', !!p.annotate);
      }
      if ('count' in p) {
        S.count = p.count || 0;
        var bd = $('fd-ann-count');
        bd.textContent = S.count;
        bd.style.display = S.count > 0 ? 'inline-flex' : 'none';
        $('fd-mi-send').querySelector('.k').textContent = S.count > 0 ? (S.count + ' 条') : '';
      }
      var on = S.ready;
      $('fd-btn-send').hidden = !on || S.count <= 0;
      if ('dirty' in p) $('fd-btn-retry').hidden = !p.dirty;
      $('fd-btn-pick').disabled = !on;
      $('fd-btn-annotate').disabled = !on;
      $('fd-mi-send').disabled = !on || S.count <= 0;
      $('fd-mi-clear').disabled = !on || S.count <= 0;
      $('fd-mi-reload').disabled = !on;
      $('fd-mi-external').disabled = !on;
      $('fd-mi-zoom-in').disabled = !on;
      $('fd-mi-zoom-out').disabled = !on;
    },
    setTheme: function (t) {
      if (!t) return;
      var st = document.documentElement.style;
      for (var k in t) st.setProperty(k, t[k]);
    },
    status: function (text) {
      var el = $('fd-status');
      if (!el) return;
      el.textContent = text || '';
      if (!text) { el.classList.remove('on'); return; }
      el.classList.add('on');
      if (statusTimer) clearTimeout(statusTimer);
      statusTimer = setTimeout(function () { el.classList.remove('on'); }, 4500);
    },
    dropOn: function (on) {
      var el = $('fd-drop');
      if (el) el.classList.toggle('on', !!on);
    },
    confirmClear: function (n) {
      $('fd-dlg-title').textContent = '清空标注';
      $('fd-dlg-text').textContent = '确定删除全部 ' + n + ' 条标注？删除后不可恢复。';
      $('fd-dlg-ok').textContent = '清空';
      pendingOk = function () { call('ui_clear_annotations'); };
      $('fd-modal').classList.add('on');
      $('fd-dlg-cancel').focus();
    }
  };

  function closeMenu() { var m = $('fd-menu'); if (m) m.classList.remove('on'); }
  function closeModal(commit) {
    $('fd-modal').classList.remove('on');
    var fn = pendingOk; pendingOk = null;
    if (commit && fn) fn();
  }

  $('fd-btn-send').addEventListener('click', function () { call('ui_send_annotations'); });
  $('fd-btn-retry').addEventListener('click', function () { call('ui_retry_save'); });
  $('fd-btn-open').addEventListener('click', function () { call('ui_open'); });
  $('fd-btn-pick').addEventListener('click', function () { call('ui_toggle_pick'); });
  $('fd-btn-annotate').addEventListener('click', function () { call('ui_toggle_annotate'); });
  $('fd-btn-more').addEventListener('click', function (ev) {
    ev.stopPropagation();
    $('fd-menu').classList.toggle('on');
  });
  $('fd-menu').addEventListener('click', function (ev) { ev.stopPropagation(); });
  $('fd-mi-send').addEventListener('click', function () { closeMenu(); call('ui_send_annotations'); });
  $('fd-mi-clear').addEventListener('click', function () { closeMenu(); call('ui_request_clear_annotations'); });
  $('fd-mi-reload').addEventListener('click', function () { closeMenu(); call('ui_reload'); });
  $('fd-mi-external').addEventListener('click', function () { closeMenu(); call('ui_open_external'); });
  $('fd-mi-zoom-in').addEventListener('click', function () { closeMenu(); call('ui_zoom_in'); });
  $('fd-mi-zoom-out').addEventListener('click', function () { closeMenu(); call('ui_zoom_out'); });
  document.addEventListener('click', closeMenu);

  $('fd-dlg-cancel').addEventListener('click', function () { closeModal(false); });
  $('fd-dlg-ok').addEventListener('click', function () { closeModal(true); });
  $('fd-modal').addEventListener('click', function (ev) {
    if (ev.target === $('fd-modal')) closeModal(false);
  });

  var eo = $('fd-empty-open');
  if (eo) eo.addEventListener('click', function () { call('ui_open'); });

  /* 弹窗/菜单的 Esc 在捕获阶段处理并掐断传播，不让拾取/标注脚本退出模式 */
  document.addEventListener('keydown', function (ev) {
    if (ev.key === 'Escape') {
      if ($('fd-modal').classList.contains('on')) {
        ev.preventDefault(); ev.stopPropagation(); closeModal(false); return;
      }
      if ($('fd-menu').classList.contains('on')) {
        ev.preventDefault(); ev.stopPropagation(); closeMenu(); return;
      }
    } else if (ev.key === 'Enter' && $('fd-modal').classList.contains('on')) {
      if (ev.target && ev.target.tagName === 'BUTTON') return;
      ev.preventDefault(); ev.stopPropagation(); closeModal(true);
    }
  }, true);

  if (window.__fdInit) window.__ui.setState(window.__fdInit);
})();
"""


def inject_page(html, *, theme=None, state=None):
    """给渲染器 HTML 注入外壳（样式 + 顶栏/菜单/弹窗/状态条 + 交互脚本）。幂等。"""
    if 'id="fd-bar"' in html:
        return html
    css = _CSS.replace("__VARS__", "; ".join(
        "%s: %s" % (k, v) for k, v in css_vars(theme).items()
    ) + ";")
    head_add = '<style id="fd-chrome-style">%s</style>' % css
    body_add = (
        _toolbar_html() + _menu_html() + _overlays_html()
        + "<script>window.__fdInit = %s;</script>" % js_json(state or {})
        + "<script>%s</script>" % _JS
    )
    head_at = html.lower().rfind("</head>")
    html = html[:head_at] + head_add + html[head_at:] if head_at >= 0 else head_add + html
    body_at = html.lower().rfind("</body>")
    return html[:body_at] + body_add + html[body_at:] if body_at >= 0 else html + body_add


def empty_page(*, formats=()):
    """空态内容页：未打开文档时的欢迎界面（外壳由 inject_page 统一加）。"""
    chips = "".join("<span>%s</span>" % escape(str(f)) for f in formats)
    parts = [
        '<!DOCTYPE html><html><head><meta charset="utf-8">',
        '<script src="qrc:///qtwebchannel/qwebchannel.js"></script>',
        "<script>%s</script>" % _BOOT_JS,
        "</head><body>",
        '<div class="fd-empty">',
        '<div class="fd-empty-icon">%s</div>' % _ICON_FILE,
        "<h1>文件设计</h1>",
        '<p class="fd-empty-sub">拖入文件，或点击下方按钮打开</p>',
        '<button type="button" class="fd-cta" id="fd-empty-open">%s打开文件</button>' % _ICON_OPEN,
        '<div class="fd-formats">%s</div>' % chips,
        '<ul class="fd-tips">',
        "<li><b>拾取</b>点击元素，回填锚点、上下文与截图</li>",
        "<li><b>标注</b>给元素写注释，一键发送给模型</li>",
        "<li><b>拖拽</b>文件可直接拖到窗口任意位置</li>",
        "</ul></div></body></html>",
    ]
    return "".join(parts)
