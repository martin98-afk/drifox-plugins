const types = ["recent", "space", "all"];
const pins = () =>
  live()
    .filter((r) => r.pinned)
    .sort((a, b) => a.pinned - b.pinned);
let visible = [],
  limit = 90;
function matches(r, k) {
  if (k === r.kind) return true;
  const suffix = r.title.toLowerCase().split(".").pop();
  if (r.kind !== "file") return false;
  return (
    {
      sheet: ["csv", "tsv", "xlsx", "xls", "ods"],
      slides: ["pptx", "ppt", "odp"],
      document: ["docx", "doc", "odt", "md", "txt"],
      pdf: ["pdf"],
    }[k] || []
  ).includes(suffix);
}
function results() {
  const selected = items.filter((r) => {
    if (Boolean(r.deleted) !== (view === "trash")) return false;
    if (query && hits && !hits.has(r.id)) return false;
    if (folder) {
      if (query ? !pathOf(r.parent).some((a) => a.id === folder) : r.parent !== folder) return false;
    } else if (view === "all" && !query && !filterKind && !owner && !source && r.parent) return false;
    if (view === "favorite" && !r.favorite) return false;
    if (!["recent", "favorite", "all", "trash"].includes(view) && !matches(r, view)) return false;
    if (filterKind && !matches(r, filterKind)) return false;
    if ((owner === "mine" && r.source === "shared") || (owner === "shared" && r.source !== "shared"))
      return false;
    return !source || source === r.source;
  });
  const time = (r) =>
    view === "trash" ? r.deleted : view === "recent" ? Math.max(r.updated, r.opened) : r.updated;
  return selected.sort((a, b) => {
    const d =
      order === "title"
        ? a.title.localeCompare(b.title)
        : order === "size"
          ? a.size - b.size
          : time(a) - time(b);
    return asc ? d : -d;
  });
}
function home() {
  current = null;
  const r = byId(folder);
  const title = r
    ? crumbs(folder)
    : view === "trash"
      ? `<div class="crumbs">${ib("back", "left", "返回")}<strong>回收站</strong></div>`
      : btn("switch", `<strong>资料空间</strong>`, "切换资料空间", "home-title");
  root.innerHTML = `<div id="scroll"><div class="home">
  <header class="top">${title}
   <div class="tools">
   <div id="find">${ico("search", 16)}<input value="${esc(query)}" placeholder="${r ? "搜索此资料空间" : view === "trash" ? "在回收站中搜索" : "搜索"}" aria-label="搜索"><button data-a="clear" title="清除搜索" ${query ? "" : "hidden"}>${ico("close", 14)}</button></div>
   ${r ? ib("more:" + r.id, "more", "更多") : ""}${view !== "trash" ? btn("create", ico("plus", 16) + "创建", "", "primary") : btn("empty", "清空回收站", "", "outline")}
   ${ib("notifications", "bell", "通知")}</div>
  </header>
  <div id="nav"></div><div id="intro"></div><div id="results"></div>
 </div></div><div id="basket"></div>`;
  $("#find input").oninput = (e) => {
    query = e.target.value.trim();
    $("#find button").hidden = !query;
    limit = 90;
    chosen.clear();
    run(async () => {
      await searchItems();
      listing();
    });
  };
  listing();
}
function listing() {
  if (!$("#results")) return;
  const base = byId(folder),
    grid = prefs.layout === "grid";
  const pinned = pins(),
    spaces = live().filter((r) => r.kind === "space");
  let intro = "";
  if (!folder && view === "recent" && !query && !owner && !filterKind && !source) {
    if (pinned.length)
      intro += `<h4>置顶</h4><div class="capsules">${pinned.map((r) => `<div class="chip"><button data-pin="${r.id}" title="按空格键选中，使用方向键移动" aria-label="调整 ${esc(r.title)} 的顺序" class="handle ${focusPin === r.id ? "active" : ""}">${ico("drag", 15)}</button>${btn("open:" + r.id, glyph(r) + esc(r.title))}</div>`).join("")}</div>`;
    if (spaces.length)
      intro += `<div class="capsules">${spaces
        .slice(0, 5)
        .map((r) => btn("open:" + r.id, glyph(r) + esc(r.title), "", "outline"))
        .join("")}${spaces.length > 5 ? ib("view:space", "more", "显示更多资料空间") : ""}</div>`;
    if (!prefs.dismiss) intro += samples();
  }
  if (base?.kind === "space")
    intro = `<header class="space-heading">${btn("rename:" + folder, glyph(base, 29) + `<h1>${esc(base.title)}</h1>`)}${btn("share:" + folder, ico("share", 16) + "分享", "", "outline")}</header>`;
  $("#intro").innerHTML = intro;
  const views = folder
    ? base?.kind === "space" && !query
      ? ["overview", "content"]
      : []
    : view === "trash"
      ? []
      : types;
  $("#nav").innerHTML =
    `<div class="tabs" role="navigation">${views.map((k) => (k === "all" ? btn("collections", (types.includes(view) ? "全部" : names[view]) + ico("down", 12), "", !["recent", "space"].includes(view) ? "active" : "") : btn((folder ? "tab:" : "view:") + k, names[k] || { overview: "概览", content: "内容" }[k], "", (folder ? tab : view) === k ? "active" : ""))).join("")}</div>
 <div class="tools">${ib("filter", "filter", "筛选", !!(source || owner || filterKind))}<i></i>${ib("grid", "grid", "网格视图", grid)}${ib("list", "list", "列表视图", !grid)}</div>`;
  const active = $("#nav .tabs .active");
  if (active)
    active.parentNode.scrollLeft = Math.max(
      0,
      active.offsetLeft + active.offsetWidth - active.parentNode.clientWidth - 24,
    );
  let content = "";
  if (base?.kind === "space" && tab === "overview" && !query) {
    content += `<div class="overview">${btn("overview:" + folder, `<div>${base.preview ? inline(base.preview) : "描述这个资料空间的用途，或请 DriFox 帮你开个头"}</div>${ico("edit")}`)}${btn("intro:" + folder, ico("sparkle", 16) + "帮我写介绍", "", "outline")}</div>`;
  }
  if (view === "image" && !folder)
    content += `<div class="sources">${btn("source:created", "你的作品", "", source === "created" ? "active" : "")}${btn("source:uploaded", "已上传", "", source === "uploaded" ? "active" : "")}</div>`;
  if (source || owner || filterKind)
    content += `<div class="sources">${btn("reset", esc([{ shared: "与你共享", mine: "你的条目" }[owner], { uploaded: "已上传", created: "生成的文件" }[source], kindLabel(filterKind)].filter(Boolean).join(" · ")) + ico("close", 14), "清除筛选", "active")}</div>`;
  if (view === "trash") content += '<p class="muted">项目将在 30 天后被永久删除。</p>';
  visible = results();
  const combined = withSuggestions(visible);
  const show = combined.slice(0, limit);
  if (!combined.length) {
    const empty =
      query || filterKind || owner || source
        ? "未找到任何项目"
        : view === "trash"
          ? "回收站为空"
          : folder
            ? "此文件夹为空"
            : view === "recent"
              ? "这里还没有内容"
              : view === "all"
                ? "这里还没有内容"
                : "暂无" + names[view];
    const type = folder ? "upload" : ["recent", "all", "favorite"].includes(view) ? "create" : "new:" + view;
    content += `<div class="empty">${ico(folder ? "folder" : view === "recent" ? "space" : view, 34)}<b>${empty}</b>${view === "trash" || query || filterKind || owner || source ? "" : btn(type, ico("plus", 16) + (folder ? "上传文件" : "创建" + (type === "create" ? "" : names[view])), "", "outline")}</div>`;
  } else {
    const header = (k, label) => btn("sort:" + k, label + (order === k ? ico(asc ? "up" : "down", 13) : ""));
    if (view !== "recent")
      content += `<div class="row heading">${btn("selectall", ico("check", 13), "全选", "selector" + (chosen.size ? " selected" : ""))}${header("title", "名称")}${header("updated", view === "trash" ? "删除时间" : view === "recent" ? "最近打开" : "修改时间")}${header("size", "大小")}${ib("sort", "down", "排序方式")}</div>`;

    content += `<div class="${grid ? "cards" : "rows"}">`;
    for (const r of show) {
      const t = view === "recent" ? Math.max(r.opened || 0, r.updated) : r.updated;
      if (r.suggested && grid) {
        content += `<div class="tile item" tabindex="0" role="button" data-a="suggest:${r.id}" title="来自聊天 · ${esc(r.session)}"><div class="preview">${glyph(r, 40)}</div><div class="name"><span>${esc(r.title)}</span></div><div class="date">${relative(t)}</div></div>`;
        continue;
      }
      if (view === "recent" && !grid) {
        content += recommendation(r, t);
        continue;
      }
      const selected = chosen.has(r.id),
        trash = view === "trash";
      const thumb =
        r.kind === "image" && !trash
          ? `<img class="thumb" data-key="${r.id}" alt="">`
          : r.preview && r.kind !== "canvas"
            ? `<div class="paper">${esc(r.preview.slice(0, 160))}</div>`
            : glyph(r, 40);
      content += `<div class="${grid ? "tile" : "row"} item ${selected ? "selected" : ""}" tabindex="0" data-id="${r.id}" role="button" aria-label="${esc(r.title)}">
    ${grid ? `<div class="preview">${thumb}</div>` : ""}
    <div class="box">${glyph(r)}</div>${btn("select:" + r.id, ico("check", 14), "选择 " + r.title, "selector" + (selected ? " selected" : ""))}
    <div class="name"><span>${esc(r.title)}</span>${r.pinned ? ico("pin", 13) : ""}${r.favorite ? ico("favorite", 13) : ""}</div>
    <div class="date">${date(trash ? r.deleted : t)}</div><div class="size">${["space", "folder"].includes(r.kind) ? "—" : textSize(r.size)}</div>
    ${ib("more:" + r.id, "more", "打开 " + r.title + " 的操作菜单")}</div>`;
    }
    content += "</div>";
    if (limit < combined.length) content += btn("moreRows", "加载更多", "", "outline");
  }
  $("#results").innerHTML = content;
  $("#basket").innerHTML = chosen.size
    ? `<div class="selection">${ib("unselect", "close", "取消选择")}<span>已选 ${chosen.size} 项</span>${view === "trash" ? ib("restore", "history", "恢复") + ib("purge", "trash", "永久删除") : ib("quote", "chat", "发送到聊天") + ib("move", "move", "移动") + ib("trash", "trash", "删除")}</div>`
    : "";
  thumbnails();
}
function select(key, extend) {
  if (extend && lastPick) {
    const a = visible.findIndex((r) => r.id === lastPick),
      b = visible.findIndex((r) => r.id === key);
    for (const r of visible.slice(Math.min(a, b), Math.max(a, b) + 1)) chosen.add(r.id);
  } else if (chosen.has(key)) chosen.delete(key);
  else chosen.add(key);
  lastPick = key;
  listing();
}
function kindLabel(k) {
  return names[k] || { pdf: "PDF 文件", document: "文档" }[k] || "";
}
function filters(el) {
  const row = (k, label) => menuRow("owner:" + k, "", label, check(owner === k));

  menu(
    el,
    (view === "trash"
      ? ""
      : row("", "全部") +
        row("mine", "你的条目") +
        row("shared", "与你共享") +
        divider +
        "<small>来源</small>" +
        menuRow("source:uploaded", "upload", "已上传", check(source === "uploaded")) +
        menuRow("source:created", "edit", "生成的文件", check(source === "created")) +
        divider) +
      menuRow("kinds", "filter", "文件类型", ico("right", 15)) +
      (view === "trash" ? "" : menuRow("view:trash", "trash", "回收站", ico("arrow", 14))),
    "filter",
  );
}
function itemMenu(el, id) {
  const r = byId(id);
  if (!r) return;
  menuId = id;
  const row = (k, i, s, cls = "") => menuRow(k + ":" + id, i, s, "", cls);
  if (r.deleted)
    return menu(
      el,
      row("restore", "history", "恢复") + row("purge", "trash", "永久删除", "danger"),
      "item-menu",
    );
  const canContain = !["image", "file"].includes(r.kind);
  const isRoot = ["space", "folder"].includes(r.kind);
  menu(
    el,
    row("quote", "chat", "发送到聊天") +
      (canWrite(r) ? row("askPage", "sparkle", "页面对话") + row("planPage", "history", "自动更新") : "") +
      (canContain ? row("child", "plus", "添加子页面") : "") +
      divider +
      row("pin", "pin", r.pinned ? "取消置顶" : "置顶") +
      row("favorite", "favorite", r.favorite ? "取消收藏" : "添加到收藏") +
      row("rename", "edit", "重命名") +
      row("duplicate", "copy", "创建副本") +
      (r.kind === "space" ? "" : row("move", "move", "移动到…")) +
      (canContain && r.kind !== "folder" ? row("history", "history", "页面活动") : "") +
      divider +
      row("link", "link", "复制链接") +
      row("share", "share", "分享") +
      (isRoot ? "" : row("export", "download", "下载")) +
      divider +
      row("trash", "trash", "删除", "danger"),
    "item-menu",
  );
}
