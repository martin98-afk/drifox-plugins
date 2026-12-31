const templates = [
  [
    "page",
    "待办事项清单",
    "## 今天\n- [ ] 列出今天最重要的事\n- [ ] 确认下一步\n\n## 本周\n- [ ] 安排时间\n\n## 笔记与想法\n",
    "check",
  ],
  [
    "page",
    "项目主页",
    "## 项目目标\n希望带来什么改变？\n\n## 里程碑\n| 日期 | 目标 | 负责人 |\n| --- | --- | --- |\n|  |  |  |\n\n## 相关资料\n",
    "folder",
  ],
  ["page", "周报", "## 本周进展\n- \n\n## 风险与阻碍\n- \n\n## 下周计划\n- [ ] ", "history"],
  [
    "slides",
    "设计评审",
    "## 设计评审\n目标与现状\n---\n## 方案对比\n方案 A · 方案 B\n---\n## 反馈与决策\n接下来做什么？",
    "slides",
  ],
  ["meeting", "会议记录", "## 议题\n\n## 讨论与决策\n\n## 后续行动\n- [ ] "],
  ["sheet", "项目跟踪表", "任务\t负责人\t截止日期\t状态\n确认范围\t\t\t进行中\n发布\t\t\t待开始"],
  [
    "sheet",
    "预算跟踪表",
    "项目\t计划\t实际\n场地\t1500\t1200\n物料\t500\t450\n合计\t=SUM(B2:B3)\t=SUM(C2:C3)",
  ],
  ["dashboard", "季度概览", "季度\t销售额\nQ1\t43\nQ2\t69\nQ3\t58\nQ4\t90"],
  [
    "page",
    "周计划表",
    "## 本周目标\n\n| 日期 | 计划 |\n| --- | --- |\n| 周一 | |\n| 周二 | |\n| 周三 | |\n| 周四 | |\n| 周五 | |",
  ],
  ["page", "常见问题解答", "## 从哪里开始？\n\n## 如何获取帮助？\n"],
  ["page", "更新日志", "## 版本与日期\n\n### 新增\n- \n\n### 修复\n- "],
  ["page", "学习计划", "## 学习目标\n\n## 每周安排\n- [ ] 阅读\n- [ ] 实践\n- [ ] 回顾"],
  [
    "page",
    "行程规划",
    "## 目的地\n\n## 行程\n| 时间 | 地点 | 交通 |\n| --- | --- | --- |\n|  |  |  |\n\n## 行李\n- [ ] ",
  ],
  ["page", "活动计划", "## 主题与嘉宾\n\n## 筹备\n- [ ] 确定场地\n- [ ] 邀请嘉宾\n\n## 当天安排\n"],
  ["page", "个人目标", "## 目标\n\n## 关键结果\n- [ ] \n\n## 复盘\n"],
  ["slides", "月度业务回顾", "## 本月摘要\n---\n## 业绩趋势\n---\n## 风险与下一步"],
  ["site", "个人主页", "## 关于我\n\n## 作品\n\n## 联系方式\n"],
  ["page", "寻找公寓", "## 需求\n\n| 房源 | 月租 | 通勤 |\n| --- | --- | --- |\n|  |  |  |"],
  ["page", "功能待办列表", "## 需求池\n| 功能 | 优先级 | 状态 |\n| --- | --- | --- |\n|  |  |  |"],
  ["page", "反馈跟踪表", "## 待处理反馈\n| 来源 | 反馈 | 下一步 |\n| --- | --- | --- |\n|  |  |  |"],
];
function templateCard(i) {
  const [kind, title, body, icon] = templates[i];
  return btn(
    "template:" + i,
    `<div class="sample s${i % 4}">${ico(icon || kind, 23)}<div class="mini"><b>${esc(title)}</b><em></em><em></em><em></em></div></div><div>${glyph({ kind }, 15)}${esc(title)}</div>`,
    "",
    "template",
  );
}
function picker() {
  modal(
    "从模板开始",
    `<div class="field">${ico("search")}<input placeholder="搜索模板"></div><div class="starters" id="catalog"></div>`,
    "",
    "",
    false,
    "wide",
  );
  const input = $(".field input");
  input.oninput = () =>
    ($("#catalog").innerHTML =
      templates.map(([k, t], i) => ((t + names[k]).includes(input.value) ? templateCard(i) : "")).join("") ||
      "未找到匹配的模板");
  input.oninput();
}
function createMenu(el) {
  menu(
    el,
    menuRow("templates", "grid", "从模板开始", ico("right", 15)) +
      divider +
      ["page", "slides", "sheet", "canvas", "dashboard", "site", "image", "meeting", "folder", "space"]
        .map((k) => menuRow("new:" + k, k, names[k]))
        .join("") +
      divider +
      menuRow("upload", "upload", "上传文件") +
      menuRow("chats", "chat", "从聊天添加"),
    "create",
  );
}
function switcher(el) {
  menu(
    el,
    menuRow("home", "space", "首页") +
      menuRow("view:favorite", "favorite", "收藏") +
      menuRow("view:trash", "trash", "回收站") +
      divider +
      live()
        .filter((r) => r.kind === "space")
        .map((r) => menuRow("open:" + r.id, "space", r.title))
        .join("") +
      menuRow("new:space", "plus", "创建资料空间") +
      menuRow("goto", "link", "打开本机链接") +
      divider +
      menuRow("recommend", "chat", "显示最近聊天文件", check(!prefs.hideChatFiles)),
    "switcher",
    "left",
  );
}
let editing = null,
  moveSet = [];
