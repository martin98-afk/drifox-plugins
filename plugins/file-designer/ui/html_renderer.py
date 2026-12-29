# -*- coding: utf-8 -*-
"""中间结构 → 完整 HTML（纯函数，无 Qt 依赖）。

页面固定白纸黑字（Word 文档本色），外围背景随主题传入；
拾取态由 body.pick 驱动 CSS hover 高亮；QWebChannel 桥对象名固定 docxbridge。
"""

import json
from html import escape


M = "http://schemas.openxmlformats.org/officeDocument/2006/math"

_HEADING_TAGS = {1: "h1", 2: "h2", 3: "h3", 4: "h4"}

_CSS = (
    ":root { --doc-fs: 15px; --accent: %(accent)s; } "
    "* { box-sizing: border-box; } "
    "html, body { margin: 0; padding: 0; } "
    "body { background: %(outer)s; font-family: 'Microsoft YaHei', sans-serif; } "
    ".page { max-width: 860px; margin: 26px auto 48px; background: #ffffff; color: #1a1a1a; "
    "padding: 56px 72px; border-radius: 6px; "
    "box-shadow: 0 1px 2px rgba(0,0,0,0.16), 0 14px 36px rgba(0,0,0,0.28); "
    "font-size: var(--doc-fs); line-height: 1.75; "
    "font-family: %(page_font)s 'SimSun', 'Microsoft YaHei', serif; } "
    "h1, h2, h3, h4 { line-height: 1.35; color: #000; "
    "font-family: 'Microsoft YaHei', 'SimHei', sans-serif; } "
    "h1 { font-size: 1.52em; margin: 0.8em 0 0.45em; } "
    "h2 { font-size: 1.33em; margin: 0.75em 0 0.4em; } "
    "h3 { font-size: 1.19em; margin: 0.7em 0 0.35em; } "
    "h4 { font-size: 1.05em; margin: 0.6em 0 0.3em; } "
    "p { margin: 0.45em 0; } "
    "p.doc-p, h1.doc-p, h2.doc-p, h3.doc-p, h4.doc-p { margin: 0.35em 0; } "
    ".lnum { display: inline-block; margin-right: 0.45em; } "
    "img { max-width: 100%%; height: auto; } "
    "figure { margin: 0.8em 0; text-align: center; } "
    "table { border-collapse: collapse; margin: 0.6em 0; width: 100%%; } "
    "td, th { border: 1px solid #9c9c9c; padding: 4px 8px; vertical-align: top; } "
    "td > p.cp { margin: 0; } "
    "body.pick [data-anchor] { cursor: crosshair; } "
    "body.pick [data-anchor]:hover { outline: 2px solid var(--accent); "
    "outline-offset: 1px; background: %(tint)s; } "
    ".sheet { position: relative; background: #ffffff; color: #1a1a1a; "
    "margin: 18px auto; border-radius: 4px; "
    "box-shadow: 0 1px 2px rgba(0,0,0,0.16), 0 12px 32px rgba(0,0,0,0.28); "
    "font-size: var(--doc-fs); line-height: 1.65; overflow: hidden; } "
    ".sheet-head { position: absolute; text-align: left; "
    "color: #444; line-height: 1.3; overflow: hidden; } "
    ".sheet-head img { max-height: 36pt; max-width: 80%%; } "
    ".sheet-foot { position: absolute; text-align: left; "
    "color: #555; line-height: 1.3; overflow: hidden; } "
    ".pageno { position: absolute; text-align: center; "
    "color: #777; font-size: 0.72em; } "
    ".sheet-body { height: 100%%; overflow: hidden; } "
    ".mr { font-family: 'Cambria Math', 'Cambria', serif; font-style: italic; } "
    ".mrb { font-weight: bold; } "
    ".frac { display: inline-block; vertical-align: middle; text-align: center; margin: 0 2px; } "
    ".frac .num { display: block; border-bottom: 1px solid currentColor; padding: 0 4px; } "
    ".frac .den { display: block; padding: 0 4px; } "
    ".rad .radsig { border-top: 1px solid currentColor; padding: 0 2px; } "
    ".raddeg { font-size: 0.7em; vertical-align: super; margin-right: 1px; } "
    "sub, sup { font-size: 0.72em; } "
    ".nary .nlim { display: inline-flex; flex-direction: column; font-size: 0.72em; "
    "vertical-align: middle; line-height: 1.1; margin-left: -2px; } "
    ".mathbox { display: inline-block; border: 1px dashed #b8860b; background: #fffbe6; "
    "padding: 1px 6px; border-radius: 3px; font-family: 'Cambria Math', serif; } "
)

# 标注覆盖层（与内置浏览器批注统一）：角标/高亮框画在视口固定层上，不改动原文 DOM
_ANNOTATE_CSS = (
    "#note-layer { position: fixed; left: 0; top: 0; width: 100vw; height: 100vh; "
    "pointer-events: none; overflow: hidden; z-index: 150; } "
    ".nbadge { position: absolute; width: 26px; height: 26px; padding: 0; margin: 0; "
    "border: 2px solid #ffffff; border-radius: 50% 50% 50% 4px; background: #2f80ed; "
    "color: #ffffff; font: 600 12px/1 -apple-system, 'Segoe UI', 'PingFang SC', 'Microsoft YaHei', sans-serif; "
    "display: flex; align-items: center; justify-content: center; "
    "box-shadow: 0 2px 10px rgba(0, 0, 0, .32); cursor: pointer; pointer-events: auto; "
    "box-sizing: border-box; user-select: none; z-index: 2; } "
    ".nbox { position: absolute; border: 2px solid #2f80ed; background: rgba(47, 128, 237, .07); "
    "border-radius: 3px; box-sizing: border-box; pointer-events: none; display: none; z-index: 1; } "
    "body.annotate [data-anchor] { cursor: crosshair; } "
    "body.annotate [data-anchor]:hover { outline: 2px solid rgba(47, 128, 237, .8); outline-offset: 1px; } "
    "#note-box { position: fixed; z-index: 220; display: flex; align-items: center; gap: 4px; "
    "width: 300px; height: 46px; padding: 0 8px; margin: 0; background: #ffffff; "
    "border: 1px solid rgba(0, 0, 0, .06); border-radius: 23px; "
    "box-shadow: 0 12px 34px rgba(0, 0, 0, .18); box-sizing: border-box; "
    "font: 13.5px/1.3 -apple-system, 'Segoe UI', 'PingFang SC', 'Microsoft YaHei', sans-serif; } "
    "#note-box input.nb-input { flex: 1; min-width: 0; height: 34px; padding: 0 4px; margin: 0; "
    "border: 0; background: transparent; color: #1f2329; font: inherit; outline: none; "
    "box-sizing: border-box; } "
    "#note-box input.nb-input::placeholder { color: #9ca3af; } "
    "#note-box button { padding: 0; margin: 0; border: 0; background: transparent; cursor: pointer; "
    "display: inline-flex; align-items: center; justify-content: center; flex-shrink: 0; "
    "box-sizing: border-box; } "
    "#note-box button.nb-del { width: 28px; height: 28px; border-radius: 50%; color: #9ca3af; display: none; } "
    "#note-box button.nb-del:hover { color: #ef4444; } "
    "#note-box button.nb-save { width: 32px; height: 32px; border-radius: 50%; background: #b9bfc7; color: #ffffff; } "
    "#note-box button.nb-save:hover { background: #2f80ed; } "
    "#note-box svg { width: 17px; height: 17px; display: block; pointer-events: none; } "
    "@media (max-width: 220px) { #note-box { padding: 0 3px; gap: 2px; } "
    "#note-box button.nb-del, #note-box button.nb-save { width: 24px; height: 24px; } } "
)

