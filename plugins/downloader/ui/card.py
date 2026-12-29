# -*- coding: utf-8 -*-
"""downloader 浮动卡 — 对齐 hana 的纸感卡片语言。

版式：
- 顶部 eyebrow 标题 + 状态统计 + 刷新/关闭
- 任务行：标题 + 状态标签，细进度条，元信息行
- 行内左右留白 14，行间 8，圆角 8，极淡边框
- 状态色低饱和：进行中灰青、完成橄榄、失败砖红

数据侧自己轮询（0.6s），卡片可见才跑，不依赖跨线程信号。
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Dict, List

_PLUGIN_ROOT = Path(__file__).resolve().parent.parent
if str(_PLUGIN_ROOT) not in sys.path:
    sys.path.insert(0, str(_PLUGIN_ROOT))

from loguru import logger  # noqa: E402

from PyQt5.QtCore import QRectF, Qt, QTimer, pyqtSignal  # noqa: E402
from PyQt5.QtGui import QColor, QPainter  # noqa: E402
from PyQt5.QtWidgets import (  # noqa: E402
    QFrame,
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)
from drifox_zero.sdk import AppIcon, ComboBox, LineEdit, TransparentToolButton  # noqa: E402

from drifox_zero.sdk import apply_font_size_to_widget  # noqa: E402
from downloader_core import engine  # noqa: E402

from . import theme  # noqa: E402

_STATUS_TEXT = {
    "pending": "排队中",
    "running": "进行中",
    "done": "已完成",
    "failed": "失败",
    "cancelled": "已取消",
}


class ThinBar(QWidget):
    """6px 细进度条。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(6)
        self._ratio = 0.0
        self._color = theme.accent_qcolor()

    def set_state(self, ratio: float, color: str) -> None:
        self._ratio = max(0.0, min(1.0, ratio))
        self._color = color
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        h = self.height()
        r = h / 2.0
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(theme.track_qcolor()))
        p.drawRoundedRect(QRectF(0, 0, self.width(), h), r, r)
        if self._ratio > 0:
            w = max(h, self.width() * self._ratio)
            p.setBrush(QColor(self._color))
            p.drawRoundedRect(QRectF(0, 0, w, h), r, r)
        p.end()


class TaskRow(QFrame):
    """单条任务。"""

    cancel_requested = pyqtSignal(str)

    def __init__(self, rec: Dict[str, Any], parent=None):
        super().__init__(parent)
        self.setObjectName("dlRow")
        self._rec = dict(rec)
        self._build_ui()
        self.refresh(rec)

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(14, 12, 14, 12)
        outer.setSpacing(8)

        head = QHBoxLayout()
        head.setSpacing(8)
        self._title = QLabel("", self)
        head.addWidget(self._title, 1)
        self._status = QLabel("", self)
        head.addWidget(self._status, 0)
        self._cancel = TransparentToolButton(AppIcon.CLOSE, self)
        self._cancel.setFixedSize(22, 22)
        self._cancel.setToolTip("取消")
        self._cancel.clicked.connect(
            lambda: self.cancel_requested.emit(str(self._rec.get("id", "")))
        )
        head.addWidget(self._cancel, 0)
        outer.addLayout(head)

        self._bar = ThinBar(self)
        outer.addWidget(self._bar)

        self._meta = QLabel("", self)
        self._meta.setWordWrap(True)
        outer.addWidget(self._meta)

    def refresh(self, rec: Dict[str, Any]) -> None:
        self._rec = dict(rec)
        title = str(rec.get("title") or rec.get("command") or rec.get("url") or "任务")
        self._title.setText(title[:80])
        self._title.setToolTip(title)

        status = str(rec.get("status") or "pending")
        self._status.setText(_STATUS_TEXT.get(status, status))

        pct = float(rec.get("percent") or 0)
        if status == "done":
            self._bar.set_state(1.0, theme.success_qcolor())
        elif status == "failed":
            self._bar.set_state(pct / 100.0, theme.error_qcolor())
        else:
            self._bar.set_state(pct / 100.0, theme.accent_qcolor())

        parts: List[str] = []
        if rec.get("kind") == "url":
            done = engine.human_size(rec.get("bytes_done"))
            total = engine.human_size(rec.get("bytes_total")) if rec.get("bytes_total") else "未知"
            parts.append(f"{pct:.1f}%  {done} / {total}")
            if rec.get("speed"):
                parts.append(f"{engine.human_size(rec['speed'])}/s")
        elif rec.get("kind") == "command":
            if rec.get("elapsed"):
                parts.append(f"已运行 {rec['elapsed']}s")
        if rec.get("path"):
            parts.append(str(rec["path"]))
        if rec.get("error"):
            parts.append(f"错误：{rec['error']}")
        self._meta.setText("  ·  ".join(parts))
        self._meta.setVisible(bool(parts))

        finished = status in ("done", "failed", "cancelled")
        self._cancel.setVisible(not finished)
        self._bar.setVisible(rec.get("kind") == "url" and not finished)
        self._style(status)

    def _style(self, status: str) -> None:
        if status == "failed":
            color = theme.error()
        elif status == "done":
            color = theme.success()
        elif status == "running":
            color = theme.accent()
        else:
            color = theme.muted()
        self._status.setStyleSheet(theme.css(11, color))
        self._meta.setStyleSheet(theme.css(11, theme.faint()))
        self._title.setStyleSheet(theme.css(13, theme.ink(), weight=600))
        self.setStyleSheet(
            f"#dlRow {{ background: {theme.bg_card()}; "
            f"border: 1px solid {theme.border()}; border-radius: {theme.RADIUS_MEDIUM}px; }}"
        )