function nameModal(kind, r) {
  const title = r ? "重命名" + names[kind] : "创建" + names[kind];
  const isSpace = kind === "space";
  editing = { kind, id: r?.id || "", rev: r?.rev, symbol: r?.symbol || "" };
  modal(
    title,
    `<div class="field">${btn("symbol", editing.symbol ? esc(editing.symbol) : ico(kind), "选择图标", "emoji")}<input maxlength="250" id="newName" placeholder="${isSpace ? "为话题或群组命名" : names[kind] + "名称"}" value="${esc(r?.title)}"></div>${!r && isSpace ? '<p class="muted">此资料空间保存在本机。创建后可通过分享包与他人分享。</p>' : ""}`,
    r ? "保存" : "创建",
    "nameSave",
  );
}
async function saveName() {
  const { id, kind, rev, symbol } = editing,
    title = $("#newName").value.trim();
  if (!title) throw Error("请输入名称");
  if (id) {
    const row = await update("edit", { id, rev, title, symbol });
    if (current?.id === id) {
      Object.assign(current, row);
      editor();
    } else if (!current) listing();
    closeModal();
  } else await create(kind, title, "", symbol);
}
async function create(kind, title = "无标题", body = "", symbol = "", parent = container()) {
  if (kind === "image") {
    await sendChat([], `请创建一张图像，主题是`);
    return;
  }
  if (kind === "meeting" && !body) body = templates[4][2];
  if (kind === "dashboard" && !body) body = "项目\t数值\nA\t10\nB\t20";
  const r = await update("create", { kind, title, body, symbol, parent: kind === "space" ? "" : parent });
  closeModal();
  await navigate(r.id);
  if (title === "无标题" && $("#docTitle")) {
    $("#docTitle").focus();
    $("#docTitle").select();
  }
}
function moveDialog(ids) {
  moveSet = ids;
  const dest = live().filter(
    (r) => !["file", "image"].includes(r.kind) && !pathOf(r.id).some((a) => ids.includes(a.id)),
  );
  const rows = () =>
    menuRow("dest", "space", "资料空间首页") +
    dest
      .filter((r) => r.title.includes($("#destQuery").value))
      .map((r) =>
        menuRow(
          "dest:" + r.id,
          r.kind,
          pathOf(r.id)
            .map((a) => a.title)
            .join(" / "),
        ),
      )
      .join("");
  modal(
    "移动到",
    `<div class="field">${ico("search")}<input id="destQuery" placeholder="搜索资料空间和页面"></div><div id="dests"></div>`,
  );
  $("#destQuery").oninput = () => ($("#dests").innerHTML = rows());
  $("#destQuery").oninput();
}
async function bulk(action, ids, extra = {}) {
  await update(
    action,
    { ids, ...extra },
    { move: "已移动", trash: "已移至回收站", restore: "已恢复", purge: "已永久删除" }[action],
  );
  closeModal();
  chosen.clear();
  if (
    (current && !byId(current.id)) ||
    byId(current?.id)?.deleted ||
    (folder && (!byId(folder) || byId(folder).deleted))
  )
    return navigate("");
  if (current) {
    Object.assign(current, byId(current.id));
    editor();
  } else home();
}
function remove(action, ids) {
  const purge = action === "purge";
  if (!ids.length) return toast("没有可操作的项目");
  const name = ids.length === 1 ? "“" + byId(ids[0]).title + "”" : ids.length + " 个项目";
  confirmBox(
    (purge ? "永久删除" : "删除") + name + "？",
    purge
      ? "项目和所有子项目将被永久删除。此操作无法撤销。"
      : "项目及其子项目将被移至回收站，并在 30 天后永久删除。你可以在此之前将其恢复。",
    purge ? "永久删除" : "删除",
    () => bulk(action, ids),
    true,
  );
}
function sharing(id) {
  const r = byId(id);
  modal(
    "分享 " + r.title,
    `<p>分享包包含当前内容、评论、子页面和附件。对方可以在资料空间中上传并编辑独立副本。</p><div class="field">${ico("link")}<input readonly value="drifox-space:${id}"></div><p class="muted">链接仅在此 DriFox 数据目录内有效。分享包不包含历史版本，后续更改不会同步。</p><footer>${btn("link:" + id, "复制本机链接", "", "outline")}${btn("pack:" + id, "导出分享包", "", "primary")}</footer>`,
  );
}
async function download(id, pack) {
  await flush();
  const r = byId(id),
    ext = pack
      ? ".dfspace"
      : ({
          sheet: ".csv",
          dashboard: ".csv",
          canvas: ".json",
          site: ".html",
          slides: ".html",
          image: "",
          file: "",
        }[r.kind] ?? ".md");
  if (await call("export", { id, pack, name: r.title + ext })) {
    toast("已保存");
    closeModal();
  }
}
async function upload(drop = false) {
  await flush();
  const parent = container();
  const result = await call("upload", { parent, drop });
  if (!result) return;
  await refresh();
  if (current) renderChildren();
  else if (!folder) await showView("all");
  else listing();
  if (result.errors.length) modal("部分文件未能上传", `<p>${esc(result.errors.join("\n"))}</p>`);
  else toast(`已上传 ${result.ids.length} 项`);
}
async function sendChat(ids, prompt = "", quote = "") {
  await flush();
  await call("chat", { ids, prompt, quote });
  toast("已添加到聊天草稿");
}
function pinKey(e, handle) {
  const id = handle.dataset.pin;
  if (e.key === " ") {
    e.preventDefault();
    if (!focusPin) {
      pinStart = pins().map((r) => r.id);
      focusPin = id;
      handle.classList.add("active");
    } else {
      focusPin = "";
      run(async () => {
        await update("order", { ids: pins().map((r) => r.id) });
        listing();
      });
    }
  } else if (focusPin && e.key === "Escape") {
    pinStart.forEach((k, i) => (byId(k).pinned = i + 1));
    focusPin = "";
    listing();
  } else if (focusPin && e.key.startsWith("Arrow")) {
    e.preventDefault();
    const rows = pins(),
      index = rows.findIndex((r) => r.id === focusPin),
      target = rows[index + (["ArrowUp", "ArrowLeft"].includes(e.key) ? -1 : 1)];
    if (target) {
      const r = byId(focusPin);
      [r.pinned, target.pinned] = [target.pinned, r.pinned];
      listing();
      $('[data-pin="' + focusPin + '"]').focus();
    }
  }
}
