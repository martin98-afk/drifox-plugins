# -*- coding: utf-8 -*-
"""卡片内自绘控件：可编辑标题、可编辑说话人徽章、会议列表项、转写行、录音按钮。

交互取向（现代桌面软件）：改名一律就地编辑——双击标题直接改，点说话人徽章直接改，
回车/失焦提交、Esc 取消。不弹输入框。

样式全部走 QSS + 少量 paintEvent，颜色来自 Theme（跟随宿主主题 token）。
"""

from __future__ import annotations

from typing import Optional

from PyQt5.QtCore import QEvent, QPointF, QRectF, QSize, Qt, pyqtSignal
from PyQt5.QtGui import QColor, QPainter, QPen, QPolygonF
from PyQt5.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSizePolicy,
    QStackedLayout,
    QVBoxLayout,
    QWidget,
)

from loguru import logger

from .store import Meeting, _fmt_clock
from .theme import RECORD_RED, Theme


class EditableTitle(QWidget):
    """双击就地编辑的标题文本。"""

    edited = pyqtSignal(str)

    def __init__(
        self,
        text: str,
        theme: Theme,
        font_delta: int = 0,
        weight: int = 600,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._theme = theme
        self._font_delta = font_delta
        self._weight = weight
        self._cancelling = False

        self._label = ElidedLabel(text, self, font_delta, "text_primary", weight)
        self._label.setCursor(Qt.IBeamCursor)
        self._label.setToolTip("双击重命名")
        self._label.installEventFilter(self)

        self._edit = QLineEdit(self)
        self._edit.hide()
        self._edit.editingFinished.connect(self._commit)
        self._edit.installEventFilter(self)

        lay = QStackedLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self._label)
        lay.addWidget(self._edit)
        lay.setCurrentWidget(self._label)
        self._lay = lay

        self.apply_theme(theme)

    # ── 对外 ──

    def text(self) -> str:
        return self._label.full_text()

    def setText(self, text: str) -> None:
        self._label.setText(text)

    def set_tooltip(self, text: str) -> None:
        self._label.setToolTip(text)

    def apply_theme(self, theme: Theme) -> None:
        self._theme = theme
        t = theme
        self._label.apply_theme(theme)
        self._edit.setStyleSheet(
            "QLineEdit {"
            f"background: {t.hover_bg}; color: {t.text_primary};"
            f"border: 1px solid {t.dim(t.accent, 0.8)}; border-radius: 6px;"
            f"padding: 1px 6px; {t.font(self._font_delta, self._weight)}"
            "}"
        )

    # ── 交互 ──

    def eventFilter(self, obj, event):  # noqa: N802 — Qt 命名
        if obj is self._label and event.type() == QEvent.MouseButtonDblClick:
            self.start_edit()
            return True
        if obj is self._edit and event.type() == QEvent.KeyPress:
            if event.key() == Qt.Key_Escape:
                self.cancel_edit()
                return True
        return super().eventFilter(obj, event)

    def start_edit(self) -> None:
        if self._lay.currentWidget() is self._edit:
            return
        self._cancelling = False
        self._edit.setText(self._label.full_text())
        width = max(self._label.width() + 80, 200)
        self._edit.setMinimumWidth(width)
        # 必须切 currentWidget：只 show() 会让输入框和标签叠在一起
        self._lay.setCurrentWidget(self._edit)
        self._edit.setFocus()
        self._edit.selectAll()

    def cancel_edit(self) -> None:
        self._cancelling = True
        self._lay.setCurrentWidget(self._label)

    def _commit(self) -> None:
        if self._cancelling:
            self._cancelling = False
            return
        if self._lay.currentWidget() is not self._edit:
            return
        new_text = self._edit.text().strip()
        self._lay.setCurrentWidget(self._label)
        if new_text and new_text != self._label.full_text():
            self._label.setText(new_text)
            self.edited.emit(new_text)


