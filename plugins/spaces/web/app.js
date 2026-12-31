let syncBusy = false,
  busy = false,
  shown = true,
  closedByBackdrop = false;
async function sync() {
  if (!host || busy || syncBusy || dirty || saving || overlay.firstChild || !popup.hidden) return;
  syncBusy = true;
  try {
    if (seq === (await call("seq")) || dirty || busy) return;
    await refresh();
    if (dirty || busy) return;
    if (current) {
      const latest = byId(current.id);
      if (!latest || latest.deleted) {
        await showView("recent");
        return;
      }
      const doc = await call("read", { id: latest.id });
      if (dirty || !current || current.id !== doc.id) return;
      if (doc.rev !== current.rev) {
        current = doc;
        editor();
        toast("已载入最新版本");
      } else {
        current.comments = doc.comments;
        renderChildren();
      }
    } else listing();
  } finally {
    syncBusy = false;
  }
}
function reset() {
  hideMenu();
  closeModal();
  chosen.clear();
  lastPick = "";
  source = owner = filterKind = query = "";
  hits = null;
  limit = 90;
  folder = "";
  tab = "overview";
  selection = "";
  rawMode = false;
  slideIndex = 0;
  sheetRows = 12;
  sheetCols = 6;
  current = null;
}
async function showView(name) {
  await flush();
  reset();
  view = name;
  await refresh();
  home();
}
async function navigate(id, overview = false, push = true) {
  await flush();
  if (push) back.push(remember());
  reset();
  await refresh();
  if (!id) {
    view = "recent";
    home();
    return;
  }
  const r = byId(id);
  if (!r || r.deleted) {
    home();
    throw Error("该项目已被移走或删除");
  }
  if (["space", "folder"].includes(r.kind) && !overview) {
    folder = id;
    view = "all";
    home();
  } else {
    current = await call("open", { id });
    editor();
  }
}
async function goBack() {
  const state = back.pop();
  if (!state) return showView("recent");
  if (state.id && byId(state.id) && !byId(state.id).deleted) await navigate(state.id, true, false);
  else {
    await flush();
    reset();
    ({ view, folder, tab, query, source, owner, filterKind } = state);
    await refresh();
    if (folder && (!byId(folder) || byId(folder).deleted)) folder = "";
    home();
  }
  $("#scroll").scrollTop = state.scroll;
}
async function reveal(payload) {
  await flush();
  await refresh();
  if (payload.id) await navigate(payload.id);
  else {
    await showView(payload.query ? "all" : "recent");
    if (payload.query) {
      query = payload.query;
      await searchItems();
      home();
    }
  }
}
function toggleSearch() {
  const input = $("#find input");
  if (input) {
    input.focus();
    input.select();
  }
}
async function act(button, e) {
  const [a, k = ""] = button.dataset.a.split(":");
  const ids = k ? [k] : Array.from(chosen),
    r = byId(k);
  if (popup.contains(button)) {
    if (["slash", "mentions"].includes(popupName)) removeShortcut();
    hideMenu();
  }
  if (
    ![
      "insert",
      "mention",
      "bold",
      "heading",
      "todo",
      "slash",
      "reference",
      "tick",
      "ask",
      "addComment",
      "tail",
      "raw",
    ].includes(a) &&
    $("#line") &&
    !rawMode
  )
    lines();
  switch (a) {
    case "cancel":
      closeModal();
      if (current?.kind === "slides") slides();
      return;
    case "confirm":
      return confirmAction();
    case "switch":
      return switcher(button);
    case "notifications":
      return notifications(button);
    case "collections":
      return collectionMenu(button);
    case "filter":
      return filters(button);
    case "view":
      if (k === "trash") back.push(remember());
      return showView(k);
    case "tab":
      tab = k;
      return listing();
    case "owner":
      owner = k;
      chosen.clear();
      return listing();
    case "source":
      source = source === k ? "" : k;
      chosen.clear();
      return listing();
    case "kinds":
      return menu(
        $("#nav [data-a=filter]"),
        [
          "document",
          "pdf",
          "page",
          "slides",
          "sheet",
          "image",
          "meeting",
          "file",
          "folder",
          "canvas",
          "site",
          "dashboard",
        ]
          .map((kind) => menuRow("kind:" + kind, kind, kindLabel(kind), check(filterKind === kind)))
          .join(""),
        "kinds",
      );
    case "kind":
      filterKind = filterKind === k ? "" : k;
      chosen.clear();
      return listing();
    case "reset":
      filterKind = owner = source = "";
      chosen.clear();
      return listing();
    case "sort":
      if (!k)
        return menu(
          button,
          ["title", "updated", "size"]
            .map((x, i) => menuRow("sort:" + x, "", ["名称", "修改时间", "大小"][i], check(order === x)))
            .join("") +
            divider +
            menuRow("asc", "up", "升序", check(asc)) +
            menuRow("desc", "down", "降序", check(!asc)),
          "sort",
        );
      asc = order === k ? !asc : k === "title";
      order = k;
      return listing();
    case "asc":
    case "desc":
      asc = a === "asc";
      return listing();
    case "grid":
    case "list":
      await setPref({ layout: a });
      return listing();
    case "clear":
      chosen.clear();
      query = "";
      hits = null;
      $("#find input").value = "";
      button.hidden = true;
      return listing();
    case "home":
      back = [];
      return showView("recent");
    case "back":
      return goBack();
    case "open":
      return navigate(k);
    case "overview":
      return navigate(k, true);
    case "intro":
      await navigate(k, true);
      return dialogue("", "帮我为这个资料空间写一段简短介绍。");
    case "moreRows":
      limit += 90;
      return listing();
    case "more":
      await flush();
      return itemMenu(button, k);
    case "select":
      return select(k, e.shiftKey);
    case "selectall":
      chosen = chosen.size ? new Set() : new Set(visible.map((r) => r.id));
      return listing();
    case "unselect":
      chosen.clear();
      return listing();
    case "create":
      return createMenu(button);
    case "new":
      if (["space", "folder"].includes(k)) return nameModal(k);
      return create(k);
    case "child":
      return create("page", "无标题", "", "", k);
    case "rename":
      await flush();
      return nameModal(r.kind, byId(k));
    case "nameSave":
      return saveName();
    case "symbol":
      return menu(
        button,
        ["📁", "🌱", "📩", "📚", "🌏", "💡", "📌", "🎯", "📷", "📝", "🚀", "🎨", "🌞", "💻", "🧩", ""]
          .map((s) => btn("emoji:" + s, s || "无", "", "emoji"))
          .join(""),
        "emojis",
        "left",
      );
    case "emoji":
      editing.symbol = k;
      $(".emoji").innerHTML = esc(k) || ico(editing.kind);
      return;
    case "dismiss":
      await setPref({ dismiss: true });
      return listing();
    case "templates":
      return picker();
    case "template":
      return create(...templates[Number(k)].slice(0, 3));
    case "upload":
      return upload();
    case "recommend":
      await setPref({ hideChatFiles: !prefs.hideChatFiles });
      suggestions = [];
      listing();
      return loadSuggestions();
    case "suggest":
      return suggest(k);
    case "take":
      return take(k);
    case "chats":
      return chatPicker();
    case "pickChat":
      return chatPage(Number(k));
    case "older":
      return chatPage(chatIndex, older);
    case "collect":
      return collectFiles();
    case "pin":
    case "favorite":
      return bulk(a, ids, { value: !(a === "pin" ? r.pinned : r.favorite) });
    case "move":
      return moveDialog(ids);
    case "dest":
      return bulk("move", moveSet, { parent: k });
    case "duplicate":
      return navigate(await update("duplicate", { id: k }));
    case "trash":
    case "purge":
      return remove(a, ids);
    case "empty":
      return remove(
        "purge",
        items.filter((r) => r.deleted).map((r) => r.id),
      );
    case "restore":
      return bulk(a, ids);
    case "share":
      return sharing(k);
    case "link":
      await call("copy", { text: "drifox-space:" + k });
      return toast("已复制本机链接");
    case "goto":
      return modal(
        "打开本机链接",
        '<div class="field"><input id="url" placeholder="drifox-space:…"></div>',
        "打开",
        "follow",
      );
    case "follow": {
      const id = $("#url")
        .value.trim()
        .replace(/^drifox-space:/, "");
      if (!byId(id)) throw Error("未找到对应项目");
      return navigate(id);
    }
    case "pack":
    case "export":
      return download(k, a === "pack");
    case "preview":
      return call("preview", { id: k });
    case "quote":
      return sendChat(ids);
    case "ask":
      return dialogue(selection);
    case "askPage":
    case "planPage":
      if (current?.id !== k) await navigate(k, true);
      return a === "askPage" ? dialogue() : schedule();
    case "idea":
      $("#question").value = [
        "总结当前页面，列出关键结论。",
        "把行动项整理为 Markdown 待办事项清单。",
        "润色" + (excerpt ? "选区" : "正文") + "，保留原意和格式。",
      ][Number(k)];
      $("#question").focus();
      return;
    case "submitQuestion":
      run(askModel);
      return;
    case "stop":
      return call("stop");
    case "copyAnswer":
      await call("copy", { text: discussion.turns[Number(k)].reply });
      return toast("已复制");
    case "clearDiscussion":
      return confirmBox(
        "清空页面对话？",
        "只清除这页的对话记录，正文保持不变。",
        "清空",
        async () => {
          await call("clear_discussion", { id: current.id });
          closeModal();
          await dialogue();
        },
        true,
      );
    case "replace":
    case "append":
    case "rewrite":
      return propose(a, Number(k));
    case "applyAnswer":
      return applyAnswer();
    case "schedule":
      return schedule();
    case "planSave":
    case "unschedule":
      return updatePlan(a === "unschedule");
    case "runNow":
      run(manualPlan);
      return;
    case "insert":
      return slash(button);
    case "mention":
      return mentions(button);
    case "reference":
      return insertText("[" + r.title + "](drifox-space:" + k + ")");
    case "slash":
      return insertText(slashItems[Number(k)][1]);
    case "bold":
      return insertText("**", "**");
    case "heading":
      return insertText("# ", "", true);
    case "todo":
      return insertText("- [ ] ", "", true);
    case "raw":
      rawMode = !rawMode;
      return editor();
    case "tail": {
      const values = current.body.split("\n");
      if (values[values.length - 1]) {
        current.body += "\n";
        mark();
        lines();
      }
      return editLine(current.body.split("\n").length - 1);
    }
    case "tick": {
      const line = current.body.split("\n")[k];
      changeLine(
        Number(k),
        line.replace(/\[([ xX])\]/, (_, c) => (c === " " ? "[x]" : "[ ]")),
      );
      return lines();
    }
    case "comments":
      return comments();
    case "addComment":
      return comments(selection);
    case "reply":
      return comments("", k);
    case "comment":
      return changeNotes("comment", { quote: selection, text: $("#noteText").value, thread });
    case "resolve":
      return changeNotes("resolve", { thread: k, value: !current.comments.find((n) => n.id === k).resolved });
    case "removeComment":
      return confirmBox(
        "删除评论？",
        "此评论和回复将一同删除。",
        "删除",
        async () => {
          await changeNotes("remove_comment", { thread: k });
          closeModal();
        },
        true,
      );
    case "sideClose":
      $(".side").hidden = true;
      return;
    case "history":
      return activity(k);
    case "activity":
      return activity(current.id, k);
    case "version":
      return version(k);
    case "revert":
      await update("revert", { id: current.id, rev: current.rev, version: previewRev });
      return navigate(current.id, true, false);
    case "reload":
      dirty = false;
      return navigate(current.id, true, false);
    case "keep": {
      const draft = current;
      const copy = await call("create", {
        kind: draft.kind,
        parent: draft.parent,
        title: draft.title + " 的副本",
        body: draft.body,
      });
      dirty = false;
      return navigate(copy.id);
    }
    case "slide":
      slideIndex = Number(k);
      return slides();
    case "addSlide":
    case "delSlide": {
      const arr = slideList();
      if (a === "addSlide") arr.splice(++slideIndex, 0, "## 新幻灯片\n");
      else arr.splice(slideIndex, 1);
      current.body = arr.join("\n---\n");
      mark();
      return slides();
    }
    case "siteView":
      return modal(
        current.title,
        current.body
          .split("\n")
          .map((s, i) => block(s, i))
          .join("<br>"),
        "",
        "",
        false,
        "wide",
      );
    case "present":
      return present();
    case "prev":
    case "next":
      slideIndex = Math.max(0, Math.min(slideList().length - 1, slideIndex + (a === "prev" ? -1 : 1)));
      return present();
    case "row":
      sheetRows = $$("tbody tr").length + 1;
      return sheet();
    case "col":
      sheetCols = $$("thead th").length;
      return sheet();
    case "chart":
      $("#chart").hidden = !$("#chart").hidden;
      return;
    case "ink":
      ink = k;
      return drawBoard();
    case "undo":
      strokes.pop();
      current.body = JSON.stringify(strokes);
      mark();
      return drawBoard();
    case "erase":
      return confirmBox(
        "清空画布？",
        "可在页面活动中恢复之前保存的版本。",
        "清空",
        () => {
          current.body = "[]";
          mark();
          drawBoard();
          closeModal();
        },
        true,
      );
  }
}
document.addEventListener("mousedown", (e) => {
  closedByBackdrop = !popup.hidden && !popup.contains(e.target) && !e.target.closest("button");
  if (closedByBackdrop) hideMenu();
  if (e.target.closest("#toolbar, #popup")) e.preventDefault();
});
document.addEventListener("click", (e) =>
  run(async () => {
    if (closedByBackdrop) {
      closedByBackdrop = false;
      return;
    }
    if (busy) return;
    const target = e.target,
      button = target.closest("[data-a]"),
      row = target.closest("[data-id]");
    if (target.closest("#line") && popupName === "selection") return;
    if (
      !popup.contains(target) &&
      !popup.hidden &&
      (!button ||
        !["collections", "filter", "create", "switch", "notifications", "more", "sort"].includes(
          button.dataset.a.split(":")[0],
        ))
    )
      hideMenu();
    if (target.classList.contains("shade")) return closeModal();
    if (target.closest("#line")) return;
    busy = true;
    try {
      if (button) return await act(button, e);
      if (row) {
        const id = row.dataset.id;
        if (byId(id).deleted && !chosen.size && !e.shiftKey) return itemMenu(row, id);
        if (chosen.size || e.shiftKey || e.ctrlKey || e.metaKey) return select(id, e.shiftKey);
        return await navigate(id);
      }
      const b = target.closest("[data-block]");
      if (b) return editLine(Number(b.dataset.block));
      if ($("#line") && !rawMode) lines();
    } finally {
      busy = false;
    }
  }),
);
document.addEventListener("contextmenu", (e) => {
  const row = e.target.closest("[data-id]");
  if (!row) return;
  e.preventDefault();
  itemMenu({ left: e.clientX, right: e.clientX + 220, top: e.clientY, bottom: e.clientY }, row.dataset.id);
});
document.addEventListener("keydown", (e) => {
  if (e.isComposing) return;
  if (e.target.dataset?.pin) return pinKey(e, e.target);
  if (!popup.hidden && ["ArrowUp", "ArrowDown"].includes(e.key)) {
    e.preventDefault();
    const options = Array.from(popup.querySelectorAll("button"));
    if (options.length)
      options[
        (options.indexOf(document.activeElement) + (e.key === "ArrowDown" ? 1 : -1) + options.length) %
          options.length
      ].focus();
    return;
  }
  if (e.key === "Escape") {
    if (!popup.hidden) hideMenu();
    else if (overlay.firstChild) {
      closeModal();
      if (current?.kind === "slides") slides();
    } else if ($(".side") && !$(".side").hidden) $(".side").hidden = true;
    else if (chosen.size) {
      chosen.clear();
      listing();
    } else if (query) $("#find button").click();
    else if (current || folder) run(goBack);
    return;
  }
  if ($(".stage") && ["ArrowRight", "ArrowLeft", " "].includes(e.key))
    return $(e.key === "ArrowLeft" ? "[data-a=prev]" : "[data-a=next]").click();
  if (e.key === "Enter" && overlay.firstChild && e.target.tagName === "INPUT")
    return overlay.querySelector("footer .primary")?.click();
  if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "s") {
    e.preventDefault();
    run(flush);
    return;
  }
  if (["INPUT", "TEXTAREA"].includes(e.target.tagName)) {
    if (e.target === $("#find input") && e.key === "Enter") {
      const first = withSuggestions(visible)[0];
      if (first && !first.deleted) run(() => (first.suggested ? suggest(first.id) : navigate(first.id)));
    }
    return;
  }
  if (overlay.firstChild) return;
  if (e.key === "Enter" && (e.target.dataset?.id || e.target.dataset?.a?.startsWith("suggest:")))
    e.target.click();
  if (!current) {
    if (e.key === "/" || ((e.metaKey || e.ctrlKey) && e.key === "f")) {
      e.preventDefault();
      toggleSearch();
    }
    if ((e.metaKey || e.ctrlKey) && e.key === "a") {
      e.preventDefault();
      chosen = new Set(visible.map((r) => r.id));
      listing();
    }
    if (chosen.size && ["Delete", "Backspace"].includes(e.key) && view !== "trash")
      remove("trash", Array.from(chosen));
  }
});
function connect(bridge) {
  host = bridge;
  host.reply.connect((text) => {
    const msg = JSON.parse(text),
      pending = waiting.get(msg.rid);
    if (!pending) return;
    waiting.delete(msg.rid);
    if (msg.error) pending.reject(Error(msg.error));
    else pending.resolve(msg.data);
  });
  host.event.connect((text) =>
    run(async () => {
      const data = JSON.parse(text);
      if (data.event === "theme") document.documentElement.className = data.dark ? "dark" : "light";
      if (data.event === "visibility") {
        shown = data.visible;
        if (shown) run(loadSuggestions);
      }
      if (data.event === "sync") await sync();
      if (data.event === "drop") await upload(true);
      if (data.event === "reveal") await reveal(data);
      if (data.event === "flush") await flush();
    }),
  );
  run(async () => {
    await reveal(await call("ready"));
    await call("mounted");
    run(loadSuggestions);
    setInterval(() => {
      if (shown && !document.hidden) run(sync);
    }, 2200);
  });
}
new QWebChannel(window.qt.webChannelTransport, (channel) => connect(channel.objects.space));
