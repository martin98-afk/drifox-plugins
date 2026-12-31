"use strict";
const $ = (s) => document.querySelector(s),
  $$ = (s) => Array.from(document.querySelectorAll(s));
const root = $("#root"),
  popup = $("#popup"),
  overlay = $("#overlay");
const esc = (s) =>
  String(s ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
const names = {
  space: "资料空间",
  page: "页面",
  folder: "文件夹",
  slides: "幻灯片",
  sheet: "电子表格",
  canvas: "画布",
  dashboard: "仪表板",
  site: "站点",
  image: "图像",
  meeting: "会议",
  file: "文件",
  all: "全部",
  recent: "推荐",
  favorite: "收藏",
  trash: "回收站",
};
const paths = {
  space: "M12 3 2 8l10 5 10-5z M3 12l9 4.5 9-4.5M3 16l9 4.5 9-4.5",
  folder: "M3 9V6a2 2 0 0 1 2-2h5l2 2h7a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z M3 10h18",
  page: "M6 3h12q2 0 2 2v14q0 2-2 2H6q-2 0-2-2V5q0-2 2-2 M9 9h6M9 13h4",
  file: "M5 5q0-2 2-2h7l5 5v11q0 2-2 2H7q-2 0-2-2z M14 3v5h5 M9 13h6M9 16h4",
  sheet: "M5 3h14q2 0 2 2v14q0 2-2 2H5q-2 0-2-2V5q0-2 2-2M3 9h18M3 15h18M9 3v18M15 3v18",
  slides: "M4 4h16v13H4z M12 17v4M8 21h8M8 12l3-3 2 2 3-3",
  canvas: "M3 3h18v18H3z M6 13q4-11 5-2t7-2",
  dashboard: "M3 3h8v8H3z M15 3h6v5h-6zM3 15h8v6H3z M15 12h6v9h-6z",
  image: "M5 3h14q2 0 2 2v14q0 2-2 2H5q-2 0-2-2V5q0-2 2-2 M3 16l5-5 5 5 4-4 4 4 M16 7a1 1 0 1 0 0 2 1 1 0 1 0 0-2",
  meeting: "M6 10v4M10 4v16M14 7v10M18 10v4M2 11v2M22 11v2",
  site: "M12 2a10 10 0 1 0 .01 0M2 12h20M12 2c-6 5-6 15 0 20 6-5 6-15 0-20",
  plus: "M12 5v14M5 12h14",
  close: "M6 6l12 12M6 18 18 6",
  left: "M15 6l-6 6 6 6",
  right: "M9 6l6 6-6 6",
  down: "M6 9l6 6 6-6",
  up: "M6 15l6-6 6 6",
  search: "M10.5 3a7.5 7.5 0 1 0 .01 0M16 16l5 5",
  check: "M5 12l5 5L19 7",
  grid: "M3 3h7v7H3z M14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z",
  list: "M4 6h.4M4 12h.4M4 18h.4M9 6h11M9 12h11M9 18h11",
  filter: "M3 6h18M6 12h12M9 18h6",
  more: "M5 12h.1M12 12h.1M19 12h.1",
  upload: "M12 16V3M7 8l5-5 5 5M4 20h16",
  download: "M12 3v13M7 11l5 5 5-5M4 20h16",
  trash: "M3 6h18M9 6V3h6v3M5 6l1 13q0 2 2 2h8q2 0 2-2l1-13M10 10v7M14 10v7",
  pin: "M9 4l11 11M11 6l-5 6H3l9 9v-3l6-5M7 17l-5 5",
  favorite: "M12 2l3 6 7 1-5 5 1 7-6-3-6 3 1-7-5-5 7-1z",
  chat: "M4 16a9 9 0 1 1 4 4l-5 1z M8 10h8M8 14h5",
  link: "M10 14l4-4 M8 11l-3 3a4 4 0 0 0 6 6l3-3M16 13l3-3a4 4 0 0 0-6-6l-3 3",
  copy: "M8 8h13v13H8zM16 5V3H3v13h2",
  edit: "M4 16 16 4q2-2 4 0t0 4L8 20l-5 1zM14 6l4 4",
  history: "M4 9a9 9 0 1 1 0 7M4 4v5h5 M12 7v6l4 2",
  move: "M3 9V4h7l2 2h8v4M3 9v10h9M11 14h10m-3-3 3 3-3 3",
  share: "M8 9H5q-2 0-2 2v8q0 2 2 2h14q2 0 2-2v-8q0-2-2-2h-3M12 15V2M7 7l5-5 5 5",
  arrow: "M6 18 18 6M7 6h11v11",
  sparkle: "M11 5q0 7-7 7 7 0 7 8 0-8 8-8-8 0-8-7M19 2v5M16.5 4.5h5",
  play: "M6 3v18l15-9z",
  drag: "M9 5h.1M15 5h.1M9 12h.1M15 12h.1M9 19h.1M15 19h.1",
};
function ico(name, size = 18) {
  return `<svg aria-hidden="true" width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="${["more", "drag"].includes(name) ? 3.3 : 1.65}" stroke-linecap="round" stroke-linejoin="round"><path d="${paths[name] || paths.page}"/></svg>`;
}
const glyph = (r, size = 18) =>
  r.symbol
    ? `<span class="symbol">${esc(r.symbol)}</span>`
    : `<span class="tone ${r.kind}">${ico(r.kind, size)}</span>`;
const btn = (a, html, title = "", cls = "") =>
  `<button type="button" class="${cls}" data-a="${esc(a)}"${title ? ` title="${esc(title)}" aria-label="${esc(title)}"` : ""}>${html}</button>`;
const ib = (a, i, title, active = false) => btn(a, ico(i), title, "round" + (active ? " active" : ""));
const menuRow = (a, i, label, tail = "", cls = "") =>
  btn(a, (i ? ico(i) : "") + `<span>${esc(label)}</span>` + tail, "", "option " + cls);
const divider = '<div class="rule"></div>';
const textSize = (n) =>
  n >= 1048576 ? (n / 1048576).toFixed(1) + " MB" : n >= 1024 ? Math.ceil(n / 1024) + " KB" : n + " B";
function day(t) {
  const d = new Date(t),
    now = new Date(),
    y = new Date();
  y.setDate(y.getDate() - 1);
  if (d.toDateString() === now.toDateString()) return "今天";
  if (d.toDateString() === y.toDateString()) return "昨天";
  return d.getFullYear() === now.getFullYear() && d.getMonth() === now.getMonth() ? "本月" : "更早";
}
function date(t) {
  const d = new Date(t),
    group = day(t);
  return (
    (["今天", "昨天"].includes(group) ? group : d.getFullYear() + "/" + (d.getMonth() + 1) + "/" + d.getDate()) +
    " " +
    String(d.getHours()).padStart(2, "0") +
    ":" +
    String(d.getMinutes()).padStart(2, "0")
  );
}
let rid = 0,
  host,
  waiting = new Map(),
  toastTimer;
function call(action, args = {}) {
  return new Promise((resolve, reject) => {
    const id = String(++rid);
    waiting.set(id, { resolve, reject });
    host.request(JSON.stringify({ rid: id, action, args }));
  });
}
function toast(message) {
  clearTimeout(toastTimer);
  const n = $("#notice");
  n.hidden = false;
  n.textContent = message;
  toastTimer = setTimeout(() => (n.hidden = true), 3200);
}
function report(err) {
  toast(err.message || String(err));
}
function run(fn) {
  Promise.resolve().then(fn).catch(report);
}
let items = [],
  prefs = {},
  seq = 0,
  current = null,
  view = "recent",
  query = "",
  hits = null,
  source = "",
  owner = "",
  folder = "",
  tab = "overview",
  chosen = new Set(),
  lastPick = "",
  order = "updated",
  asc = false,
  menuId = "",
  back = [],
  filterKind = "",
  focusPin = "",
  pinStart = null;
const byId = (id) => items.find((r) => r.id === id);
const live = () => items.filter((r) => !r.deleted);
const children = (id) => live().filter((r) => r.parent === id);
const pathOf = (id) => {
  let path = [];
  while (id && byId(id)) {
    path.unshift(byId(id));
    id = byId(id).parent;
  }
  return path;
};
const container = () => (current ? current.id : folder);
const remember = () => ({
  id: current?.id || "",
  view,
  folder,
  tab,
  query,
  source,
  owner,
  filterKind,
  scroll: $("#scroll")?.scrollTop || 0,
});
async function refresh() {
  const data = await call("index");
  items = data.items;
  prefs = data.prefs;
  seq = data.seq;
  if (query) await searchItems();
}
async function setPref(values) {
  Object.assign(prefs, values);
  await call("prefs", { values });
}
async function update(action, args = {}, message = "") {
  await flush();
  const data = await call(action, args);
  await refresh();
  if (message) toast(message);
  return data;
}
async function searchItems() {
  const original = query;
  if (!query) {
    hits = null;
    return;
  }
  const result = await call("search", { query });
  if (original === query) hits = new Set(result.map((r) => r.id));
}
let popupName = "";
function hideMenu() {
  popup.hidden = true;
  popup.innerHTML = "";
  popupName = "";
  popup.className = "";
}
function menu(anchor, html, name = "", align = "right") {
  if (popupName === name && name && !["item-menu", "mentions", "slash"].includes(name)) {
    hideMenu();
    return;
  }
  popupName = name;
  popup.innerHTML = html;
  popup.hidden = false;
  popup.className = name;
  const r = anchor.getBoundingClientRect ? anchor.getBoundingClientRect() : anchor;
  const w = popup.offsetWidth,
    h = popup.offsetHeight;
  popup.style.left = Math.max(8, Math.min(innerWidth - w - 8, align === "left" ? r.left : r.right - w)) + "px";
  popup.style.top =
    Math.max(
      8,
      Math.min(innerHeight - h - 8, r.bottom + h + 6 > innerHeight && r.top > h ? r.top - h - 5 : r.bottom + 5),
    ) + "px";
  popup.scrollTop = 0;
}
function closeModal() {
  overlay.innerHTML = "";
}
function modal(title, body, ok = "", action = "", danger = false, cls = "") {
  hideMenu();
  overlay.innerHTML = `<div class="shade"><section role="dialog" aria-modal="true" class="modal ${cls}"><header><b>${esc(title)}</b>${ib("cancel", "close", "关闭")}</header>${body}${ok ? `<footer>${btn("cancel", "取消", "", "outline")}${btn(action, esc(ok), "", danger ? "red" : "primary")}</footer>` : ""}</section></div>`;
  const input = overlay.querySelector("input,textarea");
  if (input) {
    input.focus();
    input.select();
  }
}
function confirmBox(title, body, label, fn, danger = false) {
  modal(title, `<p>${esc(body)}</p>`, label, "confirm", danger);
  confirmAction = fn;
}
let confirmAction;
function check(v) {
  return v ? ico("check", 17) : "";
}
function crumbs(id) {
  return `<div class="crumbs">${ib("back", "left", "返回")}${btn("home", "资料空间")}${pathOf(id)
    .map((r) => ico("right", 13) + btn("open:" + r.id, esc(r.title)))
    .join("")}</div>`;
}
function thumbnails() {
  for (const img of $$("img[data-key]")) {
    call("image", { id: img.dataset.key, thumb: img.classList.contains("thumb") })
      .then((url) => (img.src = url))
      .catch(() => (img.alt = "图片无法预览"));
  }
}
