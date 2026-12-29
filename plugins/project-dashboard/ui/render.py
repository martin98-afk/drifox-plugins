# -*- coding: utf-8 -*-
"""欢迎页 HTML。首次渲染和增量替换都只需插入片段，不依赖脚本或图表初始化。"""

from html import escape

# 只用本地数值决定尺寸和色块，文件名、分支和作者等外部文本不进入样式。
_COLORS = ("#4384e6", "#12a88f", "#e7a443", "#9471dc", "#db6582", "#2cabc9",
           "#81aa4d", "#b98160", "#5d6dc4", "#bc8fc5", "#8793a7")
_TEXT_ESCAPES = str.maketrans({"`": "&#96;", "*": "&#42;", "[": "&#91;", "]": "&#93;"})


def _text(value) -> str:
    """同时适配宿主首次的 Markdown 预处理及后续原生 innerHTML。"""
    return escape(" ".join(str(value).splitlines()), quote=True).translate(_TEXT_ESCAPES)


def _number(value) -> int:
    try:
        return max(0, int(value))
    except (TypeError, ValueError, OverflowError):
        return 0


# 样式只影响本插件。单行输出，避免 Markdown 将缩进或空行识别为代码块。
_CSS = " ".join("""
.pd-board {
  --ink:#192438; --muted:#586880; --edge:#dce4ef; --paper:#ffffff;
  --rail:#ebf0f7; --blue:#286dd8; --green:#098871; --tint:#edf4ff; --amber:#cb7820;
  color:var(--ink); font-size:13px; line-height:1.45; text-align:left;
  width:100%; min-width:0; max-width:1100px; margin:0 auto; font-variant-numeric:tabular-nums;
}
.pd-board.pd-dark {
  --ink:#eef3ff; --muted:#a9bad1; --edge:#384359; --paper:#202837;
  --rail:#354156; --blue:#70aaff; --green:#40cdb0; --tint:#253956; --amber:#f7b258;
}
.pd-board * { box-sizing:border-box; }
.pd-board .pd-head { display:flex; align-items:center; flex-wrap:wrap; margin-bottom:8px; }
.pd-board .pd-name { font-size:17px; font-weight:700; margin:0 10px 4px 0; overflow-wrap:anywhere; }
.pd-board .pd-branch {
  max-width:100%; padding:2px 9px; border-radius:6px; margin-bottom:4px;
  overflow-wrap:anywhere; color:var(--blue); background:var(--tint); font-weight:600;
}
.pd-board .pd-time { margin:0 0 4px auto; padding-left:6px; font-size:12px; color:var(--muted); }
.pd-board .pd-grid,.pd-board .pd-metrics { display:grid; grid-gap:10px; }
.pd-board .pd-grid { grid-template-columns:repeat(2,minmax(0,1fr)); }
.pd-board .pd-metrics { grid-template-columns:repeat(4,minmax(0,1fr)); margin-bottom:10px; }
.pd-board .pd-tile,.pd-board .pd-metric {
  min-width:0; background:var(--paper); border:1px solid var(--edge);
  border-radius:12px; padding:13px 15px;
}
.pd-board .pd-metric { padding:10px 13px; font-size:12px; color:var(--muted); overflow-wrap:anywhere; }
.pd-board .pd-value { font-size:21px; font-weight:700; line-height:1.25; color:var(--ink); margin-top:3px; }
.pd-board .pd-metric:first-child { background:var(--tint); border-color:transparent; }
.pd-board .pd-metric:first-child .pd-value { color:var(--blue); }
.pd-board .pd-title { display:flex; align-items:baseline; justify-content:space-between; margin-bottom:10px; }
.pd-board .pd-title span:first-child { font-size:14px; font-weight:650; }
.pd-board .pd-small,.pd-board .pd-empty { font-size:12px; color:var(--muted); overflow-wrap:anywhere; }
.pd-board .pd-empty { padding:12px 0; }
.pd-board .pd-trend { position:relative; padding-top:23px; }
.pd-board .pd-days {
  display:flex; height:84px; border-bottom:1px solid var(--edge);
  background:linear-gradient(to bottom,var(--rail) 1px,transparent 1px); background-size:100% 50%;
}
.pd-board .pd-day { flex:1; display:flex; align-items:flex-end; padding:0 1px; min-width:0; }
.pd-board .pd-bar { width:100%; background:var(--blue); min-height:3px; border-radius:4px 4px 0 0; }
.pd-board .pd-zero { background:var(--edge); }
.pd-board .pd-day:focus,.pd-board .pd-day:hover { background:var(--tint); outline:1px solid var(--blue); }
.pd-board .pd-day:focus .pd-bar,.pd-board .pd-day:hover .pd-bar { background:var(--green); }
.pd-board .pd-detail,.pd-board .pd-peak { position:absolute; left:0; right:0; top:0; font-size:12px; }
.pd-board .pd-detail { display:none; color:var(--green); font-weight:600; background:var(--paper); }
.pd-board .pd-day:focus .pd-detail,.pd-board .pd-day:hover .pd-detail { display:block; }
.pd-board .pd-day:hover .pd-detail { z-index:1; }
.pd-board .pd-axis { display:flex; justify-content:space-between; margin-top:6px; }
.pd-board .pd-rank { display:flex; align-items:center; min-height:29px; }
.pd-board .pd-label { flex:0 1 36%; min-width:0; overflow-wrap:anywhere; font-size:12px; }
.pd-board .pd-rail { flex:1; height:8px; background:var(--rail); margin:0 12px; border-radius:6px; }
.pd-board .pd-fill { height:100%; background:var(--green); border-radius:6px; min-width:2px; }
.pd-board .pd-files .pd-fill { background:var(--amber); }
.pd-board .pd-count { font-weight:600; font-size:12px; }
.pd-board .pd-langs { display:flex; align-items:center; }
.pd-board .pd-ring { width:86px; height:86px; border-radius:50%; padding:12px; flex:none; margin-right:14px; }
.pd-board .pd-hole {
  display:flex; align-items:center; justify-content:center; width:100%; height:100%;
  border-radius:50%; background:var(--paper); color:var(--muted); font-size:12px;
}
.pd-board .pd-legend { flex:1; min-width:0; }
.pd-board .pd-key { display:flex; align-items:center; min-height:28px; font-size:12px; }
.pd-board .pd-dot { width:8px; height:8px; border-radius:50%; margin-right:6px; flex:none; }
.pd-board .pd-key .pd-label { flex:1; margin-right:6px; }
.pd-board .pd-more { margin-top:4px; font-size:12px; }
.pd-board .pd-more summary { cursor:pointer; color:var(--blue); }
.pd-board .pd-state { border-left:3px solid var(--blue); padding:14px 18px; overflow-wrap:anywhere; }
.pd-board .pd-state .pd-small { margin-top:4px; }
@media(max-width:625px) {
  .pd-board .pd-grid { grid-template-columns:minmax(0,1fr); }
}
@media(max-width:550px) {
  .pd-board .pd-metrics { grid-template-columns:repeat(2,minmax(0,1fr)); }
  .pd-board .pd-value { font-size:18px; }
  .pd-board .pd-tile,.pd-board .pd-metric { padding:10px; }
}
@media(max-width:350px) {
  .pd-board .pd-ring { width:64px; height:64px; padding:9px; margin-right:8px; }
  .pd-board .pd-time { width:100%; margin-left:0; padding:0; }
}
""".split())