class EditableBadge(QLabel):
    """说话人胶囊：单击就地改名。"""

    edited = pyqtSignal(str)

    def __init__(self, speaker: str, label: str, theme: Theme, parent=None) -> None:
        super().__init__(label, parent)
        self.speaker = speaker
        self._theme = theme
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip("点击重命名")
        self.setAlignment(Qt.AlignCenter)
        self._edit: Optional[QLineEdit] = None
        self.apply_theme(theme)

    def apply_theme(self, theme: Theme) -> None:
        self._theme = theme
        color = theme.speaker_color(self.speaker)
        self.setStyleSheet(
            f"background: {theme.dim(color, 0.16)};"
            f"color: {color};"
            f"border: 1px solid {theme.dim(color, 0.35)};"
            "border-radius: 9px; padding: 1px 8px;"
            f"{theme.font(-3, 600)}"
        )

    def set_data(self, speaker: str, label: str, theme: Theme) -> None:
        """复用控件改数据：只重算样式当 speaker 变了（颜色按编号取）。"""
        changed = speaker != self.speaker
        self.speaker = speaker
        self._theme = theme
        self.setText(label)
        if changed:
            self.apply_theme(theme)

    def mousePressEvent(self, event):  # noqa: N802
        if event.button() == Qt.LeftButton:
            self._start_inline_edit()
        super().mousePressEvent(event)

    def _start_inline_edit(self) -> None:
        """在徽章位置上叠一个输入框，回车/失焦提交，Esc 取消。"""
        if self._edit is not None:
            return
        t = self._theme
        color = t.speaker_color(self.speaker)
        edit = QLineEdit(self.window())
        edit.setText(self.text())
        edit.setStyleSheet(
            "QLineEdit {"
            f"background: {t.card_bg_solid}; color: {color};"
            f"border: 1px solid {t.dim(color, 0.7)}; border-radius: 9px;"
            f"padding: 1px 8px; {t.font(-3, 600)}"
            "}"
        )
        edit.setFixedWidth(max(self.width() + 60, 120))
        edit.setFixedHeight(max(self.height(), 22))
        global_pos = self.mapToGlobal(self.rect().topLeft())
        edit.move(edit.parentWidget().mapFromGlobal(global_pos))
        edit.show()
        edit.setFocus()
        edit.selectAll()
        edit.editingFinished.connect(lambda: self._finish_inline_edit(edit))
        edit.installEventFilter(self)
        self._edit = edit

    def eventFilter(self, obj, event):  # noqa: N802
        if obj is self._edit and event.type() == QEvent.KeyPress:
            if event.key() == Qt.Key_Escape:
                self._close_editor(commit=False)
                return True
        return super().eventFilter(obj, event)

    def _finish_inline_edit(self, edit: QLineEdit) -> None:
        self._close_editor(commit=True, text=edit.text().strip())

    def _close_editor(self, commit: bool, text: str = "") -> None:
        edit, self._edit = self._edit, None
        if edit is None:
            return
        try:
            edit.removeEventFilter(self)
            edit.deleteLater()
        except RuntimeError:
            pass
        if commit:
            self.edited.emit(text)


