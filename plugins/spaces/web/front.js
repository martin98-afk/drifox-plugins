paths.comment = "M5 4h14q2 0 2 2v10q0 2-2 2H9l-5 3v-3q-1 0-1-2V6q0-2 2-2M7 9h10M7 13h6";
paths.bell = "M5 10a7 7 0 0 1 14 0c0 3 1 5 2 7q.5 1-1 1H4q-1.5 0-1-1c1-2 2-4 2-7 M9 19a3 3 0 0 0 6 0";
paths.zip = "M6 3h12q2 0 2 2v14q0 2-2 2H6q-2 0-2-2V5q0-2 2-2 M10 7h3m-3 3h3m-2 3h2l1.5 4h-5z";
templates.push([
  "slides",
  "Photography Portfolio",
  "## Luma Studio\nSelected works\n---\n## Portraits\n人物与光线\n---\n## Landscapes\n自然风景\n---\n## Contact\n联系我",
]);
const portfolio = templates.length - 1;
function samples() {
  const tile = (a, inner, title, hint) =>
    btn(a, `<div class="cover">${inner}</div><b>${title}</b><span>${hint}</span>`, "", "sample-card");
  return `<header class="starter"><h4>从模板开始</h4>${ib("dismiss", "close", "关闭模板建议")}</header>
 <div class="examples">${tile("template:0", '<div class="todo"><strong>待办事项清单</strong><small>今天</small><i></i><i></i><i></i></div>', "待办事项清单", "页面模板")}
 ${tile("template:" + portfolio, '<div class="stack"><div></div></div>', "Photography Portfolio", "幻灯片模板")}
 ${tile("templates", '<div class="collection"></div>', "浏览所有模板", "")}</div>`;
}
function relative(stamp) {
  const delta = Math.floor((Date.now() - stamp) / 60000);
  if (delta < 1) return "刚刚";
  if (delta < 60) return delta + "分钟前";
  if (delta < 1440) return Math.floor(delta / 60) + "小时前";
  if (delta < 43200) return Math.floor(delta / 1440) + "天前";
  return date(stamp).split(" ")[0];
}
function recommendation(r, t) {
  const ext = r.kind === "file" ? r.title.split(".").pop().toLowerCase() : "";
  const archive = ["zip", "rar", "7z", "gz", "tar"].includes(ext);
  const text = r.preview && !["sheet", "slides", "canvas", "dashboard", "image"].includes(r.kind);
  const type =
    r.kind === "file" ? (archive ? ext.toUpperCase() : ext === "pdf" ? "PDF" : "文档") : names[r.kind];
  const title = archive ? r.title.slice(0, -ext.length - 1) : r.title;
  const thumb =
    r.kind === "image"
      ? `<img class="thumb" data-key="${r.id}" alt="">`
      : text
        ? `<span class="tiny-page"><b>${esc(title)}</b>${esc(r.preview)}</span>`
        : archive
          ? ico("zip", 19)
          : glyph(r, 18);
  const shared = r.source === "shared",
    user = shared ? "分享者" : "你",
    selected = chosen.has(r.id);
  return `<div class="recent-row item ${selected ? "selected" : ""}" tabindex="0" role="button" aria-label="${esc(title)}" ${r.suggested ? `data-a="suggest:${r.id}" title="来自聊天 · ${esc(r.session)}"` : `data-id="${r.id}"`}>
 ${r.suggested ? "<i></i>" : btn("select:" + r.id, ico("check", 13), "选择 " + title, "selector" + (selected ? " selected" : ""))}
 <div class="file-icon ${text ? "plain" : ""}">${thumb}</div>
 <div class="summary"><div class="name"><span>${esc(title)}</span>${r.pinned ? ico("pin", 13) : ""}${r.favorite ? ico("favorite", 13) : ""}</div><div>${type} · ${relative(t)}</div></div>
 <div class="person"><span class="avatar ${shared ? "shared" : ""}">${user[0]}</span>${user}</div>${r.suggested ? ib("suggest:" + r.id, "plus", "从聊天添加") : ib("more:" + r.id, "more", "打开 " + r.title + " 的操作菜单")}</div>`;
}
function collectionMenu(el) {
  const kinds = [
    "all",
    "page",
    "slides",
    "sheet",
    "image",
    "meeting",
    "canvas",
    "site",
    "dashboard",
    "folder",
    "favorite",
  ];
  menu(
    el,
    kinds.map((k) => menuRow("view:" + k, k === "all" ? "grid" : k, names[k], check(view === k))).join(""),
    "collections",
    "left",
  );
}
async function notifications(el) {
  const notes = await call("notifications");
  menu(
    el,
    "<h3>通知</h3>" +
      (notes.length
        ? notes
            .map((n) => menuRow("open:" + n.item, "chat", n.author + " · " + n.title + " — " + n.text))
            .join("")
        : '<p class="muted">暂无通知</p>'),
    "notifications",
  );
}
