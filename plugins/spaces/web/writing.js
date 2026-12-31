const canWrite = (r) => r && ["page", "space", "meeting", "site", "slides"].includes(r.kind);
let exchange = null,
  discussion = null,
  excerpt = "",
  proposal = null;
const planChoices = [
  ["hour", "每小时"],
  ["day", "每天"],
  ["weekdays", "工作日"],
  ...Array.from("一二三四五六日", (d, i) => [String(i), "每周" + d]),
];
async function dialogue(quote = "", draft = "") {
  await flush();
  const id = current.id;
  const state = await call("discussion", { id });
  if (current?.id !== id) return;
  excerpt = quote;
  discussion = state;
  paintDialogue(draft);
}
function paintDialogue(draft = "") {
  const t = discussion.turns,
    plan = discussion.plan;
  const pending = exchange?.id === current.id ? exchange : null;
  const bubbles = t
    .map(
      (r, i) => `<section class="turn"><div class="question">${esc(r.question)}</div>
  ${r.quote ? `<blockquote>${esc(r.quote)}</blockquote>` : ""}<p>${esc(r.reply)}</p>
  <footer>${ib("copyAnswer:" + i, "copy", "复制回复")}${r.quote ? btn("replace:" + i, "替换选区", "", "outline") : ""}${btn("append:" + i, "插入文末", "", "outline")}${btn("rewrite:" + i, "替换全文", "", "outline")}</footer></section>`,
    )
    .join("");
  const empty =
    btn("idea:0", "总结当前页面", "", "outline") +
    btn("idea:1", "提取待办事项", "", "outline") +
    btn("idea:2", "改进表达", "", "outline");
  side(
    "页面对话",
    `<div class="writing"><header>${btn("schedule", ico("history", 15) + (plan ? "管理自动更新" : "设置自动更新"), "", "quiet")}${t.length && !pending ? ib("clearDiscussion", "trash", "清空页面对话") : ""}</header>
  ${bubbles || (!pending ? `<div class="starters-ai">${ico("sparkle", 27)}<b>${excerpt ? "如何处理选区？" : "需要我帮你做什么？"}</b>${empty}</div>` : "")}
  ${pending ? `<div class="question">${esc(pending.question)}</div><p class="muted" role="status">正在生成…</p>` : ""}
  <div class="compose">${excerpt ? `<blockquote>${esc(excerpt)}</blockquote>` : ""}<textarea aria-label="页面对话" maxlength="5000" id="question" placeholder="询问 DriFox…" ${pending ? "disabled" : ""}>${esc(draft)}</textarea><footer>${pending ? btn("stop", "停止", "", "outline") : btn("submitQuestion", "发送", "", "primary")}</footer></div>
  <small>发送时将正文和最近 6 轮页面对话交给当前模型。</small></div>`,
  );
  const input = $("#question");
  if (!pending) input.focus();
  input.onkeydown = (e) => {
    if (e.key === "Enter" && !e.shiftKey && !e.isComposing) {
      e.preventDefault();
      e.stopPropagation();
      run(askModel);
    }
  };
  $(".side").scrollTop = $(".side").scrollHeight;
}
async function askModel() {
  if (exchange) return toast("请先等待当前回复。");
  const question = $("#question")?.value.trim();
  if (!question) return;
  const id = current.id,
    quote = excerpt;
  exchange = { question, id };
  paintDialogue();
  let retry = "";
  try {
    await flush();
    const result = await call("ask", { id, question, quote });
    if (current?.id === id) discussion = result;
  } catch (e) {
    retry = question;
    report(e);
  } finally {
    exchange = null;
    if (current?.id === id && $("#question") && !$(".side").hidden) {
      excerpt = retry ? quote : "";
      paintDialogue(retry);
    }
  }
}
function propose(mode, i) {
  const turn = discussion.turns[i];
  const body = current.body;
  let next = turn.reply;
  if (mode === "append") next = body + (body ? (current.kind === "slides" ? "\n---\n" : "\n\n") : "") + next;
  if (mode === "replace") {
    if (!turn.quote || body.split(turn.quote).length !== 2)
      throw Error("无法唯一定位选区，正文可能已有变化。");
    next = body.replace(turn.quote, () => turn.reply);
  }
  proposal = { id: current.id, body, next };
  modal(
    "预览更改",
    `<div class="proposed">${esc(next)}</div><p class="muted">确认后将保存新版本，可在页面活动中恢复。</p>`,
    "应用更改",
    "applyAnswer",
    false,
    "wide",
  );
}
async function applyAnswer() {
  if (current.id !== proposal.id || current.body !== proposal.body) throw Error("页面已经改变，请重新预览。");
  current.body = proposal.next;
  proposal = null;
  closeModal();
  mark();
  editor();
  await flush();
  toast("已应用更改");
}
async function schedule() {
  await flush();
  const { plan } = await call("discussion", { id: current.id });
  const options = planChoices
    .map(
      ([k, label]) =>
        `<option value="${k}" ${k === (plan?.period || "day") ? "selected" : ""}>${label}</option>`,
    )
    .join("");
  modal(
    "自动更新",
    `<div class="plan"><textarea class="area" maxlength="5000" placeholder="例：把已完成的待办移到页末，保留其余任务。">${esc(plan?.prompt)}</textarea>
  <div class="when"><select aria-label="更新频率">${options}</select><input aria-label="时间" maxlength="5" placeholder="09:00" value="${esc(plan?.at || "09:00")}"></div>
  <p class="muted">按本机时间运行。每小时更新只使用分钟。到时将正文和要求交给 DriFox 当前模型，自动保存新版本。请保持 DriFox 运行并在启动后打开一次资料空间。</p>
  ${plan ? `<p>下次运行　${date(plan.due)}</p><p class="muted">${esc(plan.status)}</p><footer>${btn("unschedule", "停止更新", "", "quiet")}${btn("runNow", "立即运行", "", "outline")}</footer>` : ""}</div>`,
    "保存",
    "planSave",
  );
}
async function updatePlan(remove) {
  const id = current.id;
  await call("set_plan", {
    id,
    prompt: $(".plan textarea").value,
    period: remove ? "" : $(".plan select").value,
    at: $(".plan input").value.trim(),
  });
  closeModal();
  if ($("#question")) await dialogue(excerpt, $("#question").value);
  toast(remove ? "已停止更新" : "已保存自动更新");
}
async function manualPlan() {
  await flush();
  const id = current.id;
  closeModal();
  toast("正在更新页面…");
  const ok = await call("claim", { id });
  toast(ok ? "页面已更新" : "未覆盖原文，请检查计划和版本。");
  await sync();
}
