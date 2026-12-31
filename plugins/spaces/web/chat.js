let chatIndex, older;
async function chatPicker() {
  const rows = await call("sessions");
  modal(
    "从聊天添加",
    `<div class="field">${ico("search")}<input id="chatQuery" placeholder="搜索聊天"></div><div id="chatList"></div>`,
  );
  const input = $("#chatQuery");
  input.oninput = () =>
    ($("#chatList").innerHTML =
      rows
        .map((t, i) =>
          t.toLowerCase().includes(input.value.toLowerCase()) ? menuRow("pickChat:" + i, "chat", t) : "",
        )
        .join("") || "没有匹配的聊天");
  input.oninput();
}
async function chatPage(index, before = null) {
  chatIndex = index;
  const result = await call("sessionFiles", { index, before });
  older = result.before;
  modal(
    "选择附件和成果",
    `<p class="muted">只保存勾选文件的本机副本。</p><div class="pickFiles">${result.items.map((f, i) => `<label><input type="checkbox" value="${i}"><span>${esc(f.name)}<small>${f.source === "uploaded" ? "已上传" : "生成的文件"} · ${esc(f.path)}</small></span></label>`).join("") || "<p>这段聊天中没有可用文件</p>"}</div>${older != null ? btn("older", "更早的消息", "", "quiet") : ""}${btn("chats", "返回会话列表", "", "quiet")}`,
    "添加到资料空间",
    "collect",
  );
}
async function collectFiles() {
  const indices = $$(".pickFiles input")
    .filter((el) => el.checked)
    .map((el) => Number(el.value));
  if (!indices.length) throw Error("请选择要添加的文件。");
  const result = await call("collect", { parent: container(), indices });
  closeModal();
  await refresh();
  if (current) renderChildren();
  else listing();
  if (result.errors.length) modal("部分文件未能导入", `<p>${esc(result.errors.join("\n"))}</p>`);
  else toast(`已添加 ${result.ids.length} 项`);
}
let suggestions = [],
  loadingSuggestions = false;
async function loadSuggestions() {
  if (loadingSuggestions || prefs.hideChatFiles || current || view !== "recent" || folder) return;
  loadingSuggestions = true;
  try {
    suggestions = await call("recentFiles");
    if (!current && view === "recent" && !folder) listing();
  } catch {
    suggestions = [];
  } finally {
    loadingSuggestions = false;
  }
}
function withSuggestions(rows) {
  if (view !== "recent" || folder || prefs.hideChatFiles || owner === "shared" || chosen.size) return rows;
  const known = new Set(
    items.filter((r) => ["file", "image"].includes(r.kind)).map((r) => r.title + "|" + r.size),
  );
  const pending = suggestions.filter(
    (r) =>
      !known.has(r.title + "|" + r.size) &&
      (!source || source === r.source) &&
      (!filterKind || matches(r, filterKind)) &&
      query
        .toLowerCase()
        .split(/\s+/)
        .every((word) => r.title.toLowerCase().includes(word)),
  );
  if (!pending.length) return rows;
  return rows
    .concat(pending)
    .sort((a, b) => Math.max(b.updated, b.opened || 0) - Math.max(a.updated, a.opened || 0));
}
function suggest(key) {
  const r = suggestions.find((row) => row.id === key);
  if (!r) return toast("推荐内容已有变化，请重新选择。");
  modal(
    "从聊天添加",
    `<p><b>${esc(r.title)}</b> · ${textSize(r.size)}</p><p class="muted">来自「${esc(r.session)}」。将保存一份可独立管理的副本，原文件保持不变。</p>`,
    "添加并打开",
    "take:" + key,
  );
}
async function take(key) {
  const id = await call("take", { key });
  closeModal();
  suggestions = suggestions.filter((r) => r.id !== key);
  await navigate(id);
}
