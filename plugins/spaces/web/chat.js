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