_DEL_SVG = (
    '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" '
    'stroke-linecap="round" stroke-linejoin="round">'
    '<path d="M4 7h16"/><path d="M9 7V4h6v3"/><path d="M6 7l1 13h10l1-13"/></svg>'
)
_CHECK_SVG = (
    '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" '
    'stroke-linecap="round" stroke-linejoin="round">'
    '<path d="M5 12.5l4.3 4.3L19 7"/></svg>'
)
_NOTE_BOX = (
    '<div id="note-box" style="display:none">'
    '<button type="button" class="nb-del" title="删除标注" onclick="window.__deleteNote()">'
    + _DEL_SVG + '</button>'
    '<input type="text" class="nb-input" aria-label="标注评论" placeholder="添加评论…">'
    '<button type="button" class="nb-save" title="保存标注" onclick="window.__closeNote(true)">'
    + _CHECK_SVG + '</button>'
    '</div>'
)

_BOOT_JS = (
    "window.onerror = function(msg){"
    " document.title = 'JS错误: ' + msg;"
    " if (window.__bridge && window.__bridge.report_error) window.__bridge.report_error(String(msg));"
    " return false; };"
    "if (window.qt && qt.webChannelTransport) {"
    " new QWebChannel(qt.webChannelTransport, function(ch) {"
    " window.__bridge = ch.objects.docxbridge; }); }"
)

_PICK_JS = (
    "document.addEventListener('click', function(ev){"
    " if (window.__marqueeJustEnded){ window.__marqueeJustEnded = false; return; }"
    " if (ev.target.closest && ev.target.closest('#note-box, #note-layer')) return;"
    " if (window.__noteOpen){ window.__closeNote(true); return; }"
    " if (document.body.classList.contains('annotate')) {"
    "  var el2 = ev.target.closest('[data-anchor]');"
    "  if (el2) { ev.preventDefault(); ev.stopPropagation();"
    "   window.__openNote(el2, ev.clientX, ev.clientY); }"
    "  return; }"
    " var el = ev.target.closest('[data-anchor]');"
    " if (!el || !document.body.classList.contains('pick')) return;"
    " ev.preventDefault(); ev.stopPropagation();"
    " el.scrollIntoView({block: 'center'});"
    " var r = el.getBoundingClientRect();"
    " if (window.__bridge) window.__bridge.pick("
    " el.getAttribute('data-anchor'), r.left, r.top, r.width, r.height,"
    " (el.textContent || '').replace(/\\s+/g, ' ').slice(0, 200)); });"
    "document.addEventListener('keydown', function(ev){"
    " if (ev.key !== 'Escape') return;"
    " if (window.__noteOpen){ ev.preventDefault(); ev.stopPropagation();"
    "  window.__closeNote(false); return; }"
    " if (window.__bridge) window.__bridge.escape(); });"
)

_MARQUEE_JS = (
    "(function(){"
    " if (window.__marqueeInstalled) return; window.__marqueeInstalled = true;"
    " var down = false, sx = 0, sy = 0, moved = false, box = null;"
    " function active(){ return document.body.classList.contains('pick') ||"
    "  document.body.classList.contains('annotate'); }"
    " function ensureBox(){"
    "  if (!box){ box = document.createElement('div');"
    "   box.style.cssText = 'position:fixed;z-index:98;display:none;pointer-events:none;border:1px solid var(--accent);background:rgba(102,198,255,0.12);';"
    "   document.body.appendChild(box); }"
    "  return box; }"
    " function hitTest(x1, y1, x2, y2){"
    "  var hits = [];"
    "  document.querySelectorAll('[data-anchor]').forEach(function(el){"
    "   var r = el.getBoundingClientRect();"
    "   if (r.width <= 0 && r.height <= 0) return;"
    "   if (r.left < x2 && r.right > x1 && r.top < y2 && r.bottom > y1) hits.push(el); });"
    "  return hits; }"
    " document.addEventListener('mousedown', function(ev){"
    "  if (ev.button !== 0 || !active()) return;"
    "  if (ev.target.closest && ev.target.closest('#note-box, #note-layer')) return;"
    "  down = true; moved = false; sx = ev.clientX; sy = ev.clientY; });"
    " document.addEventListener('mousemove', function(ev){"
    "  if (!down) return;"
    "  var dx = ev.clientX - sx, dy = ev.clientY - sy;"
    "  if (!moved && Math.abs(dx) + Math.abs(dy) > 4){"
    "   moved = true;"
    "   var sel = window.getSelection && window.getSelection();"
    "   if (sel && sel.removeAllRanges) sel.removeAllRanges(); }"
    "  if (moved){ var b = ensureBox();"
    "   b.style.display = 'block';"
    "   b.style.left = Math.min(sx, ev.clientX) + 'px';"
    "   b.style.top = Math.min(sy, ev.clientY) + 'px';"
    "   b.style.width = Math.abs(ev.clientX - sx) + 'px';"
    "   b.style.height = Math.abs(ev.clientY - sy) + 'px'; } });"
    " document.addEventListener('mouseup', function(ev){"
    "  if (!down) return;"
    "  down = false;"
    "  if (!moved) return;"
    "  var r = box.getBoundingClientRect();"
    "  box.style.display = 'none';"
    "  var hits = hitTest(r.left, r.top, r.right, r.bottom);"
    "  if (!hits.length) return;"
    "  window.__marqueeJustEnded = true;"
    "  if (document.body.classList.contains('annotate')){"
    "   window.__openNoteMulti(hits, ev.clientX, ev.clientY); return; }"
    "  if (!window.__bridge) return;"
    "  if (hits.length === 1){"
    "   var el = hits[0]; el.scrollIntoView({block: 'center'});"
    "   var r1 = el.getBoundingClientRect();"
    "   window.__bridge.pick(el.getAttribute('data-anchor'), r1.left, r1.top,"
    "    r1.width, r1.height, (el.textContent || '').replace(/\\s+/g, ' ').slice(0, 200));"
    "   return; }"
    "  var items = hits.map(function(el2){"
    "   var r2 = el2.getBoundingClientRect();"
    "   return {anchor: el2.getAttribute('data-anchor'), x: r2.left, y: r2.top,"
    "    w: r2.width, h: r2.height,"
    "    preview: (el2.textContent || '').replace(/\\s+/g, ' ').slice(0, 200)}; });"
    "  window.__bridge.pick_many(JSON.stringify(items), r.left, r.top, r.width, r.height); });"
    "})();"
)

