# -*- coding: utf-8 -*-
"""渲染层 — 欢迎卡片「🔢 用量」tab 的 HTML 片段生成

版式照 GitHub 个人主页的贡献热力图：
- 顶部标题行「🔢 Token 用量」+ 右侧「刷新用量」（点 context-tag 触发重采）
- 30 天窗口的四指标：总 Token / 输入 Token / 输出 Token / 请求次数
- 365 天 GitHub 风格活动热力图（按周分列，7 行 = 周一至周日）

渲染约束（宿主 QWebEngine = Chromium 83，Qt 5.15.2）：
- 不用 flex `gap`（83 不支持）→ 间距一律走 margin / border-spacing
- 不用 `aspect-ratio`（84+ 才有）→ 格子用固定 px 尺寸 + flex 容器
- 不用 `min()` / `clamp()`（83 不支持）→ 尺寸全用 px
- <style> 可用（welcome body 拼进主文档）

色阶：按当日总 Token 的分位数分 5 档（抗单日尖峰，避免满屏只剩一格深色）。
"""

import html
from datetime import date, timedelta
from typing import Dict, List, Optional, Tuple

from .data import sum_window

# ── 指标窗口 ──────────────────────────────────────────────
_METRIC_DAYS = 30
_HEATMAP_DAYS = 365

_ACTION_REFRESH = "tu-refresh"

# tooltip 自举 JS：内联事件属性 + 首次触发时惰性定义全局 show 函数。
#
# 为什么不用 CSS 伪元素（旧实现 .tu-cell:hover::after）：伪元素无法测量自身
# 宽度，居中展开只能靠 nth-child 硬编码「边缘列翻转」（旧实现只兜右 3 列），
# 而卡片宽度是动态的（parent_width - 20），列宽随之变化 —— 靠近边缘的列
# 必定溢出可视区被 html{overflow:hidden} 裁掉（用户截图反馈）。
# 也不用原生 title：OS 绘制，浅色主题下黑底大字号，样式不可控。
#
# 为什么函数写在事件属性里（而非 <script>）：宿主经 innerHTML 注入片段，
# HTML 规范下 <script> 不执行（同 calendar 插件 onclick 切换月视图）。
# 委托在 .tu-grid 上（一个属性覆盖全部格子），比逐格挂 handler 省 HTML 体积。
_TIP_SHOW_JS = (
    "(function(e){"
    "var d=document.getElementById('tu-tip');"
    "var c=e.target&&e.target.closest?e.target.closest('.tu-cell'):null;"
    "if(!c||!c.getAttribute('data-tip')){if(d)d.style.display='none';return;}"
    "if(!d){d=document.createElement('div');d.id='tu-tip';document.body.appendChild(d);}"
    "d.textContent=c.getAttribute('data-tip');"
    "d.style.display='block';"
    "var r=c.getBoundingClientRect(),w=d.offsetWidth,h=d.offsetHeight;"
    "var x=Math.max(4,Math.min(r.left+r.width/2-w/2,window.innerWidth-w-4));"
    "var y=r.top-h-8;"
    "if(y<4)y=r.bottom+8;"
    "if(y+h>window.innerHeight-4)y=window.innerHeight-h-4;"
    "d.style.left=x+'px';d.style.top=y+'px';"
    "})(event||window.event)"
)

_TIP_HIDE_JS = (
    "(function(e){"
    "var to=e.relatedTarget;"
    "if(to&&to.closest&&to.closest('.tu-cell[data-tip]'))return;"
    "var d=document.getElementById('tu-tip');"
    "if(d)d.style.display='none';"
    "})(event||window.event)"
)


def _fs(size: int) -> int:
    """字号跟随 DriFox 全局 UI 字号设置（宿主 scale_font_size）"""
    try:
        from drifox_zero.sdk import scale_font_size

        return scale_font_size(size)
    except Exception:
        return size