class DownloaderCard(QFrame):
    """下载器主卡。"""

    closed = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("downloaderCard")
        self._ctx_provider = None
        self._rows: Dict[str, TaskRow] = {}
        self._notices = None
        self._notice_timer = QTimer(self)
        self._notice_timer.setSingleShot(True)
        self._notice_timer.timeout.connect(self._reset_tip)
        self._poll = QTimer(self)
        self._poll.setInterval(600)
        self._poll.timeout.connect(self.tick)
        self._build_ui()
        apply_font_size_to_widget(self)
        self.retheme()

    # ── 宿主主题刷新约定 ──

    def _apply_latest_theme(self):
        self.retheme()

    def _apply_theme(self):
        self.retheme()

    def _retheme(self):
        self.retheme()

    def set_context_provider(self, provider):
        self._ctx_provider = provider

    # ── UI ──

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        head = QHBoxLayout()
        head.setContentsMargins(18, 16, 14, 8)
        head.setSpacing(8)
        self._title = QLabel("下载器", self)
        head.addWidget(self._title, 0)
        self._summary = QLabel("", self)
        head.addWidget(self._summary, 1)
        self._refresh_btn = TransparentToolButton(AppIcon.SYNC, self)
        self._refresh_btn.setFixedSize(28, 28)
        self._refresh_btn.setToolTip("刷新")
        self._refresh_btn.clicked.connect(self.tick)
        head.addWidget(self._refresh_btn, 0)
        self._close_btn = TransparentToolButton(AppIcon.CLOSE, self)
        self._close_btn.setFixedSize(28, 28)
        self._close_btn.clicked.connect(self._on_close)
        head.addWidget(self._close_btn, 0)
        outer.addLayout(head)

        filters = QHBoxLayout()
        filters.setContentsMargins(14, 0, 14, 8)
        filters.setSpacing(8)
        self._search = LineEdit(self)
        self._search.setPlaceholderText("搜文件名、路径或错误")
        self._search.setClearButtonEnabled(True)
        self._search.setAccessibleName("搜索下载任务")
        self._scope = ComboBox(self)
        self._scope.setAccessibleName("按下载状态筛选")
        for label, key in (("全部", ""), ("未完成", "active"), ("失败", "failed"),
                           ("已完成", "done"), ("已取消", "cancelled")):
            self._scope.addItem(label, userData=key)
        filters.addWidget(self._search, 1)
        filters.addWidget(self._scope)
        outer.addLayout(filters)
        self._scope.currentIndexChanged.connect(self._apply_filters)
        self._search.textChanged.connect(self._apply_filters)
        self._scroll = QScrollArea(self)
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.NoFrame)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._scroll.setStyleSheet("background: transparent; border: none;")
        try:
            self._scroll.viewport().setAutoFillBackground(False)
        except Exception:
            pass
        self._container = QWidget(self._scroll)
        self._container.setStyleSheet("background: transparent;")
        self._list = QVBoxLayout(self._container)
        self._list.setContentsMargins(14, 4, 14, 12)
        self._list.setSpacing(8)
        self._list.setAlignment(Qt.AlignTop)
        self._scroll.setWidget(self._container)
        outer.addWidget(self._scroll, 1)

        self._empty = QLabel("暂无下载任务", self)
        self._empty.setAlignment(Qt.AlignCenter)
        outer.addWidget(self._empty, 1)

        self._tip = QLabel(self)
        self._tip.setTextFormat(Qt.PlainText)
        self._reset_tip()
        self._tip.setWordWrap(True)

        tip_wrap = QHBoxLayout()
        tip_wrap.setContentsMargins(18, 6, 18, 12)
        tip_wrap.addWidget(self._tip, 1)
        outer.addLayout(tip_wrap)

    # ── 数据 ──

    def _reset_tip(self) -> None:
        self._tip.setText("下载目录与并发数在「设置 → 插件 → 下载器」里改")
        self._tip.setToolTip("")
        self._tip.setStyleSheet(theme.css(11, theme.faint()))

    def _show_results(self) -> None:
        if not self._notices:
            return
        batch = [self._notices.popleft() for _ in range(len(self._notices))]
        failures = [item for item in batch if item[2] == "error"]
        title, body, _ = (failures or batch)[-1]
        prefix = f"{len(batch)} 条结果 · " if len(batch) > 1 else ""
        summary = " ".join(body.split())
        self._tip.setText(f"{prefix}{title} · {summary[:65]}" + ("…" if len(summary) > 65 else ""))
        self._tip.setToolTip("\n".join(f"{head} · {text}" for head, text, _ in batch))
        self._tip.setStyleSheet(theme.css(12, theme.error() if failures else theme.accent()))
        self._notice_timer.start(6500 if failures else 3500)

    def tick(self) -> None:
        self._show_results()
        try:
            data = engine.summary(limit=100)
        except Exception as e:  # noqa: BLE001
            self._summary.setText("读取失败，请刷新重试")
            logger.warning(f"[downloader] 读取任务失败: {e}")
            return
        items = data.get("items") or []
        counts = data.get("counts") or {}
        self._summary.setText(
            f"进行中 {counts.get('running', 0)} · 排队 {counts.get('pending', 0)} · "
            f"完成 {counts.get('done', 0)} · 失败 {counts.get('failed', 0)}"
        )

        seen = set()
        for rec in items:
            tid = str(rec.get("id") or "")
            if not tid:
                continue
            seen.add(tid)
            row = self._rows.get(tid)
            if row is None:
                row = TaskRow(rec, self._container)
                row.cancel_requested.connect(self._on_cancel)
                self._list.addWidget(row)
                self._rows[tid] = row
            else:
                if row._rec != rec:
                    row.refresh(rec)
            index = len(seen) - 1
            if self._list.itemAt(index).widget() is not row:
                self._list.insertWidget(index, row)
        for tid in list(self._rows.keys()):
            if tid not in seen:
                row = self._rows.pop(tid)
                row.setParent(None)
                row.deleteLater()

        self._apply_filters()

    def _apply_filters(self) -> None:
        scope = self._scope.currentData()
        words = self._search.text().casefold().split()
        visible = 0
        for row in self._rows.values():
            rec = row._rec
            status = rec.get("status", "pending")
            match = status in ("pending", "running") if scope == "active" else not scope or scope == status
            if words and match:
                fields = ("title", "path", "error", "url", "command", "id")
                text = " ".join(str(rec.get(k) or "") for k in fields).casefold()
                match = all(word in text for word in words)
            row.setVisible(match)
            visible += int(match)
        self._empty.setText("没有匹配的任务，试试清空搜索或切回全部" if self._rows else "暂无下载任务")
        self._empty.setVisible(not visible)
        self._scroll.setVisible(bool(visible))

    def _on_cancel(self, task_id: str) -> None:
        try:
            engine.cancel(task_id)
        except Exception as e:  # noqa: BLE001
            logger.warning(f"[downloader] 取消失败: {e}")
        self.tick()

    def _on_close(self) -> None:
        self.closed.emit()

    # ── 生命周期 ──

    def showEvent(self, event):
        super().showEvent(event)
        try:
            if self._ctx_provider is not None:
                self._ctx_provider()
        except Exception:
            pass
        self._notices = engine.panel_notices()
        self.retheme()
        self.tick()
        self._poll.start()

    def hideEvent(self, event):
        self._poll.stop()
        self._notices = None
        self._notice_timer.stop()
        self._reset_tip()
        super().hideEvent(event)

    # ── 主题 ──

    def retheme(self) -> None:
        self.setStyleSheet(f"#downloaderCard {{ background: transparent; }}")
        self._title.setStyleSheet(
            theme.css(15, theme.ink(), weight=600)
        )
        self._summary.setStyleSheet(theme.css(11, theme.faint()))
        self._empty.setStyleSheet(theme.css(13, theme.faint()))
        self._tip.setStyleSheet(theme.css(11, theme.faint()))
        for row in self._rows.values():
            row.refresh(row._rec)