_PAGINATE_JS = (
    "function _mkSheet(pg, idx){"
    " var s = document.createElement('section'); s.className = 'sheet';"
    " s.style.width = pg.w_pt + 'pt'; s.style.height = pg.h_pt + 'pt';"
    " var m = pg.mar || {};"
    " s.style.paddingTop = m.top + 'pt'; s.style.paddingBottom = m.bottom + 'pt';"
    " s.style.paddingLeft = m.left + 'pt'; s.style.paddingRight = m.right + 'pt';"
    " var head = document.createElement('div'); head.className = 'sheet-head';"
    " head.style.top = (m.header * 0.5) + 'pt'; head.style.left = m.left + 'pt'; head.style.right = m.right + 'pt';"
    " function fill(s2){ return String(s2).replace(/\\{\\{page\\}\\}/g, idx + 1); }"
    " if (pg.header && pg.header.html) { head.setAttribute('data-anchor', 'header'); head.innerHTML = fill(pg.header.html); }"
    " var foot = document.createElement('div'); foot.className = 'sheet-foot';"
    " foot.style.bottom = (m.footer * 0.5) + 'pt'; foot.style.left = m.left + 'pt'; foot.style.right = m.right + 'pt';"
    " if (pg.footer && pg.footer.html) { foot.setAttribute('data-anchor', 'footer'); foot.innerHTML = fill(pg.footer.html); }"
    " var pn = document.createElement('div'); pn.className = 'pageno';"
    " pn.style.bottom = '6pt'; pn.style.left = m.left + 'pt'; pn.style.right = m.right + 'pt';"
    " pn.textContent = '- ' + (idx + 1) + ' -';"
    " if (pg.footer && pg.footer.html && pg.footer.html.indexOf('{{page}}') >= 0) pn.style.display = 'none';"
    " var body = document.createElement('div'); body.className = 'sheet-body';"
    " s.appendChild(head); s.appendChild(foot); s.appendChild(pn); s.appendChild(body);"
    " return s; }"
    "function paginate(){"
    " var flow = document.getElementById('flow');"
    " var pagesEl = document.getElementById('pages');"
    " var kids = [];"
    " while (pagesEl.firstChild) {"
    "  var sheet = pagesEl.firstChild;"
    "  var bodies = sheet.querySelectorAll('.sheet-body');"
    "  bodies.forEach(function(bd){ while (bd.firstChild) kids.push(bd.removeChild(bd.firstChild)); });"
    "  pagesEl.removeChild(sheet); }"
    " while (flow.firstChild) kids.push(flow.removeChild(flow.firstChild));"
    " var pg = Object.assign({}, window.__page || {}, window.__hdrftr || {});"
    " var probe = _mkSheet(pg, 0); pagesEl.appendChild(probe);"
    " var pbody = probe.querySelector('.sheet-body');"
    " var pageH = pbody.clientHeight || 700;"
    " pagesEl.removeChild(probe);"
    " var cur = null, curBody = null, idx = 0;"
    " function newPage(){ cur = _mkSheet(pg, idx); curBody = cur.querySelector('.sheet-body');"
    "  pagesEl.appendChild(cur); idx += 1; }"
    " function _splitTable(tbl){"
    "  var colgroup = null;"
    "  for (var c = tbl.firstElementChild; c; c = c.nextElementSibling){"
    "   if (c.tagName === 'COLGROUP'){ colgroup = c; break; } }"
    "  var rows = [];"
    "  (function collect(p){"
    "   for (var ch = p.firstElementChild; ch; ch = ch.nextElementSibling){"
    "    var t = ch.tagName;"
    "    if (t === 'TR') rows.push(ch);"
    "    else if (t === 'TBODY' || t === 'THEAD' || t === 'TFOOT') collect(ch); } })(tbl);"
    "  if (rows.length < 2) return;"
    "  var totalCols = colgroup ? colgroup.querySelectorAll('col').length : 0;"
    "  function spanSafe(tr){"
    "   if (!totalCols) return true;"
    "   var cs = tr.querySelectorAll('td,th'), sum = 0;"
    "   for (var k = 0; k < cs.length; k++) sum += parseInt(cs[k].getAttribute('colspan') || '1', 10) || 1;"
    "   return sum >= totalCols; }"
    "  var curTb = document.createElement('tbody');"
    "  for (var ch = tbl.firstElementChild; ch; ){"
    "   var nx = ch.nextElementSibling;"
    "   if (ch.tagName !== 'COLGROUP') tbl.removeChild(ch);"
    "   ch = nx; }"
    "  tbl.appendChild(curTb);"
    "  function newContPage(firstRow){"
    "   newPage();"
    "   var t2 = tbl.cloneNode(false);"
    "   if (colgroup) t2.appendChild(colgroup.cloneNode(true));"
    "   curTb = document.createElement('tbody');"
    "   t2.appendChild(curTb);"
    "   curBody.appendChild(t2);"
    "   if (firstRow) curTb.appendChild(firstRow); }"
    "  function _splitRow(tr){"
    "   var tds = tr.querySelectorAll('td,th');"
    "   var tr2 = tr.cloneNode(false), td2s = [], i, c;"
    "   for (i = 0; i < tds.length; i++){"
    "    var d = tds[i].cloneNode(false); td2s.push(d); tr2.appendChild(d); }"
    "   var guard = 0, movedAny = false;"
    "   while (curBody.scrollHeight > pageH && guard++ < 400){"
    "    var moved = false;"
    "    for (i = tds.length - 1; i >= 0; i--){"
    "     var src = tds[i], last = null, n = 0;"
    "     for (c = src.firstElementChild; c; c = c.nextElementSibling){"
    "      if (c.tagName === 'P'){ n++; last = c; } }"
    "     if (n > 1 && last){"
    "      td2s[i].appendChild(src.removeChild(last)); moved = true; movedAny = true;"
    "      break; } }"
    "    if (!moved) break; }"
    "   return movedAny ? tr2 : null; }"
    "  function _drainOversize(){"
    "   var guard = 0;"
    "   while (curBody.scrollHeight > pageH && curTb.children.length === 1 && guard++ < 60){"
    "    var tr2 = _splitRow(curTb.lastElementChild);"
    "    if (!tr2) break;"
    "    newContPage(tr2); } }"
    "  var ri = 0;"
    "  while (ri < rows.length){"
    "   _drainOversize();"
    "   curTb.appendChild(rows[ri]);"
    "   if (curBody.scrollHeight > pageH){"
    "    if (curTb.children.length > 1){"
    "     var popped = [curTb.removeChild(curTb.lastElementChild)];"
    "     while (!spanSafe(popped[0]) && curTb.children.length > 1){"
    "      popped.unshift(curTb.removeChild(curTb.lastElementChild)); }"
    "     newContPage();"
    "     for (var p2 = 0; p2 < popped.length; p2++) curTb.appendChild(popped[p2]);"
    "     _drainOversize(); }"
    "    else { _drainOversize(); } }"
    "   ri += 1; } }"
    " newPage();"
    " for (var i = 0; i < kids.length; i++){"
    "  var el = kids[i];"
    "  if (el.getAttribute('data-before') === '1' && curBody.children.length > 0) newPage();"
    "  curBody.appendChild(el);"
    "  if (el.getAttribute('data-after') === '1' && i < kids.length - 1 && curBody.children.length > 1){"
    "   newPage(); }"
    "  else if (curBody.scrollHeight > pageH && el.tagName === 'TABLE'){"
    "   _splitTable(el); }"
    "  else if (curBody.scrollHeight > pageH && curBody.children.length > 1){"
    "   curBody.removeChild(el); newPage(); curBody.appendChild(el); } }"
    " var all = pagesEl.querySelectorAll('.pageno');"
    " all.forEach(function(pn, i){ pn.textContent = '- ' + (i + 1) + ' -'; });"
    " var total = pagesEl.querySelectorAll('.sheet').length;"
    " pagesEl.querySelectorAll('.shtext').forEach(function(h){"
    "  if (h.textContent.indexOf('{{pages}}') >= 0)"
    "   h.textContent = h.textContent.replace(/\\{\\{pages\\}\\}/g, total); }); }"
    "window.addEventListener('load', paginate);"
)