def _palette(is_dark: bool) -> dict:
    """明暗色板

    tooltip 的底色/边框直接取自 context-stats（echarts tooltip_bg/border），
    两个插件的悬停提示观感保持一致。
    """
    if is_dark:
        return {
            "text": "#e6e6e6",
            "muted": "#8a8a8a",
            "faint": "#7d7d7d",
            "border": "rgba(255,255,255,0.12)",
            "panel": "rgba(255,255,255,0.035)",
            "accent": "#5aa2f5",
            "tooltip_bg": "rgba(30,34,42,0.92)",
            "tooltip_border": "rgba(98,160,234,0.5)",
            "empty": "rgba(255,255,255,0.07)",
            # 5 档色阶：与浅色同语义 —— 越深代表用量越多（用户 2026-10-14 要求）
            # ⚠️ 深色底上的固有约束：越深越接近背景（#1e1e1e，亮度 30），
            # 最高档必须留足亮度差才不「沉进背景」。本组档5 #1f4a86 亮度 69，
            # 与背景差 39（≈2.3 倍），既明确最深又可辨；档间差约 25 保证 5 档分得开。
            "levels": [
                "#8ab4e8",
                "#6d9bd4",
                "#527fbd",
                "#3964a3",
                "#1f4a86",
            ],
        }
    return {
        "text": "#1f1f1f",
        "muted": "#7a7a7a",
        "faint": "#b0b0b0",
        "border": "rgba(0,0,0,0.09)",
        "panel": "rgba(0,0,0,0.025)",
        "accent": "#2b7de9",
        "tooltip_bg": "rgba(255,255,255,0.96)",
        "tooltip_border": "rgba(40,120,220,0.45)",
        "empty": "rgba(0,0,0,0.055)",
        "levels": [
            "rgba(43,125,233,0.22)",
            "rgba(43,125,233,0.42)",
            "rgba(43,125,233,0.64)",
            "rgba(33,105,215,0.85)",
            "rgba(20,80,180,1)",
        ],
    }


def _fmt_k(n: int) -> str:
    """数字缩写：130000 → '130K'，50600 → '50.6K'，1234 → '1.2K'

    截图用的是 130K / 50.5K / 4.9K 这种风格（K 大写、整数去尾 .0）。
    """
    if n >= 1_000_000_000:
        v = n / 1_000_000_000
        return f"{v:.1f}B" if v != int(v) else f"{int(v)}B"
    if n >= 1_000_000:
        v = n / 1_000_000
        return f"{v:.1f}M" if v != int(v) else f"{int(v)}M"
    if n >= 1_000:
        v = n / 1_000
        return f"{v:.1f}K" if v != int(v) else f"{int(v)}K"
    return str(n)


def _level_of(value: int, thresholds: List[int]) -> int:
    """按分位阈值定色阶（0 = 无数据）"""
    if value <= 0:
        return 0
    for i, t in enumerate(thresholds):
        if value <= t:
            return i + 1
    return len(thresholds) + 1


