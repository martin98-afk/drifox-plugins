"""会话统计欢迎卡片。直接生成 HTML 和 SVG，日期交互与明细表无需脚本。"""

from html import escape
from typing import Optional

from .data import get_stats
from .style import STYLE


def _fmt_k(n: int) -> str:
    """概要显示紧凑数字，精确值保留在明细与单日读数中。"""
    factor, unit = _scale_unit([n])
    if factor == 1:
        return str(n)
    if unit == "M" and n >= 999_950_000:
        return "1B"
    if unit == "k" and n >= 999_950:
        return "1M"
    return f"{n / factor:.1f}".removesuffix(".0") + unit


def _scale_unit(values: list) -> tuple:
    maximum = max(values, default=0)
    if maximum >= 1_000_000_000:
        return 1_000_000_000, "B"
    if maximum >= 1_000_000:
        return 1_000_000, "M"
    if maximum >= 1_000:
        return 1_000, "k"
    return 1, ""


def _axis(values):
    """两条轴共用四等分水平线，步长分别向上取整，避免一条消息变成小数。"""
    peak = max(values, default=0)
    minimum = max(1, (peak + 3) // 4)
    base = 10 ** (len(str(minimum)) - 1)
    step = next(
        int(n * base)
        for n in (1, 1.25, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10)
        if int(n * base) >= minimum
    )
    factor, unit = _scale_unit(values)
    labels = [f"{i * step / factor:g}{unit}" for i in range(4, 0, -1)] + ["0"]
    return step * 4, labels


def _metric(label, total, values, messages=False):
    change = ""
    if len(values) == 14:
        before, after = sum(values[:7]), sum(values[7:])
        change = f"{after / before - 1:+.1%}" if before else "前 7 天无记录"
    key = "cs-key cs-msg" if messages else "cs-key"
    return (
        '<div class="cs-metric">'
        f'<div class="cs-label"><span class="{key}"></span>{label}</div>'
        f'<span class="cs-total">{_fmt_k(total)}</span>'
        f'<span class="cs-change">{change}</span></div>'
    )


def _chart(rows, dark):
    tokens = [r[1] for r in rows]
    messages = [r[2] for r in rows]
    left_max, left_ticks = _axis(tokens)
    right_max, right_ticks = _axis(messages)
    grid = "".join(
        f'<div class="cs-grid" style="top:{i * 25}%">'
        f'<span class="cs-axis cs-left"><span>{left}</span></span>'
        f'<span class="cs-axis cs-right"><span>{right}</span></span></div>'
        for i, (left, right) in enumerate(zip(left_ticks, right_ticks))
    )
    count = len(rows)
    peak = max(messages)
    bars, points, dots, days, hits = [], [], [], [], []
    for i, (day, token, message, sessions) in enumerate(rows):
        height = message / right_max * 100
        y = 100 - token / left_max * 100
        points.append(f"{i * 100 + 50},{y:.3f}")
        cls = "cs-bar cs-peak" if message and message == peak else "cs-bar"
        bars.append(
            f'<div class="cs-col"><div class="{cls}" style="height:{height:.3f}%"></div></div>'
        )
        dots.append(
            f'<div class="cs-col"><div class="cs-dot" style="top:{y:.3f}%"></div></div>'
        )
        stamp = ""
        if i in (0, 3, 6, 9, count - 1):
            stamp = "今天" if i == count - 1 else day.replace("-", "/")
        days.append(f'<div class="cs-day"><span>{stamp}</span></div>')
        reading = f"{day}　{token:,} Token　{message:,} 条消息　{sessions:,} 个会话"
        hits.append(
            f'<div class="cs-hit" role="group" tabindex="0" aria-label="{reading}">'
            f'<div class="cs-tip" aria-hidden="true">{reading}</div></div>'
        )
    color = "#62a0ea" if dark else "#2878dc"
    path = " ".join(points)
    peak_day = rows[messages.index(peak)][0]
    note = f"消息最多　{peak_day} · {peak:,} 条" if peak else "近 14 天暂无消息"
    return (
        '<div class="cs-chart" role="group" aria-label="每日用量，左轴估算 Token，右轴消息条数">'
        '<div class="cs-scale" aria-hidden="true">'
        f'{grid}<div class="cs-layers">{"".join(bars)}</div>'
        f'<svg class="cs-line" viewBox="0 0 {count * 100} 100" preserveAspectRatio="none" xmlns="http://www.w3.org/2000/svg">'
        f'<polygon points="50,100 {path} {count * 100 - 50},100" fill="{color}" fill-opacity=".09"/>'
        f'<polyline points="{path}" fill="none" stroke="{color}" stroke-width="2.5" '
        'stroke-linecap="round" stroke-linejoin="round" vector-effect="non-scaling-stroke"/>'
        f'</svg><div class="cs-layers">{"".join(dots)}</div></div>'
        f'<div class="cs-days" aria-hidden="true">{"".join(days)}</div>'
        f'<div class="cs-hits">{"".join(hits)}</div>'
        f'<div class="cs-row cs-info"><span class="cs-peak-mark">{note}</span>'
        '<span class="cs-caption">悬停或按 Tab 查看单日数据</span></div></div>'
    )


def _details(rows, totals):
    def cells(day, token, message, sessions):
        return (
            f'<tr><th scope="row">{day}</th><td>{token:,}</td>'
            f"<td>{message:,}</td><td>{sessions:,}</td></tr>"
        )

    records = "".join(cells(*row) for row in reversed(rows))
    return (
        "<details><summary>逐日明细</summary>"
        '<table aria-label="按会话创建日期统计"><thead><tr>'
        '<th scope="col">日期</th><th scope="col">估算 Token</th>'
        '<th scope="col">消息</th><th scope="col">会话</th></tr></thead>'
        f"<tbody>{records}</tbody><tfoot>{cells('合计', *totals)}</tfoot></table>"
        '<div class="cs-caption">按会话创建日归集，排除归档项目。上下文用量含估算值。</div>'
        "</details>"
    )


def render_welcome_tab(ctx: Optional[dict] = None) -> str:
    """欢迎页直接写入 innerHTML，保留注入的主题模式和全部统计口径。"""
    mode_value = ctx.get("is_dark") if isinstance(ctx, dict) else None
    dark = True if mode_value is None else bool(mode_value)
    mode = "dark" if dark else "light"
    shell = f'<style>{STYLE}</style><section class="dfcs" data-mode="{mode}" aria-label="会话统计">'
    data = get_stats()
    if data.get("error"):
        reason = escape(str(data["error"])[:100])
        return (
            shell
            + f'<div class="cs-message" role="status">用量数据加载失败，稍后请重新打开统计页。<br/>{reason}</div></section>'
        )

    messages = dict(data.get("daily_messages", []))
    daily_sessions = dict(data.get("daily_sessions", []))
    rows = [
        (
            escape(day),
            int(value),
            int(messages.get(day, 0)),
            int(daily_sessions.get(day, 0)),
        )
        for day, value in data.get("daily_tokens", [])
    ]
    total_sessions = data.get("total_sessions", 0)
    used = total_sessions or any(token or msg for _, token, msg, _ in rows)
    if not rows or not used:
        return (
            shell
            + '<div class="cs-message">暂无会话数据，开始对话后将自动生成用量统计。</div></section>'
        )

    total_tokens = data.get("total_tokens", sum(r[1] for r in rows))
    total_messages = data.get("total_messages", sum(r[2] for r in rows))
    dates = f"{rows[0][0]} — {rows[-1][0]}"
    projects = len(data.get("sessions_per_project", {}))
    average = data.get("avg_messages_per_session", 0)
    compacted, rate = data.get("total_compacted", 0), data.get("compaction_rate", 0)
    return (
        shell
        + '<div class="cs-row"><div class="cs-heading">近 14 天'
        + f' <span class="cs-caption">{dates}</span></div>'
        + '<span class="cs-caption">变化幅度为近 7 天对比前 7 天</span></div>'
        + '<div class="cs-metrics">'
        + _metric("估算 Token · 左轴", total_tokens, [r[1] for r in rows])
        + _metric("消息条数 · 右轴", total_messages, [r[2] for r in rows], True)
        + "</div>"
        + _chart(rows, dark)
        + '<div class="cs-row cs-summary">'
        + f"<span>会话 <b>{total_sessions:,}</b></span><span>项目 <b>{projects:,}</b></span>"
        + f"<span>每会话 <b>{average:.1f}</b> 条</span>"
        + f"<span>已压缩 <b>{compacted:,}</b> 个（{rate:.0%}）</span></div>"
        + _details(rows, (total_tokens, total_messages, total_sessions))
        + "</section>"
    )