_ANNOTATE_JS = r"""
window.__annotations = window.__restored || [];
window.__noteOpen = false;
window.__hoverSeq = null;
window.__activeSeq = null;
window.__badges = {};
window.__noteBoxes = [];
window.__STYLE_KEYS = ['font-size', 'font-family', 'font-weight', 'font-style', 'color',
 'background-color', 'line-height', 'text-align', 'text-decoration', 'letter-spacing', 'opacity'];
window.__anchorsOf = function(a){ return a.anchors || (a.anchor ? [a.anchor] : []); };
window.__findBySeq = function(seq){
 for (var i = 0; i < window.__annotations.length; i++)
  if (String(window.__annotations[i].seq) === String(seq)) return window.__annotations[i];
 return null; };
window.__elsOf = function(a){
 var out = [];
 window.__anchorsOf(a).forEach(function(anchor){
  document.querySelectorAll('[data-anchor="' + anchor + '"]').forEach(function(el){
   if (out.indexOf(el) < 0) out.push(el); }); });
 return out; };
window.__noteLayer = function(){
 var layer = document.getElementById('note-layer');
 if (!layer){ layer = document.createElement('div'); layer.id = 'note-layer';
  document.body.appendChild(layer); }
 return layer; };
window.__hideBoxes = function(){
 (window.__noteBoxes || []).forEach(function(b){ if (b.parentNode) b.parentNode.removeChild(b); });
 window.__noteBoxes = []; };
window.__showBoxes = function(els){
 window.__hideBoxes();
 var layer = window.__noteLayer();
 (els || []).slice(0, 8).forEach(function(el){
  var r = el.getBoundingClientRect();
  if (r.width <= 0 && r.height <= 0) return;
  var b = document.createElement('div');
  b.className = 'nbox';
  b.style.display = 'block';
  b.style.left = r.left + 'px'; b.style.top = r.top + 'px';
  b.style.width = r.width + 'px'; b.style.height = r.height + 'px';
  layer.appendChild(b); window.__noteBoxes.push(b); }); };
window.__placeBadge = function(badge, x, y){
 var vw = window.innerWidth || document.documentElement.clientWidth || 1000;
 var left = Math.max(2, Math.min(vw - 30, x - 2));
 badge.style.left = left + 'px';
 if (y < 74){
  badge.style.top = Math.max(2, y - 2) + 'px';
  badge.style.borderRadius = '4px 50% 50% 50%';
 } else {
  badge.style.top = (y - 26) + 'px';
  badge.style.borderRadius = '50% 50% 50% 4px'; } };
window.__refreshMarks = function(){
 var vw = window.innerWidth || document.documentElement.clientWidth || 0;
 var vh = window.innerHeight || document.documentElement.clientHeight || 0;
 (window.__annotations || []).forEach(function(a){
  var badge = (window.__badges || {})[String(a.seq)];
  if (!badge) return;
  var els = window.__elsOf(a);
  var r = null;
  for (var i = 0; i < els.length; i++){
   var rr = els[i].getBoundingClientRect();
   if (rr.width > 0 || rr.height > 0){ r = rr; break; } }
  if (!r){ badge.style.display = 'none'; return; }
  var onScreen = r.left < vw && r.top < vh && r.right > 0 && r.bottom > 0;
  badge.style.display = onScreen ? 'flex' : 'none';
  if (!onScreen) return;
  if (els[i].closest('table.grid')){
   badge.classList.add('sheet-note');
   badge.style.left = (r.right - 23) + 'px';
   badge.style.top = (r.top + Math.max(0, (r.height - 20) / 2)) + 'px';
  } else window.__placeBadge(badge, r.left, r.top); });
 var active = window.__hoverSeq || window.__activeSeq;
 if (active){
  var a2 = window.__findBySeq(active);
  if (a2) window.__showBoxes(window.__elsOf(a2)); else window.__hideBoxes();
 } else if (!window.__noteOpen){
  window.__hideBoxes(); } };
window.__renderMarks = function(){
 var layer = window.__noteLayer();
 layer.querySelectorAll('.nbadge').forEach(function(b){ b.parentNode.removeChild(b); });
 window.__badges = {};
 document.querySelectorAll('table.grid .has-note').forEach(function(el){ el.classList.remove('has-note'); });
 (window.__annotations || []).forEach(function(a, i){
  window.__elsOf(a).forEach(function(el){ if (el.closest('table.grid')) el.classList.add('has-note'); });
  a.seq = i + 1;
  var b = document.createElement('button');
  b.type = 'button'; b.className = 'nbadge';
  b.textContent = String(a.seq);
  b.title = a.comment || '点击编辑批注';
  b.addEventListener('click', function(ev){
   ev.preventDefault(); ev.stopPropagation(); ev.stopImmediatePropagation();
   window.__openNoteFor(a); }, true);
  b.addEventListener('mouseenter', function(){
   if (window.__noteOpen) return;
   window.__hoverSeq = String(a.seq);
   window.__refreshMarks(); }, false);
  b.addEventListener('mouseleave', function(){
   if (window.__hoverSeq === String(a.seq)){
    window.__hoverSeq = null;
    if (!window.__noteOpen) window.__refreshMarks(); } }, false);
  b.addEventListener('mousedown', function(ev){
   ev.stopPropagation(); ev.stopImmediatePropagation(); }, true);
  layer.appendChild(b);
  window.__badges[String(a.seq)] = b; });
 window.__refreshMarks(); };
window.__openNoteFor = function(a){
 window.__openNoteMulti(window.__elsOf(a)); };
window.__styleEl = function(el){
 var nodes = el.querySelectorAll ? el.querySelectorAll('*') : [];
 for (var i = 0; i < nodes.length; i++){
  var n = nodes[i], direct = '';
  for (var c = n.firstChild; c; c = c.nextSibling)
   if (c.nodeType === 3) direct += c.nodeValue;
  if (direct.trim()) return n; }
 return el; };
window.__stylesOf = function(els){
 var out = {};
 (els || []).forEach(function(el){
  var anchor = el.getAttribute && el.getAttribute('data-anchor');
  if (!anchor || out[anchor]) return;
  var cs = getComputedStyle(window.__styleEl(el));
  var d = {};
  for (var i = 0; i < window.__STYLE_KEYS.length; i++){
   var key = window.__STYLE_KEYS[i];
   var v = cs.getPropertyValue(key);
   if (v) d[key] = String(v).slice(0, 120); }
  out[anchor] = d; });
 return out; };
// 在视口坐标内避开固定顶栏和提示条，最后再换算为受 body.zoom 影响的 CSS 坐标。
window.__placeNote = function(){
 if (!window.__noteOpen) return;
 var box = document.getElementById('note-box');
 var view = window.visualViewport;
 var left = view ? view.offsetLeft : 0, top = view ? view.offsetTop : 0;
 var vw = view ? view.width : (document.documentElement.clientWidth || window.innerWidth);
 var vh = view ? view.height : (document.documentElement.clientHeight || window.innerHeight);
 if (!vw || !vh) return;
 var bar = document.getElementById('fd-bar'), status = document.getElementById('fd-status');
 var low = Math.max(top, bar ? bar.getBoundingClientRect().bottom : top);
 var high = top + vh;
 var h = box.getBoundingClientRect().height;
 var gap = Math.max(0, Math.min(10, (high - low - h) / 2));
 low += gap;
 high -= gap;
 var zoom = h / box.offsetHeight || 1;
 var width = Math.min(300, Math.floor((vw - 20) / zoom)) + 'px';
 if (box.style.width !== width) box.style.width = width;
 var w = box.getBoundingClientRect().width;
 if (status && status.classList.contains('on')){
  var limit = status.getBoundingClientRect().top - 10;
  if (limit >= low + h) high = Math.min(high, limit); }
 var el = window.__noteTargets[0], rect = el && el.getBoundingClientRect();
 var point = window.__notePoint;
 var px = point ? point.x : (rect ? rect.left + rect.width / 2 : left + vw / 2);
 var py = point ? point.y : (rect ? rect.top + rect.height / 2 : low + h / 2);
 var x = px - w - 16;
 if (x < left + 10) x = px + 32;
 x = Math.max(left + 10, Math.min(left + vw - w - 10, x));
 var y = py - h / 2;
 // 面板过窄、左右放不下时，优先保留正在评论的原文。
 if (rect && x < rect.right && x + w > rect.left && y < rect.bottom && y + h > rect.top){
  if (rect.bottom + 8 + h <= high) y = rect.bottom + 8;
  else if (rect.top - 8 - h >= low) y = rect.top - 8 - h; }
 y = Math.min(Math.max(low, y), high - h);
 box.style.left = (x / zoom) + 'px';
 box.style.top = (Math.max(top, y) / zoom) + 'px'; };
window.__openNote = function(el, px, py){ window.__openNoteMulti([el], px, py); };
window.__openNoteMulti = function(els, px, py){
 var box = document.getElementById('note-box');
 window.__noteTargets = els || [];
 var existing = null;
 if (els && els.length){
  var anc0 = els[0].getAttribute('data-anchor');
  for (var i = 0; i < window.__annotations.length && !existing; i++)
   if (window.__anchorsOf(window.__annotations[i]).indexOf(anc0) >= 0)
    existing = window.__annotations[i];
  if (existing)
   for (var k = 0; k < els.length; k++)
    if (window.__anchorsOf(existing).indexOf(els[k].getAttribute('data-anchor')) < 0){
     existing = null; break; } }
 box.setAttribute('data-editing', existing ? String(existing.seq) : '');
 var input = box.querySelector('.nb-input');
 input.value = existing ? (existing.comment || '') : '';
 input.placeholder = els && els.length > 1
  ? ('对这 ' + els.length + ' 个元素的评论…')
  : '添加评论…';
 box.querySelector('.nb-del').style.display = existing ? 'inline-flex' : 'none';
 box.style.display = 'flex';
 // 键盘、辅助技术和 element.click() 通常传入 (0, 0)，按目标元素定位。
 window.__notePoint = Number.isFinite(px) && Number.isFinite(py) && (px || py)
  ? {x: px, y: py} : null;
 window.__noteOpen = true;
 window.__activeSeq = existing ? String(existing.seq) : null;
 window.__placeNote();
 window.__refreshMarks();
 input.focus({preventScroll: true}); };
window.__closeNote = function(commit){
 var box = document.getElementById('note-box');
 var input = box.querySelector('.nb-input');
 var comment = input.value.trim();
 var els = window.__noteTargets || [];
 var editingSeq = box.getAttribute('data-editing') || '';
 box.style.display = 'none';
 window.__noteOpen = false;
 window.__noteTargets = null;
 box.removeAttribute('data-editing');
 window.__activeSeq = null;
 if (!commit){ window.__refreshMarks(); return; }
 if (editingSeq){
  if (!comment){ window.__removeAnnotation(editingSeq); return; }
  var a = window.__findBySeq(editingSeq);
  if (a){
   a.comment = comment;
   if (window.__bridge && window.__bridge.annotate_updated)
    window.__bridge.annotate_updated(String(a.seq), comment); }
  window.__renderMarks();
  return; }
 if (!comment || !els.length){ window.__refreshMarks(); return; }
 var anchors = els.map(function(el){ return el.getAttribute('data-anchor'); });
 var snippet = (els[0].textContent || '').replace(/\s+/g, ' ').trim().slice(0, 120);
 var seq = window.__annotations.length + 1;
 var styles = window.__stylesOf(els);
 var x1 = 1e9, y1 = 1e9, x2 = -1e9, y2 = -1e9;
 els.forEach(function(el){
  var r = el.getBoundingClientRect();
  x1 = Math.min(x1, r.left); y1 = Math.min(y1, r.top);
  x2 = Math.max(x2, r.right); y2 = Math.max(y2, r.bottom); });
 window.__annotations.push({anchors: anchors, comment: comment, seq: seq, snippet: snippet, styles: styles});
 window.__renderMarks();
 if (window.__bridge && window.__bridge.annotate_added)
  window.__bridge.annotate_added(
   JSON.stringify(anchors), comment, seq, snippet,
   x1, y1, x2 - x1, y2 - y1, JSON.stringify(styles)); };
window.__deleteNote = function(){
 var box = document.getElementById('note-box');
 var editingSeq = box.getAttribute('data-editing') || '';
 box.style.display = 'none';
 box.removeAttribute('data-editing');
 window.__noteOpen = false;
 window.__noteTargets = null;
 window.__activeSeq = null;
 window.__hideBoxes();
 if (editingSeq) window.__removeAnnotation(editingSeq); };
window.__removeAnnotation = function(seq){
 var a = window.__findBySeq(seq);
 if (!a) return;
 var goneSeq = String(a.seq);
 var i = window.__annotations.indexOf(a);
 if (i >= 0) window.__annotations.splice(i, 1);
 window.__renumber();
 if (window.__bridge && window.__bridge.annotate_deleted)
  window.__bridge.annotate_deleted(goneSeq); };
window.__renumber = function(){
 (window.__annotations || []).forEach(function(a, i){ a.seq = i + 1; });
 window.__renderMarks(); };
window.__clearAnnotations = function(){
 if (window.__noteOpen) window.__closeNote(false);
 window.__annotations = [];
 window.__hoverSeq = null;
 window.__activeSeq = null;
 window.__noteOpen = false;
 window.__hideBoxes();
 window.__renderMarks(); };
window.__restoreAnnotations = function(){
 window.__annotations = window.__restored || [];
 (window.__annotations || []).forEach(function(a, i){ a.seq = i + 1; });
 window.__renderMarks(); };
(function(){
 var box = document.getElementById('note-box');
 if (box){
  box.addEventListener('mousedown', function(ev){ ev.stopPropagation(); }, false);
  box.addEventListener('click', function(ev){ ev.stopPropagation(); }, false); }
 document.addEventListener('keydown', function(ev){
  if (!window.__noteOpen) return;
  if (ev.key === 'Enter' && !ev.isComposing && ev.target && ev.target.classList &&
      ev.target.classList.contains('nb-input')){
   ev.preventDefault(); ev.stopPropagation();
   window.__closeNote(true); } });
 function reposition(){ window.__placeNote(); window.__refreshMarks(); }
 window.addEventListener('scroll', reposition, true);
 window.addEventListener('resize', reposition);
 if (window.visualViewport){
  window.visualViewport.addEventListener('resize', window.__placeNote);
  window.visualViewport.addEventListener('scroll', window.__placeNote); }
 setInterval(function(){
  if (window.__noteOpen) window.__placeNote();
  if (window.__annotations && window.__annotations.length) window.__refreshMarks(); }, 400);
})();
window.addEventListener('load', function(){ window.__restoreAnnotations(); });
"""