def _thresholds(totals: List[int], levels: int = 4) -> List[int]:
    """按分位数取色阶阈值（抗单日尖峰）

    只对有活动的日期取分位（无活动日为 0，会把分位全部压到 0）。
    样本不足时退化为等距切分。
    """
    vals = sorted(t for t in totals if t > 0)
    if not vals:
        return []
    # 需要足够的样本量才让分位数有意义
    if len(vals) < 8:
        step = max(1, vals[-1] // max(1, levels))
        return [step * i for i in range(1, levels + 1)]
    cuts = []
    for i in range(1, levels + 1):
        idx = min(len(vals) - 1, int(round(len(vals) * i / (levels + 1))) - 1)
        cuts.append(vals[max(0, idx)])
    # 去重 + 保序（大量同日同量级时分位可能重复）
    out: List[int] = []
    for c in cuts:
        if not out or c > out[-1]:
            out.append(c)
    return out


# ── 热力图几何 ────────────────────────────────────────────


def _heatmap_cells(daily: Dict[str, list], end: date, days: int) -> Tuple[List[List[dict]], List[Tuple[int, str]]]:
    """生成热力图格子矩阵（按周分列）

    Returns:
        (weeks, month_labels)
        - weeks: [[7 个格子 dict], ...]，每周从周一开始（ISO 惯例）
        - month_labels: [(列索引, "10月")]
    """
    # 起点回退到 days 之前最近的周一，让首列从周一开始
    start = end - timedelta(days=days - 1)
    grid_start = start - timedelta(days=start.weekday())

    weeks: List[List[dict]] = []
    month_labels: List[Tuple[int, str]] = []
    cur = grid_start
    last_month = None
    while cur <= end:
        # 月标签：每月第一个进入窗口的列打一次标
        if last_month is None or cur.month != last_month:
            month_labels.append((len(weeks), f"{cur.month}月"))
            last_month = cur.month
        col = []
        for _ in range(7):
            d = cur.isoformat()
            in_range = start <= cur <= end
            slot = daily.get(d) if in_range else None
            if in_range and slot:
                total = slot[0] + slot[1]
                req = slot[2]
            else:
                total = 0
                req = 0
            col.append({"date": d, "total": total, "requests": req, "in_range": in_range})
            cur += timedelta(days=1)
        weeks.append(col)
    return weeks, month_labels


def _month_label_spans(labels: List[Tuple[int, str]], n_cols: int) -> List[str]:
    """月标签行：每个标签占「本月起始周 → 下月起始周」的比例宽度

    纯 CSS 实现，不依赖容器宽度（render_func 产出静态 HTML，卡片宽度运行时才定）：
    每个标签独占一段 flex 宽度，空间由布局保证，窄容器下相邻标签不会压字。

    宽窄两态：数字与「月」后缀分两个 span，窄容器（media query ≤560px）隐藏后缀，
    只留「10」这样的两字符，避免「10月11月」粘连。
    """
    spans: List[str] = []
    for i, (idx, text) in enumerate(labels):
        end = labels[i + 1][0] if i + 1 < len(labels) else n_cols
        grow = max(1, end - idx)
        num = text.removesuffix("月")
        spans.append(
            f'<span class="tu-month" style="flex:{grow} 1 0;">'
            f'{html.escape(num)}<span class="tu-month-suffix">月</span></span>'
        )
    return spans


def _render_heatmap(daily: Dict[str, list], end: date, days: int, p: dict) -> str:
    """GitHub 风格年度热力图（HTML flex 网格，非 SVG / 非 echarts）

    自适应：格子用「宽度自适应 + padding-bottom:100%」构成正方形（Chromium 83
    不支持 aspect-ratio），列宽 flex:1 1 0 均分容器 → 窗口任意宽度下都不横向
    溢出（卡片宽度是动态的：主程序按 parent_width - 20 算）。

    tooltip：`data-tip` 存文案，`.tu-grid` 内联事件委托（onmouseover /
    onmouseout）定位自绘的 #tu-tip（fixed，挂 body）。不用 CSS 伪元素 ——
    伪元素测不到宽度，边缘列在动态卡片宽度下必被裁（见 _TIP_SHOW_JS 注释）；
    不用原生 `title` —— OS 绘制，浅色下黑底大字号，样式不可控。
    """
    weeks, month_labels = _heatmap_cells(daily, end, days)
    thresholds = _thresholds([c["total"] for w in weeks for c in w if c["in_range"]], 4)
    n_cols = max(1, len(weeks))

    label_html = '<div class="tu-months">' + "".join(_month_label_spans(month_labels, n_cols)) + "</div>"

    # 格子矩阵：每列一个 flex 列（周一起共 7 格）
    cells_html: List[str] = []
    for col in weeks:
        cells_html.append('<div class="tu-week">')
        for c in col:
            lvl = _level_of(c["total"], thresholds) if c["in_range"] else 0
            color = p["empty"] if lvl == 0 else p["levels"][min(lvl, len(p["levels"])) - 1]
            tip = f"{c['date']} · 总 {_fmt_k(c['total'])} · {c['requests']} 次请求"
            cells_html.append(
                f'<span class="tu-cell" data-tip="{html.escape(tip, quote=True)}" '
                f'style="background:{color};"></span>'
            )
        cells_html.append("</div>")

    legend_w = 10
    return (
        '<div class="tu-heat">'
        + label_html
        + f'<div class="tu-grid" onmouseover="{_TIP_SHOW_JS}" onmouseout="{_TIP_HIDE_JS}">'
        + "".join(cells_html)
        + "</div>"
        '<div class="tu-legend">'
        '<span class="tu-legend-label">少</span>'
        + "".join(
            f'<span class="tu-cell tu-legend-cell" style="width:{legend_w}px;'
            f'height:{legend_w}px;margin-left:2px;background:{c};"></span>'
            for c in [p["empty"]] + p["levels"]
        )
        + '<span class="tu-legend-label">多</span>'
        "</div></div>"
    )


# ── 指标区 ────────────────────────────────────────────────


def _render_metrics(summary: dict, p: dict) -> str:
    """30 天四指标：总 Token / 输入 Token / 输出 Token / 请求次数"""
    items = [
        ("总 Token", _fmt_k(summary["total"])),
        ("输入 Token", _fmt_k(summary["input"])),
        ("输出 Token", _fmt_k(summary["output"])),
        ("请求次数", f"{summary['requests']:,}"),
    ]
    cells = []
    for label, value in items:
        cells.append(
            f'<div class="tu-metric">'
            f'<div class="tu-metric-label">{html.escape(label)}</div>'
            f'<div class="tu-metric-value">{html.escape(value)}</div>'
            f"</div>"
        )
    return f'<div class="tu-metrics">{"".join(cells)}</div>'


# ── 入口 ──────────────────────────────────────────────────


def _loading_html(is_dark: bool) -> str:
    p = _palette(is_dark)
    return (
        f'<div class="tu-wrap tu-loading" style="color:{p["muted"]};">'
        f'<div style="font-size:{_fs(13)}px; font-weight:600; margin-bottom:4px;">'
        f"🔢 Token 用量</div>"
        f'<div style="font-size:{_fs(12)}px;">正在统计 API 用量…</div>'
        f'<div style="font-size:{_fs(11)}px; margin-top:6px; opacity:0.75;">'
        f"首次需解压会话数据，约 1 秒</div></div>"
    )


def _error_html(err: str, is_dark: bool) -> str:
    p = _palette(is_dark)
    return (
        f'<div class="tu-wrap" style="color:{p["muted"]}; font-size:{_fs(12)}px;">'
        f"⚠️ 用量统计失败：{html.escape(err[:120])}</div>"
    )


def _empty_html(is_dark: bool) -> str:
    p = _palette(is_dark)
    return (
        f'<div class="tu-wrap" style="color:{p["muted"]};">'
        f'<div style="font-size:{_fs(13)}px; font-weight:600; margin-bottom:6px;">🔢 Token 用量</div>'
        f'<div style="font-size:{_fs(12)}px;">暂无 API 用量记录</div>'
        f'<div style="font-size:{_fs(11)}px; margin-top:6px;">'
        f"用支持 usage 返回的模型对话后，这里会出现输入/输出 Token 统计</div></div>"
    )


_CSS_TEMPLATE = """
.tu-wrap { font-family: inherit; padding: 2px 0 4px; }
.tu-head { display: flex; justify-content: space-between; align-items: baseline; margin-bottom: 10px; }
.tu-title { font-size: {fs_title}px; font-weight: 700; color: {text}; }
.tu-refresh { font-size: {fs_small}px; color: {accent}; cursor: pointer; flex-shrink: 0; }
.tu-refresh:hover { text-decoration: underline; }
.tu-panel { border: 1px solid {border}; border-radius: 10px; background: {panel}; padding: 12px 14px 14px; }
.tu-window { font-size: {fs_base}px; color: {muted}; margin-bottom: 12px; }
 .tu-tabs { display: flex; margin: 0 0 14px; }
.tu-tabs button { font: inherit; font-size: 12px; color: {muted}; padding: 5px 13px; border-radius: 7px; background: transparent; border: 1px solid {border}; cursor: pointer; margin-right: 6px; }
.tu-tabs button[aria-pressed=true], .tu-tabs button:hover { color: {accent}; border-color: {accent}; }
.tu-panel [hidden] { display: none !important; }
.tu-trend { font-size: {fs_base}px; color: {muted}; margin: 12px 0 6px; }
.tu-metrics { display: flex; margin: 0 -8px; }
.tu-metric:first-child .tu-metric-value { color: {accent}; }
@media (max-width: 500px) { .tu-metrics { flex-wrap: wrap; } .tu-panel .tu-metric { flex: 1 1 42%; padding-bottom: 8px; } }
.tu-metric { flex: 1 1 0; padding: 0 8px; min-width: 0; }
.tu-metric-label { font-size: {fs_small}px; color: {faint}; white-space: nowrap; }
.tu-metric-value { font-size: {fs_value}px; font-weight: 600; color: {text}; margin-top: 2px;
  white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.tu-divider { height: 1px; background: {border}; margin: 14px 0 12px; }
.tu-heat-head { display: flex; justify-content: space-between; align-items: baseline; margin-bottom: 8px; }
.tu-heat-title { font-size: {fs_base}px; font-weight: 600; color: {text}; }
.tu-heat-range { font-size: {fs_small}px; color: {muted}; }
.tu-heat { margin-top: 2px; }
.tu-months { display: flex; height: 15px; overflow: hidden; }
.tu-month { font-size: {fs_tiny}px; color: {muted}; white-space: nowrap;
  overflow: hidden; min-width: 0; }
/* 窄容器只留数字：卡片宽度是动态的（parent_width - 20），只能靠视口媒体查询
   近似判断；数字两字符约 12px，中间月跨度 4~5 列在 420px 下约 32px，够放 */
@media (max-width: 560px) { .tu-month-suffix { display: none; } }
.tu-grid { display: flex; }
/* 列宽均分容器；格子用 padding-bottom:100% 撑成正方形（Chromium 83 无 aspect-ratio），
   间距用 margin 实现（Chromium 83 无 flex gap） */
.tu-week { flex: 1 1 0; min-width: 0; margin-right: 2px; }
.tu-cell { display: block; width: 100%; padding-bottom: 100%; border-radius: 2px;
  margin-bottom: 2px; box-sizing: border-box; }
.tu-week:last-child { margin-right: 0; }
.tu-legend { display: flex; align-items: center; justify-content: flex-end; margin-top: 8px; }
.tu-legend-label { font-size: {fs_tiny}px; color: {muted}; margin: 0 3px; }
.tu-legend-cell { width: 10px; height: 10px; padding-bottom: 0; margin-bottom: 0; }
/* tooltip：JS 自绘（#tu-tip 挂 body、fixed 定位、由 _TIP_SHOW_JS 实测钳制）。
   不用原生 title —— 原生由 OS 绘制，浅色下是黑底 + 系统大字号，样式不可控
   （Chromium 83 无 ::-webkit-tooltip）。配色取自 context-stats 的 echarts
   tooltip_bg / tooltip_border，两插件观感一致。 */
#tu-tip {
  display: none; position: fixed; left: 0; top: 0; z-index: 9999;
  background: {tooltip_bg}; border: 1px solid {tooltip_border}; color: {text};
  font-size: {fs_tiny}px; line-height: 1.5; white-space: nowrap;
  padding: 4px 7px; border-radius: 5px; pointer-events: none;
  box-shadow: 0 2px 6px rgba(0,0,0,0.18);
}
"""


def _css(is_dark: bool) -> str:
    """填充 CSS 模板（单花括号占位，直接 .format 会与 CSS 自身的大括号冲突）"""
    p = _palette(is_dark)
    out = _CSS_TEMPLATE
    for key, value in (
        ("border", p["border"]),
        ("panel", p["panel"]),
        ("text", p["text"]),
        ("muted", p["muted"]),
        ("faint", p["faint"]),
        ("accent", p["accent"]),
        ("tooltip_bg", p["tooltip_bg"]),
        ("tooltip_border", p["tooltip_border"]),
        ("fs_title", _fs(15)),
        ("fs_value", _fs(19)),
        ("fs_base", _fs(12)),
        ("fs_small", _fs(11)),
        ("fs_tiny", _fs(10)),
    ):
        out = out.replace("{" + key + "}", str(value))
    return out


def _fox_activity(ctx) -> str:
    """独立展示服务生命周期内的主回合，不计入账单和每日热力图。"""
    try:
        key = "service.fox-runtime:totals"
        caps = (ctx or {}).get("capabilities")
        if caps is None:
            from drifox_zero.sdk import caps_for

            read = caps_for(key, plugin="token-usage", surface="ui")
        else:
            read = caps[key] if key in caps else None
        row = read() if callable(read) else None
        if row and row.get("runs"):
            return (
                f'<div class="tu-window">Fox 本次加载以来 · 已结束 {int(row["runs"])} 轮'
                f' · 复用读取 {int(row["reused"])} 次 · 纠正事件 {int(row["corrections"])} 次'
                f' · 核验回执 {int(row["verified"])} 条</div>'
            )
    except Exception:
        pass
    return ""


def render_html(ctx: Optional[dict], data: dict) -> str:
    """数据就绪时渲染完整版式"""
    is_dark = bool(ctx.get("is_dark")) if isinstance(ctx, dict) else False
    p = _palette(is_dark)
    today = date.today()

    daily = data.get("daily") or {}
    has_usage = any(slot[2] > 0 for slot in daily.values())
    if not has_usage:
        return _empty_html(is_dark) + f"<style>{_css(is_dark)}</style>"

    def period(days):
        summary = sum_window(daily, days, today)
        previous = sum_window(daily, days, today - timedelta(days=days))
        base = previous["total"]
        current = summary["total"]
        trend = f'较前 {days} 天 {current / base - 1:+.1%}' if base else "前期无用量记录"
        average = _fmt_k(current // summary["requests"]) if summary["requests"] else "—"
        hidden = "" if days == _METRIC_DAYS else " hidden"
        return (
            f'<div data-period="{days}"{hidden}>'
            f'<div class="tu-window">过去 {days} 天 · {summary["active_days"]} 天有活动</div>'
            f'{_render_metrics(summary, p)}'
            f'<div class="tu-trend">{trend} · 每次请求平均 {average} Token</div></div>'
        )

    periods = "".join(period(days) for days in (7, _METRIC_DAYS, 90))
    tabs = "".join(
        f'<button type="button" aria-pressed="{str(days == _METRIC_DAYS).lower()}" data-days="{days}">{days} 天</button>'
        for days in (7, _METRIC_DAYS, 90)
    )
    switch = (
        "var b=event.target,d=b.getAttribute('data-days');if(d){"
        "var p=this.parentNode,items=p.querySelectorAll('[data-period]'),btns=this.querySelectorAll('button');"
        "for(var i=0;i<items.length;i++){items[i].hidden=items[i].getAttribute('data-period')!==d;"
        "btns[i].setAttribute('aria-pressed',btns[i]===b?'true':'false');}}"
    )

    return (
        f'<div class="tu-wrap">'
        f'<div class="tu-head">'
        f'<span class="tu-title">🔢 Token 用量</span>'
        f'<span class="context-tag tu-refresh" data-type="{_ACTION_REFRESH}" data-content="refresh">刷新用量</span>'
        f"</div>"
        f'<div class="tu-panel">'
        f'<div class="tu-tabs" onclick="{switch}">{tabs}</div>'
        f"{periods}"
        f"{_fox_activity(ctx)}"
        f'<div class="tu-divider"></div>'
        f'<div class="tu-heat-head">'
        f'<span class="tu-heat-title">每日活动</span>'
        f'<span class="tu-heat-range">过去一年 · 已扫描 {int(data.get("sessions") or 0)} 个会话</span>'
        f"</div>"
        f"{_render_heatmap(daily, today, _HEATMAP_DAYS, p)}"
        f"</div></div>"
        f"<style>{_css(is_dark)}</style>"
    )


def render_tab(ctx: Optional[dict] = None) -> str:
    """register_welcome_tab 的 render_func

    Args:
        ctx: 主程序注入的上下文（含 is_dark）
    """
    from . import collector

    is_dark = bool(ctx.get("is_dark")) if isinstance(ctx, dict) else False
    cached = collector.get_cached()
    if cached is not None:
        # 先显示上次结果，数据库变化时才后台重算，避免长期停在首次空状态。
        if collector._is_stale():
            collector.get_collector().start()
        if cached.get("error"):
            return _error_html(cached["error"], is_dark) + f"<style>{_css(is_dark)}</style>"
        return render_html(ctx, cached)

    # 未命中：起后台采集，本轮先返回加载占位
    collector.get_collector().start()
    return _loading_html(is_dark) + f"<style>{_css(is_dark)}</style>"