def _board(content: str, dark: bool) -> str:
    theme = " pd-dark" if dark else ""
    return f'<div class="pd-board{theme}"><style>{_CSS}</style>{content}</div>'


def status_html(title: str, message: str, dark: bool) -> str:
    return _board(
        f'<div class="pd-tile pd-state" role="status">{_text(title)}'
        f'<div class="pd-small">{_text(message)}</div></div>', dark,
    )


def _trend(daily: list) -> str:
    if not daily:
        return '<div class="pd-empty">暂无提交记录</div>'
    peak = max(_number(value) for _, value in daily)
    bars = []
    for day, value in daily:
        count = _number(value)
        height = count * 100 / max(peak, 1)
        tip = f"{_text(day)} · {count:,} 次提交"
        bars.append(
            f'<span class="pd-day" tabindex="0" role="img" aria-label="{tip}">'
            f'<span class="pd-bar{"" if count else " pd-zero"}" style="height:{height:.2f}%"></span>'
            f'<span class="pd-detail">{tip}</span></span>'
        )
    note = f"单日最高 {peak:,} 次" if peak else "近 30 天暂无提交"
    return (
        f'<div class="pd-trend"><span class="pd-peak pd-small">{note}</span>'
        f'<div class="pd-days">{"".join(bars)}</div><div class="pd-axis pd-small">'
        f'<span>{_text(daily[0][0])}</span><span>{_text(daily[-1][0])}</span></div></div>'
    )


