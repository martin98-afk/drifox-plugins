# -*- coding: utf-8 -*-
"""Context Browser —— 任选一个请求，展开它实际由哪些消息组成。"""

from __future__ import annotations

import html
import re
from typing import Any, Dict, List, Optional

from PyQt5.QtCore import Qt, QTimer
from PyQt5.QtWidgets import (
    QHBoxLayout, QLabel, QLineEdit, QPushButton,
    QListWidget,
    QListWidgetItem,
    QSplitter,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from .analyzer import CATEGORY_COLORS, CATEGORY_LABELS, SessionAnalysis, _content_text
from .fmt import fmt_int, fmt_k, fmt_ts
from .scrollbars import scrollbar_style
from .theme import Palette
from .widgets import css, css_html


def _cat_of(comp: Dict[str, int]) -> str:
    if not comp:
        return "overhead"
    return max(comp.items(), key=lambda kv: kv[1])[0]


class ContextBrowser(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._palette = Palette()
        self._analysis: Optional[SessionAnalysis] = None
        self._selected = -1
        self._session_id = ""
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        self._page = 0  # 从最新一页向前浏览
        self._rows = []
        self._search = QLineEdit(self)
        self._search.setPlaceholderText("查找本次请求的消息、角色或分类")
        self._search.setClearButtonEnabled(True)
        self._search.setMaxLength(256)
        self._search_delay = QTimer(self)
        self._search_delay.setSingleShot(True)
        self._search_delay.timeout.connect(self._filter)
        self._search.textChanged.connect(lambda: self._search_delay.start(150))
        self._search.returnPressed.connect(self._filter)
        self._count = QLabel(self)
        self._older = QPushButton("较早", self)
        self._newer = QPushButton("较新", self)
        bar = QHBoxLayout()
        bar.addWidget(self._search, 1)
        bar.addWidget(self._count)
        for button, delta in ((self._older, 1), (self._newer, -1)):
            button.setEnabled(False)
            button.setCursor(Qt.PointingHandCursor)
            button.clicked.connect(lambda _, d=delta: self._change_page(d))
            bar.addWidget(button)
        layout.addLayout(bar)

        self._splitter = QSplitter(Qt.Horizontal, self)
        self._splitter.setChildrenCollapsible(False)

        self._list = QListWidget(self._splitter)
        self._list.setObjectName("ciStepList")
        self._list.setMinimumWidth(150)
        self._list.setMaximumWidth(230)
        self._list.currentRowChanged.connect(self._on_row)

        self._detail = QTextBrowser(self._splitter)
        self._detail.setObjectName("ciStepDetail")
        self._detail.setOpenExternalLinks(False)
        self._detail.setFrameShape(QTextBrowser.NoFrame)

        self._splitter.addWidget(self._list)
        self._splitter.addWidget(self._detail)
        self._splitter.setStretchFactor(0, 0)
        self._splitter.setStretchFactor(1, 1)
        layout.addWidget(self._splitter, 1)
        self._apply_style()

    def set_palette_obj(self, palette: Palette) -> None:
        self._palette = palette
        self._apply_style()
        self._render_list()

    def _apply_style(self) -> None:
        p = self._palette
        selected_fg = "#1f1f1f" if p.is_dark else "#ffffff"
        # hover 用文字色的低透明度，明暗主题都可见且不会是实黑/实白
        hover_bg = p.alpha(p.text_primary, 18)
        self._search.setStyleSheet(
            f"QLineEdit {{ background: {css(hover_bg)}; color: {css(p.text_primary)};"
            f" border: 1px solid {css(p.border)}; border-radius: 7px; padding: 6px 9px; }}"
            f"QLineEdit:focus {{ border-color: {css(p.accent)}; }}"
        )
        self._count.setStyleSheet(f"color: {css(p.text_secondary)}; font-size: {p.fs(-2)}px;")
        for button in (self._newer, self._older):
            button.setStyleSheet(
                f"QPushButton {{ background: {css(hover_bg)}; color: {css(p.text_primary)};"
                " padding: 6px 10px; border-radius: 7px; }"
                f"QPushButton:hover {{ background: {css(p.accent)}; color: {selected_fg}; }}"
                f"QPushButton:disabled {{ color: {css(p.alpha(p.text_primary, 105))}; }}"
            )
        self._list.setStyleSheet(
            f"QListWidget {{ background: transparent; border: none; outline: none; }}"
            f"QListWidget::item {{ color: {css(p.text_secondary)}; padding: 5px 6px; border-radius: 6px;"
            f" margin: 1px 0; }}"
            f"QListWidget::item:selected {{ background: {css(p.accent)}; color: {selected_fg}; }}"
            f"QListWidget::item:hover {{ background: {css(hover_bg)}; }}"
            + scrollbar_style(self._palette, 6)
        )
        self._detail.setStyleSheet(
            f"QTextBrowser {{ background: transparent; border: none; color: {css(p.text_primary)};"
            f" font-size: {p.fs(-1)}px; }}"
            + scrollbar_style(self._palette, 6)
        )

    def set_analysis(self, analysis: SessionAnalysis) -> None:
        same_session = analysis.meta.session_id == self._session_id
        keep = self._selected if same_session and 0 <= self._selected < len(analysis.steps) else -1
        if not same_session:
            self._search.clear()
        if keep < 0:
            self._page = 0
        self._session_id = analysis.meta.session_id
        self._analysis = analysis
        self._selected = keep if keep >= 0 else (len(analysis.steps) - 1 if analysis.steps else -1)
        self._render_list()

    def _render_list(self) -> None:
        self._list.blockSignals(True)
        self._list.clear()
        analysis = self._analysis
        if analysis is None:
            self._list.blockSignals(False)
            return
        for i, step in enumerate(analysis.steps):
            delta = step.delta_tokens
            delta_text = f"  {'+' if delta >= 0 else ''}{fmt_k(delta)}" if delta else ""
            text = f"#{i + 1}  {fmt_k(step.input_tokens)}{delta_text}\n{fmt_ts(step.ts, False)} · {step.model[:18]}"
            item = QListWidgetItem(text)
            self._list.addItem(item)
        self._list.setCurrentRow(self._selected)
        self._list.blockSignals(False)
        self._render_detail(self._selected)

    def _on_row(self, row: int) -> None:
        self._selected = row
        self._page = 0
        self._render_detail(row)

    def _change_page(self, delta):
        if self._search_delay.isActive():
            self._filter()
            return
        self._page = max(0, self._page + delta)
        self._show_page()

    def _filter(self):
        self._page = 0
        self._show_page()

    def _render_detail(self, row: int) -> None:
        self._rows = []
        self._search_delay.stop()
        analysis = self._analysis
        if analysis is None or not analysis.steps or not (0 <= row < len(analysis.steps)):
            self._count.clear()
            self._older.setEnabled(False)
            self._newer.setEnabled(False)
            self._detail.setHtml(
                f"<div style='color:{css_html(self._palette.text_secondary)}; padding:12px'>选择一个请求查看组成</div>"
            )
            return
        step = analysis.steps[row]
        p = self._palette
        parts: List[str] = []
        parts.append(
            "<div style='padding:2px 0 8px 0'>"
            f"<span style='font-size:{p.fs(0)}px;font-weight:600;color:{css_html(p.text_primary)}'>Step #{row + 1}</span>"
            f"<span style='color:{css_html(p.alpha(p.text_primary, 190))}'> · {html.escape(step.ts)} · {html.escape(step.model)}</span><br/>"
            f"<span style='color:{css_html(p.text_primary)}'>上下文 ≈ {fmt_int(step.input_tokens)} tokens</span>"
            f"<span style='color:{css_html(p.alpha(p.text_primary, 190))}'> · 输出 {fmt_int(step.output_tokens)}"
            f" · {'API 精确值' if step.has_usage else '本地估算'}</span>"
            "</div>"
        )
        # 分类汇总
        comp = step.context_composition
        total = sum(comp.values()) or 1
        chips = []
        for key, value in sorted(comp.items(), key=lambda kv: -kv[1]):
            if value <= 0:
                continue
            color = CATEGORY_COLORS.get(key, "#888888")
            pct = value / total * 100
            chips.append(
                f"<span style='background:{color}33;color:{css_html(p.text_primary)};border:1px solid {color}88;"
                f"border-radius:7px;padding:1px 6px;margin-right:4px'>{html.escape(CATEGORY_LABELS.get(key, key))}"
                f" {pct:.0f}%</span>"
            )
        parts.append("<div style='line-height:22px;padding-bottom:10px'>" + " ".join(chips) + "</div>")

        # 消息列表（system + 0..step.index）
        rows: List[Dict[str, Any]] = []
        if analysis.system_tokens:
            rows.append(
                {
                    "idx": -1,
                    "role": "system",
                    "category": "system",
                    "tokens": analysis.system_tokens,
                    "text": analysis.meta.system_prompt,
                    "ts": "",
                }
            )
        for i in range(0, min(step.index + 1, len(analysis.messages))):
            msg = analysis.messages[i]
            cats = analysis.msg_categories[i] if i < len(analysis.msg_categories) else {}
            token_count = analysis.msg_tokens[i] if i < len(analysis.msg_tokens) else 0
            text = _content_text(msg.get("content"))
            if not text and msg.get("tool_calls"):
                text = " → ".join(
                    str((c.get("function") or {}).get("name") or "") for c in msg.get("tool_calls") or []
                )
            rows.append(
                {
                    "idx": i,
                    "role": str(msg.get("role") or ""),
                    "category": _cat_of(cats),
                    "tokens": token_count,
                    "text": text,
                    "ts": str(msg.get("timestamp") or ""),
                }
            )
        self._rows = rows
        self._heading = "".join(parts)
        self._show_page()

    def _show_page(self):
        self._search_delay.stop()
        if self._selected < 0 or self._analysis is None:
            return
        p = self._palette
        parts = [self._heading]
        query = self._search.text().strip()
        match = re.compile(re.escape(query), re.I) if query else None
        rows = self._rows
        if match:
            rows = [
                item for item in rows
                if match.search(item["text"] or "") or match.search(item["role"])
                or match.search(CATEGORY_LABELS.get(item["category"], item["category"]))
            ]
        size = 80
        self._page = min(self._page, max(0, (len(rows) - 1) // size))
        end = len(rows) - size * self._page
        start = max(0, end - size)
        self._count.setText(f"{start + 1}–{end} / {len(rows)}" if end else "0 条")
        self._older.setEnabled(start > 0)
        self._newer.setEnabled(self._page > 0)
        if not rows:
            hint = "没有匹配的消息，试试其他关键词" if query else "本次请求暂无消息"
            parts.append(f"<p>{hint}</p>")
        for item in rows[start:end]:
            color = CATEGORY_COLORS.get(item["category"], "#888888")
            text = (item["text"] or "").replace("\n", " ")
            hit = match.search(text) if match else None
            if hit:
                begin = max(0, hit.start() - 60)
                finish = max(begin + 180, hit.end() + 40)
                preview = (
                    ("…" if begin else "") + html.escape(text[begin:hit.start()])
                    + '<span style="background-color:#ffe39c;color:#352408">'
                    + html.escape(hit.group()) + "</span>" + html.escape(text[hit.end():finish])
                    + ("…" if len(text) > finish else "")
                )
            else:
                preview = html.escape(text[:180]) + ("…" if len(text) > 180 else "")
            role = html.escape(item["role"])
            cat = html.escape(CATEGORY_LABELS.get(item["category"], item["category"]))
            ts = html.escape(fmt_ts(item["ts"], False)) if item["ts"] else ""
            parts.append(
                "<div style='border-left:3px solid %s;background:%s;margin:3px 0;padding:5px 8px;border-radius:4px'>"
                "<div style='color:%s;font-size:%spx'>%s · %s · %s tokens %s</div>"
                "<div style='color:%s;font-size:%spx'>%s</div></div>"
                % (
                    color,
                    css_html(p.alpha(p.border, 22)),
                    css_html(p.alpha(p.text_primary, 195)),
                    p.fs(-3),
                    role,
                    cat,
                    fmt_int(item["tokens"]),
                    ts,
                    css_html(p.text_primary),
                    p.fs(-1),
                    preview,
                )
            )
        self._detail.setHtml("".join(parts))
        self._detail.verticalScrollBar().setValue(0)