class RecordButton(QPushButton):
    """圆形录音按钮，三态：录音（麦克风） / 暂停（两条竖线） / 继续（三角）。

    自绘而不用图标字体：按钮底色是强调色/红色，qfluentwidgets 的 FluentIcon
    按主题取色，在彩色底上会变暗看不清；自绘能保证白描边在任何底色上可见。
    """

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._mode = "record"
        self._accent = "#2563eb"
        self._hover = False
        self.setFixedSize(52, 52)
        self.setCursor(Qt.PointingHandCursor)
        self.setStyleSheet("background: transparent; border: none;")
        self.setFocusPolicy(Qt.NoFocus)

    def set_colors(self, accent: str) -> None:
        self._accent = accent
        self.update()

    def set_mode(self, mode: str) -> None:
        """mode: record（空闲）/ pause（录音中）/ resume（暂停中）。"""
        self._mode = mode
        self.update()

    def enterEvent(self, event):  # noqa: N802
        self._hover = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):  # noqa: N802
        self._hover = False
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        recording = self._mode in ("pause", "resume")
        base = QColor(RECORD_RED if recording else self._accent)
        if self._hover:
            base = base.lighter(112)
        if not self.isEnabled():
            base.setAlpha(90)
        rect = QRectF(1.5, 1.5, self.width() - 3, self.height() - 3)
        p.setPen(Qt.NoPen)
        p.setBrush(base)
        p.drawEllipse(rect)

        cx, cy = self.width() / 2.0, self.height() / 2.0
        white = QColor("#ffffff")
        if not self.isEnabled():
            white.setAlpha(130)

        if self._mode == "pause":
            # 两条竖线：暂停
            p.setBrush(white)
            p.drawRoundedRect(QRectF(cx - 6.0, cy - 7.0, 4.0, 14.0), 1.6, 1.6)
            p.drawRoundedRect(QRectF(cx + 2.0, cy - 7.0, 4.0, 14.0), 1.6, 1.6)
        elif self._mode == "resume":
            # 三角：继续
            path = QPolygonF(
                [
                    QPointF(cx - 4.5, cy - 8.0),
                    QPointF(cx + 8.0, cy),
                    QPointF(cx - 4.5, cy + 8.0),
                ]
            )
            p.setBrush(white)
            p.drawPolygon(path)
        else:
            p.setBrush(white)
            p.drawRoundedRect(QRectF(cx - 4.0, cy - 9.5, 8.0, 14.0), 4.0, 4.0)
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(white, 2.0, Qt.SolidLine, Qt.RoundCap))
            p.drawArc(QRectF(cx - 8.5, cy - 4.5, 17.0, 14.0), 200 * 16, 140 * 16)
            p.drawLine(QPointF(cx, cy + 9.5), QPointF(cx, cy + 14.0))
            p.drawLine(QPointF(cx - 4.5, cy + 14.0), QPointF(cx + 4.5, cy + 14.0))
        p.end()


class ElidedLabel(QLabel):
    """单行省略文本：宽度不足时以 … 截尾（QLabel 自身只会硬裁）。"""

    def __init__(
        self,
        text: str = "",
        parent: Optional[QWidget] = None,
        font_delta: int = -2,
        color_attr: str = "text_secondary",
        weight: Optional[int] = None,
    ) -> None:
        super().__init__(parent)
        self._full_text = ""
        self._font_delta = font_delta
        self._color_attr = color_attr
        self._weight = weight
        self.setMinimumWidth(0)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.setText(text)

    def setText(self, text: str) -> None:  # noqa: N802 — 覆盖 QLabel API
        self._full_text = text or ""
        self._apply_elide()

    def full_text(self) -> str:
        return self._full_text

    def minimumSizeHint(self) -> QSize:  # noqa: N802 — 覆盖 QLabel API
        # 全文宽度不参与最小尺寸：否则长标题会把列表项撑到不可收缩
        return QSize(0, super().minimumSizeHint().height())

    def apply_theme(self, theme: Theme) -> None:
        color = getattr(theme, self._color_attr, theme.text_secondary)
        self.setStyleSheet(
            f"background: transparent; {theme.font(self._font_delta, self._weight)} "
            f"{theme.fg(color)}"
        )
        self._apply_elide()

    def resizeEvent(self, event):  # noqa: N802 — Qt 命名
        super().resizeEvent(event)
        self._apply_elide()

    def _apply_elide(self) -> None:
        text = self._full_text
        avail = max(0, self.width())
        if text and avail > 0:
            text = self.fontMetrics().elidedText(text, Qt.ElideRight, avail)
        if text != super().text():
            super().setText(text)


class _MeetingChip(QWidget):
    """折叠态的单条会议：首字方块 + 右上角状态点。"""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("mnChip")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setAttribute(Qt.WA_Hover, True)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)

        self._initial = QLabel(self)
        self._initial.setAlignment(Qt.AlignCenter)
        self._initial.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self._dot = QLabel(self)
        self._dot.setFixedSize(7, 7)
        self._dot.setAttribute(Qt.WA_TransparentForMouseEvents, True)

    def resizeEvent(self, event):  # noqa: N802 — Qt 命名
        super().resizeEvent(event)
        self._initial.setGeometry(self.rect())
        self._dot.move(self.width() - 12, 4)

    def apply_state(
        self,
        text: str,
        theme: Theme,
        selected: bool,
        status: str,
        has_summary: bool,
    ) -> None:
        self._initial.setText(text)
        self._initial.setStyleSheet(
            f"background: transparent; {theme.font(2, 600)} "
            f"{theme.fg(theme.accent if selected else theme.text_secondary)}"
        )
        if selected:
            bg = theme.with_alpha(theme.accent, 0.2)
            border = theme.with_alpha(theme.accent, 0.55)
        else:
            bg = theme.with_alpha(theme.text_primary, 0.06)
            border = "transparent"
        self.setStyleSheet(
            "QWidget#mnChip {"
            f"background: {bg}; border: 1px solid {border}; border-radius: 12px;"
            "}"
            "QWidget#mnChip:hover {"
            f"background: {theme.with_alpha(theme.text_primary, 0.10)};"
            "}"
        )
        if status == "recording":
            self._dot.setStyleSheet(f"background: {theme.error}; border-radius: 3.5px;")
        elif has_summary:
            self._dot.setStyleSheet(f"background: {theme.success}; border-radius: 3.5px;")
        else:
            self._dot.setStyleSheet("background: transparent;")


