# -*- coding: utf-8 -*-
"""B站值班工作台：状态摘要、日报阅读、近期视频与折叠诊断。"""
from __future__ import annotations

import datetime as dt
import re
import subprocess
import sys
import time
import traceback
from html import escape
from typing import Callable, Optional

from PyQt5.QtCore import QThread, Qt, QUrl, pyqtSignal
from PyQt5.QtGui import (
    QColor, QDesktopServices, QFont, QPalette, QTextBlockFormat, QTextCharFormat, QTextCursor,
)
from PyQt5.QtWidgets import (
    QBoxLayout,
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QTextBrowser,
    QToolButton,
    QVBoxLayout,
    QWidget,
)
from loguru import logger
from drifox_zero.sdk import (
    AppIcon,
    PrimaryPushButton,
    TransparentToolButton,
    isDarkTheme,
)


class _Reader(QTextBrowser):
    """只读内容；链接交给系统浏览器，不自动读取日报里的外部资源。"""

    def __init__(self, parent):
        super().__init__(parent)
        self.setFrameShape(QFrame.NoFrame)
        self.setOpenLinks(False)
        self.setOpenExternalLinks(False)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setMinimumWidth(0)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Expanding)
        self.anchorClicked.connect(self._open_link)

    def loadResource(self, resource_type, url):
        return None

    def _open_link(self, url: QUrl):
        if url.scheme().lower() in {"http", "https"}:
            QDesktopServices.openUrl(url)


class _Worker(QThread):
    # 卡片关闭或读取超时后，仍由线程自身持有引用直至 finished。
    active = set()

    def __init__(self, fn):
        super().__init__()
        self.fn = fn
        self.result = None
        self.error = ""
        self.has_result = False
        self.finished.connect(self._release, Qt.QueuedConnection)

    def run(self):
        try:
            self.result = self.fn()
        except Exception as e:
            self.error = f"{e}\n{traceback.format_exc()}"
        self.has_result = True

    def _release(self):
        self.active.discard(self)
        self.deleteLater()