def _fold(rows: list) -> str:
    result = "".join(rows[:4])
    if len(rows) > 4:
        result += (
            f'<details class="pd-more"><summary>其余 {len(rows) - 4} 项</summary>'
            f'{"".join(rows[4:])}</details>'
        )
    return result


def _ranks(rows: list, unit: str) -> str:
    if not rows:
        return '<div class="pd-empty">暂无统计数据</div>'
    peak = max(_number(count) for _, count in rows) or 1
    items = []
    for name, value in rows:
        count = _number(value)
        items.append(
            f'<div class="pd-rank"><span class="pd-label">{_text(name)}</span>'
            f'<div class="pd-rail"><div class="pd-fill" style="width:{count * 100 / peak:.2f}%"></div></div>'
            f'<span class="pd-count">{count:,} {unit}</span></div>'
        )
    return _fold(items)


def _languages(rows: list, total: int) -> str:
    groups = [(name, _number(count)) for name, count, _ in rows[:10]]
    shown = sum(n for _, n in groups)
    if not shown:
        return '<div class="pd-empty">暂无带扩展名的文件</div>'
    if total > shown:
        groups.append(("其他", total - shown))
    total = max(total, shown)
    stops, labels = [], []
    offset = 0
    for (name, count), color in zip(groups, _COLORS):
        start = offset * 100 / total
        offset += count
        stops.append(f"{color} {start:.3f}% {offset * 100 / total:.3f}%")
        pct = count * 100 / total
        percent = f"{pct:.1f}%" if pct >= 0.1 else "不足 0.1%"
        labels.append(
            f'<div class="pd-key"><span class="pd-dot" style="background:{color}"></span>'
            f'<span class="pd-label">{_text(name)}</span><span class="pd-count">{count:,}</span>'
            f'<span class="pd-small"> · {percent}</span></div>'
        )
    return (
        f'<div class="pd-langs"><div class="pd-ring" aria-hidden="true" '
        f'style="background:conic-gradient({",".join(stops)})"><div class="pd-hole">文件</div></div>'
        f'<div class="pd-legend">{_fold(labels)}</div></div>'
    )


def render_dashboard(data: dict, dark: bool) -> str:
    daily = data.get("daily_commits") or []
    files = _number(data.get("total_files"))
    metrics = (
        ("近 30 天提交", data.get("total_commits")), ("活跃天数", data.get("active_days")),
        ("扫描文件", files), ("已识别语言行数", data.get("total_lines")),
    )
    header = (
        f'<div class="pd-head"><span class="pd-name">{_text(data.get("repo_name") or "项目看板")}</span>'
        f'<span class="pd-branch">{_text(data.get("branch") or "尚无提交")}</span>'
        f'<span class="pd-time">更新于 {_text(data.get("generated_at") or "—")}</span></div>'
    )
    stats = "".join(
        f'<div class="pd-metric">{label}<div class="pd-value">{_number(value):,}</div></div>'
        for label, value in metrics
    )
    charts = (
        ("daily", "提交趋势", "近 30 天", _trend(daily)),
        ("authors", "贡献者", "全历史 · 不含合并", _ranks(data.get("contributors") or [], "次")),
        ("languages", "语言分布", "按文件数", _languages(data.get("languages") or [], files)),
        ("files", "文件类型", "按扩展名", _ranks(data.get("file_types") or [], "个")),
    )
    tiles = "".join(
        f'<div class="pd-tile pd-{key}"><div class="pd-title"><span>{title}</span>'
        f'<span class="pd-small">{note}</span></div>{body}</div>'
        for key, title, note, body in charts
    )
    return _board(f'{header}<div class="pd-metrics">{stats}</div><div class="pd-grid">{tiles}</div>', dark)