def _summary_line(summary_md: str) -> str:
    """摘要首行：跳过标题与列表符号，取第一段有内容的正文。"""
    for raw in (summary_md or "").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or line.startswith("```") or line.startswith("|"):
            continue
        line = line.lstrip("-*>+ ").strip()
        if line:
            return line
    return ""


class MeetingListItem(QFrame):
    """左侧会议列表的单条：双击标题就地改名，右键出快捷菜单。"""

    clicked = pyqtSignal(str)
    renamed = pyqtSignal(str, str)  # (meeting_id, new_title)
    context_requested = pyqtSignal(str, object)  # (meeting_id, global_pos)

    # 折叠态方块边长 / 收起摘要的窄宽阈值
    _CHIP_SIZE = 40
    _NARROW_WIDTH = 240

    def __init__(self, meeting: Meeting, theme: Theme, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.meeting_id = meeting.id
        self._selected = False
        self._compact = False
        self._narrow = False
        self._status = meeting.status
        self._has_summary = bool((meeting.summary_md or "").strip())
        self._theme = theme
        self._full_title = meeting.display_title()
        self._summary_text = _summary_line(meeting.summary_md)
        self.setCursor(Qt.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

        # 折叠态：首字方块（与展开态正文互斥显示）
        self._chip = _MeetingChip(self)
        self._chip.setFixedSize(self._CHIP_SIZE, self._CHIP_SIZE)
        self._chip.hide()

        self._body = QWidget(self)
        self._body.setStyleSheet("background: transparent;")
        lay = QVBoxLayout(self._body)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(3)

        top = QHBoxLayout()
        top.setSpacing(8)
        self._title = EditableTitle(
            meeting.display_title(), theme, font_delta=1, weight=600, parent=self._body
        )
        self._title.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self._title.edited.connect(self._on_title_edited)
        self._title.set_tooltip(self._full_title)
        # 搜索用的小写标题缓存：避免每次输入都去读磁盘上的会议文件
        self.search_text = meeting.display_title().lower()
        top.addWidget(self._title, 1)
        self._dot = QLabel(self._body)
        self._dot.setFixedSize(8, 8)
        top.addWidget(self._dot, 0, Qt.AlignVCenter)
        lay.addLayout(top)

        # 元信息：时间 · 时长 · 段数，一行放不下就省略（字号跟随宿主档位，不能写死行高）
        meta_bits = [meeting.created_at and _fmt_date(meeting.created_at) or ""]
        if meeting.duration_sec:
            meta_bits.append(_fmt_clock(meeting.duration_sec))
        if meeting.segments:
            meta_bits.append(f"{len(meeting.segments)} 段")
        self._meta = ElidedLabel(
            " · ".join([b for b in meta_bits if b]),
            self._body,
            font_delta=-3,
            color_attr="text_muted",
        )
        lay.addWidget(self._meta)

        self._summary: Optional[ElidedLabel] = None
        if self._summary_text:
            self._summary = ElidedLabel(self._summary_text, self._body)
            lay.addWidget(self._summary)
        lay.addStretch(1)

        root = QVBoxLayout(self)
        root.setSpacing(0)
        root.addWidget(self._body, 1)
        root.addWidget(self._chip, 0, Qt.AlignCenter)
        self._root = root
        self._apply_margins()

        self.apply_theme(theme)

    def _apply_margins(self) -> None:
        if self._compact:
            self._root.setContentsMargins(0, 0, 0, 0)
        else:
            self._root.setContentsMargins(12, 10, 12, 10)

    def apply_theme(self, theme: Theme) -> None:
        self._theme = theme
        self._title.apply_theme(theme)
        self._meta.apply_theme(theme)
        if self._summary is not None:
            self._summary.apply_theme(theme)
        if self._status == "recording":
            self._dot.setStyleSheet(f"background: {theme.error}; border-radius: 4px;")
        elif self._has_summary:
            self._dot.setStyleSheet(f"background: {theme.success}; border-radius: 4px;")
        else:
            self._dot.setStyleSheet("background: transparent;")
        self._apply_state()

    def set_status(self, status: str, theme: Theme) -> None:
        self._status = status
        self.apply_theme(theme)

    def _on_title_edited(self, text: str) -> None:
        self._full_title = text
        self.search_text = (text or "").lower()
        self.renamed.emit(self.meeting_id, text)
        if self._compact:
            self._title.setText(text[:1] or "会")
            self._apply_state()

    def set_selected(self, selected: bool) -> None:
        self._selected = selected
        self._apply_state()

    def set_compact(self, compact: bool) -> None:
        """窄条模式切成首字方块；完整标题与时间保留在悬停提示中。"""
        compact = bool(compact)
        if self._compact == compact:
            return
        self._compact = compact
        if compact:
            tip = self._full_title
            if self._meta.full_text():
                tip = f"{tip}\n{self._meta.full_text()}"
            self.setToolTip(tip)
            self._title.setText(self._full_title[:1] or "会")
            self._body.hide()
            self._chip.show()
            self._apply_margins()
            self.setFixedHeight(self._CHIP_SIZE)
        else:
            self.setToolTip("")
            self._title.setText(self._full_title)
            self._chip.hide()
            self._body.show()
            self._apply_margins()
            self.setMinimumHeight(0)
            self.setMaximumHeight(16777215)
            self._apply_height()
        self._apply_state()

    def _apply_height(self) -> None:
        """三行（带摘要）与两行；窄侧栏里丢掉摘要优先保标题和元信息。"""
        if self._compact:
            return
        show_summary = self._summary is not None and not self._narrow
        if self._summary is not None:
            self._summary.setVisible(show_summary)
        self.updateGeometry()

    def resizeEvent(self, event):  # noqa: N802 — Qt 命名
        super().resizeEvent(event)
        if self._compact:
            return
        narrow = self.width() < self._NARROW_WIDTH
        if narrow != self._narrow:
            self._narrow = narrow
            self._apply_height()

    def _apply_state(self) -> None:
        theme = self._theme
        if self._compact:
            # 背景/边框交给方块自身，整条透明才不会在 46px 窄条里糊成一片
            self.setStyleSheet("MeetingListItem { background: transparent; border: none; }")
            self._chip.apply_state(
                self._full_title[:1] or "会",
                theme,
                self._selected,
                self._status,
                self._has_summary,
            )
            return
        bg = theme.selected_bg if self._selected else "transparent"
        border = theme.dim(theme.accent, 0.45) if self._selected else "transparent"
        self.setStyleSheet(
            "MeetingListItem {"
            f"background: {bg}; border: 1px solid {border}; border-radius: 12px;"
            "}"
            f"MeetingListItem:hover {{ background: {theme.selected_bg if self._selected else theme.hover_bg}; }}"
        )

    def mousePressEvent(self, event):  # noqa: N802 — Qt 命名
        if event.button() == Qt.LeftButton:
            self.clicked.emit(self.meeting_id)
        super().mousePressEvent(event)

    def contextMenuEvent(self, event):  # noqa: N802
        self.context_requested.emit(self.meeting_id, event.globalPos())


class TranscriptRow(QWidget):
    """一条转写：[00:12] [说话人 1] 文本…

    支持 set_data 就地复用：转写整页刷新时逐行改数据比销毁重建快两个数量级
    （600 行实测 327ms → 1ms），精转与说话人改名都因此不再卡主线程。
    """

    speaker_renamed = pyqtSignal(str, str)  # (speaker, new_name)

    def __init__(
        self,
        t: float,
        speaker: str,
        label: str,
        text: str,
        theme: Theme,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._theme = theme
        self._speaker = ""
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 3, 0, 3)
        lay.setSpacing(10)
        self._lay = lay

        self._time = QLabel(_fmt_clock(t))
        self._time.setFixedWidth(52)
        self._time.setAlignment(Qt.AlignRight | Qt.AlignTop)
        lay.addWidget(self._time, 0, Qt.AlignTop)

        self._badge: Optional[EditableBadge] = None
        self._text = QLabel(text)
        self._text.setWordWrap(True)
        self._text.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self._text.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        lay.addWidget(self._text, 1)

        self.set_data(t, speaker, label, text, theme)
        # 首帧保证行级 QSS 生效：set_data 的 theme_changed 此时为 False
        self.apply_theme(theme)

    def set_data(
        self, t: float, speaker: str, label: str, text: str, theme: Theme
    ) -> None:
        """复用本行显示另一段数据。只改文字，不重建子控件。

        QSS 只取决于 theme 对象与 speaker 颜色：theme 没换、speaker 没变时
        跳过 apply_theme，否则 600 行的 3 次 setStyleSheet polish 会吃掉 37ms。
        """
        theme_changed = theme is not self._theme
        self._theme = theme
        self._speaker = speaker
        self._time.setText(_fmt_clock(t))
        self._text.setText(text)
        if speaker:
            if self._badge is None:
                self._badge = EditableBadge(speaker, label, theme)
                self._badge.edited.connect(self._on_badge_edited)
                self._lay.insertWidget(1, self._badge, 0, Qt.AlignTop)
            else:
                self._badge.set_data(speaker, label, theme)
            self._badge.setVisible(True)
        elif self._badge is not None:
            # 隐藏不计入布局尺寸；保留控件以便下次 set_data 再用
            self._badge.setVisible(False)
        # badge 的 set_data 已按 speaker 变化重算自身 QSS；行级两类标签的 QSS
        # 只随 theme 变，speaker 变化不影响它们的样式
        if theme_changed:
            self.apply_theme(theme)

    def update_speaker_label(self, speaker: str, label: str) -> None:
        """说话人改名：只更新匹配徽章的文字，零重建。"""
        if self._badge is not None and self._badge.speaker == speaker:
            self._badge.setText(label)

    def _on_badge_edited(self, name: str) -> None:
        # 动态取当前 speaker：复用行后编号会变，不能捕获构造时的值
        self.speaker_renamed.emit(self._speaker, name)

    def apply_theme(self, theme: Theme) -> None:
        self._time.setStyleSheet(
            f"background: transparent; {theme.font(-3)} {theme.fg(theme.text_muted)}"
        )
        self._text.setStyleSheet(
            f"background: transparent; {theme.font(0)} {theme.fg(theme.text_primary)}"
        )
        if self._badge is not None:
            self._badge.apply_theme(theme)


class EmptyState(QWidget):
    """空状态：一行主文案 + 一行引导。"""

    def __init__(self, title: str, subtitle: str, theme: Theme, parent=None) -> None:
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 40, 24, 40)
        lay.setSpacing(8)
        lay.addStretch(1)
        self._title = QLabel(title)
        self._title.setAlignment(Qt.AlignCenter)
        lay.addWidget(self._title)
        self._sub = QLabel(subtitle)
        self._sub.setAlignment(Qt.AlignCenter)
        self._sub.setWordWrap(True)
        lay.addWidget(self._sub)
        lay.addStretch(1)
        self.apply_theme(theme)

    def apply_theme(self, theme: Theme) -> None:
        self._title.setStyleSheet(
            f"background: transparent; {theme.font(2, 600)} {theme.fg(theme.text_secondary)}"
        )
        self._sub.setStyleSheet(
            f"background: transparent; {theme.font(-1)} {theme.fg(theme.text_muted)}"
        )


def _fmt_date(ts: float) -> str:
    import time

    try:
        return time.strftime("%m-%d %H:%M", time.localtime(ts))
    except (ValueError, OSError) as e:
        logger.debug(f"[meeting-notes] 时间格式化失败: {e}")
        return ""