def _tint(accent):
    """强调色 → 拾取态 hover 底色（hex 转 rgba；非法值回退浅蓝）。"""
    s = str(accent or "").strip()
    if s.startswith("#") and len(s) == 7:
        try:
            r, g, b = int(s[1:3], 16), int(s[3:5], 16), int(s[5:7], 16)
            return "rgba(%d, %d, %d, 0.10)" % (r, g, b)
        except ValueError:
            pass
    return "rgba(102, 198, 255, 0.10)"


def render_html(blocks, *, outer="#1d2533", accent="#66c6ff", doc_font=None,
                page_setup=None, hdr_ftr=None, restored=None):
    tint = _tint(accent)
    body = "".join(_render_block(b) for b in blocks)
    if doc_font is None:  # 从块级 fmt 推断文档默认字体（docx_parser 已注入 docDefaults）
        for b in blocks:
            f = (b.get("fmt") or {}).get("font")
            if f:
                doc_font = f
                break
    safe_font = (doc_font or "").replace("'", "")
    page_font = f"'{safe_font}', " if safe_font else ""
    css_vars = {"accent": accent, "outer": outer, "tint": tint, "page_font": page_font}
    setup_json = json.dumps(page_setup or {}, ensure_ascii=False)
    hf_html = {}
    for kind in ("header", "footer"):
        v = (hdr_ftr or {}).get(kind) or {}
        hf_html[kind] = {"html": _render_hf(v.get("blocks"))}
    hdr_json = json.dumps(hf_html, ensure_ascii=False)
    restored_json = json.dumps(restored or [], ensure_ascii=False)
    return (
        '<!DOCTYPE html><html><head><meta charset="utf-8">'
        f"<style>{_CSS % css_vars}{_ANNOTATE_CSS}</style>"
        '<script src="qrc:///qtwebchannel/qwebchannel.js"></script>'
        f"<script>{_BOOT_JS}</script>"
        '<script>window.__page = ' + setup_json + ';'
        'window.__hdrftr = ' + hdr_json + ';'
        'window.__restored = ' + restored_json + ';</script>'
        "</head><body>"
        f"<div id=\"flow\" style=\"display:none\">{body}</div>"
        "<div id=\"pages\"></div>"
        f"{_NOTE_BOX}"
        f"<script>{_PAGINATE_JS}</script>"
        f"<script>{_ANNOTATE_JS}</script>"
        f"<script>{_MARQUEE_JS}</script>"
        f"<script>{_PICK_JS}</script></body></html>"
    )


