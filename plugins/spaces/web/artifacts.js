let slideIndex = 0,
  strokes = [],
  ink = "#2174cf",
  sheetRows = 12,
  sheetCols = 6;
function artifact(r) {
  if (r.kind === "slides") slides();
  if (r.kind === "sheet" || r.kind === "dashboard") sheet();
  if (r.kind === "canvas") drawBoard();
}
const slideList = () => current.body.split(/\n---\n/);
function slideMarkup(s, i) {
  const art = i === 0 && s === "## Luma Studio\nSelected works";
  return `<div class="slide ${art ? "slide-art" : ""}">${
    art
      ? ""
      : s
          .split("\n")
          .map((line, i) => block(line, i))
          .join("<br>")
  }</div>`;
}
function slides() {
  const arr = slideList();
  slideIndex = Math.max(0, Math.min(slideIndex, arr.length - 1));
  $("#toolbar").innerHTML =
    btn("addSlide", ico("plus", 15) + "添加幻灯片", "", "outline") +
    ib("delSlide", "trash", "删除此页") +
    btn("present", ico("play", 15) + "演示", "", "primary");
  $("#body").innerHTML =
    `<div class="film">${arr.map((s, i) => btn("slide:" + i, i + 1 + "　" + esc(s.replace(/^#+ /, "").split("\n")[0].slice(0, 14) || "无标题"), "", slideIndex === i ? "active" : "")).join("")}</div><div id="previewSlide">${slideMarkup(arr[slideIndex], slideIndex)}</div><textarea class="area" aria-label="当前幻灯片" placeholder="输入幻灯片标题和内容">${esc(arr[slideIndex])}</textarea>`;
  $(".area").oninput = (e) => {
    arr[slideIndex] = e.target.value;
    current.body = arr.join("\n---\n");
    mark();
    $("#previewSlide").innerHTML = slideMarkup(arr[slideIndex], slideIndex);
  };
}
function present() {
  const arr = slideList();
  overlay.innerHTML = `<div class="stage">${slideMarkup(arr[slideIndex], slideIndex)}<div class="tools">${ib("prev", "left", "上一页")}${slideIndex + 1} / ${arr.length}${ib("next", "right", "下一页")}${ib("cancel", "close", "退出演示")}</div></div>`;
}
function compute(value, rows) {
  const f = value.match(/^=(SUM|AVERAGE|MIN|MAX)\(([A-Z])(\d+):([A-Z])(\d+)\)$/i);
  if (!f) return value;
  const data = rows
    .slice(Number(f[3]) - 1, Number(f[5]))
    .flatMap((r) => r.slice(f[2].toUpperCase().charCodeAt(0) - 65, f[4].toUpperCase().charCodeAt(0) - 64))
    .filter((x) => x.trim() && isFinite(Number(x)))
    .map(Number);
  if (!data.length) return "0";
  const sum = data.reduce((a, b) => a + b, 0);
  return String(
    { SUM: sum, AVERAGE: sum / data.length, MIN: Math.min(...data), MAX: Math.max(...data) }[f[1].toUpperCase()],
  );
}
function chart(rows) {
  const data = rows.slice(1).filter((r) => r[0] && r[1] && Number.isFinite(Number(r[1])));
  const max = data.reduce((m, r) => Math.max(m, Math.abs(Number(r[1]))), 1);
  return `<div class="chart"><h3>${esc(rows[0]?.[1])}</h3>${data.map((r) => `<div><span>${esc(r[0])}</span><b style="width:${(Math.abs(Number(r[1])) / max) * 68}%"></b>${esc(r[1])}</div>`).join("")}</div>`;
}
function sheet() {
  const data = current.body.split("\n").map((row) => row.split("\t"));
  const cols = data.reduce((m, r) => Math.max(m, r.length), sheetCols),
    n = Math.max(sheetRows, data.length);
  const board = current.kind === "dashboard";
  $("#toolbar").innerHTML =
    btn("row", "＋ 行", "", "outline") +
    btn("col", "＋ 列", "", "outline") +
    btn("chart", ico("dashboard", 15) + "图表", "", "quiet") +
    btn("export:" + current.id, ico("download", 15) + "CSV", "", "quiet");
  if (cols * n > 25000) {
    $("#body").innerHTML = "<p>表格较大，请下载 CSV 查看。</p>";
    return;
  }
  $("#body").innerHTML =
    `<div id="chart" ${board ? "" : "hidden"}>${chart(data)}</div><div class="table-wrap"><table><thead><tr><th></th>${Array.from({ length: cols }, (_, i) => "<th>" + String.fromCharCode(65 + i) + "</th>").join("")}</tr></thead><tbody>${Array.from({ length: n }, (_, i) => `<tr><th>${i + 1}</th>${Array.from({ length: cols }, (_, j) => `<td><input aria-label="${String.fromCharCode(65 + j)}${i + 1}" data-cell="${i},${j}" value="${esc(compute(data[i]?.[j] || "", data))}"></td>`).join("")}</tr>`).join("")}</tbody></table></div>`;
  const value = (i, j) => data[i]?.[j] || "";
  function set(i, j, v) {
    while (data.length <= i) data.push([]);
    while (data[i].length <= j) data[i].push("");
    data[i][j] = v;
    current.body = data.map((r) => r.join("\t")).join("\n");
    mark();
  }
  for (const input of $$("[data-cell]")) {
    const [i, j] = input.dataset.cell.split(",").map(Number);
    input.onfocus = () => (input.value = value(i, j));
    input.oninput = () => set(i, j, input.value);
    input.onblur = () => {
      for (const c of $$("[data-cell]")) {
        const original = value(...c.dataset.cell.split(",").map(Number));
        if (original.startsWith("=")) c.value = compute(original, data);
      }
      $("#chart").innerHTML = chart(data);
    };
    input.onkeydown = (e) => {
      if (e.key === "Enter" && !e.isComposing) $('[data-cell="' + (i + 1) + "," + j + '"]')?.focus();
    };
    input.onpaste = (e) => {
      const text = e.clipboardData?.getData("text/plain");
      if (!text || !/[\t\n]/.test(text)) return;
      e.preventDefault();
      text
        .replace(/\r/g, "")
        .trimEnd()
        .split("\n")
        .forEach((row, a) => row.split("\t").forEach((v, b) => set(i + a, j + b, v)));
      sheet();
    };
  }
}
function drawBoard() {
  try {
    strokes = JSON.parse(current.body || "[]");
    if (!Array.isArray(strokes)) throw Error();
  } catch {
    $("#body").innerHTML = "<p>无法读取画布数据，请查看历史版本。</p>";
    return;
  }
  $("#toolbar").innerHTML =
    ["#2174cf", "#e86538", "#269767", "#292929"]
      .map((c, i) =>
        btn(
          "ink:" + c,
          `<i style="background:${c}"></i>`,
          ["蓝", "橙", "绿", "黑"][i],
          "swatch round" + (c === ink ? " active" : ""),
        ),
      )
      .join("") +
    ib("undo", "history", "撤销一笔") +
    ib("erase", "trash", "清空画布");
  $("#body").innerHTML = '<canvas width="1400" height="920"></canvas>';
  const c = $("canvas"),
    ctx = c.getContext("2d");
  function render() {
    ctx.clearRect(0, 0, c.width, c.height);
    ctx.lineWidth = 5;
    ctx.lineCap = "round";
    ctx.lineJoin = "round";
    for (const s of strokes) {
      if (!Array.isArray(s?.points)) continue;
      ctx.strokeStyle = s.ink;
      ctx.beginPath();
      for (const p of s.points) if (Array.isArray(p)) ctx.lineTo(Number(p[0]), Number(p[1]));
      ctx.stroke();
    }
  }
  let drawing = false;
  function add(e) {
    const r = c.getBoundingClientRect();
    strokes[strokes.length - 1].points.push([
      Math.round(((e.clientX - r.left) * 1400) / r.width),
      Math.round(((e.clientY - r.top) * 920) / r.height),
    ]);
    render();
  }
  c.onmousedown = (e) => {
    drawing = true;
    strokes.push({ ink, points: [] });
    add(e);
  };
  c.onmousemove = (e) => {
    if (drawing) add(e);
  };
  c.onmouseup = c.onmouseleave = () => {
    if (drawing) {
      drawing = false;
      current.body = JSON.stringify(strokes);
      mark();
    }
  };
  render();
}
