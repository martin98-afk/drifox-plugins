let dirty = false,
  saving = null,
  saveTimer = null,
  rawMode = false,
  currentBlock = -1,
  selection = "",
  thread = "",
  previewRev = 0;
function mark() {
  dirty = true;
  if ($("#state")) $("#state").textContent = "正在保存…";
  clearTimeout(saveTimer);
  saveTimer = setTimeout(() => run(flush), 260);
}
async function flush() {
  clearTimeout(saveTimer);
  if (saving) await saving;
  if (!current || !dirty) return;
  const r = current;
  const args = { id: r.id, rev: r.rev, title: r.title, body: r.body };
  dirty = false;
  saving = call("edit", args)
    .then((data) => {
      r.rev = data.rev;
      r.updated = data.updated;
      if (byId(r.id)) Object.assign(byId(r.id), data);
      if ($("#state") && !dirty) $("#state").textContent = "已保存";
    })
    .catch((err) => {
      dirty = true;
      if ($("#state")) $("#state").textContent = "未保存";
      modal(
        "未能保存",
        `<p>${esc(err.message)}</p><footer>${btn("cancel", "继续编辑", "", "outline")}${btn("reload", "重新加载", "", "outline")}${btn("keep", "另存为副本", "", "primary")}</footer>`,
      );
      throw err;
    })
    .finally(() => (saving = null));
  await saving;
  if (dirty) await flush();
}
function inline(text) {
  return esc(text)
    .replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
    .replace(/~~(.+?)~~/g, "<s>$1</s>")
    .replace(/\x60([^\x60]+)\x60/g, "<code>$1</code>")
    .replace(
      /\[([^\]\n]+)\]\(drifox-space:([0-9a-f]{32})\)/g,
      '<button class="ref" data-a="open:$2">$1</button>',
    );
}
function block(s, i) {
  if (s.match(/^\|[ |:-]+\|$/) && s.includes("---")) return "";
  const task = s.match(/^\s*- \[([ xX])\]\s?(.*)/);
  if (task)
    return `<div class="task">${btn("tick:" + i, task[1] === " " ? "" : ico("check", 13), "切换完成状态", "tick" + (task[1] === " " ? "" : " done"))}<span>${inline(task[2])}</span></div>`;
  const h = s.match(/^(#{1,3}) (.*)/);
  if (h) return "<h" + h[1].length + ">" + inline(h[2]) + "</h" + h[1].length + ">";
  if (s.startsWith("> ")) return "<blockquote>" + inline(s.slice(2)) + "</blockquote>";
  if (s.startsWith("- ")) return "•　" + inline(s.slice(2));
  if (s === "---") return "<hr>";
  if (s.startsWith("|") && s.endsWith("|"))
    return (
      '<div class="cells">' +
      s
        .slice(1, -1)
        .split("|")
        .map((c) => "<span>" + inline(c.trim()) + "</span>")
        .join("") +
      "</div>"
    );
  return inline(s) || "<br>";
}
function editor() {
  const r = current;
  const file = ["image", "file"].includes(r.kind);
  const top = `<header class="docbar">${crumbs(r.parent)}<div class="tools"><span id="state"></span>${ib("quote:" + r.id, "chat", "发送到聊天")}${ib("comments", "comment", "评论")}${btn("share:" + r.id, "分享", "", "outline")}${ib("more:" + r.id, "more", "更多")}</div></header>`;
  root.innerHTML =
    top +
    `<div class="workspace"><div id="scroll"><article class="doc ${r.kind}"><div class="doc-name">${btn("rename:" + r.id, glyph(r, 26), "修改图标和名称", "doc-icon")}<input id="docTitle" maxlength="250" aria-label="标题" placeholder="无标题" value="${esc(r.title)}" ${file ? "readonly" : ""}></div>
 <div id="toolbar"></div><div id="body"></div><div id="children"></div></article></div><aside class="side" hidden></aside></div>`;
  $("#docTitle").oninput = (e) => {
    r.title = e.target.value || "无标题";
    mark();
  };
  $("#docTitle").onkeydown = (e) => {
    if (e.key === "Enter") editLine(0);
  };
  const el = $("#body");
  if (file) {
    $("#toolbar").innerHTML =
      btn("export:" + r.id, ico("download", 16) + "下载", "", "outline") +
      (r.kind === "file" ? btn("preview:" + r.id, "打开文件预览", "", "outline") : "");
    el.innerHTML =
      r.kind === "image"
        ? `<img class="full-image" data-key="${r.id}" alt="">`
        : r.body
          ? `<pre>${esc(r.body)}</pre>`
          : `<div class="empty">${ico("file", 52)}<p>${textSize(r.size)}</p></div>`;
    thumbnails();
  } else if (["sheet", "slides", "canvas", "dashboard"].includes(r.kind)) artifact(r);
  else {
    $("#toolbar").innerHTML =
      ib("insert", "plus", "插入") +
      btn("bold", "<strong>B</strong>", "粗体", "round") +
      btn("heading", "H₁", "标题", "round") +
      ib("todo", "check", "待办事项") +
      ib("mention", "link", "提及页面") +
      ib("upload", "upload", "添加文件") +
      btn("raw", rawMode ? "完成" : "Markdown", "", "quiet") +
      btn("ask", ico("sparkle", 15) + "询问 DriFox", "", "quiet");
    if (r.kind === "site")
      $("#toolbar").innerHTML +=
        btn("siteView", "预览站点", "", "outline") + btn("export:" + r.id, "下载 HTML", "", "outline");
    lines();
  }
  if (r.kind === "slides")
    $("#toolbar").insertAdjacentHTML(
      "beforeend",
      btn("ask", ico("sparkle", 15) + "询问 DriFox", "", "quiet"),
    );
  renderChildren();
}
function renderChildren() {
  if (!current || !$("#children") || ["image", "file"].includes(current.kind)) return;
  const rows = children(current.id);
  $("#children").innerHTML =
    `<header><h4>子页面和附件</h4><div class="tools">${ib("upload", "upload", "上传文件")}${ib("child:" + current.id, "plus", "添加子页面")}</div></header>` +
    rows.map((r) => menuRow("open:" + r.id, r.kind, r.title, ico("right", 14))).join("");
}
function lines() {
  const el = $("#body");
  if (!el) return;
  currentBlock = -1;
  if (rawMode) {
    el.innerHTML = '<textarea id="line" aria-label="Markdown 正文"></textarea>';
    bindLine($("#line"), -1);
    return;
  }
  const body = current.body;
  let code = false;
  el.innerHTML =
    body
      .split("\n")
      .map((s, i) => {
        const fence = /^`{3}/.test(s);
        const cls = fence ? " fence" : code ? " source-line" : "";
        const html = !body
          ? '<span class="muted">输入 / 使用命令，或输入 @ 提及页面</span>'
          : code || fence
            ? esc(s) || "<br>"
            : block(s, i);
        if (fence) code = !code;
        return `<div class="block${cls}" data-block="${i}">${html}</div>`;
      })
      .join("") + '<div class="tail" data-a="tail"></div>';
}
function editLine(i, pos) {
  if (!$("#body .block")) return;
  selection = "";
  lines();
  const el = $('[data-block="' + i + '"]');
  if (!el) return;
  currentBlock = i;
  el.innerHTML = '<textarea id="line" rows="1" aria-label="编辑区块"></textarea>';
  const input = $("#line");
  bindLine(input, i);
  input.focus();
  const p = pos === undefined ? input.value.length : pos;
  input.setSelectionRange(p, p);
}
function changeLine(i, value) {
  const values = current.body.split("\n");
  values[i] = value;
  current.body = values.join("\n");
  mark();
}
function bindLine(input, i) {
  const all = i === -1;
  input.value = all ? current.body : current.body.split("\n")[i] || "";
  function resize() {
    input.style.height = "auto";
    input.style.height = Math.max(all ? 280 : 28, input.scrollHeight + 2) + "px";
  }
  resize();
  input.oninput = () => {
    if (all) {
      current.body = input.value;
      mark();
    } else {
      const arr = current.body.split("\n");
      arr.splice(i, Number(input.dataset.count || 1), input.value);
      input.dataset.count = input.value.split("\n").length;
      current.body = arr.join("\n");
      mark();
    }
    resize();
    const trigger = shortcut(input);
    if (trigger?.[1] === "/") slash(input, trigger[2]);
    else if (trigger) mentions(input, trigger[2]);
    else if (["slash", "mentions"].includes(popupName)) hideMenu();
  };
  input.onselect = input.onmouseup = () => {
    selection = input.value.slice(input.selectionStart, input.selectionEnd);
    if (selection && popupName !== "selection")
      menu(
        input,
        menuRow("bold", "edit", "粗体") +
          menuRow("addComment", "chat", "添加评论") +
          menuRow("ask", "sparkle", "询问 DriFox"),
        "selection",
        "left",
      );
  };
  input.onkeydown = (e) => {
    if (e.isComposing) return;
    if (["slash", "mentions"].includes(popupName)) {
      if (["ArrowUp", "ArrowDown"].includes(e.key)) return;
      if (e.key === "Enter" && !e.shiftKey && popup.querySelector("button")) {
        e.preventDefault();
        e.stopPropagation();
        popup.querySelector("button").click();
        return;
      }
    }
    const a = input.selectionStart,
      b = input.selectionEnd;
    if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "b") {
      e.preventDefault();
      insertText("**", "**");
      return;
    }
    if (all) return;
    const arr = current.body.split("\n"),
      offset = i + input.value.slice(0, a).split("\n").length - 1;
    if (e.key === "Enter" && !popup.hidden && ["slash", "mentions"].includes(popupName)) {
      e.preventDefault();
      popup.querySelector("button")?.click();
      return;
    }
    if (e.key === "Enter") {
      e.preventDefault();
      hideMenu();
      const prefix = input.value.match(/^(- \[ \] |- )/)?.[0] || "";
      const before = input.value.slice(0, a),
        after = input.value.slice(b);
      arr.splice(i, Number(input.dataset.count || 1), before, prefix + after);
      current.body = arr.join("\n");
      mark();
      editLine(offset + 1, prefix.length);
    } else if (e.key === "Backspace" && i && a === 0 && b === 0) {
      e.preventDefault();
      const p = arr[i - 1].length;
      arr.splice(i - 1, 2, arr[i - 1] + arr[i]);
      current.body = arr.join("\n");
      mark();
      editLine(i - 1, p);
    } else if (e.key === "ArrowUp" && i && a === 0) {
      e.preventDefault();
      editLine(i - 1);
    } else if (e.key === "ArrowDown" && offset < arr.length - 1 && b === input.value.length) {
      e.preventDefault();
      editLine(offset + 1, 0);
    }
  };
}
function shortcut(input) {
  if (!input || input.selectionStart !== input.selectionEnd) return null;
  return input.value.slice(0, input.selectionStart).match(/(?:^|\s)([/@])([^\s/@]{0,40})$/);
}
function removeShortcut() {
  const input = $("#line");
  const trigger = shortcut(input);
  if (!trigger) return;
  const end = input.selectionStart;
  const start = end - 1 - trigger[2].length;
  input.value = input.value.slice(0, start) + input.value.slice(end);
  input.setSelectionRange(start, start);
  input.oninput();
  hideMenu();
}
function insertText(before, after = "", prefix = false) {
  if (!$("#line")) editLine(0);
  const input = $("#line");
  if (!input) return;
  let a = prefix ? 0 : input.selectionStart,
    b = prefix ? 0 : input.selectionEnd;
  const middle = prefix ? "" : input.value.slice(input.selectionStart, b);
  input.value = input.value.slice(0, a) + before + middle + after + input.value.slice(b);
  input.focus();
  const caret = a + before.length + middle.length;
  input.setSelectionRange(caret, caret);
  input.oninput();
  hideMenu();
}
const slashItems = [
  ["一级标题", "# "],
  ["二级标题", "## "],
  ["三级标题", "### "],
  ["待办事项", "- [ ] "],
  ["无序列表", "- "],
  ["有序列表", "1. "],
  ["引用", "> "],
  ["分隔线", "---"],
  ["表格", "| 名称 | 内容 |\n| --- | --- |\n|  |  |"],
  ["代码", "\x60\x60\x60\n\n\x60\x60\x60"],
];
function slash(el, filter = "") {
  const options = slashItems.map(([title], i) => ["slash:" + i, "", title]);
  options.push(
    ["child:" + current.id, "page", "子页面"],
    ["upload", "upload", "图片或文件"],
    ["ask", "sparkle", "询问 DriFox"],
  );
  const html = options
    .filter(([, , title]) => title.toLowerCase().includes(filter.toLowerCase()))
    .map(([action, icon, title]) => menuRow(action, icon, title))
    .join("");
  if (!html) return hideMenu();
  menu(el, html, "slash", "left");
}
function mentions(el, filter = "") {
  const rows = live()
    .filter((r) => r.id !== current.id && r.title.toLowerCase().includes(filter.toLowerCase()))
    .slice(0, 60);
  menu(
    el,
    rows.map((r) => menuRow("reference:" + r.id, r.kind, r.title)).join("") || "<p>没有匹配的项目</p>",
    "mentions",
    "left",
  );
}
function side(title, content) {
  const node = $(".side");
  node.hidden = false;
  node.innerHTML = `<header><h3>${esc(title)}</h3>${ib("sideClose", "close", "关闭")}</header>${content}`;
}
function comments(quote = "", reply = "") {
  const notes = current.comments || [];
  selection = quote;
  thread = reply;
  const lines = notes
    .filter((n) => !n.thread)
    .map(
      (
        n,
      ) => `<div class="note"><header><b>${esc(n.author)}</b>${ib("removeComment:" + n.id, "trash", "删除评论")}</header>
 ${n.quote ? `<blockquote>${esc(n.quote)}</blockquote>` : ""}<p>${esc(n.text)}</p>
 ${notes
   .filter((a) => a.thread === n.id)
   .map((a) => `<p><b>${esc(a.author)}</b>　${esc(a.text)}</p>`)
   .join("")}
 <footer>${btn("reply:" + n.id, "回复", "", "quiet")}${btn("resolve:" + n.id, n.resolved ? "重新打开" : "解决", "", "quiet")}</footer></div>`,
    )
    .join("");
  side(
    "评论",
    lines +
      `<div class="compose">${quote ? `<blockquote>${esc(quote)}</blockquote>` : ""}<textarea id="noteText" placeholder="${reply ? "回复…" : "添加评论…"}"></textarea><footer>${btn("comment", "发送", "", "primary")}</footer></div>`,
  );
  $("#noteText").focus();
}
async function changeNotes(action, p) {
  await flush();
  current.comments = await call(action, { id: current.id, ...p });
  comments();
}
async function activity(id, mode = "versions") {
  if (current?.id !== id) await navigate(id, true);
  await flush();
  const rows = await call("history", { id });
  const tabs = ["views", "edits", "versions"]
    .map((k, i) => btn("activity:" + k, ["查看", "编辑", "版本"][i], "", k === mode ? "active" : ""))
    .join("");
  side(
    "页面活动",
    `<div class="tabs">${tabs}</div>` +
      (mode === "views"
        ? `<p>浏览 ${current.views} 次</p><p>最近打开于 ${date(current.opened)}</p>`
        : `<h4>当前版本 · ${current.rev}</h4>${rows.map((r) => menuRow("version:" + r.rev, "history", date(r.updated) + " · " + r.author + " · v" + r.rev)).join("")}`),
  );
}
async function version(num) {
  const r = await call("version", { id: current.id, version: Number(num) });
  previewRev = r.rev;
  modal(r.title + " · v" + num, `<pre>${esc(r.body)}</pre>`, "恢复此版本", "revert", false, "wide");
}