def _fmt_style(f):
    """Block.fmt / run 属性 dict → 内联 CSS 片段。字号以 Word 五号 10.5pt 为基准转 em（保留缩放）。"""
    if not f:
        return ""
    parts = []
    if f.get("align"):
        parts.append(f"text-align:{f['align']}")
    if f.get("first_line_chars"):
        try:
            parts.append(f"text-indent:{float(f['first_line_chars']):g}em")
        except (TypeError, ValueError):
            pass
    elif f.get("first_line_pt"):
        parts.append(f"text-indent:{f['first_line_pt']}pt")
    if f.get("left_pt"):
        parts.append(f"margin-left:{f['left_pt']}pt")
    if f.get("before_pt"):
        parts.append(f"margin-top:{f['before_pt']}pt")
    if f.get("after_pt"):
        parts.append(f"margin-bottom:{f['after_pt']}pt")
    if f.get("line"):
        parts.append(f"line-height:{f['line']}")
    if f.get("size_pt"):
        try:
            parts.append(f"font-size:{round(float(f['size_pt']) / 10.5, 2)}em")
        except (TypeError, ValueError):
            pass
    if f.get("font") or f.get("font_east"):
        fname = (f.get("font") or f.get("font_east") or "").replace("'", "")
        if fname:
            parts.append(f"font-family:'{fname}'")
    if f.get("color"):
        parts.append(f"color:{f['color']}")
    for side, css in (f.get("borders") or {}).items():
        if side in ("top", "bottom", "left", "right"):
            parts.append(f"border-{side}:{css}")
    return (";".join(parts) + ";") if parts else ""


