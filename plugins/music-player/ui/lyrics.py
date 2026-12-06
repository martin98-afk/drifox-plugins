# -*- coding: utf-8 -*-
"""music-player 歌词视图：LRC 解析 + 当前行高亮 + 平滑滚动。

设计口径（对齐 hana 的歌词区）：
- 当前行 accent 色加粗，邻近两行 66% 不透明，远处 34%
- 上下边缘渐隐（用遮罩渐变）
- 自动滚动到当前行，用户手动滚动后 3 秒内不抢
"""

from __future__ import annotations

import re
from typing import List, Tuple

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QFrame, QLabel, QScrollArea, QVBoxLayout, QWidget

from .theme import (  # noqa: E402
    css, lyric_current, lyric_far, lyric_near,
)

LRC_RE = re.compile(r"\[(\d{1,2}):(\d{1,2})(?:[.:](\d{1,3}))?\]")


def parse_lrc(raw: str) -> List[Tuple[float, str]]:
    """解析 LRC 成 [(秒, 文本)]，按时间升序。"""
    out: List[Tuple[float, str]] = []
    for line in (raw or "").splitlines():
        stamps = LRC_RE.findall(line)
        if not stamps:
            continue
        body = LRC_RE.sub("", line).strip()
        if not body:
            continue
        for mm, ss, frac in stamps:
            sec = int(mm) * 60 + int(ss)
            if frac:
                sec += int(frac) / (10 ** len(frac))
            out.append((float(sec), body))
    out.sort(key=lambda x: x[0])
    return out


class LyricsView(QWidget):
    """歌词列。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._lines: List[Tuple[float, str]] = []
        self._labels: List[QLabel] = []
        self._current = -1
        self._user_scrolled = False
        self._overlay = False

        self._scroll = QScrollArea(self)
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.NoFrame)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._scroll.setStyleSheet("background: transparent; border: none;")
        try:
            self._scroll.viewport().setAutoFillBackground(False)
            self._scroll.verticalScrollBar().valueChanged.connect(self._on_scroll)
        except Exception:
            pass

        self._inner = QWidget(self._scroll)
        self._inner.setStyleSheet("background: transparent;")
        self._box = QVBoxLayout(self._inner)
        self._box.setContentsMargins(0, 24, 8, 24)
        self._box.setSpacing(0)
        self._box.addStretch(1)
        self._scroll.setWidget(self._inner)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self._scroll)

        self._unlock = QTimer(self)
        self._unlock.setSingleShot(True)
        self._unlock.setInterval(3000)
        self._unlock.timeout.connect(lambda: setattr(self, "_user_scrolled", False))

    # ── 数据 ──

    def set_lyric(self, raw: str) -> None:
        self._lines = parse_lrc(raw)
        self._current = -1
        self._rebuild()

    def set_overlay(self, enabled: bool) -> None:
        """在封面舞台上切换浅色文字层。"""
        self._overlay = bool(enabled)
        self.retheme()

    def clear(self) -> None:
        self._lines = []
        self._current = -1
        self._rebuild()

    def _rebuild(self) -> None:
        for lb in self._labels:
            lb.setParent(None)
            lb.deleteLater()
        self._labels.clear()

        if not self._lines:
            hint = QLabel("暂无歌词", self._inner)
            hint.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
            hint.setStyleSheet(css(13, lyric_far()))
            self._box.insertWidget(0, hint)
            self._labels.append(hint)
            return

        for i, (_, text) in enumerate(self._lines):
            lb = QLabel(text, self._inner)
            lb.setWordWrap(True)
            lb.setStyleSheet(css(14, lyric_far(), line_height=1.7))
            self._box.insertWidget(i, lb)
            self._labels.append(lb)

    def sync(self, position_ms: int) -> None:
        if not self._lines:
            return
        sec = position_ms / 1000.0
        idx = -1
        for i, (t, _) in enumerate(self._lines):
            if t <= sec:
                idx = i
            else:
                break
        if idx == self._current:
            return
        self._current = idx
        for i, lb in enumerate(self._labels):
            if i == idx:
                lb.setStyleSheet(
                    css(15, lyric_current(), weight=600, line_height=1.7)
                )
            else:
                dist = abs(i - idx) if idx >= 0 else 99
                color = lyric_near() if dist <= 2 else lyric_far()
                lb.setStyleSheet(css(14, color, line_height=1.7))
        if 0 <= idx < len(self._labels) and not self._user_scrolled:
            try:
                self._scroll.ensureWidgetVisible(self._labels[idx], 0, 120)
            except Exception:
                pass

    def _on_scroll(self, _value: int) -> None:
        self._user_scrolled = True
        self._unlock.start()

    def retheme(self) -> None:
        if self._overlay:
            current = "#F7F8FA"
            near = "rgba(255,255,255,0.78)"
            far = "rgba(255,255,255,0.50)"
            for i, lb in enumerate(self._labels):
                if i == self._current:
                    lb.setStyleSheet(css(15, current, weight=600, line_height=1.7))
                else:
                    color = near if self._current >= 0 and abs(i - self._current) <= 2 else far
                    lb.setStyleSheet(css(14, color, line_height=1.7))
            return
        if not self._lines:
            for lb in self._labels:
                lb.setStyleSheet(css(13, lyric_far()))
            return
        for i, lb in enumerate(self._labels):
            if i == self._current:
                lb.setStyleSheet(
                    css(15, lyric_current(), weight=600, line_height=1.7)
                )
            else:
                dist = abs(i - self._current) if self._current >= 0 else 99
                color = lyric_near() if dist <= 2 else lyric_far()
                lb.setStyleSheet(css(14, color, line_height=1.7))