class BiliScrollCard(QWidget):
    """保留原值班能力的原生 Qt 工作台。"""

    closed = pyqtSignal()

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._context_provider: Optional[Callable[[], dict]] = None
        self._thread: Optional[QThread] = None
        self._round_running = False
        self._thread_started_at = 0.0
        self._seen_rows: list[dict] = []
        self._summary_columns = 0
        self._setup_ui()

    def set_context_provider(self, provider: Callable[[], dict]):
        self._context_provider = provider
        self._apply_theme()

    def show_card(self):
        """宿主藏卡后重新打开时，显式恢复可见性。"""
        self._apply_theme()
        self._async_load()
        self.setVisible(True)

    def refresh_style(self):
        self._apply_theme()

    def _apply_theme(self):
        try:
            ctx = (self._context_provider() or {}) if self._context_provider else {}
        except Exception as error:
            logger.debug(f"[bili-scroll] 主题上下文暂不可用，使用默认主题：{error}")
            ctx = {}
        dark = ctx.get("is_dark", isDarkTheme())
        colors = ctx.get("colors") or {}
        text = colors.get("text_primary") or ("#ececf0" if dark else "#23252c")
        secondary = colors.get("text_secondary") or ("#a6a8b3" if dark else "#717582")
        accent = colors.get("accent") or ("#9b92f8" if dark else "#6554c0")
        border = colors.get("border") or ("rgba(255,255,255,0.10)" if dark else "rgba(0,0,0,0.09)")
        surface = "rgba(255,255,255,0.035)" if dark else "rgba(255,255,255,0.65)"
        soft = "rgba(255,255,255,0.045)" if dark else "rgba(0,0,0,0.025)"
        button_text = colors.get("button_text_on_accent") or ("#202027" if dark else "#ffffff")
        base = max(12, int(ctx.get("font_size") or 14))
        font = QFont(ctx.get("font_family") or self.font().family())
        font.setPixelSize(base)
        self.setFont(font)
        self._base_font_size = base
        self._secondary_color = secondary
        self._accent_color = accent
        self._border_color = border
        self.setObjectName("biliDutyCard")
        self.setStyleSheet(f"""
            QWidget#biliDutyCard {{ background: {"#181a20" if dark else "#f6f7fb"}; color: {text}; }}
            QFrame#biliStatus {{ background: {surface}; border-top: 1px solid {border}; }}
            QFrame#biliStatus QLabel {{ color: {text}; font-size: {base - 1}px; }}
            QFrame#biliStatus QLabel[error="true"] {{ color: {"#ffac95" if dark else "#ae3622"}; }}
            QWidget#biliDutyPage, QScrollArea#biliDutyScroll {{ background: transparent; border: none; }}
            QWidget#biliDutyPage QLabel {{ color: {text}; background: transparent; border: none; }}
            QWidget#biliDutyPage QLabel[role="muted"] {{ color: {secondary}; font-size: {base - 2}px; }}
            QWidget#biliDutyPage QLabel[role="title"] {{ font-size: {base + 8}px; font-weight: 650; }}
            QWidget#biliDutyPage QLabel[role="section"] {{ font-size: {base + 1}px; font-weight: 600; }}
            QWidget#biliDutyPage QLabel[role="value"] {{ font-size: {base + 4}px; font-weight: 600; }}
            QWidget#biliDutyPage QLabel[role="empty-title"] {{ font-size: {base + 1}px; font-weight: 600; }}
            QComboBox#reportDates {{
                border: 1px solid {border}; border-radius: 7px; padding: 5px 8px;
                background: {soft}; color: {text}; font-size: {base - 1}px;
            }}
            QComboBox#reportDates:focus {{ border-color: {accent}; }}
            QFrame#dailyQuota {{ border-top: 3px solid {accent}; }}
            QFrame[role="metric"] {{ background: {soft}; border: 1px solid {border}; border-radius: 10px; }}
            QFrame[role="panel"] {{ background: {surface}; border: 1px solid {border}; border-radius: 12px; }}
            QTextBrowser {{ color: {text}; background: transparent; border: none; padding: 0; selection-background-color: {accent}; }}
            QToolButton#biliDetails {{ color: {secondary}; background: transparent; border: none; padding: 6px 0; text-align: left; }}
            QToolButton#biliDetails:hover {{ color: {accent}; }}
            QTextBrowser#biliDiagnostics {{ background: {soft}; border: 1px solid {border}; border-radius: 8px; padding: 10px; font-size: {base - 2}px; }}
            QScrollBar:vertical {{ background: transparent; width: 6px; margin: 0; }}
            QScrollBar::handle:vertical {{ background: {border}; border-radius: 3px; min-height: 24px; }}
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
            QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: transparent; }}
        """)
        self._run_btn.setFont(font)
        self._run_btn.setFixedWidth(max(96, self._run_btn.fontMetrics().horizontalAdvance("值班中…") + 36))
        self._run_btn.setStyleSheet(
            f"PrimaryPushButton {{ background: {accent}; color: {button_text}; border: none;"
            " border-radius: 8px; padding: 7px 18px; font-weight: 600; }"
            "PrimaryPushButton:hover { border: 1px solid rgba(127,127,127,0.4); }"
            f"PrimaryPushButton:disabled {{ background: {soft}; color: {secondary}; }}"
        )
        for reader in (self._report_view, self._seen_view, self._diagnostics):
            palette = reader.palette()
            palette.setColor(QPalette.Link, QColor(accent))
            reader.setPalette(palette)
            reader.setFont(font)
            reader.document().setDefaultFont(font)
            reader.document().setDefaultStyleSheet(
                f"body {{ color: {text}; line-height: 1.6; }} "
                f"a {{ color: {accent}; text-decoration: none; }} "
                f"p {{ margin-top: 6px; margin-bottom: 10px; }} "
                f"h1 {{ font-size: {base + 7}px; }} h2 {{ font-size: {base + 4}px; }} "
                f"h3 {{ font-size: {base + 2}px; margin-top: 18px; }} "
                f"blockquote {{ color: {secondary}; }}"
            )
        self._format_report()
        self._render_seen()

    def _format_report(self):
        """Qt Markdown 自带字符格式会覆盖 CSS，显式统一段距和链接颜色。"""
        block = self._report_view.document().begin()
        while block.isValid():
            cursor = QTextCursor(block)
            fmt = block.blockFormat()
            level = fmt.headingLevel()
            fmt.setTopMargin(8 if level else 0)
            fmt.setBottomMargin(4 if level else 5)
            fmt.setLineHeight(125, QTextBlockFormat.ProportionalHeight)
            cursor.setBlockFormat(fmt)
            if level:
                cursor.select(QTextCursor.BlockUnderCursor)
                heading = QTextCharFormat()
                heading.setFontPointSize((self._base_font_size + max(2, 9 - level * 2)) * 0.75)
                cursor.mergeCharFormat(heading)
            iterator = block.begin()
            while not iterator.atEnd():
                fragment = iterator.fragment()
                if fragment.isValid() and fragment.charFormat().isAnchor():
                    cursor.setPosition(fragment.position())
                    cursor.setPosition(fragment.position() + fragment.length(), QTextCursor.KeepAnchor)
                    link = QTextCharFormat()
                    link.setForeground(QColor(self._accent_color))
                    link.setFontUnderline(False)
                    cursor.mergeCharFormat(link)
                iterator += 1
            block = block.next()

    def _notify(self, text: str, ok: bool = False):
        """状态固定在发起卡片底部，滚动、切换会话或后台返回均不创建浮窗。"""
        self._hint_lb.setText(text if len(text) <= 140 else text[:139] + "…")
        self._hint_lb.setToolTip(escape(text) if len(text) > 140 else "")
        self._hint_lb.setProperty("error", not ok)
        self._hint_lb.style().unpolish(self._hint_lb)
        self._hint_lb.style().polish(self._hint_lb)

    def _worker_alive(self) -> bool:
        """后台线程是否真的还在跑。

        值班轮预期 5-20 分钟（session.turn 自带 20 分钟超时兜底），以线程存活为准，
        不设秒级超时，否则值班期间点开卡片就会被误报「超时已恢复」而线程还在跑；
        读状态正常 1-2 秒，超过 25 秒视为僵死，允许重新发起。
        """
        if self._thread is None:
            return False
        if getattr(self._thread, "has_result", False):
            # finished 已排进 UI 事件队列，等待本轮结果渲染。
            return True
        if self._round_running:
            if self._thread.isRunning():
                return True
            self._round_running = False
            self._run_btn.setText("跑一轮")
            message = "值班线程已结束，可重新跑一轮"
        elif time.monotonic() - self._thread_started_at > 25:
            message = "状态读取超时已恢复，可继续操作"
        else:
            return True
        self._thread = None
        self._run_btn.setEnabled(True)
        self._refresh_btn.setEnabled(True)
        self._notify(message)
        return False

    def _label(self, text: str, role: str = "", parent=None) -> QLabel:
        lb = QLabel(text, parent or self._page)
        lb.setTextFormat(Qt.PlainText)
        lb.setProperty("role", role)
        lb.setMinimumWidth(0)
        lb.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        return lb

    def _empty_state(self, title: str, description: str, parent) -> QWidget:
        empty = QWidget(parent)
        layout = QVBoxLayout(empty)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(8)
        layout.addStretch()
        for text, role in ((title, "empty-title"), (description, "muted")):
            lb = self._label(text, role, empty)
            lb.setAlignment(Qt.AlignCenter)
            lb.setWordWrap(True)
            layout.addWidget(lb)
        layout.addStretch()
        return empty

    def _panel(self, title: str, subtitle: str, empty_title: str, empty_hint: str):
        panel = QFrame(self._page)
        panel.setProperty("role", "panel")
        panel.setMinimumWidth(0)
        panel.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Ignored)
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(8)
        heading = QHBoxLayout()
        heading.addWidget(self._label(title, "section", panel), 1)
        meta = self._label(subtitle, "muted", panel)
        meta.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Preferred)
        heading.addWidget(meta)
        layout.addLayout(heading)
        stack = QStackedWidget(panel)
        stack.setMinimumWidth(0)
        stack.setMinimumHeight(160)
        stack.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        stack.addWidget(self._empty_state(empty_title, empty_hint, stack))
        reader = _Reader(stack)
        stack.addWidget(reader)
        layout.addWidget(stack, 1)
        return panel, stack, reader, meta

    def _setup_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        self._page_scroll = QScrollArea(self)
        self._page_scroll.setObjectName("biliDutyScroll")
        self._page_scroll.setWidgetResizable(True)
        self._page_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._page = QWidget(self._page_scroll)
        self._page.setObjectName("biliDutyPage")
        self._page_scroll.setWidget(self._page)
        root.addWidget(self._page_scroll)
        lay = QVBoxLayout(self._page)
        lay.setContentsMargins(24, 20, 24, 16)
        lay.setSpacing(16)

        header = QHBoxLayout()
        header.setSpacing(8)
        titles = QVBoxLayout()
        titles.setSpacing(4)
        self._title_lb = self._label("B站值班", "title")
        titles.addWidget(self._title_lb)
        titles.addWidget(self._label("替你筛选值得看的内容", "muted"))
        header.addLayout(titles, 1)
        self._run_btn = PrimaryPushButton("跑一轮", self._page)
        self._run_btn.setMinimumWidth(96)
        self._run_btn.setFixedHeight(36)
        self._run_btn.setToolTip("后台搜视频、读字幕、写日报，约 5–20 分钟；评论仍受原有授权控制")
        self._run_btn.clicked.connect(self._on_run_round)
        header.addWidget(self._run_btn)
        self._refresh_btn = TransparentToolButton(AppIcon.SYNC, self._page)
        self._refresh_btn.setToolTip("刷新状态与日报")
        self._refresh_btn.clicked.connect(self._async_load)
        header.addWidget(self._refresh_btn)
        self._close_btn = TransparentToolButton(AppIcon.CLOSE, self._page)
        self._close_btn.setToolTip("关闭值班卡片")
        self._close_btn.clicked.connect(self._on_close)
        header.addWidget(self._close_btn)
        lay.addLayout(header)

        self._summary_grid = QGridLayout()
        self._summary_grid.setSpacing(10)
        self._metric_cards = []
        self._metric_values = {}
        for key, title, hint in (
            ("quota", "今日精选", "已挑选 / 每日配额"),
            ("credential", "登录凭证", "仅检查本地凭证"),
            ("schedule", "自动值班", "按已配置时段运行"),
            ("comment", "自动评论", "由你在设置中授权"),
        ):
            box = QFrame(self._page)
            box.setProperty("role", "metric")
            if key == "quota":
                box.setObjectName("dailyQuota")
            column = QVBoxLayout(box)
            column.setContentsMargins(14, 12, 14, 12)
            column.setSpacing(5)
            column.addWidget(self._label(title, "muted", box))
            value = self._label("—", "value", box)
            column.addWidget(value)
            column.addWidget(self._label(hint, "muted", box))
            self._metric_cards.append(box)
            self._metric_values[key] = value
        lay.addLayout(self._summary_grid)

        self._body_layout = QBoxLayout(QBoxLayout.LeftToRight)
        self._body_layout.setSpacing(14)
        self._report_panel, self._report_stack, self._report_view, self._report_meta = self._panel(
            "日报", "", "今天的精选，正在等你", "点击「跑一轮」，完成后在这里查看日报",
        )
        # 历史日报：标题右侧日期下拉，切换即换内容（数据随快照一次性带回，切换不再读盘）
        self._report_picker = QComboBox(self._report_panel)
        self._report_picker.setObjectName("reportDates")
        self._report_picker.setAccessibleName("选择日报日期")
        self._report_picker.setFixedWidth(164)
        self._chosen_day = None
        self._report_picker.setVisible(False)
        self._report_picker.currentIndexChanged.connect(self._on_report_picked)
        self._report_meta.setVisible(False)
        self._report_panel.layout().itemAt(0).layout().addWidget(self._report_picker, 0)
        self._seen_panel, self._seen_stack, self._seen_view, self._seen_meta = self._panel(
            "最近看过", "0 条记录", "还没有浏览记录", "处理过的视频会在这里留下记录，避免重复筛选",
        )
        self._body_layout.addWidget(self._report_panel, 3)
        self._body_layout.addWidget(self._seen_panel, 2)
        lay.addLayout(self._body_layout, 1)

        status = QFrame(self)
        status.setObjectName("biliStatus")
        footer = QHBoxLayout(status)
        footer.setContentsMargins(18, 8, 18, 8)
        footer.setSpacing(8)
        self._hint_lb = self._label("关键词、时段与评论授权可在插件设置中调整", "muted")
        self._hint_lb.setWordWrap(True)
        self._hint_lb.setTextInteractionFlags(Qt.TextSelectableByMouse)
        footer.addWidget(self._hint_lb, 1)
        self._open_btn = TransparentToolButton(AppIcon.FOLDER, self._page)
        self._open_btn.setToolTip("打开值班数据目录：日报、判重表、归档")
        self._open_btn.clicked.connect(self._open_data_dir)
        footer.addWidget(self._open_btn)
        root.addWidget(status)

        self._details_btn = QToolButton(self._page)
        self._details_btn.setObjectName("biliDetails")
        self._details_btn.setText("环境检查")
        self._details_btn.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self._details_btn.setArrowType(Qt.RightArrow)
        self._details_btn.setCheckable(True)
        self._details_btn.toggled.connect(self._toggle_details)
        lay.addWidget(self._details_btn, 0, Qt.AlignLeft)
        self._diagnostics = _Reader(self._page)
        self._diagnostics.setObjectName("biliDiagnostics")
        self._diagnostics.setFixedHeight(144)
        self._diagnostics.hide()
        lay.addWidget(self._diagnostics)
        self._update_layout(self.width())
        self._apply_theme()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._update_layout(event.size().width())

    def _update_layout(self, width: int):
        columns = 2 if width < 680 else 4
        if columns != self._summary_columns:
            while self._summary_grid.count():
                self._summary_grid.takeAt(0)
            for column in range(4):
                self._summary_grid.setColumnStretch(column, 0)
            for index, box in enumerate(self._metric_cards):
                self._summary_grid.addWidget(box, index // columns, index % columns)
            for column in range(columns):
                self._summary_grid.setColumnStretch(column, 1)
            self._summary_columns = columns
        narrow = width < 900
        self._body_layout.setDirection(QBoxLayout.TopToBottom if narrow else QBoxLayout.LeftToRight)
        self._report_panel.setMinimumHeight(260 if narrow else 330)
        self._seen_panel.setMinimumHeight(230 if narrow else 330)

    def _toggle_details(self, checked: bool):
        self._diagnostics.setVisible(checked)
        self._details_btn.setArrowType(Qt.DownArrow if checked else Qt.RightArrow)

    # ── 数据加载 ────────────────────────────────────────

    def _async_load(self):
        if self._worker_alive() or self._round_running:
            return
        self._refresh_btn.setEnabled(False)
        self._run_btn.setEnabled(False)
        if not getattr(self, "_round_result", None):
            self._notify("正在刷新状态与日报…", ok=True)
        self._start_worker(self._load_snapshot)

    def _load_snapshot(self) -> dict:
        from biliscroll_core.diagnostics import collect_status
        from biliscroll_core.store import DutyStore

        status = collect_status()
        store = DutyStore()
        path = store.report_path()
        reports = []
        try:
            files = sorted(store.out_dir.glob("*.md"), reverse=True)[:30]
        except Exception:
            files = []
        for item in files:
            try:
                text = item.read_text(encoding="utf-8", errors="replace")
            except Exception:
                continue
            reports.append({"day": item.stem, "text": "\n".join(text.splitlines()[-120:]),
                            "today": item.stem == dt.date.today().isoformat()})
        today = next((r for r in reports if r["today"]), None)
        return {"status": status, "report": (today or {}).get("text", ""), "report_path": str(path),
                "reports": reports, "seen_rows": store.seen_recent(limit=12)}

    def _render_snapshot(self, snap: dict):
        status: dict = snap.get("status", {})
        credential = str(status.get("扫码凭证", ""))
        if credential.startswith("已存在"):
            credential_text = "已保存"
        elif credential.startswith("不存在"):
            credential_text = "未登录"
        elif credential:
            credential_text = "需重新登录"
        else:
            credential_text = "未知"
        comment = str(status.get("自动评论", ""))
        schedule = str(status.get("自动跑", ""))
        values = {
            "quota": str(status.get("今日已挑/配额", "—")),
            "credential": credential_text,
            "schedule": "仅手动" if schedule.startswith("关") else schedule.replace(" ", " · ") or "—",
            "comment": "已开启" if comment.startswith("开") else "已关闭" if comment == "关" else "—",
        }
        for key, text in values.items():
            self._metric_values[key].setText(text)
            self._metric_values[key].setToolTip(text)
        self._metric_values["credential"].setToolTip(f"{credential or '未读取到凭证信息'}；未校验登录有效性")
        self._metric_values["comment"].setToolTip(comment or "未读取到评论设置")
        current = self._report_picker.currentData()
        scroll = self._report_view.verticalScrollBar()
        offset = scroll.value()
        self._reports = snap.get("reports") or []
        self._report_picker.blockSignals(True)
        self._report_picker.clear()
        for item in self._reports:
            day = item.get("day", "")
            label = f"{day}（今天）" if item.get("today") else day
            self._report_picker.addItem(label, userData=day)
        index = self._report_picker.findData(self._chosen_day) if self._chosen_day else -1
        if index < 0:
            self._chosen_day = None
            index = next((i for i, item in enumerate(self._reports) if item.get("today")), 0)
        selected = self._reports[index] if self._reports else {}
        self._report_picker.setCurrentIndex(index if selected else -1)
        self._report_picker.blockSignals(False)
        multiple = len(self._reports) > 1
        self._report_picker.setVisible(multiple)
        self._report_meta.setVisible(bool(selected) and not multiple)
        self._report_meta.setText(self._report_picker.currentText())
        self._show_report((selected.get("text") if selected else snap.get("report")) or "")
        if current and current == selected.get("day"):
            scroll.setValue(offset)
        self._seen_rows = snap.get("seen_rows") or []
        self._render_seen()
        self._diagnostics.setPlainText("\n\n".join(
            f"{key}：{value}" for key, value in status.items() if key != "最近判重"
        ) or "暂未读取到环境信息")
        self._notify(getattr(self, "_round_result", None) or
                     f"{dt.datetime.now():%H:%M} 已更新 · 设置 → 插件 → bili-scroll", ok=True)
        self._round_result = None
        self._refresh_btn.setEnabled(True)
        self._run_btn.setEnabled(not self._round_running)

    def _show_report(self, report: str):
        self._report_view.setMarkdown(report or "")
        self._format_report()
        self._report_stack.setCurrentIndex(1 if (report or "").strip() else 0)

    def _on_report_picked(self, _index: int):
        day = self._report_picker.currentData()
        for item in getattr(self, "_reports", []):
            if item.get("day") == day:
                self._chosen_day = day
                self._show_report(item.get("text") or "")
                self._report_view.verticalScrollBar().setValue(0)
                return

    def _render_seen(self):
        rows = []
        for row in self._seen_rows:
            title = escape(str(row.get("title") or "未命名视频"))
            bvid = str(row.get("bvid") or "")
            if re.fullmatch(r"BV[A-Za-z0-9]+", bvid):
                title = f'<a href="https://www.bilibili.com/video/{bvid}">{title}</a>'
            meta = " · ".join(str(row.get(k) or "") for k in ("up", "date") if row.get(k))
            state = escape(str(row.get("status") or "已处理"))
            rows.append(
                f'<p style="margin-top:14px; margin-bottom:5px; font-weight:600;">{title}</p>'
                f'<p style="font-size:12px; color:{self._secondary_color};">'
                f'{state} &nbsp;·&nbsp; {escape(meta)}<br>{escape(bvid)}</p>'
            )
        self._seen_view.setHtml("".join(rows))
        self._seen_stack.setCurrentIndex(1 if rows else 0)
        self._seen_meta.setText(f"{len(rows)} 条记录")

    # ── 业务动作保持原入口 ──────────────────────────────

    def _on_run_round(self):
        alive = self._worker_alive()
        if self._round_running or alive:
            self._notify("上一轮还在跑，请稍后查看" if self._round_running else "正在读取状态，稍等一两秒再点")
            return
        if not self._credential_present():
            message = "B站还没登录：到 设置 → 插件 → B站日报 点「扫码登录」，或在对话里喊「扫码登录B站」"
            self._notify(message)
            return
        self._round_running = True
        self._run_btn.setText("值班中…")
        self._run_btn.setEnabled(False)
        self._refresh_btn.setEnabled(False)
        self._notify("正在搜视频、读字幕并整理日报，约 5–20 分钟。完成后可在这里查看结果", ok=True)
        self._start_worker(self._run_round, self._render_round)

    def _run_round(self) -> dict:
        from biliscroll_core.round_runner import run_duty_round

        try:
            return {"round": run_duty_round()}
        except Exception as e:
            return {"round": {"status": "error", "error": f"{type(e).__name__}: {e}", "text": ""}}

    @staticmethod
    def _credential_present() -> bool:
        """本地凭证文件是否存在（在线有效性由值班轮/设置卡鉴）。"""
        try:
            from biliscroll_core.diagnostics import _check_credential
            from biliscroll_core.paths import plugin_data_root

            return str(_check_credential(plugin_data_root())).startswith("已存在")
        except Exception:  # noqa: BLE001 — 预检失败不阻断，让值班轮自己报错
            return True

    def _render_round(self, snap: dict):
        self._round_running = False
        self._run_btn.setText("跑一轮")
        self._run_btn.setEnabled(True)
        self._refresh_btn.setEnabled(True)
        result = snap.get("round", {})
        status = result.get("status")
        error = str(result.get("error") or "").strip()
        text = str(result.get("text") or "").strip()
        if status == "success":
            self._round_result = (
                f"上一轮已完成 ✓（模型：{result.get('model') or '跟随当前对话模型'}，" + (f"输出 {len(text)} 字" if text else "无文字输出") + "）"
            )
            self._notify(self._round_result, ok=True)
            self._hint_lb.setToolTip(escape(text[:2000]))
            self._async_load()
        elif status == "need_login":
            message = error or "B站未登录：先扫码登录再跑一轮"
            self._notify(message)
        elif status == "busy":
            self._notify("已有一轮值班在运行，可稍后刷新查看日报", ok=True)
        elif status == "timeout":
            message = f"本轮超时已取消：{error or '模型长时间无响应'}"
            self._notify(message)
        else:
            message = f"值班轮未完成（{status}）：{error or '无错误信息'}"
            self._notify(message)

    def _open_data_dir(self):
        try:
            from biliscroll_core.paths import plugin_data_root

            root = plugin_data_root()
            if root is None:
                self._notify("值班数据目录暂不可用，请检查插件设置")
                return
            if sys.platform == "win32":
                os_startfile = __import__("os").startfile  # noqa: S310 - 用户主动点开自己的数据目录
                os_startfile(str(root))
            elif sys.platform == "darwin":
                subprocess.Popen(["open", str(root)])
            else:
                subprocess.Popen(["xdg-open", str(root)])
        except Exception as e:
            logger.warning(f"[bili-scroll] 打开数据目录失败: {e}")
            self._notify(f"打开值班数据目录失败：{e}")

    def _on_close(self):
        self.closed.emit()

    # ── 线程基建（模板协议） ────────────────────────────

    def _start_worker(self, fn: Callable, render: Callable = None):
        thread = _Worker(fn)
        thread.finished.connect(self._on_worker_done, Qt.QueuedConnection)
        self._thread = thread
        self._pending_render = render
        self._thread_started_at = time.monotonic()
        thread.active.add(thread)
        thread.start()

    def _on_worker_done(self):
        thread = self.sender()
        if thread is not self._thread:
            return
        self._thread = None
        if thread.error or not thread.has_result:
            self._on_worker_error(thread.error or "后台线程提前结束")
            return
        result = thread.result
        render = self._pending_render or self._render_snapshot
        try:
            render(result)
        except Exception as e:
            logger.exception(f"[bili-scroll] 渲染失败: {e}")
            self._on_worker_error(f"内容显示失败：{e}")

    def _on_worker_error(self, err: str):
        logger.error(f"[bili-scroll] 卡片加载失败: {err}")
        self._refresh_btn.setEnabled(True)
        self._round_running = False
        self._run_btn.setText("跑一轮")
        self._run_btn.setEnabled(True)
        self._round_result = None
        self._notify(f"读取或执行失败：{err.splitlines()[0] if err else '未知错误'}")

    def deleteLater(self):
        self._thread = None
        super().deleteLater()