def _render_block(b):
    a = escape(b["anchor"], quote=True)
    kind = b["kind"]
    if kind == "table":
        return _render_table(b)
    brk = ""
    if b.get("page_break_before"):
        brk += ' data-before="1"'
    if b.get("page_break"):
        brk += ' data-after="1"'
    if kind == "image":
        style = _fmt_style(b.get("fmt"))
        st_attr = f' style="{escape(style, quote=True)}"' if style else ""
        return f'<figure data-anchor="{a}"{st_attr}{brk}><img src="{b["image"]}" alt=""></figure>'
    tag = _HEADING_TAGS.get(b.get("level") or 0, "h4") if kind == "heading" else "p"
    style = _fmt_style(b.get("fmt"))
    inner = _render_runs(b.get("runs"))
    if b.get("list_label"):
        inner = f'<span class="lnum">{escape(b["list_label"])}</span>{inner}'
    elif b.get("is_list"):
        inner = '<span class="lnum">&#8226;</span>' + inner
    st_attr = f' style="{escape(style, quote=True)}"' if style else ""
    return f'<{tag} class="doc-p" data-anchor="{a}"{st_attr}{brk}>{inner}</{tag}>'


def _render_runs(runs):
    out = []
    for r in runs or []:
        if "image" in r:
            w = r.get("width_pt")
            st = f"vertical-align:middle;width:{w}pt" if w else "vertical-align:middle"
            out.append(f'<img src="{r["image"]}" style="{st}">')
        elif "math" in r:
            out.append(_render_math(r["math"]))
        else:
            t = escape(r.get("text", ""))
            if not t:
                continue
            t = t.replace("\n", "<br>").replace("\t", "&nbsp;&nbsp;&nbsp;&nbsp;")
            style = _fmt_style({k: r[k] for k in ("size_pt", "color", "font_east") if r.get(k)})
            if r.get("bold"):
                t = f"<strong>{t}</strong>"
            if r.get("italic"):
                t = f"<em>{t}</em>"
            if r.get("underline"):
                t = f"<u>{t}</u>"
            if style:
                t = f'<span style="{escape(style, quote=True)}">{t}</span>'
            out.append(t)
    return "".join(out)


def _render_table(b):
    a = escape(b["anchor"], quote=True)
    widths = b.get("col_widths") or []
    total = sum(w for w in widths if w > 0)
    parts = [f'<table data-anchor="{a}">']
    if total > 0:
        cols = []
        for w in widths:
            pct = round(w * 100.0 / total, 1) if w > 0 else None
            cols.append(f'<col style="width:{pct}%">' if pct else "<col>")
        parts.append(f"<colgroup>{''.join(cols)}</colgroup>")
    for row in b["rows"]:
        parts.append("<tr>")
        for cell in row:
            attrs = f' data-anchor="{escape(cell["anchor"], quote=True)}"'
            if cell.get("colspan", 1) > 1:
                attrs += f' colspan="{cell["colspan"]}"'
            if cell.get("rowspan", 1) > 1:
                attrs += f' rowspan="{cell["rowspan"]}"'
            para_runs = cell.get("para_runs")
            if para_runs is not None:
                # 逐段落出块级 <p>：分页 JS 可在段落边界拆单行超高行
                inner = "".join(
                    f'<p class="cp">{_render_runs(pr)}</p>' for pr in para_runs if pr
                )
                if not inner:
                    inner = escape(cell.get("text", ""))
            else:
                inner = _render_runs(cell.get("runs")) or escape(cell.get("text", ""))
            parts.append(f"<td{attrs}>{inner}</td>")
        parts.append("</tr>")
    parts.append("</table>")
    return "".join(parts)


def _render_hf(blocks):
    """页眉/页脚结构化块 → HTML 片段（表格还原边框/列宽/合并）。"""
    out = []
    for b in blocks or []:
        if b.get("kind") == "tbl":
            out.append(_render_hf_table(b))
            continue
        style = _fmt_style(b.get("fmt"))
        st = f' style="{escape(style, quote=True)}"' if style else ""
        out.append(f"<p{st}>{_render_runs(b.get('runs'))}</p>")
    return "".join(out)

def _render_hf_table(b):
    widths = b.get("col_widths") or []
    total = sum(w for w in widths if w > 0)
    borders = b.get("borders") or {}
    css = []
    for side, key in (("top", "top"), ("bottom", "bottom"), ("left", "left"),
                      ("right", "right"), ("insideH", "bottom"), ("insideV", "right")):
        if side in borders:
            css.append(f"border-{key}:{borders[side]}")
    pad = b.get("cell_pad_pt") or 5.4
    td_style = f"padding:1pt {pad:g}pt;vertical-align:top;" + ";".join(css)
    parts = ['<table style="border-collapse:collapse;width:100%;table-layout:fixed;margin:0">']
    if total > 0:
        cols = "".join(
            f'<col style="width:{round(w * 100.0 / total, 1)}%">' if w > 0 else "<col>" for w in widths
        )
        parts.append(f"<colgroup>{cols}</colgroup>")
    for row in b.get("rows") or []:
        parts.append("<tr>")
        for cell in row:
            attrs = []
            if cell.get("colspan", 1) > 1:
                attrs.append(f'colspan="{cell["colspan"]}"')
            if cell.get("rowspan", 1) > 1:
                attrs.append(f'rowspan="{cell["rowspan"]}"')
            a = (" " + " ".join(attrs)) if attrs else ""
            inner = _render_runs(cell.get("runs")) or escape(cell.get("text", ""))
            parts.append(f'<td{a} style="{escape(td_style, quote=True)}">{inner}</td>')
        parts.append("</tr>")
    parts.append("</table>")
    return "".join(parts)

def _render_math(xml_str):
    from lxml import etree

    try:
        el = etree.fromstring(xml_str.encode())
    except etree.XMLSyntaxError:
        return '<span class="mathbox">[公式]</span>'
    return f'<span class="doc-math">{omml_to_html(el)}</span>'


def _kids(el):
    """递归拼接子元素（含直接文本与 tail）。"""
    if el is None:
        return ""
    out = el.text or ""
    for c in el:
        if isinstance(c.tag, str):
            out += omml_to_html(c)
        if c.tail:
            out += escape(c.tail)
    return out


def omml_to_html(el):
    """OMML 元素 → HTML/CSS 模拟公式。未覆盖结构降级为其子内容的拼接。"""
    from lxml import etree

    try:
        q = etree.QName(el)
    except ValueError:
        return ""
    if q.namespace != M:
        return _kids(el)
    t = q.localname
    if t == "r":
        txt = "".join(x.text or "" for x in el.findall(f"{{{M}}}t"))
        if not txt:
            return ""
        sty = el.find(f"{{{M}}}rPr/{{{M}}}sty")
        bold = sty is not None and sty.get(f"{{{M}}}val") == "b"
        cls = "mr mrb" if bold else "mr"
        return f'<span class="{cls}">{escape(txt)}</span>'
    if t == "f":
        return (
            '<span class="frac">'
            f'<span class="num">{_kids(el.find(f"{{{M}}}num"))}</span>'
            f'<span class="den">{_kids(el.find(f"{{{M}}}den"))}</span></span>'
        )
    if t == "sSub":
        return f'{_kids(el.find(f"{{{M}}}e"))}<sub>{_kids(el.find(f"{{{M}}}sub"))}</sub>'
    if t == "sSup":
        return f'{_kids(el.find(f"{{{M}}}e"))}<sup>{_kids(el.find(f"{{{M}}}sup"))}</sup>'
    if t == "sSubSup":
        return (
            f'{_kids(el.find(f"{{{M}}}e"))}'
            f'<sub>{_kids(el.find(f"{{{M}}}sub"))}</sub>'
            f'<sup>{_kids(el.find(f"{{{M}}}sup"))}</sup>'
        )
    if t == "rad":
        deghide = el.find(f"{{{M}}}radPr/{{{M}}}degHide") is not None
        deg = "" if deghide else f'<span class="raddeg">{_kids(el.find(f"{{{M}}}deg"))}</span>'
        return f'<span class="rad">{deg}&#8730;<span class="radsig">{_kids(el.find(f"{{{M}}}e"))}</span></span>'
    if t == "nary":
        chr_el = el.find(f"{{{M}}}naryPr/{{{M}}}chr")
        sym = chr_el.get(f"{{{M}}}val") if chr_el is not None else "&#8747;"
        sub = el.find(f"{{{M}}}sub")
        sup = el.find(f"{{{M}}}sup")
        lims = ""
        if sub is not None or sup is not None:
            lims = (
                '<span class="nlim">'
                f'<span>{_kids(sub)}</span><span>{_kids(sup)}</span></span>'
            )
        return f'<span class="nary">{sym}{lims}</span>{_kids(el.find(f"{{{M}}}e"))}'
    if t == "d":
        beg = el.find(f"{{{M}}}dPr/{{{M}}}begChr")
        end = el.find(f"{{{M}}}dPr/{{{M}}}endChr")
        b = beg.get(f"{{{M}}}val") if beg is not None else "("
        e = end.get(f"{{{M}}}val") if end is not None else ")"
        inner = "".join(_kids(x) for x in el.findall(f"{{{M}}}e"))
        return f"{escape(b)}{inner}{escape(e)}"
    return _kids(el)
