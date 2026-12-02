# -*- coding: utf-8 -*-
"""GitPanelCard 浮动卡片 — Git 控制面板

功能：
- 文件变更列表（已暂存 / 未暂存）
- 暂存 / 取消暂存 / 放弃修改
- 提交（含提交并推送 / 暂存全部并提交模式）
- AI 生成提交描述（自动重试）
- 搁置列表 / 应用 / 弹出 / 删除
- 分支切换 / 创建 / 删除
- 提交历史（Graph 图）
- Diff 预览对话框

设计约束（闭包）：
- 不导入 app.core 或 app.widgets 内部的任何模块
- 所有 Git 操作通过 subprocess 完成，在 QThread 中异步执行
"""

import os
import re
import subprocess
import sys
import threading
import time
import traceback
from datetime import datetime
from typing import Any, Callable, List, Optional, Tuple

from .llm_config import (
    DEFAULT_COMMIT_PROMPT,
    get_llm_config,
    load_plugin_text_config,
    resolve_model,
    strip_thinking,
)

from PyQt5.QtCore import QObject, QPoint, QPointF, QRunnable, QRect, QSize, QSettings, QThread, Qt, QTimer, QThreadPool, pyqtSignal
from PyQt5.QtGui import (
    QBrush, QColor, QFont, QFontDatabase, QFontMetrics, QIcon, QIconEngine, QKeySequence,
    QPainter, QPainterPath, QPen, QPixmap,
)
from PyQt5.QtWidgets import (
    QComboBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QShortcut,
    QSplitter,
    QToolButton,
    QGridLayout,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSizePolicy,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)
from qfluentwidgets import (
    Action,
    FluentIcon,
    FluentLabelBase,
    IconWidget,
    InfoBar,
    InfoBarPosition,
    MaskDialogBase,
    RoundMenu,
    ScrollArea,
    SmoothScrollDelegate,
    StrongBodyLabel,
    TransparentToolButton,
    isDarkTheme,
    qconfig,
)
from loguru import logger

from .diff_renderer import diff_body, hunk_caption, render_diff_html, render_split_diff
from .elided_label import _ElidedLabel
from .git_core import GitRepo, GitResult, file_hunks
from .changes_view import ChangesView, change_paths
from .task_runner import TaskRunner

PLUGIN_NAME = "git-panel"

# AI 生成提交描述的采样/上限（与原一次性调用逐点一致：temperature=0.3 / max_tokens=500）。
# 思考模式显式关闭：EngineSession 的 model_config_override 是顶层浅合并，
# override 里没有的键会从「当前窗口模型配置」漏进来（思考模式/思考等级等），
# 增强模型不支持思考时会在 extra_body 里塞无效参数 → 特殊服务商 400。
# 交给主程序注入：o1/o3 等拒收 temperature 的模型由 transport 的 skip_params 自动剔除。
_COMMIT_AI_PARAMS = {"温度": 0.3, "最大Token": 500, "思考模式": False}
# 单文件 diff 字符上限：按文件边界截断（超限加显式标记），而非整体切字符。
# 参考 VSCode Copilot 单文件 100KB 限额，此处取更保守值控总 token 成本。
_AI_PER_FILE_LIMIT = 12000
# 整个 user 消息的 diff 总预算：防文件数很多时总量失控。
# 超出后按改动量降序装到装不下为止，未被装下的文件在清单里标「未包含」。
_AI_TOTAL_DIFF_BUDGET = 40000
# turn() 内部超时（秒）与硬看门狗缓冲：daemon 线程下内部超时收尾可能整链未发生
# （cron-tasks 实测），超时后放弃等待直接报错，避免按钮永久卡在「生成中…」
_AI_TURN_TIMEOUT = 120.0
_AI_WATCHDOG_GRACE = 30.0
# AI 生成自动重试：服务商偶发 429/5xx、网络抖动、思考型模型空输出都值得再试一次
_AI_MAX_ATTEMPTS = 3
_AI_RETRY_BACKOFF = (2.0, 4.0)  # 第 2/3 次尝试前的等待秒数

# 提交模式下拉（VSCode 风格）：选中即记忆，主按钮按当前模式执行。
# 顺序即菜单顺序，前两项为提交方式组、末项为提交后动作组（菜单构建时插分隔线）
_COMMIT_MODE_LABELS = {
    "commit": "提交",
    "stage_commit": "暂存全部并提交",
    "commit_push": "提交并推送",
}


# ========================================================================
# 1. 主题色辅助
# ========================================================================


def _fallback_colors() -> dict:
    """无上下文时的 fallback 颜色"""
    dark = isDarkTheme()
    if dark:
        return {
            "text_primary": "rgba(255,255,255,0.9)",
            "text_secondary": "rgba(255,255,255,0.55)",
            "border": "rgba(255,255,255,0.1)",
            "accent": "#62a0ea",
            "success": "#50e3c2",
            "card_bg": "rgba(33,33,38,240)",
        }
    return {
        "text_primary": "rgba(0,0,0,0.85)",
        "text_secondary": "rgba(0,0,0,0.45)",
        "border": "rgba(0,0,0,0.1)",
        "accent": "#2878dc",
        "success": "#10b981",
        "card_bg": "rgba(255,255,255,240)",
    }


def _text_color(secondary: bool = False) -> str:
    """fallback 文字颜色"""
    if isDarkTheme():
        return "rgba(255,255,255,0.55)" if secondary else "rgba(255,255,255,0.9)"
    return "rgba(0,0,0,0.45)" if secondary else "rgba(0,0,0,0.85)"


def _fallback_semantic(key: str) -> str:
    """语义色兜底：主题色板缺键时按明暗二分

    accent=强调（hash/链接）、add=新增行、del=删除行、
    hover=悬停底、panel=展开区底
    """
    dark = isDarkTheme()
    table = {
        "accent": ("#62a0ea", "#2878dc"),
        "add": ("#50e3c2", "#16a34a"),
        "del": ("#f14c4c", "#dc2626"),
        "hover": ("rgba(255,255,255,0.07)", "rgba(0,0,0,0.05)"),
        "panel": ("rgba(255,255,255,0.045)", "rgba(0,0,0,0.04)"),
        "solid": ("rgba(48,48,50,0.98)", "rgba(255,255,255,0.98)"),
    }
    d, l = table[key]
    return d if dark else l


class _StrokeIconEngine(QIconEngine):
    """VS Code 风格细线描边图标（QIconEngine 使其随主题色重绘）。

    kind: more / close，图形绘制在 24×24 参考坐标内。
    """

    def __init__(self, kind: str, color: str):
        super().__init__()
        self.kind = kind
        self.color = _css_color_to_qcolor(color)

    def clone(self):
        return _StrokeIconEngine(self.kind, self.color.name(QColor.HexArgb))

    def pixmap(self, size, mode, state):
        image = QPixmap(size)
        image.fill(Qt.transparent)
        painter = QPainter(image)
        self.paint(painter, image.rect(), mode, state)
        painter.end()
        return image

    def paint(self, painter: QPainter, rect: QRect, mode, state):
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing, True)
        # 以 24×24 为参考缩放到目标矩形，居中留白
        side = min(rect.width(), rect.height())
        ox = rect.x() + (rect.width() - side) / 2
        oy = rect.y() + (rect.height() - side) / 2
        painter.translate(ox, oy)
        painter.scale(side / 24.0, side / 24.0)

        pen = QPen(self.color)
        pen.setWidthF(1.7)
        pen.setCapStyle(Qt.RoundCap)
        pen.setJoinStyle(Qt.RoundJoin)
        painter.setPen(pen)
        painter.setBrush(Qt.NoBrush)

        if self.kind == "more":
            # 三个水平圆点
            painter.setBrush(self.color)
            pen.setWidthF(0)
            painter.setPen(Qt.NoPen)
            for x in (5.5, 12, 18.5):
                painter.drawEllipse(QPointF(x, 12), 1.6, 1.6)
        elif self.kind == "branch":
            for x, y in ((7, 4), (7, 20), (17, 7)):
                painter.drawEllipse(QPointF(x, y), 2.4, 2.4)
            painter.drawLine(QPointF(7, 6.4), QPointF(7, 17.6))
            curve = QPainterPath(QPointF(17, 9.4))
            curve.cubicTo(17, 16, 7, 12, 7, 17.6)
            painter.drawPath(curve)
        elif self.kind == "close":
            painter.drawLine(QPointF(6.5, 6.5), QPointF(17.5, 17.5))
            painter.drawLine(QPointF(17.5, 6.5), QPointF(6.5, 17.5))

        painter.restore()


def _git_icon(kind: str, color: str = "") -> QIcon:
    """从本地 SVG 加载图标，与 AI 按钮 FluentIcon 同机制（QIcon(path)）。

    深浅两套：dark 主题用 *_dark.svg（浅描边），否则用 * .svg（深描边）。
    """
    name = f"{kind}_dark" if isDarkTheme() else kind
    path = os.path.join(os.path.dirname(__file__), "icons", f"{name}.svg")
    return QIcon(path)


def _stroke_pixmap(kind: str, color: str, size: int = 16) -> QPixmap:
    """直接绘制描边图标，避免 QIcon 缓存把透明底变成黑色方块。"""
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    _StrokeIconEngine(kind, color).paint(painter, pixmap.rect(), QIcon.Normal, QIcon.Off)
    painter.end()
    return pixmap


def _css_color_to_qcolor(val: str) -> QColor:
    """CSS 颜色串 → QColor（QColor 构造不认 rgba()/rgb() 函数串，hex 与色名才可直填）"""
    val = (val or "").strip()
    m = re.match(
        r"^rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*(?:,\s*([\d.]+)\s*)?\)$", val
    )
    if m:
        c = QColor(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        if m.group(4) is not None:
            c.setAlphaF(min(max(float(m.group(4)), 0.0), 1.0))
        return c
    c = QColor(val)
    return c if c.isValid() else QColor(128, 128, 128, 12)


def _diff_area_bg() -> str:
    """diff 区域背景：深色主题深底，浅色主题浅底"""
    return "rgba(0,0,0,0.2)" if isDarkTheme() else "rgba(0,0,0,0.04)"


def _system_ui_font_family() -> str:
    """系统界面字体族。

    QFontDatabase.systemFont(GeneralFont) 在中文 Windows 上返回宋体（SimSun），
    与宿主实际界面字体不符；宿主 design_tokens.system_font_family() 走 QMenu
    字体（Microsoft YaHei UI），这里保持一致。无 QApplication 时退回 systemFont。
    """
    from PyQt5.QtWidgets import QApplication

    app = QApplication.instance()
    if app is not None:
        try:
            return QApplication.font("QMenu").family()
        except Exception:  # noqa: BLE001
            pass
    return QFontDatabase.systemFont(QFontDatabase.GeneralFont).family()

def _ctx_font(ctx: dict) -> Tuple[str, int]:
    ff = ctx.get("font_family") or _system_ui_font_family()
    fs = ctx.get("font_size", 14)
    return ff, fs

def _pixel_font(family: str, pixel_size: int) -> QFont:
    """按像素字号构造字体。

    QFont(family, size) 的 size 是磅值（pointSize），而宿主 ctx.font_size 是
    像素值：14pt ≈ 18.7px，直接用会放大约 33%。统一走 setPixelSize。
    """
    font = QFont(family)
    font.setPixelSize(max(8, int(pixel_size)))
    return font


def _ctx_text_color(ctx: dict, secondary: bool = False) -> str:
    colors = ctx.get("colors", {})
    key = "text_secondary" if secondary else "text_primary"
    val = colors.get(key, "")
    return val if val else _text_color(secondary)


def _ctx_border_color(ctx: dict) -> str:
    return ctx.get("colors", {}).get("border", "rgba(128,128,128,0.15)")


def _make_style(color: str, font_family: str = "", font_size: int = 0, extra: str = "") -> str:
    parts = [f"color: {color};"]
    if font_family:
        parts.append(f"font-family: '{font_family}';")
    if font_size:
        parts.append(f"font-size: {font_size}px;")
    if extra:
        parts.append(extra)
    return " ".join(parts)


# ========================================================================
# 3. 异步 Worker
# ========================================================================


class _Worker(QObject):
    """后台执行任意阻塞操作，通过信号返回结果"""

    finished = pyqtSignal(object)
    error = pyqtSignal(str)

    def __init__(self, fn, *args, **kwargs):
        super().__init__()
        self._fn = fn
        self._args = args
        self._kwargs = kwargs

    def run(self):
        try:
            result = self._fn(*self._args, **self._kwargs)
            self.finished.emit(result)
        except Exception as e:
            self.error.emit(f"{e}\n{traceback.format_exc()}")


class _InfoBarStack:
    """InfoBar 悬浮管理容器

    InfoBar 不加入任何布局（加入布局会实际占位），而是交给
    InfoBarManager 按 position 悬浮定位在父控件上（带滑入动画）。
    本类仅维护活动 InfoBar 列表，兼容旧版 `_info_bar_layout` 的
    addWidget / count / removeWidget 接口（测试依赖）。
    """

    def __init__(self):
        self._bars: list = []

    def addWidget(self, bar):
        if bar not in self._bars:
            self._bars.append(bar)

    def removeWidget(self, bar):
        if bar in self._bars:
            self._bars.remove(bar)

    def count(self) -> int:
        return len(self._bars)


# ========================================================================
# 4. 文件变更行控件
# ========================================================================

_STATUS_MAP = {
    # VSCode 风格字母标记（非 emoji），颜色区分类型
    "M": ("M", "#e2c08d", "修改"),
    "A": ("A", "#50e3c2", "新增"),
    "D": ("D", "#f14c4c", "删除"),
    "R": ("R", "#62a0ea", "重命名"),
    "C": ("C", "#62a0ea", "复制"),
    "??": ("U", "#f0a030", "未跟踪"),
    # 两位组合冲突码
    "UU": ("!", "#f0a030", "双方修改冲突"),
    "AA": ("!", "#f0a030", "双方新增冲突"),
    "DD": ("!", "#f0a030", "双方删除冲突"),
    "DU": ("!", "#f0a030", "删除/修改冲突"),
    "UD": ("!", "#f0a030", "修改/删除冲突"),
    "AU": ("!", "#f0a030", "新增/修改冲突"),
    "UA": ("!", "#f0a030", "修改/新增冲突"),
}

_CONFLICT_STATUS = {"UU", "AA", "DD", "DU", "UD", "AU", "UA"}


class _FileRowWidget(QWidget):
    """单个文件变更行"""

    staged_changed = pyqtSignal()  # 暂存/取消暂存后触发刷新
    diff_requested = pyqtSignal(str, bool, str)  # (path, staged, status)

    def __init__(self, file_info: dict, parent=None):
        super().__init__(parent)
        self.setObjectName("FileRow")
        self._info = file_info
        self._setup_ui()

    def _setup_ui(self):
        self.setMinimumHeight(28)
        self.setStyleSheet(
            "#FileRow { background: transparent; }"
            "#FileRow:hover { background: rgba(128,128,128,0.06); border-radius: 4px; }"
        )

        ly = QHBoxLayout(self)
        ly.setContentsMargins(8, 3, 8, 3)
        ly.setSpacing(6)

        # 状态字母（VSCode 风格：M/A/D/R/U/!，颜色区分类型）
        st = self._info["status"]
        letter, color, desc = _STATUS_MAP.get(st, ("?", "#888", "未知"))
        status_lb = QLabel(letter, self)
        status_lb.setFixedWidth(22)
        status_lb.setAlignment(Qt.AlignCenter)
        status_lb.setProperty("keepColor", True)  # 主题刷新时保留语义色
        status_lb.setStyleSheet(
            "background: transparent; font-size: 12px; font-weight: 700; "
            "font-family: 'Consolas', 'Courier New', monospace; "
            f"color: {color};"
        )
        status_lb.setToolTip(f"{desc} ({st})")
        ly.addWidget(status_lb)

        # 文件路径（超长自动省略 + tooltip 显示完整路径，不撑宽侧栏/不挤掉按钮）
        path_lb = _ElidedLabel(self._info["path"], self)
        path_lb.setStyleSheet(
            f"background: transparent; color: {_text_color()}; "
            f"font-size: 13px;"
        )
        path_lb.setAlignment(Qt.AlignVCenter | Qt.AlignLeft)
        path_lb.setCursor(Qt.PointingHandCursor)
        path_lb.mousePressEvent = lambda e: self.diff_requested.emit(
            self._info["path"], self._info["staged"], self._info["status"]
        )
        ly.addWidget(path_lb, 1)

        # 暂存/取消暂存按钮（冲突文件用「解决冲突」菜单代替）
        if self._info["status"] in _CONFLICT_STATUS:
            conflict_btn = QPushButton("!", self)
            conflict_btn.setFixedSize(24, 22)
            conflict_btn.setToolTip("解决冲突")
            conflict_btn.setStyleSheet(
                "QPushButton { background: rgba(240,160,48,0.15); border: none; border-radius: 4px; "
                "color: #f0a030; font-size: 13px; font-weight: 700; padding: 0; }"
                "QPushButton:hover { background: rgba(240,160,48,0.3); }"
            )
            conflict_btn.clicked.connect(self._on_conflict_menu)
            ly.addWidget(conflict_btn)
        elif self._info["staged"]:
            btn = TransparentToolButton(FluentIcon.CANCEL, self)
            btn.setFixedSize(22, 22)
            btn.setToolTip("取消暂存")
            btn.clicked.connect(self._on_unstage)
        else:
            btn = TransparentToolButton(FluentIcon.ADD, self)
            btn.setFixedSize(22, 22)
            btn.setToolTip("暂存")
            btn.clicked.connect(self._on_stage)
        if self._info["status"] not in _CONFLICT_STATUS:
            ly.addWidget(btn)

        # 放弃修改按钮（SVG 图标；冲突文件改用「解决冲突」菜单，避免误操作）
        if self._info["status"] not in _CONFLICT_STATUS:
            discard_btn = TransparentToolButton(FluentIcon.ERASE_TOOL, self)
            discard_btn.setFixedSize(22, 22)
            discard_btn.setToolTip("放弃修改")
            discard_btn.clicked.connect(self._on_discard)
            ly.addWidget(discard_btn)

    def _get_repo_path(self) -> str:
        p = self
        while p:
            if hasattr(p, "_repo_path"):
                return p._repo_path
            p = p.parent()
        return ""

    def _on_stage(self):
        repo = self._get_repo_path()
        if not repo:
            return
        self._run_row_async(
            lambda: GitRepo(repo).stage_paths([self._info["path"]]),
            self._on_stage_done,
        )

    def _on_stage_done(self, res: GitResult):
        if res.ok:
            self.staged_changed.emit()
        else:
            logger.error(f"[git-panel] stage failed: {self._info['path']}: {res.error_message}")

    def _on_unstage(self):
        repo = self._get_repo_path()
        if not repo:
            return
        self._run_row_async(
            lambda: GitRepo(repo).restore_staged(change_paths(self._info)),
            self._on_unstage_done,
        )

    def _on_unstage_done(self, res: GitResult):
        if res.ok:
            self.staged_changed.emit()
        else:
            logger.error(f"[git-panel] unstage failed: {self._info['path']}: {res.error_message}")

    def _on_discard(self):
        path = self._info["path"]
        st = self._info["status"]
        message = (f"删除未跟踪文件 {path}？此操作不可恢复。" if st == "??" else
                   f"将 {path} 恢复为暂存区的版本？此文件未暂存的更改将丢失。")
        if not _confirm_ask("撤销更改", message, self):
            return
        repo = self._get_repo_path()
        if not repo:
            return
        g = GitRepo(repo)
        # 未跟踪文件用 git clean，已跟踪文件用 git checkout
        if st == "??":
            fn = lambda: g.clean_untracked([path])
        else:
            fn = lambda: g.checkout_discard([path])
        self._run_row_async(fn, self._on_discard_done)

    def _on_discard_done(self, res: GitResult):
        path = self._info["path"]
        st = self._info["status"]
        if res.ok:
            self.staged_changed.emit()
        else:
            logger.error(f"[git-panel] discard failed: {path} (status={st}): {res.error_message}")

    def _run_row_async(self, fn, on_done):
        """在后台线程执行行级 git 操作，不阻塞主线程"""
        # 防抖：已有操作进行中则忽略重复触发
        if getattr(self, "_row_thread", None) is not None and self._row_thread.isRunning():
            logger.warning("[git-panel] 行操作进行中，忽略重复触发")
            return
        self._cleanup_row_thread()

        def _safe_done(result):
            # 行控件可能已删除（deleteLater 或 C++ 侧销毁），保护回调
            if getattr(self, "_cleaning_up", False):
                return
            try:
                on_done(result)
            except RuntimeError:
                logger.warning("[git-panel] 行控件已销毁，忽略异步回调")

        w = _Worker(fn)
        t = QThread(self)
        w.moveToThread(t)
        t.started.connect(w.run)
        w.finished.connect(_safe_done)
        w.error.connect(lambda err: logger.error(f"[git-panel] 行操作失败: {err}"))
        w.finished.connect(t.quit)
        w.error.connect(t.quit)
        w.finished.connect(w.deleteLater)
        w.error.connect(w.deleteLater)
        t.finished.connect(t.deleteLater)
        # 保存引用防止 _Worker 被 GC（无 parent，仅靠局部变量会被立即回收）
        self._row_worker = w
        self._row_thread = t
        t.start()

    def _cleanup_row_thread(self):
        """清理行级线程引用（非阻塞，线程结束后由 finished 链自行销毁）"""
        if getattr(self, "_row_thread", None) is not None:
            try:
                self._row_thread.quit()
                self._row_thread.wait(0)
            except RuntimeError:
                pass
            self._row_thread = None
        self._row_worker = None

    def deleteLater(self):
        self._cleaning_up = True
        self._cleanup_row_thread()
        super().deleteLater()

    # ── 冲突解决 ──

    def _is_conflict(self) -> bool:
        return self._info.get("status", "") in _CONFLICT_STATUS

    def _on_conflict_menu(self):
        """「解决冲突」按钮：弹出操作菜单"""
        menu = self._build_conflict_menu()
        if menu:
            menu.exec(self.cursor().pos())

    def _build_conflict_menu(self) -> Optional[RoundMenu]:
        menu = RoundMenu(parent=self)

        def _act(text: str, handler) -> Action:
            a = Action(text)
            a.triggered.connect(handler)
            return a

        menu.addAction(_act("使用 ours（当前分支）", lambda: self._run_conflict_op("ours")))
        menu.addAction(_act("使用 theirs（合并来源）", lambda: self._run_conflict_op("theirs")))
        menu.addSeparator()
        menu.addAction(_act("标记为已解决", self._on_mark_resolved))
        menu.addAction(_act("打开文件", self._open_file))
        return menu

    def _run_conflict_op(self, side: str):
        repo = self._get_repo_path()
        path = self._info["path"]
        if not repo:
            return
        g = GitRepo(repo)
        fn = (lambda: g.checkout_ours(path)) if side == "ours" else (lambda: g.checkout_theirs(path))
        self._run_row_async(fn, self._on_conflict_done)

    def _on_conflict_done(self, res: GitResult):
        path = self._info["path"]
        if res.ok:
            self.staged_changed.emit()
        else:
            logger.error(f"[git-panel] 冲突解决失败: {path}: {res.error_message}")

    def _on_mark_resolved(self):
        repo = self._get_repo_path()
        if not repo:
            return
        self._run_row_async(
            lambda: GitRepo(repo).stage_paths([self._info["path"]]),
            self._on_conflict_done,
        )

    def _open_file(self):
        repo = self._get_repo_path()
        path = self._info["path"]
        if not repo:
            return
        full = os.path.join(repo, path)
        if not os.path.isfile(full):
            return
        try:
            try:
                from app.plugins.sdk import caps_for
                api = caps_for("file.open", plugin="git-panel", surface="ui")
                if api and api["open"](full, fallback=False):
                    return
            except Exception as err:
                logger.debug(f"[git-panel] 宿主文件预览不可用: {err}")
            if sys.platform.startswith("win") and os.path.splitext(full)[1].lower() not in {
                ".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".ico", ".pdf",
            }:
                subprocess.Popen(["notepad.exe", full])
            elif sys.platform.startswith("win"):
                os.startfile(full)  # noqa: S606
            elif sys.platform == "darwin":
                subprocess.Popen(["open", full])
            else:
                subprocess.Popen(["xdg-open", full])
        except OSError as e:
            logger.error(f"[git-panel] 打开文件失败: {e}")

    # ── 右键菜单 ──

    def contextMenuEvent(self, event):
        menu = self._build_context_menu()
        if menu:
            menu.exec(event.globalPos())

    def _build_context_menu(self) -> Optional[RoundMenu]:
        menu = RoundMenu(parent=self)
        st = self._info["status"]

        def _act(text: str, handler) -> Action:
            a = Action(text)
            a.triggered.connect(handler)
            return a

        if self._is_conflict():
            menu.addAction(_act("使用 ours（当前分支）", lambda: self._run_conflict_op("ours")))
            menu.addAction(_act("使用 theirs（合并来源）", lambda: self._run_conflict_op("theirs")))
            menu.addSeparator()
            menu.addAction(_act("标记为已解决", self._on_mark_resolved))
            menu.addAction(_act("打开文件", self._open_file))
        else:
            if self._info["staged"]:
                menu.addAction(_act("取消暂存", self._on_unstage))
            else:
                menu.addAction(_act("暂存此文件", self._on_stage))
            if not self._info["staged"]:
                menu.addSeparator()
                label = "放弃未跟踪文件" if st == "??" else "放弃修改"
                menu.addAction(_act(label, self._on_discard))

        menu.addSeparator()
        menu.addAction(_act("复制相对路径", self._copy_path))
        menu.addAction(_act("添加到 .gitignore", self._add_to_gitignore))
        menu.addAction(_act("在文件管理器中显示", self._reveal_in_file_manager))
        return menu

    def _copy_path(self):
        from PyQt5.QtWidgets import QApplication

        QApplication.clipboard().setText(self._info["path"])

    def _add_to_gitignore(self):
        repo = self._get_repo_path()
        path = self._info["path"]
        if not repo:
            return
        gi_path = os.path.join(repo, ".gitignore")
        # 目录条目追加 /（gitignore 目录匹配约定）
        entry = path
        if os.path.isdir(os.path.join(repo, path)):
            entry = path.rstrip("/") + "/"
        if os.path.exists(gi_path) and not os.access(gi_path, os.W_OK):
            logger.error(f"[git-panel] .gitignore 无写权限: {gi_path}")
            return
        try:
            existing = ""
            if os.path.exists(gi_path):
                with open(gi_path, "r", encoding="utf-8") as f:
                    existing = f.read()
            lines = existing.splitlines()
            if entry in lines:
                return  # 已存在，去重
            with open(gi_path, "a", encoding="utf-8") as f:
                if existing and not existing.endswith("\n"):
                    f.write("\n")
                f.write(entry + "\n")
            self.staged_changed.emit()  # .gitignore 变化 → 刷新
        except OSError as e:
            logger.error(f"[git-panel] 写入 .gitignore 失败: {e}")

    def _reveal_in_file_manager(self):
        repo = self._get_repo_path()
        path = self._info["path"]
        if not repo:
            return
        full = os.path.join(repo, path)
        try:
            if sys.platform.startswith("win"):
                subprocess.Popen(["explorer", "/select,", full])
            elif sys.platform == "darwin":
                subprocess.Popen(["open", "-R", full])
            else:
                subprocess.Popen(["xdg-open", os.path.dirname(full)])
        except OSError as e:
            logger.error(f"[git-panel] 打开文件管理器失败: {e}")


# ========================================================================
# 5. Diff 预览对话框
# ========================================================================


def _card_bg_rgba() -> str:
    """弹窗卡片不透明背景色（取自 fallback 主题色）"""
    bg = _fallback_colors().get("card_bg", "rgba(33,33,38,240)")
    if isinstance(bg, str):
        return bg
    return f"rgba({bg.red()}, {bg.green()}, {bg.blue()}, {bg.alpha()})"


# MaskDialogBase 要求 parent 非 None（其 __init__ 里取 parent.width()）；
# 无有效父窗口时兜底到常驻隐藏 QWidget，保证离屏测试/无窗口场景可用。
# 惰性创建：模块导入时机可能早于 QApplication 实例化（QWidget 无 app 会崩）。
_DIALOG_PARENT_BACKUP = None  # type: Optional[QWidget]


def _get_dialog_parent_backup() -> QWidget:
    global _DIALOG_PARENT_BACKUP
    if _DIALOG_PARENT_BACKUP is None:
        _DIALOG_PARENT_BACKUP = QWidget()
    return _DIALOG_PARENT_BACKUP


def _dialog_parent(parent) -> QWidget:
    """返回对话框挂载父窗口：优先 Tab 管理器单例，其次调用方顶层窗口。

    宿主环境挂到 TabManagerWindow 可让遮罩铺满主窗口而非仅卡片区域；
    插件无宿主（测试/独立运行）时依次回退：调用方顶层窗口 > 活动窗口 > 兜底。
    """
    try:
        from app.widgets.tab_manager_window import TabManagerWindow

        win = TabManagerWindow.get_instance()
        if win is not None:
            return win
    except Exception:
        pass
    if parent is not None:
        top = parent.window()
        if top is not None:
            return top
    from PyQt5.QtWidgets import QApplication

    app = QApplication.instance()
    if app is not None and app.activeWindow() is not None:
        return app.activeWindow()
    return _get_dialog_parent_backup()


class _PreviewDialog(MaskDialogBase):
    def done(self, result):
        # 直接结束模态循环，快速关闭时淡入动画不会覆盖关闭动画的完成信号。
        QDialog.done(self, result)


class _DiffDialog(_PreviewDialog):
    """Diff 预览对话框（宿主 MaskDialogBase 风格）"""

    hunk_requested = pyqtSignal(str)

    def __init__(self, repo_path: str, file_path: str, staged: bool,
                 status: str = "", parent=None, ff: str = "", fs: int = 0, original: str = ""):
        super().__init__(_dialog_parent(parent))
        self._repo_path = repo_path
        self._file_path = file_path
        self._staged = staged
        self._original_path = original
        self._diff_text = ""
        self._status = status  # git 状态码（"??" 未跟踪等），决定 diff 获取方式
        self._ff = ff
        self._fs = fs
        self.setShadowEffect(60, (0, 10), QColor(0, 0, 0, 100))
        self.setClosableOnMaskClicked(True)
        self.setDraggable(True)
        self.setMaskColor(QColor(0, 0, 0, 180))
        self._setup_ui()
        qconfig.themeChangedFinished.connect(self._on_theme_changed)
        self._load_diff()

    def _on_theme_changed(self):
        if not self.isVisible():
            return
        self._apply_theme()
        self._render_diff()

    def _apply_theme(self):
        dark = isDarkTheme()
        bg = "#252526" if dark else "#f3f3f3"
        editor_bg = "#1e1e1e" if dark else "#ffffff"
        fg = "#d4d4d4" if dark else "#333333"
        border = "#414141" if dark else "#d4d4d4"
        self.widget.setStyleSheet(
            f"#diffWidget {{ background: {bg}; border: 1px solid {border}; border-radius: 8px; }}"
        )
        self._split_diff.setStyleSheet(
            f"QToolButton {{ color: {fg}; background: transparent; border: 1px solid {border}; "
            "border-radius: 3px; padding: 3px 8px; }"
            f"QToolButton:checked {{ background: {'#343f4b' if dark else '#e2edf8'}; }}"
        )
        if hasattr(self, "_title"):
            self._title.setStyleSheet(
                f"background: transparent; color: {fg}; font-family: '{self._ff or 'Segoe UI'}'; "
                f"font-size: {max(self._fs - 1, 13)}px; font-weight: 600;"
            )
        if hasattr(self, "_hunks"):
            self._hunks.setStyleSheet(
                f"QComboBox {{ color: {fg}; background: {editor_bg}; border: 1px solid {border}; "
                "border-radius: 3px; padding: 3px 8px; }"
                f"QComboBox QAbstractItemView {{ color: {fg}; background: {editor_bg}; }}"
            )
            self._hunk_button.setStyleSheet(
                f"QPushButton {{ color: {fg}; background: {'#343f4b' if dark else '#e2edf8'}; "
                f"border: 1px solid {border}; border-radius: 3px; padding: 3px 10px; }}"
            )
        self._diff_area.setStyleSheet(
            f"QTextEdit {{ background: {editor_bg}; border: 1px solid {border}; border-radius: 3px; "
            f"padding: 2px; font-family: Consolas, monospace; color: {fg}; font-size: {max(self._fs - 1, 13)}px; }}"
        )
        bar = self._diff_scroll.vScrollBar
        bar.setStyleSheet(
            f"QScrollBar:vertical {{ width: 8px; background: transparent; }}"
            f"QScrollBar::handle:vertical {{ background: {'rgba(255,255,255,0.25)' if dark else 'rgba(0,0,0,0.22)'}; border-radius: 4px; min-height: 28px; }}"
            "QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }"
        )

    def _setup_ui(self):
        self.widget.setObjectName("diffWidget")
        dark = isDarkTheme()
        fg = "#d4d4d4" if dark else "#333333"
        border = "#414141" if dark else "#d4d4d4"
        ly = QVBoxLayout(self.widget)
        ly.setContentsMargins(12, 8, 12, 12)
        ly.setSpacing(6)

        # 头部
        hdr = QWidget(self.widget)
        hdr.setStyleSheet("background: transparent;")
        hl = QHBoxLayout(hdr)
        hl.setContentsMargins(0, 0, 0, 0)

        icon = IconWidget(FluentIcon.DOCUMENT, hdr)
        icon.setFixedSize(16, 16)
        hl.addWidget(icon)
        title = _ElidedLabel(self._file_path, hdr, Qt.ElideLeft)
        self._title = title
        title.setStyleSheet(
            f"background: transparent; color: {fg}; font-family: '{self._ff or 'Segoe UI'}'; "
            f"font-size: {max(self._fs - 1, 13)}px; font-weight: 600;"
        )
        hl.addWidget(title, 1)
        self._split_diff = QToolButton(hdr)
        self._split_diff.setText("并排对比")
        self._split_diff.setCheckable(True)
        self._split_diff.setChecked(True)
        self._split_diff.setStyleSheet(
            f"QToolButton {{ color: {fg}; background: transparent; border: 1px solid {border}; "
            "border-radius: 3px; padding: 3px 8px; }"
            f"QToolButton:checked {{ background: {'#343f4b' if dark else '#e2edf8'}; }}"
        )
        self._split_diff.setToolTip("切换并排与行内差异")
        self._split_diff.toggled.connect(self._render_diff)
        hl.addWidget(self._split_diff)

        # 右上角关闭按钮（叉号）
        close_btn = TransparentToolButton(FluentIcon.CLOSE, hdr)
        close_btn.setFixedSize(22, 22)
        close_btn.setToolTip("关闭")
        close_btn.clicked.connect(self.accept)
        hl.addWidget(close_btn)

        # Diff 内容
        self._diff_area = QTextEdit(self.widget)
        self._diff_area.setReadOnly(True)
        self._diff_scroll = SmoothScrollDelegate(self._diff_area)
        self._apply_theme()
        ly.addWidget(hdr)
        self._hunk_tools = QWidget(self.widget)
        hunk_row = QHBoxLayout(self._hunk_tools)
        hunk_row.setContentsMargins(0, 0, 0, 0)
        self._hunks = QComboBox(self._hunk_tools)
        self._hunks.currentIndexChanged.connect(self._locate_hunk)
        self._hunks.setAccessibleName("选择改动块")
        self._hunks.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self._hunks.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        hunk_row.addWidget(self._hunks)
        hunk_row.addStretch()
        hunk_button = QPushButton("取消暂存此块" if self._staged else "暂存此块", self._hunk_tools)
        self._hunk_button = hunk_button
        hunk_button.clicked.connect(self._apply_selected_hunk)
        hunk_row.addWidget(hunk_button)
        self._hunk_tools.hide()
        ly.addWidget(self._hunk_tools)
        ly.addWidget(self._diff_area, 1)
        self._apply_theme()

        self.widget.setFixedSize(960, 600)
        self._center_widget()

    def _center_widget(self):
        """让 widget 在 dialog 中保持居中"""
        self.widget.setFixedSize(max(1, min(960, self.width() - 16)),
                                 max(1, min(600, self.height() - 16)))
        x = max(0, (self.width() - self.widget.width()) // 2)
        y = max(0, (self.height() - self.widget.height()) // 2)
        self.widget.move(x, y)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._center_widget()

    def _load_diff(self):
        """异步加载 diff，避免大文件 diff 阻塞主线程"""
        self._diff_area.setPlainText("加载中…")
        repo, path, staged, status = GitRepo(self._repo_path), self._file_path, self._staged, self._status
        runner = TaskRunner()
        self.destroyed.connect(runner.dispose)
        self._diff_runner = runner
        original = self._original_path
        runner.submit(lambda: _DiffDialog._fetch_diff(repo, path, staged, status, original),
                      self._on_diff_loaded, self._on_diff_error)

    @staticmethod
    def _fetch_diff(g, path, staged, status, original) -> str:
        # 未跟踪文件（??）：git diff 不显示未跟踪内容，直接读文件构造全新增 diff
        if status == "??":
            content = g.file_content(path)
            if not content:
                return ""
            body = content.rstrip("\n").splitlines()
            lines = ["--- /dev/null", f"+++ b/{path}"]
            lines.append(f"@@ -0,0 +1,{len(body)} @@")
            lines.extend(f"+{ln}" for ln in body)
            return "\n".join(lines)
        return g.diff(path, staged, original)

    def _on_diff_loaded(self, stdout: str):
        self._diff_text = stdout
        if self._status == "M":
            for number, (label, patch) in enumerate(file_hunks(stdout), start=1):
                self._hunks.addItem(f"第 {number} 块  {hunk_caption(label)}", userData=patch)
            self._hunk_tools.setVisible(self._hunks.count() > 0)
        self._split_diff.setEnabled(bool(stdout))
        if stdout.count("\n") > 1500:
            self._split_diff.setChecked(False)
        self._render_diff()

    def _locate_hunk(self):
        label = self._hunks.currentText().partition("  ")[2]
        if label:
            if not self._split_diff.isChecked():
                label = file_hunks(self._hunks.currentData())[0][0]
            cursor = self._diff_area.document().find(label)
            if not cursor.isNull():
                cursor.setPosition(cursor.selectionStart())
                self._diff_area.setTextCursor(cursor)
                self._diff_area.ensureCursorVisible()

    def _apply_selected_hunk(self):
        patch = self._hunks.currentData()
        if patch:
            self.hunk_requested.emit(patch)
            self.accept()

    def _render_diff(self):
        stdout = self._diff_text
        if not stdout:
            self._diff_area.setPlainText("(空文件)" if self._status == "??" else "(无差异)")
            return
        if self._split_diff.isChecked():
            left, right = ("HEAD", "暂存区") if self._staged else ("暂存区", "工作区")
            char_width = self._diff_area.fontMetrics().horizontalAdvance("0")
            visible_diff = stdout if self._status == "??" else diff_body(stdout)
            self._diff_area.setHtml(render_split_diff(visible_diff, left, right, isDarkTheme(), char_width))
            if self._hunks.currentIndex() > 0:
                self._locate_hunk()
            return
        try:
            # 词级高亮渲染（difflib.SequenceMatcher）
            colored = render_diff_html(
                diff_body(stdout),
                base_color=_text_color(),
                secondary_color=_text_color(secondary=True),
                dark=isDarkTheme(),
            )
            self._diff_area.setHtml(colored)
            if self._hunks.currentIndex() > 0:
                self._locate_hunk()
        except Exception as e:
            self._diff_area.setPlainText(f"加载 diff 失败: {e}")

    def _on_diff_error(self, err: str):
        self._diff_area.setPlainText(f"加载 diff 失败: {err}")


# ========================================================================
# 5.5 确认弹窗（Fluent 风格，替代 QMessageBox）
# ========================================================================


def _dialog_font(parent) -> tuple:
    """从调用方（卡片）取系统字体家族与弹窗字号（px），兜底微软雅黑 13"""
    ff = getattr(parent, "_cached_ff", "") or "Microsoft YaHei"
    try:
        fs = int(getattr(parent, "_cached_fs", 14) or 14)
    except (TypeError, ValueError):
        fs = 14
    return ff, max(11, fs - 1)


class _ConfirmDialog(MaskDialogBase):
    """Fluent 风格确认弹窗（宿主 MaskDialogBase 风格）"""

    def __init__(self, title: str, message: str, parent=None):
        super().__init__(_dialog_parent(parent))
        self._confirmed = False
        self._caller = parent
        if parent is not None:  # 继承调用方（卡片）的系统字体与字号
            try:
                self.setFont(parent.font())
            except RuntimeError:
                pass
        self.setShadowEffect(60, (0, 10), QColor(0, 0, 0, 100))
        self.setClosableOnMaskClicked(True)
        self.setDraggable(True)
        self.setMaskColor(QColor(0, 0, 0, 180))
        self._setup_ui(title, message)

    def _setup_ui(self, title: str, message: str):
        colors = _fallback_colors()
        bg = colors.get("card_bg", "rgba(33,33,38,240)")
        if isinstance(bg, str):
            bg_rgba = bg
        else:
            bg_rgba = f"rgba({bg.red()}, {bg.green()}, {bg.blue()}, {bg.alpha()})"
        tc = colors.get("text_primary", _text_color())
        tcs = colors.get("text_secondary", _text_color(secondary=True))
        border = colors.get("border", "rgba(128,128,128,0.15)")
        ff, fpx = _dialog_font(self._caller)
        self.widget.setObjectName("confirmWidget")
        self.widget.setStyleSheet(f"""
            #confirmWidget {{
                background: {bg_rgba};
                border: 1px solid {border};
                border-radius: 12px;
            }}
        """)

        cl = QVBoxLayout(self.widget)
        cl.setContentsMargins(24, 20, 24, 16)
        cl.setSpacing(12)

        # 标题
        title_lb = QLabel(title, self.widget)
        title_lb.setStyleSheet(
            f"color: {tc}; font-family: '{ff}'; font-size: {fpx + 2}px; font-weight: 600; background: transparent;"
        )
        cl.addWidget(title_lb)

        # 消息
        msg_lb = QLabel(message, self.widget)
        msg_lb.setWordWrap(True)
        msg_lb.setStyleSheet(
            f"color: {tcs}; font-family: '{ff}'; font-size: {fpx}px; background: transparent;"
        )
        cl.addWidget(msg_lb, 1)

        # 按钮行
        btn_row = QHBoxLayout()
        btn_row.addStretch(1)

        cancel_btn = QPushButton("取消", self.widget)
        cancel_btn.setFixedSize(80, 32)
        cancel_btn.setStyleSheet(
            f"QPushButton {{ background: rgba(128,128,128,0.12); border: none; border-radius: 6px; "
            f"color: {tc}; font-family: '{ff}'; font-size: {fpx}px; }}"
            "QPushButton:hover { background: rgba(128,128,128,0.22); }"
        )
        cancel_btn.clicked.connect(self.reject)
        btn_row.addWidget(cancel_btn)

        confirm_btn = QPushButton("确定", self.widget)
        confirm_btn.setFixedSize(80, 32)
        confirm_btn.setStyleSheet(
            "QPushButton { background: rgba(98,160,234,0.2); border: none; border-radius: 6px; "
            f"color: #62a0ea; font-family: '{ff}'; font-size: {fpx}px; font-weight: 600; }}"
            "QPushButton:hover { background: rgba(98,160,234,0.35); }"
        )
        confirm_btn.clicked.connect(self._on_confirm)
        btn_row.addWidget(confirm_btn)

        cl.addLayout(btn_row)

        self.widget.setFixedSize(360, 180)
        self._center_widget()

    def _center_widget(self):
        """让 widget 在 dialog 中保持居中"""
        x = max(0, (self.width() - self.widget.width()) // 2)
        y = max(0, (self.height() - self.widget.height()) // 2)
        self.widget.move(x, y)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._center_widget()

    def _on_confirm(self):
        self._confirmed = True
        self.accept()

    @staticmethod
    def ask(title: str, message: str, parent=None) -> bool:
        dlg = _ConfirmDialog(title, message, parent)
        dlg.exec_()
        return dlg._confirmed


# ========================================================================
# 5.6 统一弹窗入口（宿主优先，插件闭包回退）
# ========================================================================

# git-panel 自身保持可独立运行（无宿主时用本地 _ConfirmDialog/_InputDialog）；
# 宿主环境则直接复用系统 MaskDialogBase 组件（Colors 主题一致）


class _InputDialog(MaskDialogBase):
    """单输入弹窗（无宿主时的本地回退，样式与宿主 SingleInputDialog 一致）"""

    DEFAULT_WIDTH = 420
    DEFAULT_HEIGHT = 180

    def __init__(self, title: str, hint: str = "", confirm_text: str = "确认",
                 cancel_text: str = "取消", parent=None):
        super().__init__(_dialog_parent(parent))
        self._hint = hint
        self._caller = parent
        if parent is not None:  # 继承调用方（卡片）的系统字体与字号
            try:
                self.setFont(parent.font())
            except RuntimeError:
                pass
        self.setShadowEffect(60, (0, 10), QColor(0, 0, 0, 100))
        self.setClosableOnMaskClicked(True)
        self.setDraggable(True)
        self.setMaskColor(QColor(0, 0, 0, 180))
        self._setup_ui(title, confirm_text, cancel_text)

    def _setup_ui(self, title, confirm_text, cancel_text):
        colors = _fallback_colors()
        bg = colors.get("card_bg", "rgba(33,33,38,240)")
        if isinstance(bg, str):
            bg_rgba = bg
        else:
            bg_rgba = f"rgba({bg.red()}, {bg.green()}, {bg.blue()}, {bg.alpha()})"
        tc = colors.get("text_primary", _text_color())
        tcs = colors.get("text_secondary", _text_color(secondary=True))
        border = colors.get("border", "rgba(128,128,128,0.15)")
        ff, fpx = _dialog_font(self._caller)

        self.widget.setObjectName("inputWidget")
        self.widget.setStyleSheet(f"""
            #inputWidget {{
                background: {bg_rgba};
                border: 1px solid {border};
                border-radius: 10px;
            }}
        """)
        cl = QVBoxLayout(self.widget)
        cl.setContentsMargins(24, 20, 24, 16)
        cl.setSpacing(10)

        title_lb = QLabel(title, self.widget)
        title_lb.setStyleSheet(
            f"color: {tc}; font-family: '{ff}'; font-size: {fpx + 2}px; font-weight: 600; background: transparent;"
        )
        cl.addWidget(title_lb)

        self._input = QLineEdit(self.widget)
        self._input.setPlaceholderText(self._hint)
        self._input.setStyleSheet(
            f"QLineEdit {{ background: rgba(128,128,128,0.08); border: 1px solid {border}; "
            f"border-radius: 6px; padding: 7px 10px; color: {tc}; font-family: '{ff}'; font-size: {fpx}px; }}"
            "QLineEdit:focus { border-color: #62a0ea; }"
        )
        self._input.returnPressed.connect(self._on_confirm)
        cl.addWidget(self._input)

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        cancel_btn = QPushButton(cancel_text, self.widget)
        cancel_btn.setFixedSize(80, 32)
        cancel_btn.setStyleSheet(
            f"QPushButton {{ background: rgba(128,128,128,0.12); border: none; border-radius: 6px; "
            f"color: {tc}; font-family: '{ff}'; font-size: {fpx}px; }}"
            "QPushButton:hover { background: rgba(128,128,128,0.22); }"
        )
        cancel_btn.clicked.connect(self.reject)
        btn_row.addWidget(cancel_btn)

        confirm_btn = QPushButton(confirm_text, self.widget)
        confirm_btn.setFixedSize(80, 32)
        confirm_btn.setStyleSheet(
            "QPushButton { background: rgba(98,160,234,0.2); border: none; border-radius: 6px; "
            f"color: #62a0ea; font-family: '{ff}'; font-size: {fpx}px; font-weight: 600; }}"
            "QPushButton:hover { background: rgba(98,160,234,0.35); }"
        )
        confirm_btn.clicked.connect(self._on_confirm)
        btn_row.addWidget(confirm_btn)
        cl.addLayout(btn_row)

        self.widget.setFixedSize(self.DEFAULT_WIDTH, self.DEFAULT_HEIGHT)
        self._center_widget()

    def _center_widget(self):
        x = max(0, (self.width() - self.widget.width()) // 2)
        y = max(0, (self.height() - self.widget.height()) // 2)
        self.widget.move(x, y)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._center_widget()

    def _on_confirm(self):
        self.accept()

    def text(self) -> str:
        return self._input.text().strip()


def _confirm_ask(title: str, message: str, parent=None) -> bool:
    """统一确认弹窗：宿主环境用系统 ConfirmDialog，否则本地 _ConfirmDialog"""
    try:
        from app.widgets.common_dialogs import ConfirmDialog
    except Exception:
        return _ConfirmDialog.ask(title, message, parent)
    holder = {"ok": False}

    def _yes():
        holder["ok"] = True

    d = ConfirmDialog(title=title, content=message, confirm_text="确定",
                      cancel_text="取消", parent=_dialog_parent(parent))
    d.confirmed.connect(_yes)
    d.exec_()
    return holder["ok"]


def _input_ask(title: str, hint: str = "", parent=None,
               confirm_text: str = "确认", cancel_text: str = "取消") -> str:
    """单输入弹窗：宿主环境用系统 SingleInputDialog，否则本地 _InputDialog"""
    try:
        from app.widgets.common_dialogs import SingleInputDialog
    except Exception:
        SingleInputDialog = None

    if SingleInputDialog is not None:
        holder = {"text": ""}

        def _got(t: str):
            holder["text"] = t

        d = SingleInputDialog(title=title, hint=hint, confirm_text=confirm_text,
                              cancel_text=cancel_text, parent=_dialog_parent(parent))
        if parent is not None:  # 继承调用方系统字体
            try:
                d.setFont(parent.font())
            except RuntimeError:
                pass
        d.confirmed.connect(_got)
        d.exec_()
        return holder["text"]
    dlg = _InputDialog(title, hint=hint, confirm_text=confirm_text,
                       cancel_text=cancel_text, parent=parent)
    dlg.exec_()
    return dlg.text()


# ========================================================================
# 6. 可折叠区域控件
# ========================================================================


class _PaneHeaderBar(QFrame):
    """分区标题栏：整行可点切换折叠，右侧按钮各自保留原功能

    点击标题文字由 heading 自行处理；点击行内空白/边距落到本控件，
    等价于点 heading。落在子控件（按钮）上的点击已被子控件消费，
    这里再用 childAt 兜住「子控件 ignore 事件」的情况（如禁用按钮）。
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self._heading = None

    def set_heading(self, heading):
        self._heading = heading
        self.setCursor(Qt.PointingHandCursor)

    def mouseReleaseEvent(self, event):
        heading = self._heading
        if (event.button() == Qt.LeftButton and heading is not None
                and self.childAt(event.pos()) is None):
            heading.click()
            event.accept()
            return
        super().mouseReleaseEvent(event)


# ========================================================================
# 7. Stash 行控件
# ========================================================================


class _StashRowWidget(QWidget):
    """单个 stash 条目"""

    action_requested = pyqtSignal(str, str)  # (action, ref)

    def __init__(self, stash_info: dict, parent=None):
        super().__init__(parent)
        self._info = stash_info
        self.setMinimumHeight(28)
        self.setObjectName("StashRow")
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip("双击查看搁置内容")
        self.setStyleSheet(
            "#StashRow { background: transparent; }"
            "#StashRow:hover { background: rgba(128,128,128,0.06); border-radius: 4px; }"
        )
        ly = QHBoxLayout(self)
        ly.setContentsMargins(16, 2, 8, 2)
        ly.setSpacing(6)

        # 图标
        icon = IconWidget(FluentIcon.SAVE, self)
        icon.setFixedSize(16, 16)
        icon.setStyleSheet("background: transparent;")
        ly.addWidget(icon)

        # 描述（双击整行 = 查看内容）
        msg_lb = QLabel(f"{stash_info['ref']}: {stash_info['message']}", self)
        msg_lb.setStyleSheet(
            f"background: transparent; color: {_text_color()}; font-size: 12px;"
        )
        msg_lb.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        msg_lb.setWordWrap(True)
        ly.addWidget(msg_lb)

        # 应用（保留该搁置；双击整行可先查看内容，确认后再应用）
        apply_btn = QPushButton("应用", self)
        apply_btn.setFixedSize(40, 22)
        apply_btn.setToolTip("应用搁置内容到工作区（保留该搁置）")
        apply_btn.setStyleSheet(
            "QPushButton { background: rgba(98,160,234,0.15); border: none; border-radius: 4px; "
            f"color: {_text_color()}; font-size: 11px; padding: 0 4px; }}"
            "QPushButton:hover { background: rgba(98,160,234,0.3); }"
        )
        apply_btn.clicked.connect(lambda: self.action_requested.emit("apply", stash_info["ref"]))
        ly.addWidget(apply_btn)

        # 删除
        del_btn = QPushButton("删除", self)
        del_btn.setFixedSize(40, 22)
        del_btn.setStyleSheet(
            "QPushButton { background: rgba(241,76,76,0.15); border: none; border-radius: 4px; "
            f"color: {_text_color()}; font-size: 11px; padding: 0 4px; }}"
            "QPushButton:hover { background: rgba(241,76,76,0.3); }"
        )
        del_btn.clicked.connect(lambda: self.action_requested.emit("drop", stash_info["ref"]))
        ly.addWidget(del_btn)

    def mouseDoubleClickEvent(self, event):
        """双击整行 = 查看搁置内容"""
        self.action_requested.emit("view", self._info["ref"])
        super().mouseDoubleClickEvent(event)


# ========================================================================
# 8. 分支行控件
# ========================================================================


class _BranchRowWidget(QWidget):
    """单个分支行"""

    switch_requested = pyqtSignal(str)  # branch_name
    delete_requested = pyqtSignal(str)  # branch_name

    def __init__(self, branch_info: dict, parent=None, ff: str = "", fs: int = 0):
        super().__init__(parent)
        self._info = branch_info
        self.setMinimumHeight(28)
        self.setObjectName("BranchRow")
        self.setStyleSheet(
            "#BranchRow { background: transparent; }"
            "#BranchRow:hover { background: rgba(128,128,128,0.06); border-radius: 4px; }"
        )
        ly = QHBoxLayout(self)
        ly.setContentsMargins(16, 2, 8, 2)
        ly.setSpacing(6)

        # 图标（当前分支实心点）
        marker = "●" if branch_info["current"] else "○"
        marker_color = "#50e3c2" if branch_info["current"] else _text_color(secondary=True)
        icon = QLabel(marker, self)
        icon.setFixedWidth(14)
        icon.setProperty("keepColor", True)
        icon.setStyleSheet(f"background: transparent; color: {marker_color}; font-size: 14px;")
        ly.addWidget(icon)

        # 分支名
        text = branch_info["name"]
        if branch_info["current"]:
            text += " (当前)"
        elif branch_info.get("checked_out_elsewhere"):
            text += " (其他工作树)"
        name_lb = QLabel(text, self)
        name_lb.setWordWrap(True)
        name_lb.setProperty("keepColor", True)  # 字号已随系统字体显式指定，避免 retheme 重涂
        if branch_info["current"]:
            name_lb.setStyleSheet(
                f"background: transparent; color: #50e3c2; font-family: '{ff}'; "
                f"font-size: {max(fs - 1, 11)}px; font-weight: 600;"
            )
        else:
            name_lb.setStyleSheet(
                f"background: transparent; color: {_text_color()}; font-family: '{ff}'; "
                f"font-size: {max(fs - 1, 11)}px;"
            )
        name_lb.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        ly.addWidget(name_lb)

        # 切换按钮（非当前分支）
        if not branch_info["current"]:
            occupied = branch_info.get("checked_out_elsewhere", False)
            switch_btn = QPushButton("切换", self)
            switch_btn.setFixedSize(40, 22)
            if occupied:
                # 分支在另一 worktree 检出：git 禁止在此检出，置灰并提示
                switch_btn.setEnabled(False)
                switch_btn.setToolTip("该分支已在其他工作树中检出，无法在此切换")
                switch_btn.setStyleSheet(
                    "QPushButton { background: rgba(128,128,128,0.1); border: none; "
                    f"border-radius: 4px; color: {_text_color(secondary=True)}; font-size: 11px; padding: 0 4px; }}"
                )
            else:
                switch_btn.setStyleSheet(
                    "QPushButton { background: rgba(98,160,234,0.15); border: none; border-radius: 4px; "
                    f"color: {_text_color()}; font-size: 11px; padding: 0 4px; }}"
                    "QPushButton:hover { background: rgba(98,160,234,0.3); }"
                )
                switch_btn.clicked.connect(lambda: self.switch_requested.emit(branch_info["name"]))
            ly.addWidget(switch_btn)

            del_btn = QPushButton("删除", self)
            del_btn.setFixedSize(40, 22)
            if occupied:
                del_btn.setEnabled(False)
                del_btn.setToolTip("该分支已在其他工作树中检出，无法删除")
                del_btn.setStyleSheet(
                    "QPushButton { background: rgba(128,128,128,0.1); border: none; "
                    f"border-radius: 4px; color: {_text_color(secondary=True)}; font-size: 11px; padding: 0 4px; }}"
                )
            else:
                del_btn.setStyleSheet(
                    "QPushButton { background: rgba(241,76,76,0.15); border: none; border-radius: 4px; "
                    f"color: {_text_color()}; font-size: 11px; padding: 0 4px; }}"
                    "QPushButton:hover { background: rgba(241,76,76,0.3); }"
                )
                del_btn.clicked.connect(lambda: self.delete_requested.emit(branch_info["name"]))
            ly.addWidget(del_btn)


# ========================================================================
# 9. 提交历史行控件（graph 视图）
# ========================================================================

_LANE_COLORS = ["#62a0ea", "#50e3c2", "#e2c08d", "#c586c0", "#f14c4c", "#89d185", "#dcb67a", "#4fc1ff"]
_LANE_W = 14   # graph 每条分支列宽（px）
_ROW_H = 22    # 提交行统一行高（px）


def _relative_time(iso: str, now=None) -> str:
    """ISO 时间 → 相对时间；解析失败回退日期部分。7 天内相对，更早显示日期。"""
    try:
        dt = datetime.fromisoformat(iso)
    except (ValueError, TypeError):
        return iso[:10] if iso else ""
    if dt.tzinfo is None:
        now = now or datetime.now()
    else:
        now = now or datetime.now(dt.tzinfo)
    sec = max((now - dt).total_seconds(), 0.0)
    if sec < 60:
        return "刚刚"
    if sec < 3600:
        return f"{int(sec // 60)} 分钟前"
    if sec < 86400:
        return f"{int(sec // 3600)} 小时前"
    if sec < 172800:
        return "昨天"
    if sec < 604800:
        return f"{int(sec // 86400)} 天前"
    if dt.year == now.year:
        return dt.strftime("%m-%d")
    return dt.strftime("%Y-%m-%d")


def _parse_refs(refs: str) -> list:
    """git %D → [(text, kind)]，kind: current / local / remote / tag"""
    out = []
    for part in (refs or "").split(","):
        part = part.strip()
        if not part:
            continue
        if part.startswith("HEAD -> "):
            out.append((part[len("HEAD -> "):], "current"))
        elif part == "HEAD":
            out.append(("HEAD", "current"))
        elif part.startswith("tag: "):
            out.append((part[len("tag: "):], "tag"))
        elif "/" in part:
            out.append((part, "remote"))
        else:
            out.append((part, "local"))
    return out


_BADGE_STYLES = {
    # kind: (bg_rgba, fg)
    "current": ("#58a6ff", "#151515"),
    "local":   ("rgba(80,227,194,0.12)", "#50e3c2"),
    "remote":  ("#b180d7", "#151515"),
    "tag":     ("rgba(226,192,141,0.16)", "#e2c08d"),
    "dim":     (None, None),  # 渲染时用次级文字色
}


def _make_ref_badge(text: str, kind: str, parent) -> QLabel:
    """分支/标签小徽章"""
    bg, fg = _BADGE_STYLES.get(kind, _BADGE_STYLES["local"])
    if bg is None:
        fg = _text_color(secondary=True)
        bg = "rgba(128,128,128,0.20)"
    lb = QLabel(text, parent)
    lb.setToolTip(text)
    lb.setStyleSheet(
        f"background: {bg}; color: {fg}; border-radius: 7px; "
        "font-size: 10px; padding: 1px 6px;"
    )
    return lb


def _compute_lanes(commits: list, branch_name: str = "") -> int:
    """GitGraph 式并行分支列计算，就地附加 _lane/_color/_lane_in/_lane_out/_head/_unpushed。

    槽位模型（关键）：lanes 是**持久槽位**数组，槽位 j 代表一条分支轨道，
    只在没有后续提交认领时才释放为空洞（None）。绝不做「按 hash 去重后压缩
    索引」——那会让同一条分支在相邻两行落到不同 x 坐标，绘制层的分叉/汇合
    判定（靠比较 in/out 的 x 集合）随之把直线误判成分叉。

    处理顺序（拓扑序：父提交必在子提交之后出现）：
    1. 本行提交认领已有槽位（hash 匹配），否则新开槽位并分配颜色
    2. 快照 _lane_in（进线）
    3. mainline（parents[0]）继承本槽位；merge 的其余 parent 各占一个空槽或新槽
    4. 快照 _lane_out（出线）

    未推送判定：从所有 remote 指针出发沿 parents 传播「已推送」标记，
    而非按 index 截断（旧逻辑在无 origin/<branch> 指针时把全部提交标为未推送）。

    返回最大并行列数。
    """
    max_lanes = 1

    # ── 未推送判定：remote 指针 → 沿 parents 传播 ──
    pushed: set = set()
    hash_to_parents = {c["hash"]: (c.get("parents") or []) for c in commits}
    queue = []
    for c in commits:
        for text, kind in _parse_refs(c.get("refs", "")):
            if kind == "remote":
                queue.append(c["hash"])
    while queue:
        h = queue.pop()
        if h in pushed:
            continue
        pushed.add(h)
        queue.extend(hash_to_parents.get(h, []))

    lanes: list = []  # [{"hash": str|None, "color": str}]

    def _alloc_slot(hash_: str, color: str) -> int:
        """优先复用空洞，其次追加新槽"""
        for j, ln in enumerate(lanes):
            if ln["hash"] is None:
                lanes[j] = {"hash": hash_, "color": color}
                return j
        lanes.append({"hash": hash_, "color": color})
        return len(lanes) - 1

    for c in commits:
        c["_unpushed"] = c["hash"] not in pushed
        hash_ = c["hash"]

        # 1. 认领槽位
        idx = next((j for j, ln in enumerate(lanes) if ln["hash"] == hash_), None)
        if idx is None:
            idx = _alloc_slot(hash_, _LANE_COLORS[len(lanes) % len(_LANE_COLORS)])
        color = lanes[idx]["color"]
        c["_lane"] = idx
        c["_color"] = color
        c["_head"] = any(kind == "current" for _, kind in _parse_refs(c.get("refs", "")))

        # 2. 进线快照
        c["_lane_in"] = [(j, ln["color"]) for j, ln in enumerate(lanes)
                         if ln["hash"] is not None]

        # 2.5 释放冗余槽：同一 commit 的出边被本行（idx）消费后，
        # 其余指向它的槽已终结，不清掉会导致幽灵绿线无限延续、
        # 且 lane_out 残留使绘制层「汇合」判定永不触发（分叉起点不显示）。
        for j, ln in enumerate(lanes):
            if j != idx and ln["hash"] == hash_:
                lanes[j] = {"hash": None, "color": ln["color"]}

        # 3. 出边记账：mainline 继承本槽，merge 的其余 parent 各占一槽
        parents = c.get("parents") or []
        lanes[idx] = {"hash": parents[0] if parents else None, "color": color}
        for pr in parents[1:]:
            if any(ln["hash"] == pr for ln in lanes):
                continue  # 已被别的槽位记账，不重复占槽
            _alloc_slot(pr, _LANE_COLORS[len(lanes) % len(_LANE_COLORS)])

        # 4. 出线快照
        c["_lane_out"] = [(j, ln["color"]) for j, ln in enumerate(lanes)
                          if ln["hash"] is not None]
        max_lanes = max(max_lanes, len(c["_lane_in"]), len(c["_lane_out"]), idx + 1)

    return max_lanes


class _GraphColumnWidget(QWidget):
    """提交行左侧 graph 列：圆点 + 分支线。

    跨行连续感由各行自绘拼接：同列竖线贯通中线，
    分叉从圆点斜出、汇合经中线斜入圆点，HEAD 空心高亮。
    """

    def __init__(self, info: dict, lanes: int, parent=None):
        super().__init__(parent)
        self._info = info
        self.setFixedWidth(lanes * _LANE_W)

    def paintEvent(self, event):
        info = self._info
        lane_in = info.get("_lane_in") or []
        lane_out = info.get("_lane_out") or []
        if "_lane" not in info:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        h, mid, w = self.height(), self.height() // 2, _LANE_W
        dot_x = info["_lane"] * w + w // 2
        # lane 0 = 当前分支主线：加粗醒目；其余分支线较细弱化
        in_xs = {j: (j * w + w // 2, cl) for j, cl in lane_in}
        out_xs = {j: (j * w + w // 2, cl) for j, cl in lane_out}

        def _pen(lane: int, color: str) -> QPen:
            return QPen(QColor(color), 2.0 if lane == 0 else 1.3)

        for j, (x, cl) in in_xs.items():
            p.setPen(_pen(j, cl))
            p.drawLine(x, 0, x, mid)
        for j, (x, cl) in out_xs.items():
            p.setPen(_pen(j, cl))
            p.drawLine(x, mid, x, h)
        for j, (x, cl) in in_xs.items():
            if x not in [v[0] for v in out_xs.values()] and x != dot_x:  # 汇合
                p.setPen(_pen(j, cl))
                p.drawLine(x, mid, dot_x, mid)
        for j, (x, cl) in out_xs.items():
            if x not in [v[0] for v in in_xs.values()] and x != dot_x:  # 分叉
                p.setPen(_pen(j, cl))
                p.drawLine(dot_x, mid, x, mid)

        p.setPen(Qt.NoPen)
        if info.get("_head"):
            # 空心圆标记当前检出的提交。
            c = QColor(info["_color"])
            p.setPen(QPen(c, 2))
            p.setBrush(Qt.NoBrush)
            p.drawEllipse(QPointF(dot_x, mid), 5.4, 5.4)
        else:
            p.setBrush(QColor(info["_color"]))
            p.drawEllipse(QPointF(dot_x, mid), 4.5, 4.5)


class _CommitFileRow(QWidget):
    """展开列表中的单文件行：+N −M 路径（路径可省略），点击查看该文件 diff"""

    clicked = pyqtSignal(str)  # path

    def __init__(self, hash_: str, f: dict, parent=None, theme: dict = None):
        super().__init__(parent)
        self._hash = hash_
        self._path = f["path"]
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip(f"查看 {f['path']} 的 diff")
        self.setObjectName("CommitFileRow")

        t = theme or {}
        ff = t.get("ff", "")
        fs = int(t.get("fs", 14) or 14)
        tc = t.get("tc") or _text_color()
        tcs = t.get("tcs") or _text_color(secondary=True)
        add_c = t.get("add") or _fallback_semantic("add")
        del_c = t.get("del") or _fallback_semantic("del")
        hover = t.get("hover") or _fallback_semantic("hover")
        font_part = f"font-family: '{ff}'; font-size: {max(fs - 1, 11)}px;" if ff else ""
        self.setStyleSheet(
            "#CommitFileRow { background: transparent; border-radius: 4px; "
            f"color: {tc}; {font_part} padding: 2px 8px; }} "
            f"#CommitFileRow:hover {{ background: {hover}; }}"
        )

        ly = QHBoxLayout(self)
        ly.setContentsMargins(0, 0, 0, 0)
        ly.setSpacing(6)

        # +N −M 统计（bin 文件无增删行数）
        stat_lb = QLabel(self)
        if f["add"] == 0 and f["del"] == 0:
            stat_lb.setText("bin")
        else:
            stat_lb.setTextFormat(Qt.RichText)
            stat_lb.setText(
                f"<span style='color:{add_c}'>+{f['add']}</span> "
                f"<span style='color:{del_c}'>−{f['del']}</span>"
            )
        # bin 场景无 span 着色，需显式次要色否则继承默认黑（深色主题不可见）
        stat_lb.setProperty("keepColor", True)
        stat_lb.setStyleSheet(f"background: transparent; color: {tcs}; {font_part}")
        ly.addWidget(stat_lb)

        # 文件路径（可省略 label：超长中间省略，tooltip 完整路径）
        path_lb = _ElidedLabel(f["path"], self)
        path_lb.setProperty("keepColor", True)  # 字号已随系统字体显式指定，避免 retheme 重涂
        path_lb.setStyleSheet(
            f"background: transparent; color: {tc}; {font_part}"
        )
        path_lb.setAlignment(Qt.AlignVCenter | Qt.AlignLeft)
        ly.addWidget(path_lb, 1)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.clicked.emit(self._path)
        super().mousePressEvent(event)


class _CommitFilesWidget(QWidget):
    """提交行展开的文件列表（最多显示 20 个）；左侧延续 graph 竖线保持连续"""

    file_requested = pyqtSignal(str, str)  # (hash, path)

    def paintEvent(self, event):
        # 浅底圆角 + 延续主行 graph 竖线（当前 commit 出线的所有列），展开区不断线
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(self._panel_color)
        p.drawRoundedRect(self.rect(), 6, 6)
        lane_out = self._info.get("_lane_out") or []
        h = self.height()
        for j, cl in lane_out:
            p.setPen(QPen(QColor(cl), 1.5))
            x = j * _LANE_W + _LANE_W // 2
            p.drawLine(x, 0, x, h)

    def __init__(self, info: dict, parent=None, theme: dict = None):
        super().__init__(parent)
        self._info = info
        t = theme or {}
        ff = t.get("ff", "")
        fs = int(t.get("fs", 14) or 14)
        tc = t.get("tc") or _text_color()
        tcs = t.get("tcs") or _text_color(secondary=True)
        # 展开区底色随主题（card_bg_dim / 明暗二分），解析 rgba() 串后再入 QPainter
        self._panel_color = _css_color_to_qcolor(
            t.get("panel") or _fallback_semantic("panel")
        )
        ly = QVBoxLayout(self)
        ly.setContentsMargins(20, 4, 12, 6)
        ly.setSpacing(0)
        files = info.get("stat_files") or []
        if not files:
            empty = QLabel("（无文件变更 / merge commit）", self)
            empty.setProperty("keepColor", True)  # 字号已随系统字体显式指定，避免 retheme 重涂
            empty.setStyleSheet(
                f"color: {tcs}; font-family: '{ff}'; "
                f"font-size: {max(fs - 2, 10)}px; padding: 2px 6px;"
            )
            ly.addWidget(empty)
            return
        for f in files[:20]:
            row = _CommitFileRow(info["hash"], f, self, theme=t)
            row.clicked.connect(lambda p, h=info["hash"]: self.file_requested.emit(h, p))
            ly.addWidget(row)
        if len(files) > 20:
            more = QLabel(f"… 其余 {len(files) - 20} 个文件（双击行查看完整 diff）", self)
            more.setProperty("keepColor", True)  # 字号已随系统字体显式指定，避免 retheme 重涂
            more.setStyleSheet(
                f"color: {tcs}; font-family: '{ff}'; "
                f"font-size: {max(fs - 2, 10)}px; padding: 2px 6px;"
            )
            ly.addWidget(more)


class _CommitRowWidget(QWidget):
    """单个提交行（graph 视图）：悬停详情卡 tooltip，单击展开文件列表，双击完整 diff"""

    expand_toggled = pyqtSignal(object)  # self
    detail_requested = pyqtSignal(str)   # hash（双击，保留）
    commit_action = pyqtSignal(str, str)  # (action, hash) 右键菜单动作

    def __init__(self, commit_info: dict, graph_lanes: int = 2, parent=None,
                 theme: dict = None):
        super().__init__(parent)
        self._info = commit_info
        self._files_widget = None
        self.setObjectName("CommitRow")
        self.setCursor(Qt.PointingHandCursor)

        t = theme or {}
        ff = t.get("ff", "")
        fs = int(t.get("fs", 14) or 14)
        tc = t.get("tc") or _text_color()
        tcs = t.get("tcs") or _text_color(secondary=True)
        hover = t.get("hover") or _fallback_semantic("hover")

        outer = QVBoxLayout(self)
        outer.setContentsMargins(8, 0, 8, 0)
        outer.setSpacing(0)

        # 主行（固定 22px；hover 高亮与点击/双击都挂在它身上）
        self._main = QWidget(self)
        self._main.setObjectName("CommitRowMain")
        self._main.setFixedHeight(_ROW_H)
        self._main.setCursor(Qt.PointingHandCursor)
        self._main.setToolTip(self._build_tooltip())
        self._main.setStyleSheet(
            "#CommitRowMain { background: transparent; }"
            f"#CommitRowMain:hover {{ background: {hover}; border-radius: 4px; }}"
        )
        self._main.mousePressEvent = self._on_main_press
        self._main.mouseDoubleClickEvent = self._on_main_double
        outer.addWidget(self._main)

        ly = QHBoxLayout(self._main)
        ly.setContentsMargins(0, 0, 0, 0)
        ly.setSpacing(6)

        # graph 列（圆点 + 分支线）
        ly.addWidget(_GraphColumnWidget(commit_info, max(1, graph_lanes), self._main))

        # 提交信息（尾部省略：窄空间下中间省略的头尾拼接观感差；tooltip 由主程序自绘气泡体系接管）
        subject_lb = _ElidedLabel(
            commit_info["subject"], self._main, elide_mode=Qt.ElideRight
        )
        subject_lb.setProperty("keepColor", True)  # 字号已随系统字体显式指定，避免 retheme 重涂
        subject_lb.setStyleSheet(
            f"background: transparent; color: {tc}; font-family: '{ff}'; "
            f"font-size: {max(fs - 2, 11)}px;"
        )
        ly.addWidget(subject_lb, 1)
        author = _ElidedLabel(commit_info.get("author", ""), self._main, elide_mode=Qt.ElideRight)
        author.setProperty("keepColor", True)
        author.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Preferred)
        author.setMaximumWidth(62)
        author.setStyleSheet(f"color: {tcs}; font-size: {max(fs - 3, 10)}px;")
        ly.addWidget(author)
        refs = _parse_refs(commit_info.get("refs", ""))
        for text, kind in refs[:2]:
            badge = _make_ref_badge(text, kind, self._main)
            badge.setMaximumWidth(84)
            badge.setProperty("keepColor", True)
            ly.addWidget(badge)

        # 主程序对 QWidget.setToolTip 有全局自绘气泡接管（simple_hover_tooltip）。
        # HoverEnter 会沿 hover 链同时到达壳与所有子控件，每层各设文本会叠出
        # 多个同内容气泡——因此气泡只挂壳一层，子控件显式清空（空文本不弹）。
        tip = self._build_tooltip()
        self.setToolTip(tip)
        self._main.setToolTip("")
        for child in self._main.findChildren(QWidget):
            child.setToolTip("")

    def _build_tooltip(self) -> str:
        """VSCode 式悬停详情卡（纯文本多行：QToolTip 对富文本解析不可靠）"""
        info = self._info
        when_rel = _relative_time(info.get("date_iso", "")) or info["date"]
        stat = info.get("stat_files") or []
        lines = [
            info["subject"],
            f"{info['hash']}  {info.get('refs', '')}".strip(),
            f"{info.get('author', '')} · {when_rel}（{info.get('date_iso') or info['date']}）",
        ]
        if stat:
            lines.append(
                f"{len(stat)} files changed, +{info.get('stat_add', 0)} −{info.get('stat_del', 0)}"
            )
        else:
            lines.append("无文件变更（merge）")
        lines.append("单击展开文件列表 · 双击完整 diff")
        return "\n".join(lines)

    def info(self) -> dict:
        return self._info

    def is_expanded(self) -> bool:
        return self._files_widget is not None

    def expand(self, widget: QWidget) -> None:
        self._files_widget = widget
        self.layout().addWidget(widget)

    def collapse(self) -> None:
        if self._files_widget is not None:
            self._files_widget.deleteLater()
            self._files_widget = None

    def _on_main_press(self, event):
        if event.button() == Qt.LeftButton:
            self.expand_toggled.emit(self)
        elif event.button() == Qt.RightButton:
            self._show_context_menu(event.globalPos())
        QWidget.mousePressEvent(self._main, event)

    def _show_context_menu(self, global_pos):
        """提交历史右键菜单（VSCode 风格：复制/检出/还原/重置）"""
        from PyQt5.QtWidgets import QApplication

        info = self._info
        h = info["hash"]

        def _act(text, handler):
            a = Action(text)
            a.triggered.connect(handler)
            return a

        menu = RoundMenu(parent=self)
        menu.addAction(_act("复制提交哈希", lambda: QApplication.clipboard().setText(h)))
        menu.addAction(_act("复制提交描述", lambda: QApplication.clipboard().setText(info["subject"])))
        menu.addSeparator()
        menu.addAction(_act("检出此提交", lambda: self.commit_action.emit("checkout", h)))
        menu.addAction(_act("还原此提交", lambda: self.commit_action.emit("revert", h)))
        reset_menu = RoundMenu("重置分支到此提交", menu)
        for label, mode in (
            ("Soft（改动保留在暂存区）", "soft"),
            ("Mixed（改动保留在工作区）", "mixed"),
            ("Hard（丢弃后续全部改动）", "hard"),
        ):
            reset_menu.addAction(
                _act(label, lambda checked=False, m=mode: self.commit_action.emit(f"reset:{m}", h))
            )
        menu.addMenu(reset_menu)
        menu.exec(global_pos)

    def _on_main_double(self, event):
        self.detail_requested.emit(self._info["hash"])
        QWidget.mouseDoubleClickEvent(self._main, event)


# ========================================================================
# 9.5 Commit 详情对话框
# ========================================================================

_COMMIT_DIFF_LIMIT = 5000


class _CommitDetailDialog(_PreviewDialog):
    """Commit 详情对话框：元信息条 + 完整 diff（词级高亮）"""

    def __init__(self, repo_path: str, hash_: str, parent=None,
                 file_path: str = "", ff: str = "", fs: int = 0):
        super().__init__(_dialog_parent(parent))
        self._repo_path = repo_path
        self._hash = hash_
        self._file_path = file_path
        self._ff = ff
        self._fs = fs
        self.setShadowEffect(60, (0, 10), QColor(0, 0, 0, 100))
        self.setClosableOnMaskClicked(True)
        self.setDraggable(True)
        self.setMaskColor(QColor(0, 0, 0, 180))
        self._setup_ui()
        self._load()

    def _setup_ui(self):
        self.widget.setObjectName("commitWidget")
        self.widget.setStyleSheet(
            f"#commitWidget {{ background: {_card_bg_rgba()}; "
            "border: 1px solid rgba(128,128,128,0.15); border-radius: 12px; }"
        )
        ly = QVBoxLayout(self.widget)
        ly.setContentsMargins(16, 16, 16, 16)
        ly.setSpacing(8)

        # 头部：hash + 右上角关闭
        hdr = QWidget(self.widget)
        hdr.setStyleSheet("background: transparent;")
        hl = QHBoxLayout(hdr)
        hl.setContentsMargins(0, 0, 0, 0)
        hl.setSpacing(6)

        self._hash_lb = QLabel(self._hash, hdr)
        self._hash_lb.setStyleSheet(
            "background: transparent; color: #62a0ea; "
            f"font-size: {max(self._fs - 1, 11)}px; "
            "font-family: 'Consolas', monospace;"
        )
        self._hash_lb.setCursor(Qt.PointingHandCursor)
        self._hash_lb.setToolTip("点击复制完整 hash")
        self._hash_lb.mousePressEvent = self._on_hash_click
        hl.addWidget(self._hash_lb)
        if self._file_path:
            path_lb = QLabel(self._file_path, hdr)
            path_lb.setStyleSheet(
                "background: rgba(128,128,128,0.10); border-radius: 4px; padding: 2px 8px; "
                f"color: {_text_color(secondary=True)}; font-family: '{self._ff}'; "
                f"font-size: {max(self._fs - 2, 10)}px;"
            )
            path_lb.setToolTip(self._file_path)
            hl.addWidget(path_lb)
        hl.addStretch(1)

        close_btn = TransparentToolButton(FluentIcon.CLOSE, hdr)
        close_btn.setFixedSize(22, 22)
        close_btn.setToolTip("关闭")
        close_btn.clicked.connect(self.accept)
        hl.addWidget(close_btn)

        ly.addWidget(hdr)

        self._meta_lb = QLabel("加载中…", self.widget)
        self._meta_lb.setStyleSheet(
            f"background: transparent; color: {_text_color(secondary=True)}; "
            f"font-family: '{self._ff}'; font-size: {max(self._fs - 2, 10)}px;"
        )
        ly.addWidget(self._meta_lb)

        self._msg_lb = QLabel("", self.widget)
        self._msg_lb.setWordWrap(True)
        self._msg_lb.setStyleSheet(
            f"background: transparent; color: {_text_color()}; "
            f"font-family: '{self._ff}'; font-size: {max(self._fs - 1, 11)}px;"
        )
        ly.addWidget(self._msg_lb)

        # Diff 区
        self._diff_area = QTextEdit(self.widget)
        self._diff_area.setReadOnly(True)
        self._diff_area.setStyleSheet(
            "QTextEdit { background: " + _diff_area_bg() + "; border: 1px solid rgba(128,128,128,0.15); "
            "border-radius: 6px; padding: 8px; font-family: 'Consolas', 'Courier New', monospace; "
            f"color: {_text_color()}; font-size: {max(self._fs - 1, 11)}px; }}"
        )
        ly.addWidget(self._diff_area, 1)

        self.widget.setFixedSize(820, 700)
        self._center_widget()

    def _center_widget(self):
        """让 widget 在 dialog 中保持居中"""
        x = max(0, (self.width() - self.widget.width()) // 2)
        y = max(0, (self.height() - self.widget.height()) // 2)
        self.widget.move(x, y)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._center_widget()

    def _on_hash_click(self, event):
        from PyQt5.QtWidgets import QApplication

        QApplication.clipboard().setText(self._hash)
        self._hash_lb.setText(f"{self._hash}  ·  已复制")

    def _load(self):
        """异步加载 git show 输出"""
        self._diff_area.setPlainText("加载中…")
        repo, commit, path = GitRepo(self._repo_path), self._hash, self._file_path
        def read():
            return repo.show_commit_file(commit, path) if path else repo.show_commit(commit)
        runner = TaskRunner()
        self.destroyed.connect(runner.dispose)
        self._detail_runner = runner
        runner.submit(read, self._on_loaded, self._on_error)

    @staticmethod
    def _parse_show_output(text: str) -> dict:
        """解析 git show --format=fuller --stat 输出

        返回 {"hash", "author", "date", "message", "diff"}
        """
        result = {
            "hash": "",
            "author": "",
            "date": "",
            "message": "",
            "diff": "",
        }
        lines = text.splitlines()
        msg_lines: List[str] = []
        diff_start = None

        for i, line in enumerate(lines):
            if line.startswith("commit ") and not result["hash"]:
                result["hash"] = line.split()[1].strip()
            elif line.startswith("Author:"):
                result["author"] = line.split(":", 1)[1].strip()
            elif line.startswith(("CommitDate:", "AuthorDate:", "Date:")) and not result["date"]:
                result["date"] = line.split(":", 1)[1].strip()
            elif line.startswith("diff --git"):
                diff_start = i
                break
            elif line.startswith("    ") and not diff_start:
                # 缩进的 message 正文
                stripped = line[4:]
                if stripped:
                    msg_lines.append(stripped)

        result["message"] = "\n".join(msg_lines)
        if diff_start is not None:
            result["diff"] = "\n".join(lines[diff_start:])
        return result

    def _on_loaded(self, res: GitResult):
        if not res.ok:
            self._diff_area.setPlainText(f"加载 commit 失败: {res.error_message}")
            return
        info = self._parse_show_output(res.stdout)
        if info["hash"]:
            self._hash_lb.setText(info["hash"])
            self._hash = info["hash"]
        meta = " · ".join(x for x in (info["author"], info["date"]) if x)
        # 单文件 diff 无元信息时清掉「加载中…」残留
        self._meta_lb.setText(meta)
        if info["message"]:
            self._msg_lb.setText(info["message"])

        diff = info["diff"] or res.stdout
        total = len(diff.splitlines())
        if total > _COMMIT_DIFF_LIMIT:
            lines = diff.splitlines()[:_COMMIT_DIFF_LIMIT]
            diff = "\n".join(lines) + "\n"
            self._diff_area.setPlainText("")
            self._diff_area.append(
                f"diff 过大，仅显示前 {_COMMIT_DIFF_LIMIT} 行（共 {total} 行）\n"
            )
        if not diff.strip():
            self._diff_area.setPlainText("(无文件变更)")
            return
        try:
            colored = render_diff_html(
                diff,
                base_color=_text_color(),
                secondary_color=_text_color(secondary=True),
                dark=isDarkTheme(),
            )
            self._diff_area.setHtml(colored)
        except Exception as e:
            self._diff_area.setPlainText(f"渲染失败: {e}")

    def _on_error(self, err: str):
        self._diff_area.setPlainText(f"加载 commit 失败: {err}")


# ========================================================================
# 9.7 Stash 详情对话框
# ========================================================================


class _StashDetailDialog(_PreviewDialog):
    """Stash 详情对话框：完整 diff（git stash show -p）"""

    def __init__(self, repo_path: str, ref: str, parent=None, ff: str = "", fs: int = 0):
        super().__init__(_dialog_parent(parent))
        self._repo_path = repo_path
        self._ref = ref
        self._ff = ff
        self._fs = fs
        self.setShadowEffect(60, (0, 10), QColor(0, 0, 0, 100))
        self.setClosableOnMaskClicked(True)
        self.setDraggable(True)
        self.setMaskColor(QColor(0, 0, 0, 180))
        self._setup_ui()
        self._load()

    def _setup_ui(self):
        self.widget.setObjectName("stashDetailWidget")
        self.widget.setStyleSheet(
            f"#stashDetailWidget {{ background: {_card_bg_rgba()}; "
            "border: 1px solid rgba(128,128,128,0.15); border-radius: 12px; }"
        )
        ly = QVBoxLayout(self.widget)
        ly.setContentsMargins(16, 16, 16, 16)
        ly.setSpacing(8)

        # 标题 + 右上角关闭
        hdr = QWidget(self.widget)
        hdr.setStyleSheet("background: transparent;")
        hl = QHBoxLayout(hdr)
        hl.setContentsMargins(0, 0, 0, 0)
        hl.setSpacing(6)
        title = StrongBodyLabel(f"{self._ref} 内容", hdr)
        hl.addWidget(title)
        hl.addStretch(1)
        status_lb = QLabel("[搁置内容]", hdr)
        status_lb.setStyleSheet(f"color: {_text_color(secondary=True)}; background: transparent;")
        hl.addWidget(status_lb)

        close_btn = TransparentToolButton(FluentIcon.CLOSE, hdr)
        close_btn.setFixedSize(22, 22)
        close_btn.setToolTip("关闭")
        close_btn.clicked.connect(self.accept)
        hl.addWidget(close_btn)
        ly.addWidget(hdr)

        # Diff 区
        self._diff_area = QTextEdit(self.widget)
        self._diff_area.setReadOnly(True)
        self._diff_area.setStyleSheet(
            "QTextEdit { background: " + _diff_area_bg() + "; border: 1px solid rgba(128,128,128,0.15); "
            "border-radius: 6px; padding: 8px; font-family: 'Consolas', 'Courier New', monospace; "
            f"color: {_text_color()}; font-size: {max(self._fs - 1, 11)}px; }}"
        )
        ly.addWidget(self._diff_area, 1)

        self.widget.setFixedSize(760, 520)
        self._center_widget()

    def _center_widget(self):
        """让 widget 在 dialog 中保持居中"""
        x = max(0, (self.width() - self.widget.width()) // 2)
        y = max(0, (self.height() - self.widget.height()) // 2)
        self.widget.move(x, y)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._center_widget()

    def _load(self):
        """异步加载 stash diff"""
        self._diff_area.setPlainText("加载中…")
        m = re.search(r"stash@\{(\d+)\}", self._ref)
        idx = int(m.group(1)) if m else 0
        repo = GitRepo(self._repo_path)
        runner = TaskRunner()
        self.destroyed.connect(runner.dispose)
        self._stash_runner = runner
        runner.submit(lambda: repo.stash_show(idx), self._on_loaded, self._on_error)

    def _on_loaded(self, res: GitResult):
        if not res.ok:
            self._diff_area.setPlainText(f"加载失败: {res.error_message}")
            return
        stdout = res.stdout
        if not stdout.strip():
            self._diff_area.setPlainText("(无文件变更)")
            return
        try:
            colored = render_diff_html(
                stdout,
                base_color=_text_color(),
                secondary_color=_text_color(secondary=True),
                dark=isDarkTheme(),
            )
            self._diff_area.setHtml(colored)
        except Exception as e:
            self._diff_area.setPlainText(f"渲染失败: {e}")

    def _on_error(self, err: str):
        self._diff_area.setPlainText(f"加载失败: {err}")


# ========================================================================
# 10. GitPanelCard 主卡片
# ========================================================================


def _clean_commit_message(text: str) -> str:
    """清洗模型输出，提高回填可用率。

    实测失败样本三类：``` 代码围栏整体包裹、「好的/以下是…」引导句、
    Co-Authored-By / Generated with 尾注。逐类剥离，保留干净描述本体。
    """
    t = (text or "").strip()
    t = strip_thinking(t)  # 去 <think>…</think>（部分模型思考内容会混进正文）
    if t.startswith("```"):
        t = re.sub(r"^```[a-zA-Z0-9_-]*[ \t]*\n?", "", t)
        t = re.sub(r"\n?```\s*$", "", t).strip()
    lines = t.splitlines()
    # 尾注：Co-Authored-By / Generated with ... / 空行后的签名
    while lines and re.match(
        r"^\s*(co-authored-by\s*:|generated\s+(with|by)|[\U0001F916])", lines[-1], re.I
    ):
        lines.pop()
    t = "\n".join(lines).strip()
    # 引导句：首行以「好的/当然/以下是/这是/提交描述/提交信息」等开头且冒号收尾 → 整行去掉
    # （仅多行时执行：单行全是引导句时剥完为空，保留原样让上层判空重试）
    if "\n" in t:
        first, rest = t.split("\n", 1)
        if re.match(
            r"^\s*(好的|当然|以下是|这是|下面是|提交描述|提交信息|commit\s*message)"
            r".*[:：]\s*$",
            first,
            re.I,
        ):
            t = rest.strip()
    return t


class _AISignals(QObject):
    done = pyqtSignal(str)
    error = pyqtSignal(str)
    status = pyqtSignal(str)  # 重试进度（如「第 2/3 次尝试」）


class _AIGenerateTask(QRunnable):
    """后台调 LLM 根据暂存 diff 生成提交描述。

    经宿主 EngineSession（EP3 契约）驱动，而非自建 openai client 直发
    chat.completions.create —— 后者绕过 ModelAdapter / Serializer / Transport
    三层分派，导致服务商伪装头缺失（CodeBuddy X-Product + 动态 Authorization、
    OpenCode x-opencode-session）→ 401 / 400 MissingSessionID，且 GPT-5 系
    应走 /v1/responses、思考参数映射与智能重试全部失效。

    改走 create_engine_session 后以上链路自动生效，插件零协议知识。

    自动重试：服务商偶发 429/5xx、网络抖动、思考型模型空输出在单次调用下
    表现为「成功率低需手动反复重试」，这里在后台线程内最多尝试 _AI_MAX_ATTEMPTS
    次（指数退避），空文本/超时/报错均重试，取消不重试。
    """

    def __init__(self, system: str, user: str, llm_config: dict, signals, services=None):
        super().__init__()
        self._system = system
        self._user = user
        self._llm = llm_config
        self._signals = signals
        self._services = services
        self._cancelled = threading.Event()  # 用户点击停止
        self._lock = threading.Lock()
        self._session = None    # 当前活跃 EngineSession（供 cancel 打断）
        self._turn_done = None  # 当前轮完成信号
        self.setAutoDelete(True)

    def cancel(self):
        """用户请求停止：置位并尽力打断当前 turn()（非阻塞，数秒内生效）"""
        self._cancelled.set()
        with self._lock:
            session, done = self._session, self._turn_done
        if session is not None and done is not None and not done.is_set():
            try:
                session.cancel()
            except Exception:
                pass

    def run(self):
        last_err = ""
        text = ""
        for attempt in range(1, _AI_MAX_ATTEMPTS + 1):
            if self._cancelled.is_set():
                return  # 用户已停止：静默退出（UI 已自行复位，不再回报）
            if attempt > 1:
                self._signals.status.emit(
                    f"前次失败（{last_err[:40]}），自动重试 {attempt}/{_AI_MAX_ATTEMPTS}…"
                )
                if self._cancelled.wait(_AI_RETRY_BACKOFF[min(attempt - 2, len(_AI_RETRY_BACKOFF) - 1)]):
                    return

            holder: dict = {}
            done = threading.Event()
            self._spawn_turn(holder, done)

            # 分段等待 + 硬看门狗：不信任 turn() 内部超时（cron-tasks 实测 daemon
            # 线程下超时收尾可能整链不发生），到期放弃等待直接报错；等待期间发现
            # 停止立即 session.cancel() 打断，turn 以 cancelled=True 快速返回
            retryable = True
            deadline = time.monotonic() + _AI_TURN_TIMEOUT + _AI_WATCHDOG_GRACE
            while not done.wait(0.2):
                if self._cancelled.is_set():
                    with self._lock:
                        session = self._session
                    if session is not None:
                        try:
                            session.cancel()
                        except Exception:
                            pass
                if time.monotonic() >= deadline:
                    last_err = f"生成超时（>{int(_AI_TURN_TIMEOUT)}s）"
                    break
            else:
                if self._cancelled.is_set():
                    return  # 已停止：丢弃本轮结果，不回填
                text = holder.get("text", "")
                err = holder.get("error")
                cleaned = _clean_commit_message(text)
                if err:
                    last_err = str(err)
                    if "已取消" in last_err:
                        retryable = False  # 用户主动取消，不再重试
                elif not cleaned:
                    last_err = "模型返回为空"
                    text = ""
                else:
                    self._signals.done.emit(cleaned)
                    return

            if attempt >= _AI_MAX_ATTEMPTS or not retryable:
                break

        if self._cancelled.is_set():
            return
        self._signals.error.emit(last_err or "生成失败")

    def _spawn_turn(self, holder: dict, done: threading.Event):
        """单次尝试：开 daemon 线程调 EngineSession，结果写入 holder 后 set(done)"""

        def _turn():
            session: Any = None
            try:
                create = (self._services or {}).get("create_engine_session")
                if not callable(create):
                    holder["error"] = "主程序未提供 create_engine_session 服务，请升级 DriFox 至 0.5.10+"
                    return
                session = create(
                    "git-panel",
                    model_config_override=self._llm,
                    # 全局 hook 全跳过：BuildSystemPrompt 等注入会混进提交描述指令污染输出
                    hook_policy_id="none",
                )
                with self._lock:
                    self._session = session
                    self._turn_done = done
                try:
                    result = session.turn(
                        system=self._system,
                        user=self._user,
                        tools=[],
                        timeout=_AI_TURN_TIMEOUT,
                    )
                finally:
                    session.cleanup()
                if getattr(result, "timed_out", False):
                    holder["error"] = f"生成超时（>{int(_AI_TURN_TIMEOUT)}s）"
                elif getattr(result, "cancelled", False):
                    holder["error"] = "已取消"
                elif getattr(result, "error", None):
                    holder["error"] = str(result.error)
                else:
                    holder["text"] = getattr(result, "text", "") or ""
            except Exception as e:  # 顶层屏障：后台线程静默死亡比报错更糟
                logger.error(f"[git-panel] AI 生成提交描述失败: {e}")
                holder["error"] = f"{type(e).__name__}: {e}"
            finally:
                with self._lock:
                    self._session = None
                    self._turn_done = None
                done.set()

        threading.Thread(target=_turn, daemon=True, name="git-panel-turn").start()


class GitPanelCard(QWidget):
    """Git 控制面板浮动卡片"""

    closed = pyqtSignal()

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._context_provider: Optional[Callable[[], dict]] = None
        self._repo_path: str = ""
        self._project_path = ""
        self._drafts = {}
        self._ai_request = None
        self._ai_signals = None
        self._is_loading = False
        self._worker_thread: Optional[QThread] = None
        self._worker: Optional[_Worker] = None
        self._commit_busy = False
        self._sync_busy = False

        # 缓存上下文
        self._sidebar_bg = "#181818" if isDarkTheme() else "#f8f8f8"
        self._cached_tc = _text_color()
        self._cached_tcs = _text_color(secondary=True)
        self._cached_border = "rgba(128,128,128,0.15)"
        self._cached_ff = "Microsoft YaHei"
        self._cached_fs = 14
        self._cached_accent = _fallback_semantic("accent")
        self._cached_add = _fallback_semantic("add")
        self._cached_del = _fallback_semantic("del")
        self._cached_hover = _fallback_semantic("hover")
        self._cached_panel = _fallback_semantic("panel")
        self._cached_solid = _fallback_semantic("solid")

        self._runner = TaskRunner()
        self._settings = QSettings("DriFox", "git-panel")
        saved_mode = str(self._settings.value("commit_mode", "commit"))
        self._commit_mode = saved_mode if saved_mode in _COMMIT_MODE_LABELS else "commit"
        runner = self._runner
        self.destroyed.connect(lambda *_: runner.dispose())
        self._generation = 0
        self._snapshot = {}
        self._history_fingerprint = None
        self._disposed = False
        self._setup_ui()
        qconfig.themeChangedFinished.connect(self._on_theme_changed)
        self._scroll_timer = QTimer(self)
        self._scroll_timer.setSingleShot(True)
        self._scroll_timer.timeout.connect(self._restore_scroll_pos)
        self._status_timer = QTimer(self)
        self._status_timer.setSingleShot(True)
        self._status_timer.timeout.connect(self._reset_status)
        self._poll_timer = QTimer(self)
        self._poll_timer.setInterval(5000)
        # 轮询静默：后台轮询不得每次弹「加载中…」，否则右上角状态每 5 秒闪一次
        self._poll_timer.timeout.connect(lambda: self._async_refresh(0, silent=True))

    def _on_theme_changed(self):
        """系统主题切换后立即重建本卡片和已打开的自绘内容。"""
        if self._disposed:
            return
        self._apply_latest_theme()
        if self._snapshot.get("log") is not None:
            self._history_fingerprint = None
            self._clear_history()
            self._render_history(self._snapshot)
        if hasattr(self, "_diff_area"):
            self._render_diff()

    # ── 上下文注入 ──

    def set_context_provider(self, provider: Callable[[], dict]):
        self._context_provider = provider

    def show_card(self):
        self._apply_latest_theme()
        self.setVisible(True)
        self._async_refresh(0)

    def _apply_latest_theme(self):
        if self._context_provider is None:
            return
        try:
            ctx = self._context_provider()
        except Exception:
            return
        font_family, font_size = _ctx_font(ctx)
        tc = _ctx_text_color(ctx)
        tcs = _ctx_text_color(ctx, secondary=True)
        border_c = _ctx_border_color(ctx)
        theme_colors = ctx.get("colors", {}) or {}

        def _sem(cache_key: str, ctx_key: str) -> str:
            """主题色板优先，缺键回退明暗二分"""
            val = theme_colors.get(ctx_key, "")
            return val if val else _fallback_semantic(cache_key)

        self._sidebar_bg = theme_colors.get("card_bg_solid") or ("#181818" if isDarkTheme() else "#f8f8f8")
        self._cached_tc = tc
        self._cached_tcs = tcs
        self._cached_border = border_c
        self._cached_accent = _sem("accent", "accent")
        self._cached_add = _sem("add", "syntax_success")
        self._cached_del = _sem("del", "syntax_error")
        self._cached_hover = _sem("hover", "hover_bg")
        self._cached_panel = _sem("panel", "card_bg_dim")
        self._cached_solid = _sem("solid", "card_bg_solid")
        self._cached_ff = font_family or _system_ui_font_family()
        self._cached_fs = font_size

        ui_font = _pixel_font(self._cached_ff, max(11, font_size - 1))
        if self.font().family() != ui_font.family() or self.font().pixelSize() != ui_font.pixelSize():
            self.setFont(ui_font)

        theme_key = (isDarkTheme(), font_family, font_size, tc, tcs, border_c, repr(theme_colors))
        if theme_key != getattr(self, "_applied_theme_key", None):
            self._applied_theme_key = theme_key
            self._retheme()

        # 仓库变更使旧请求失效，避免将上一仓库内容绘制到新项目。
        repo_path = ctx.get("project_root", "")
        if repo_path != self._project_path:
            if self._project_path:
                self._drafts[self._project_path] = self._commit_input.toPlainText()
            if self._ai_request is not None:
                self._on_ai_cancel(notify=False)
            self._project_path = repo_path
            self._repo_path = repo_path
            self._generation += 1
            self._snapshot = {}
            self._history_fingerprint = None
            self._changes_view.set_items([])
            self._path_filter.clear()
            self._clear_history()
            self._commit_input.setPlainText(self._drafts.get(repo_path, ""))
            self._commit_busy = False
            self._update_commit_availability()
            self._set_sync_busy(False)

        # 应用插件图标（DriFox 注入 ctx["plugin_icon"] = {light, dark} 路径）
        # 与 plugin-marketplace 卡片同机制：IconWidget.setIcon(QIcon(path))
        # 路径缓存：轮询每 5 秒走一次本方法，重复从磁盘解析 SVG 纯属浪费
        try:
            from PyQt5.QtGui import QIcon
            icon_info = ctx.get("plugin_icon", {}) or {}
            theme = "dark" if isDarkTheme() else "light"
            icon_path = icon_info.get(theme, "") or icon_info.get("light", "")
            if icon_path and icon_path != getattr(self, "_applied_icon_path", None):
                self._applied_icon_path = icon_path
                self._repo_icon.setIcon(QIcon(icon_path))
        except Exception as e:
            logger.debug(f"[git-panel] 插件图标应用失败: {e}")

        # 更新 header 样式（同串重复 setStyleSheet 会触发整棵子树 repolish，
        # 轮询每 5 秒走一次这里，只在首次设置）
        if not getattr(self, "_header_style_applied", False):
            self._header_style_applied = True
            self._header_widget.setStyleSheet("background: transparent;")

    def _apply_branch_badge_style(self):
        """分支徽章使用宿主面板色和正文字体。"""
        fs = self._cached_fs or 14
        self._branch_lb.setStyleSheet(
            "background: transparent; padding: 1px 2px; "
            f"color: {self._cached_tc}; font-weight: 600; font-size: {max(fs - 1, 11)}px;"
        )

    def _theme_snapshot(self) -> dict:
        """细项构建用主题快照：色板 + 字体一次取齐

        构造即适配当前主题；主题切换后随数据刷新/重建生效
        """
        return {
            "tc": self._cached_tc,
            "tcs": self._cached_tcs,
            "accent": self._cached_accent,
            "add": self._cached_add,
            "del": self._cached_del,
            "hover": self._cached_hover,
            "panel": self._cached_panel,
            "ff": self._cached_ff,
            "fs": self._cached_fs,
        }

    def _retheme(self):
        tc = self._cached_tc
        ff = self._cached_ff
        fs = self._cached_fs
        tcs = self._cached_tcs
        border_c = self._cached_border

        # 自绘图标（右上角 + 同步按钮组）随主题前景色重建
        # （QIconEngine 改色后须重新 setIcon 才可靠重绘）
        for btn in (
            getattr(self, "_more_btn", None),
            getattr(self, "_close_btn", None),
            getattr(self, "_push_btn", None),
            getattr(self, "_pull_btn", None),
            getattr(self, "_fetch_btn", None),
            getattr(self, "_local_refresh_btn", None),
        ):
            if btn is not None:
                kind = btn.property("strokeKind")
                if kind:
                    if btn.property("svgIcon"):
                        btn.setIcon(_git_icon(kind))
                    else:
                        btn.setIcon(QIcon(_StrokeIconEngine(kind, tcs)))

        self._content_widget.setStyleSheet(
            f"QWidget#cardContent {{ background: {self._sidebar_bg}; border: none; }}"
        )

        # 分隔线
        self._separator.setStyleSheet(
            f"QFrame {{ border: none; border-top: 1px solid {border_c}; margin: 0; max-height: 1px; }}"
        )

        # 分支徽章：字号由 QSS 决定（setFont 会被 QSS font-size 压回去）
        try:
            self._apply_branch_badge_style()
        except (RuntimeError, TypeError):
            pass

        # 状态标签
        self._status_lb.setStyleSheet(
            f"background: transparent; color: {tcs}; font-family: '{ff}'; font-size: {fs - 2}px;"
        )

        # 提交描述框（QPlainTextEdit，选择器须匹配；跟随主题字体字号；右侧留 AI 按钮位）
        input_bg = "#313131" if isDarkTheme() else "#ffffff"
        self._commit_input.setStyleSheet(
            f"QPlainTextEdit {{ background: {input_bg}; border: 1px solid {self._cached_border}; "
            "border-radius: 3px; padding: 2px 32px 2px 5px; "
            f"color: {tc}; font-family: '{ff}'; font-size: {fs - 2}px; }}"
            "QPlainTextEdit:focus { border-color: rgba(98,160,234,0.6); }"
        )

        # 提交条（实心蓝自拼，颜色/字体随主题重应用）
        try:
            self._apply_commit_bar_style()
        except RuntimeError:
            pass

        # 提交描述框（正文与 placeholder 均跟随 widget 字体）
        try:
            self._commit_input.setFont(_pixel_font(ff, max(10, fs - 2)))
            self._adjust_input_height()
        except RuntimeError:
            pass

        # 滚动条
        sh_hex = "rgba(255,255,255,0.12)" if isDarkTheme() else "rgba(0,0,0,0.12)"
        sh_hover = "rgba(255,255,255,0.22)" if isDarkTheme() else "rgba(0,0,0,0.22)"
        self._scroll.setStyleSheet(
            "ScrollArea { background: transparent; border: none; }"
            "ScrollArea > QWidget > QWidget { background: transparent; }"
            f"QScrollBar:vertical {{ width: 6px; background: transparent; }}"
            f"QScrollBar::handle:vertical {{ background: {sh_hex}; border-radius: 3px; min-height: 30px; }}"
            f"QScrollBar::handle:vertical:hover {{ background: {sh_hover}; }}"
            "QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }"
        )

        heading_font = _pixel_font(ff, max(fs - 1, 11))
        for heading in (self._changes_heading, self._graph_heading):
            heading.setFont(heading_font)
            heading.setMinimumHeight(max(22, heading.fontMetrics().height() + 3))
            heading.setStyleSheet(
                f"QToolButton {{ font-family: '{ff}'; color: {tc}; background: transparent; border: none; font-size: {max(fs - 1, 11)}px; font-weight: 600; }}"
                f"QToolButton:hover {{ background: {self._cached_hover}; }}"
            )
        self._branch_icon.setPixmap(_stroke_pixmap("branch", tc))
        self._branch_icon.setStyleSheet("background: transparent; border: none;")
        self._repo_sync.setStyleSheet(
            f"QLabel {{ color: {tcs}; background: transparent; "
            f"font-family: '{ff}'; font-size: {max(fs - 1, 11)}px; padding: 0 2px; }}"
        )
        self._repo_name.setStyleSheet(
            f"color: {tc}; background: transparent; font-weight: 600; font-size: {fs}px;"
        )
        self._repo_name.setProperty("keepColor", True)
        for bar in (self._changes_header, self._graph_header):
            bar.setStyleSheet(f"QFrame#scmHeader {{ border: none; border-top: 1px solid {border_c}; }}")
        self._changes_view.setStyleSheet(
            f"QTreeView {{ background: transparent; color: {tc}; border: none; outline: none; font-family: '{ff}'; font-size: {max(fs - 1, 11)}px; }}"
            f"QTreeView::item:hover {{ background: {self._cached_hover}; }}"
            f"QTreeView::item:selected {{ background: {self._cached_panel}; color: {tc}; }}"
        )
        changes_bar = self._changes_view.scrollDelagate.vScrollBar
        changes_bar.setStyleSheet(
            f"QScrollBar:vertical {{ width: 8px; background: transparent; }}"
            f"QScrollBar::handle:vertical {{ background: {'rgba(255,255,255,0.25)' if isDarkTheme() else 'rgba(0,0,0,0.22)'}; border-radius: 4px; min-height: 28px; }}"
            "QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }"
        )
        # delegate 自绘路径不继承 QSS 的 color，显式下发主题正文色
        try:
            self._changes_view.set_theme_colors(_css_color_to_qcolor(tc), self._cached_accent)
        except (RuntimeError, AttributeError, TypeError):
            pass
        # 悬停气泡：原生 QToolTip 的字号/底色被宿主全局接管，改由插件自绘
        try:
            self._changes_view.set_tooltip_theme(
                tc, self._cached_solid, border_c, ff, max(fs - 3, 11)
            )
        except (RuntimeError, AttributeError, TypeError):
            pass
        self._summary_lb.setStyleSheet(f"color: {tcs}; background: transparent; font-size: {max(fs - 2, 10)}px;")
        self._path_filter.setStyleSheet(
            f"QLineEdit {{ background: {self._cached_panel}; color: {tc}; border: 1px solid {border_c};"
            f" border-radius: 5px; padding: 3px 6px; font-size: {max(fs - 2, 11)}px; }}"
            f"QLineEdit:focus {{ border-color: {self._cached_accent}; }}"
        )

        # Labels 样式更新
        for child in self.findChildren(QLabel):
            if child.property("keepColor"):
                # 语义色标签（状态字母/分支标记/hash 等）保留自身颜色
                continue
            try:
                from qfluentwidgets import FluentLabelBase
                if isinstance(child, FluentLabelBase) and ff:
                    child.setFont(_pixel_font(ff, fs))

                ss = child.styleSheet()
                if not ss:
                    continue
                new_ss = re.sub(r"color:\s*[^;]+;", f"color: {tc};", ss)
                if fs:
                    new_ss = re.sub(r"font-size:\s*[^;]+;", f"font-size: {fs}px;", new_ss)
                if ff and f"font-family: '{ff}'" not in new_ss:
                    new_ss += f" font-family: '{ff}';"
                child.setStyleSheet(new_ss)
            except RuntimeError:
                pass

        # 按钮样式更新：跟随主题字体/字号（保留各自语义色）
        for child in self.findChildren(QPushButton):
            try:
                ss = child.styleSheet()
                if not ss:
                    continue
                new_ss = ss
                if fs:
                    new_ss = re.sub(
                        r"font-size:\s*[^;]+;",
                        f"font-size: {max(fs - 3, 11)}px;",
                        new_ss,
                    )
                if ff and f"font-family: '{ff}'" not in new_ss:
                    # 必须插入 QPushButton 块内：追加到样式末尾（块外）会被 Qt 忽略
                    new_ss = new_ss.replace(
                        "QPushButton {",
                        f"QPushButton {{ font-family: '{ff}';",
                    )
                child.setStyleSheet(new_ss)
            except RuntimeError:
                pass

        # 字体兜底：宿主可能把主题字体（楷体/行楷等）设为全局应用字体，
        # 子控件在 QSS 只声明字号时会固化当时继承的 family。逐个按现有
        # 字号/字重重设 family，避免依赖父级 QSS 级联的 polish 时机；
        # 自身 QSS 声明了 font-family 的控件（等宽 hash/状态字母）仍以 QSS 为准。
        for child in self.findChildren(QWidget):
            try:
                f = child.font()
                if f.family() == ff:
                    continue
                nf = QFont(f)
                nf.setFamily(ff)
                child.setFont(nf)
            except RuntimeError:
                pass

    # ── 界面 ──

    def _setup_ui(self):
        self.setMinimumHeight(0)
        # 面板表面由宿主 CardContainer 绘制（dock 停靠区自带背景/边框/圆角，
        # 随主题 refresh_style 刷新）；本卡片只做透明承托，避免双层边框嵌套。
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setStyleSheet("GitPanelCard { background: transparent; border: none; }")

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # 侧栏表面优先沿用宿主色板，子区块使用透明背景。
        self._content_widget = QWidget(self)
        self._content_widget.setObjectName("cardContent")
        self._content_widget.setAttribute(Qt.WA_StyledBackground)
        self._content_widget.setStyleSheet(f"QWidget#cardContent {{ background: {self._sidebar_bg}; border: none; }}")
        content = QVBoxLayout(self._content_widget)
        # 与宿主容器 padding（bottom 容器 8/6/8/6）对齐，剥离自绘面板后不再叠加
        content.setContentsMargins(0, 0, 0, 0)
        content.setSpacing(0)

        # InfoBar 悬浮层（不占布局空间）：InfoBar 由 InfoBarManager 按
        # position 自动定位在卡片顶部，带滑入动画，关闭后自动清理。
        self._info_bar_layout = _InfoBarStack()

        self._build_header(content)

        # 分隔线（标题区与操作区分界：标题行正下方）
        self._separator = QFrame(self)
        self._separator.setFrameShape(QFrame.HLine)
        self._separator.setFrameShadow(QFrame.Sunken)
        self._separator.setMaximumHeight(1)
        content.addWidget(self._separator)

        self._splitter = QSplitter(Qt.Vertical, self)
        self._splitter.setChildrenCollapsible(False)
        self._splitter.setHandleWidth(4)
        self._splitter.setStyleSheet(
            "QSplitter::handle:vertical { background: transparent; }"
            "QSplitter::handle:vertical:hover, QSplitter::handle:vertical:pressed { background: #007acc; }"
        )
        content.addWidget(self._splitter, 1)
        panes = []
        for _ in range(2):
            pane = QWidget(self._splitter)
            layout = QVBoxLayout(pane)
            layout.setContentsMargins(0, 0, 0, 0)
            layout.setSpacing(0)
            self._splitter.addWidget(pane)
            panes.append(layout)
        self._build_pane_header(panes[0], "更改", "changes")
        self._build_action_panel(panes[0])
        self._build_body(*panes)
        self._split_ratio = max(1, min(99, self._settings.value("changes_height_percent", 60, type=int)))
        self._pane_state = None
        self._splitter.splitterMoved.connect(self._remember_split)
        self._pane_filler = QWidget(self)
        content.addWidget(self._pane_filler, 1)
        self._build_empty_state()

        root.addWidget(self._content_widget)
        self._sync_panes()
        self._update_commit_availability([])

    def _build_header(self, root: QVBoxLayout):
        """头部一行：仓库名（原标题位）+ 分支 + 同步 + 状态 + 更多 + 关闭。

        原先独立的「存储库」折叠区（标题行 + 数据行）整体并入此行，
        省出两行高度；无仓库时仓库名位置显示「源代码管理」。
        """
        self._header_widget = QWidget(self)
        self._header_widget.setStyleSheet("background: transparent;")
        hly = QHBoxLayout(self._header_widget)
        hly.setContentsMargins(12, 2, 6, 2)
        hly.setSpacing(4)

        self._repo_icon = IconWidget(FluentIcon.FOLDER, self._header_widget)
        self._repo_icon.setFixedSize(16, 16)
        hly.addWidget(self._repo_icon)

        self._repo_name = _ElidedLabel("源代码管理", self._header_widget)
        self._repo_name.setProperty("keepColor", True)
        hly.addWidget(self._repo_name, 1)

        self._branch_icon = QLabel(self._header_widget)
        self._branch_icon.setFixedSize(16, 16)
        hly.addWidget(self._branch_icon)

        self._branch_lb = _ElidedLabel("", self._header_widget)
        self._branch_lb.setProperty("keepColor", True)
        self._branch_lb.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)
        self._branch_lb.setMinimumWidth(35)
        self._branch_lb.setMaximumWidth(160)
        self._branch_lb.setCursor(Qt.PointingHandCursor)
        self._branch_lb.mousePressEvent = lambda event: self._show_branch_menu()
        hly.addWidget(self._branch_lb)

        self._repo_sync = QLabel(self._header_widget)
        self._repo_sync.setProperty("keepColor", True)
        self._repo_sync.setAlignment(Qt.AlignVCenter | Qt.AlignRight)
        self._repo_sync.hide()
        hly.addWidget(self._repo_sync)

        # 状态（刷新按钮左侧；空文本自动隐藏，不占空间）
        self._status_dot = QLabel("●", self._header_widget)
        self._status_dot.hide()
        self._status_dot.setProperty("keepColor", True)
        self._status_dot.setStyleSheet(
            "background: transparent; color: #62a0ea; font-size: 10px;"
        )
        hly.addWidget(self._status_dot)

        self._status_lb = _ElidedLabel("", self._header_widget)
        self._status_lb.setProperty("keepColor", True)
        self._status_lb.setMinimumWidth(0)
        self._status_lb.setMaximumWidth(96)
        self._status_lb.setAlignment(Qt.AlignVCenter | Qt.AlignRight)
        self._status_lb.setStyleSheet(
            f"background: transparent; color: {self._cached_tcs}; font-size: 11px;"
        )
        self._status_lb.setVisible(False)
        hly.addWidget(self._status_lb)

        # 右上角三个按钮统一用 VS Code 风格细线自绘图标。
        # TransparentToolButton 无底色，贴合 VS Code 标题栏的扁平观感。
        # strokeKind 供主题切换时按图形重建图标。

        def _header_icon_btn(kind: str, tip: str, handler) -> TransparentToolButton:
            btn = TransparentToolButton(QIcon(_StrokeIconEngine(kind, self._cached_tcs)), self._header_widget)
            btn.setProperty("strokeKind", kind)
            btn.setIconSize(QSize(16, 16))
            btn.setFixedSize(22, 22)
            btn.setToolTip(tip)
            btn.clicked.connect(handler)
            hly.addWidget(btn)
            return btn

        self._more_btn = _header_icon_btn("more", "更多 Git 操作", self._show_more_menu)
        self._close_btn = _header_icon_btn("close", "关闭", self._on_close)

        root.addWidget(self._header_widget)

    def _build_action_panel(self, root: QVBoxLayout):
        """提交消息框与主操作按钮。"""
        panel = QFrame(self)
        self._action_panel = panel
        panel.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Maximum)
        panel.setObjectName("panelAction")
        panel.setStyleSheet("#panelAction { background: transparent; border: none; }")
        pl = QVBoxLayout(panel)
        pl.setContentsMargins(11, 2, 12, 5)
        pl.setSpacing(4)

        # ── 行 2：提交描述（随内容增高） + 底部按钮行 ──
        row2 = QWidget(panel)
        self._commit_editor = row2
        row2.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Maximum)
        row2.setStyleSheet("background: transparent;")
        r2 = QVBoxLayout(row2)
        r2.setContentsMargins(0, 0, 0, 0)
        r2.setSpacing(4)

        # 提交描述（初始单行高度，输入/换行时自动增高，上限封顶）
        # VSCode 风格：AI 生成图标按钮内嵌输入框右上角（QGridLayout 同格叠放）
        input_wrap = QWidget(row2)
        input_wrap.setStyleSheet("background: transparent;")
        igl = QGridLayout(input_wrap)
        igl.setContentsMargins(0, 0, 0, 0)
        self._commit_input = QPlainTextEdit(input_wrap)
        self._commit_input.setPlaceholderText("提交说明（Ctrl / ⌘ + Enter 提交）")
        for key in ("Ctrl+Return", "Meta+Return"):
            shortcut = QShortcut(QKeySequence(key), self._commit_input)
            shortcut.setContext(Qt.WidgetWithChildrenShortcut)
            shortcut.activated.connect(self._on_commit)
        self._commit_input.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._commit_input.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self._commit_input.setFixedHeight(30)
        self._commit_input.textChanged.connect(self._adjust_input_height)
        self._commit_input.updateRequest.connect(self._on_input_update_request)
        input_bg = "#313131" if isDarkTheme() else "#ffffff"
        self._commit_input.setStyleSheet(
            f"QPlainTextEdit {{ background: {input_bg}; border: 1px solid {self._cached_border}; "
            "border-radius: 3px; padding: 2px 32px 2px 5px; }"
            "QPlainTextEdit:focus { border-color: rgba(98,160,234,0.6); }"
        )
        igl.addWidget(self._commit_input, 0, 0)

        self._ai_btn = TransparentToolButton(FluentIcon.ROBOT, input_wrap)
        self._ai_btn.setFixedSize(32, 26)
        self._ai_btn.setIconSize(QSize(16, 16))
        self._ai_btn.setToolTip("根据暂存区变更由 AI 生成提交描述（失败自动重试）")
        self._ai_btn.setCursor(Qt.PointingHandCursor)
        self._ai_btn.clicked.connect(self._on_ai_generate)
        # 透明容器只占自身大小并靠右垂直居中：
        # 不能用无对齐的 addWidget，否则容器 stretch 铺满整格盖住输入框、吃掉点击。
        # 输入框右侧 40px padding 正好留给这个按钮。
        ai_holder = QWidget(input_wrap)
        ai_holder.setStyleSheet("background: transparent;")
        ahl = QHBoxLayout(ai_holder)
        ahl.setContentsMargins(0, 0, 3, 0)
        ahl.addWidget(self._ai_btn)
        igl.addWidget(ai_holder, 0, 0, Qt.AlignVCenter | Qt.AlignRight)
        r2.addWidget(input_wrap)

        # 提交行：占满一行 + 右侧下拉切换提交模式（VSCode Commit 按钮同构）。
        # 不用 PrimarySplitPushButton：其 sizePolicy 固定不拉伸，且主题色（teal）
        # 与面板蓝色语言冲突；自拼实心蓝条，颜色复用面板 accent
        self._commit_bar = QFrame(row2)
        self._commit_bar.setObjectName("commitBar")
        ch = QHBoxLayout(self._commit_bar)
        ch.setContentsMargins(0, 0, 0, 0)
        ch.setSpacing(0)
        self._commit_btn = QPushButton(_COMMIT_MODE_LABELS[self._commit_mode], self._commit_bar)
        self._commit_btn.setIcon(FluentIcon.ACCEPT.icon(color=QColor("white")))
        self._commit_btn.setIconSize(QSize(14, 14))
        self._commit_btn.setObjectName("commitMain")
        self._commit_btn.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self._commit_btn.setFixedHeight(26)
        self._commit_btn.setCursor(Qt.PointingHandCursor)
        self._commit_btn.setToolTip("提交暂存区变更；右侧箭头可切换提交模式")
        self._commit_btn.clicked.connect(self._primary_action)
        ch.addWidget(self._commit_btn, 1)

        sep = QFrame(self._commit_bar)
        sep.setFixedSize(1, 14)
        sep.setStyleSheet("background: rgba(255,255,255,0.30); border: none;")
        self._commit_sep = sep
        ch.addWidget(sep)

        self._commit_drop = QPushButton("▾", self._commit_bar)
        self._commit_drop.setObjectName("commitDrop")
        self._commit_drop.setFixedSize(26, 26)
        self._commit_drop.setCursor(Qt.PointingHandCursor)
        self._commit_drop.setToolTip("切换提交模式")
        self._commit_drop.clicked.connect(self._show_commit_menu)
        ch.addWidget(self._commit_drop)

        self._mode_menu = RoundMenu(parent=self._commit_bar)
        for mode, label in _COMMIT_MODE_LABELS.items():
            if mode == "commit_push":
                # VSCode 式分组：提交方式 | 提交后动作
                self._mode_menu.addSeparator()
            act = Action(label, self._mode_menu, triggered=lambda _=False, m=mode: self._set_commit_mode(m))
            act.setCheckable(True)
            act.setChecked(mode == self._commit_mode)
            self._mode_menu.addAction(act)
        self._apply_commit_bar_style()
        r2.addWidget(self._commit_bar)

        # 初始单行高度（_retheme 提供 QSS 字体后由 _adjust_input_height 精调）
        QTimer.singleShot(0, self._adjust_input_height)

        pl.addWidget(row2)

        root.addWidget(panel)

    def _on_input_update_request(self, _rect=None, _dy=0):
        """换行/布局变化时也驱动高度自适应（textChanged 在换行时不可靠）"""
        self._adjust_input_height()

    def _adjust_input_height(self):
        """提交描述框随内容自动增高（单行起步，封顶 160px）

        注意：QPlainTextEdit 下 document().size().height() 是行数不是像素，
        必须按「估算行数 × lineSpacing + 垂直 chrome」计算；
        软折行（无 \n 的长段落）按 viewport 宽度估算。已用 PyQt5 实测验证。
        """
        edit = self._commit_input
        fm = edit.fontMetrics()
        # 估算总行数：逐 block 显式行 + 长段按宽度软折行
        avail = max(160, edit.viewport().width() - 16)
        lines = 0
        blk = edit.document().firstBlock()
        while blk.isValid():
            w = fm.horizontalAdvance(blk.text())
            lines += max(1, int(w / avail) + (1 if w % avail else 0))
            blk = blk.next()
        lines = max(1, lines)
        # 垂直附加：QSS padding 6×2 + border 1×2 + documentMargin 4×2 + 余量（实测标定）
        target = max(30, min(lines * fm.lineSpacing() + 14, 160))
        if edit.height() != target:
            edit.setFixedHeight(target)

    def _set_status_text(self, text: str):
        """设置标题行状态文本（刷新按钮左侧）；空文本自动隐藏"""
        self._status_lb.setText(text)
        self._status_dot.setVisible(bool(text))
        self._status_lb.setVisible(bool(text))



    def _build_pane_header(self, root, title, kind):
        bar = _PaneHeaderBar(self)
        bar.setObjectName("scmHeader")
        row = QHBoxLayout(bar)
        row.setContentsMargins(3, 0, 8, 0)
        row.setSpacing(2)
        heading = QToolButton(bar)
        heading.setText(title)
        heading.setAccessibleName(title)
        heading.setCheckable(True)
        heading.setChecked(True)
        heading.setAutoRaise(True)
        heading.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        heading.setArrowType(Qt.DownArrow)
        bar.set_heading(heading)
        row.addWidget(heading)
        row.addStretch()
        root.addWidget(bar)
        if kind == "changes":
            self._changes_header, self._changes_heading = bar, heading
            self._filter_btn = TransparentToolButton(FluentIcon.SEARCH, bar)
            self._filter_btn.setToolTip("筛选变更文件")
            self._filter_btn.setCheckable(True)
            self._view_btn = TransparentToolButton(FluentIcon.FOLDER, bar)
            self._view_btn.clicked.connect(self._toggle_changes_view)
            self._changes_refresh = TransparentToolButton(FluentIcon.SYNC, bar)
            self._changes_refresh.setToolTip("刷新更改")
            self._changes_refresh.clicked.connect(lambda: self._async_refresh(0))
            for button in (self._filter_btn, self._view_btn, self._changes_refresh):
                button.setFixedSize(22, 22)
                button.setIconSize(QSize(15, 15))
                row.addWidget(button)
        else:
            self._graph_header, self._graph_heading = bar, heading
            def remote_button(kind, tip, handler):
                button = TransparentToolButton(_git_icon(kind), bar)
                button.setProperty("strokeKind", kind)
                button.setProperty("svgIcon", True)
                button.setFixedSize(22, 22)
                button.setIconSize(QSize(16, 16))
                button.setToolTip(tip)
                button.clicked.connect(handler)
                row.addWidget(button)
                return button

            self._fetch_btn = remote_button("fetch", "获取", self._do_fetch)
            self._pull_btn = remote_button("pull", "拉取", self._do_pull)
            self._push_btn = remote_button("push", "推送", self._do_push)
            self._local_refresh_btn = remote_button("refresh", "刷新", lambda: self._async_refresh(0))
        heading.toggled.connect(self._toggle_pane)
        return bar

    def _build_body(self, root: QVBoxLayout, graph_layout: QVBoxLayout):
        """更改与源代码管理图使用独立的折叠区，共享侧栏高度。"""
        self._path_filter = QLineEdit(self)
        self._path_filter.setPlaceholderText("筛选文件路径")
        self._path_filter.setAccessibleName("筛选变更文件路径")
        self._path_filter.setClearButtonEnabled(True)
        root.addWidget(self._path_filter)
        self._changes_view = ChangesView(self)
        self._changes_view.diff_requested.connect(self._on_diff_request)
        self._changes_view.action_requested.connect(self._on_file_action)
        self._changes_view.context_requested.connect(self._show_file_context)
        self._update_view_button()
        self._scroll = ScrollArea(self)
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.NoFrame)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self._content = QWidget(self._scroll)
        self._content.setStyleSheet("background: transparent;")
        self._content_layout = QVBoxLayout(self._content)
        self._content_layout.setContentsMargins(0, 4, 0, 4)
        self._content_layout.setSpacing(0)
        self._content_layout.setAlignment(Qt.AlignTop)
        self._scroll.setWidget(self._content)

        # 列表、筛选无结果提示、仓库初始化提示共用内容区。
        # 提示用 AlignCenter 水平+垂直居中于内容区，不再贴卡片底部。
        stage = QWidget(self)
        stage.setStyleSheet("background: transparent;")
        self._stage_layout = QGridLayout(stage)
        self._stage_layout.setContentsMargins(0, 0, 0, 0)
        self._changes_stage = stage
        self._stage_layout.addWidget(self._changes_view, 0, 0)
        root.addWidget(stage, 1)
        self._build_pane_header(graph_layout, "图", "graph")
        graph_layout.addWidget(self._scroll, 1)

        self._summary_lb = QLabel(self)
        self._summary_lb.setProperty("keepColor", True)
        self._summary_lb.setAlignment(Qt.AlignCenter)
        self._stage_layout.addWidget(self._summary_lb, 0, 0, Qt.AlignCenter)
        self._summary_lb.hide()
        self._path_filter.textChanged.connect(self._filter_paths)
        self._filter_btn.toggled.connect(self._toggle_filter)

    def _toggle_filter(self, checked):
        self._sync_panes()
        if checked:
            self._path_filter.setFocus()
        else:
            self._path_filter.clear()

    def _filter_paths(self, text):
        self._changes_view.set_filter(text)
        self._update_changes_summary()

    def _update_changes_summary(self):
        is_empty = self._changes_view.model().rowCount() == 0
        self._summary_lb.setText("没有匹配的文件")
        self._summary_lb.setVisible(
            is_empty and self._changes_heading.isChecked() and bool(self._snapshot.get("status")) and self._empty.isHidden()
        )

    def _popup(self, menu, anchor=None, pos=None):
        old = getattr(self, "_popup_menu", None)
        if old is not None and old is not menu:
            try:
                old.close()
                old.deleteLater()
            except RuntimeError:
                pass
        self._popup_menu = menu
        if pos is None:
            anchor = anchor or self._more_btn
            pos = anchor.mapToGlobal(QPoint(0, anchor.height()))
        menu.exec(pos)

    def _show_more_menu(self):
        menu = RoundMenu(parent=self)
        for text, handler in (
            ("暂存全部", self._on_stage_all),
            ("取消暂存全部", self._on_unstage_all),
            ("放弃全部未暂存修改…", self._on_discard_unstaged_all),
            ("搁置当前更改…", self._on_stash_create),
            ("管理搁置…", self._show_stash_menu),
            ("管理分支…", self._show_branch_menu),
            ("修改上次提交…", self._on_amend),
            ("同步更改…", self._sync_changes),
            ("推送", self._do_push), ("拉取", self._do_pull), ("获取", self._do_fetch),
        ):
            action = Action(text, menu, triggered=handler)
            if handler == self._sync_changes:
                action.setEnabled(bool(self._snapshot.get("upstream")))
            menu.addAction(action)
        self._popup(menu)

    def _load_menu_data(self, fn, callback):
        generation = self._generation
        def done(data):
            if generation == self._generation and self.isVisible():
                callback(data)
        self._runner.submit(fn, done, self._on_worker_error)

    def _show_branch_menu(self):
        repo = GitRepo(self._repo_path)
        self._load_menu_data(repo.branch_list,
                             lambda items: self._popup(self._build_branch_menu(items), self._branch_lb))

    def _build_branch_menu(self, branches):
        menu = RoundMenu(parent=self)
        menu.addAction(Action("新建分支…", menu, triggered=self._on_create_branch))
        menu.addSeparator()
        for branch in branches:
            name = branch["name"]
            current = branch.get("current", False)
            elsewhere = branch.get("checked_out_elsewhere", False)
            label = f"{'✓ ' if current else ''}{name}"
            sub = RoundMenu(label, menu)
            switch = Action("切换到此分支", sub, triggered=lambda _=False, n=name: self._on_switch_branch(n))
            switch.setEnabled(not current and not elsewhere)
            sub.addAction(switch)
            delete = Action("删除分支…", sub, triggered=lambda _=False, n=name: self._on_delete_branch(n))
            delete.setEnabled(not current and not elsewhere)
            sub.addAction(delete)
            menu.addMenu(sub)
        return menu

    def _show_stash_menu(self):
        repo = GitRepo(self._repo_path)
        self._load_menu_data(repo.stash_list,
                             lambda items: self._popup(self._build_stash_menu(items)))

    def _build_stash_menu(self, stashes):
        menu = RoundMenu(parent=self)
        menu.addAction(Action("搁置当前更改…", menu, triggered=self._on_stash_create))
        menu.addSeparator()
        if not stashes:
            action = Action("无搁置记录", menu)
            action.setEnabled(False)
            menu.addAction(action)
        for stash in stashes:
            ref = stash["ref"]
            sub = RoundMenu(f"{ref}  {stash['message'][:55]}", menu)
            for kind, title in (("view", "查看内容"), ("apply", "应用并保留"), ("pop", "应用并删除…"), ("drop", "删除…")):
                sub.addAction(Action(title, sub, triggered=lambda _=False, k=kind, r=ref: self._on_stash_action(k, r)))
            menu.addMenu(sub)
        return menu

    def _on_stash_create(self):
        message = _input_ask("搁置当前更改", "搁置说明（不包含未跟踪文件）:", parent=self,
                             confirm_text="搁置", cancel_text="取消")
        if not message:
            return
        repo = GitRepo(self._repo_path)
        self._run_git_async(lambda: repo.stash_push(message or "WIP"),
                            lambda result: self._on_op_done("更改已搁置", result))

    def _on_amend(self):
        if not _confirm_ask("修改上次提交", "将暂存区更改合入上次提交；提交哈希会改变。确定继续吗？", self):
            return
        repo = GitRepo(self._repo_path)
        message = self._commit_input.toPlainText().strip()
        self._run_git_async(lambda: repo.commit(message, amend=True), self._on_commit_done)

    def _file_helper(self, info):
        old = getattr(self, "_file_action_helper", None)
        if old is not None:
            old.deleteLater()
        helper = _FileRowWidget(dict(info), self)
        helper.hide()
        helper._repo_path = self._repo_path
        # 保留行控件原有的完成回调（含成功刷新与失败日志），仅把执行器换成面板队列。
        helper._run_row_async = self._run_git_async
        # 连续操作不同文件时，撤销结果仍由卡片接收，避免回调到已销毁的行。
        helper._on_discard_done = lambda result: self._on_op_done("已撤销更改", result)
        helper.staged_changed.connect(lambda: self._async_refresh(0))
        self._file_action_helper = helper
        return helper

    def _on_file_action(self, action, info):
        if action == "open":
            self._file_helper(info)._open_file()
            return
        if action == "conflict":
            helper = self._file_helper(info)
            self._popup(helper._build_conflict_menu())
            return
        if action == "discard":
            if info.get("staged"):
                self._show_info_bar("info", "无法放弃已暂存更改", "请先取消暂存，再放弃工作区修改")
                return
            if info.get("isDir"):
                entries = info["entries"]
                untracked = sum(i["status"] == "??" for i in entries)
                message = f"撤销 {info['path']}/ 下当前列出的 {len(entries)} 个文件的工作区更改？"
                if untracked:
                    message += f" 其中 {untracked} 个未跟踪文件将被永久删除。"
                repo = GitRepo(self._repo_path)
                if _confirm_ask("撤销目录更改", message, self):
                    self._run_git_async(lambda: repo.discard_entries(entries),
                                        lambda result: self._on_directory_discard_done(result))
            else:
                self._file_helper(info)._on_discard()
            return
        repo = GitRepo(self._repo_path)
        # 目录节点携带 files 列表：一次 git 调用批量处理，避免逐文件刷新
        paths = info["files"] if "files" in info else change_paths(info)
        if action == "unstage":
            fn = lambda: repo.restore_staged(paths)  # noqa: E731
            label = "已取消暂存"
        else:
            fn = lambda: repo.stage_paths(paths)  # noqa: E731
            label = "已暂存"
        if len(paths) > 1:
            label = f"{label} {len(paths)} 个文件"
        self._run_git_async(fn, lambda result: self._on_op_done(label, result))

    def _on_directory_discard_done(self, result):
        self._on_op_done("已撤销目录更改", result)
        if not result.ok:
            self._async_refresh(0)

    def _show_file_context(self, info, pos):
        if "batch_action" in info:
            action = info["batch_action"]
            title = "取消暂存" if action == "unstage" else "暂存"
            menu = RoundMenu(parent=self)
            menu.addAction(Action(f"{title}所选更改", menu, triggered=lambda: self._on_file_action(action, info)))
            if "discard_target" in info:
                menu.addAction(Action("撤销目录更改…", menu, triggered=lambda: self._on_file_action(
                    "discard", info["discard_target"])))
            self._popup(menu, pos=pos)
            return
        helper = self._file_helper(info)
        menu = helper._build_context_menu()
        self._popup(menu, pos=pos)

    def _toggle_changes_view(self):
        mode = "tree" if self._changes_view.mode == "list" else "list"
        self._changes_view.set_mode(mode)
        self._update_view_button()

    def _update_view_button(self):
        tree = self._changes_view.mode == "tree"
        self._view_btn.setIcon(FluentIcon.MENU if tree else FluentIcon.FOLDER)
        self._view_btn.setToolTip("切换为列表" if tree else "切换为文件树")
        self._view_btn.setAccessibleName(self._view_btn.toolTip())

    def _toggle_pane(self):
        self._sync_panes()
        if self.sender() is self._graph_heading and self._graph_heading.isChecked():
            self._async_refresh(0)

    def _sync_panes(self):
        available = self._empty.isHidden()
        self._empty_box.setVisible(not available)
        changes = self._changes_heading.isChecked() and available
        graph = self._graph_heading.isChecked() and available
        self._more_btn.setEnabled(available and bool(self._repo_path))
        # 标题位的仓库名常驻：无仓库时退回标题文字，避免整行只剩右侧按钮
        for widget in (self._repo_icon, self._branch_icon, self._branch_lb):
            widget.setVisible(available)
        self._repo_sync.setVisible(available and bool(self._repo_sync.text()))
        if not available:
            self._repo_name.setText("源代码管理")
            self._repo_name.setToolTip("")
        self._changes_header.setVisible(available)
        self._graph_header.setVisible(available)
        self._changes_heading.setArrowType(Qt.DownArrow if changes else Qt.RightArrow)
        self._graph_heading.setArrowType(Qt.DownArrow if graph else Qt.RightArrow)
        self._action_panel.setVisible(changes)
        self._changes_refresh.setVisible(changes)
        self._view_btn.setVisible(changes)
        self._filter_btn.setVisible(changes)
        self._path_filter.setVisible(changes and self._filter_btn.isChecked())
        self._changes_stage.setVisible(changes or not available)
        self._changes_view.setVisible(changes)
        self._scroll.setVisible(graph)
        self._pane_filler.setVisible(available and not (changes or graph))
        state = (available, changes, graph)
        if state != self._pane_state:
            self._pane_state = state
            for idx, (expanded, header) in enumerate(((changes or not available, self._changes_header),
                                                      (graph, self._graph_header))):
                pane = self._splitter.widget(idx)
                pane.setVisible(available or idx == 0)
                pane.setMaximumHeight(16777215 if expanded else header.sizeHint().height())
            self._splitter.handle(1).setEnabled(changes and graph)
            self._splitter.setMaximumHeight(16777215 if changes or graph or not available else
                                            self._changes_header.sizeHint().height() + self._graph_header.sizeHint().height() + 4)
            if changes and graph:
                self._splitter.setSizes([self._split_ratio * 100, (100 - self._split_ratio) * 100])
        self._update_changes_summary()

    def _remember_split(self, *_):
        top, bottom = self._splitter.sizes()
        if self._pane_state == (True, True, True) and top and bottom:
            self._split_ratio = round(100 * top / (top + bottom))
            self._settings.setValue("changes_height_percent", self._split_ratio)

    def _clear_history(self):
        self._expanded_row = None
        while self._content_layout.count():
            item = self._content_layout.takeAt(0)
            if item.widget():
                item.widget().hide()
                item.widget().deleteLater()


    def _build_empty_state(self):
        """空状态提示"""
        self._empty = QLabel("输入命令 /git-panel 打开 Git 控制面板", self)
        self._empty.setAlignment(Qt.AlignCenter)
        self._empty.setStyleSheet(
            f"color: {_text_color(secondary=True)}; background: transparent; "
            "font-size: 13px; padding: 40px;"
        )
        self._empty.setVisible(False)
        empty_box = QWidget(self)
        controls = QVBoxLayout(empty_box)
        controls.addWidget(self._empty, 0, Qt.AlignCenter)
        self._init_btn = QPushButton("初始化仓库", empty_box)
        self._init_btn.clicked.connect(self._init_repository)
        self._init_btn.hide()
        controls.addWidget(self._init_btn, 0, Qt.AlignCenter)
        self._empty_box = empty_box
        self._stage_layout.addWidget(empty_box, 0, 0, Qt.AlignCenter)
        empty_box.hide()

    def _init_repository(self):
        path = self._repo_path
        if not path or not _confirm_ask("初始化 Git 仓库", f"在以下目录创建 Git 仓库？\n{path}", self):
            return
        self._run_git_async(GitRepo(path).init, lambda result: self._on_op_done("仓库已初始化", result))

    # ── 比例高度 ──

    def sizeHint(self):
        from PyQt5.QtCore import QSize
        base = super().sizeHint()
        win = self.window()
        if win and win.height() > 0:
            return QSize(max(base.width(), 200), int(win.height() * 0.85))
        return base

    def showEvent(self, event):
        super().showEvent(event)
        self._poll_timer.start()
        win = self.window()
        if win:
            win.installEventFilter(self)
            self.updateGeometry()

    def hideEvent(self, event):
        self._poll_timer.stop()
        debounce = getattr(self, "_refresh_debounce", None)
        if debounce is not None:
            debounce.stop()
        super().hideEvent(event)

    def eventFilter(self, obj, event):
        from PyQt5.QtCore import QEvent
        if obj is self.window() and event.type() == QEvent.Resize:
            self.updateGeometry()
        return super().eventFilter(obj, event)

    # ── 异步刷新 ──

    def _async_refresh(self, delay: int = 300, silent: bool = False):
        """后台获取所有 Git 数据（300ms 去抖：连续触发合并为一次）

        silent=True 供后台轮询使用：不显示「加载中…」、失败也不弹 InfoBar。
        去抖期间只要有一个非静默请求加入，合并后的刷新就恢复可见加载态。
        """
        if getattr(self, "_refresh_debounce", None) is None:
            self._refresh_debounce = QTimer(self)
            self._refresh_debounce.setSingleShot(True)
            self._refresh_debounce.timeout.connect(self._do_async_refresh)
        self._pending_silent = silent and getattr(self, "_pending_silent", True)
        self._refresh_debounce.start(delay)

    def _do_async_refresh(self):
        """请求捕获仓库和页面；同类等待请求合并，写操作不会被刷新拦截。"""
        if self._disposed:
            return
        silent = getattr(self, "_pending_silent", True)
        self._pending_silent = True
        self._apply_latest_theme()
        repo, generation = self._project_path, self._generation
        history = self._graph_heading.isChecked()
        limit = getattr(self, "_log_limit", 30)
        if not silent:
            self._set_loading(True)

        def done(data):
            if generation != self._generation or repo != self._project_path:
                return
            self._on_refresh_done(data, silent)

        def error(message):
            if generation == self._generation:
                self._on_refresh_error(message, silent)

        self._runner.submit(
            lambda: GitPanelCard._fetch_all_data(repo, history, limit),
            done, error, key="refresh",
        )

    @staticmethod
    def _fetch_all_data(repo: str, history: bool = False, log_limit: int = 30) -> dict:
        """纯后台读取，变更页不查询日志、搁置和分支列表。"""
        if not repo:
            return {"error": "未获取到项目路径"}
        root = GitRepo(repo).worktree_root()
        if not root.ok:
            if root.code == 128 and "not a git repository" in root.stderr.lower() and os.path.isdir(repo):
                return {"error": "当前项目不是 Git 仓库", "can_init": True}
            return {"error": root.error_message, "transient_error": True}
        g = GitRepo(root.stdout)
        sv2 = g.status_v2()
        if sv2.get("error"):
            return {"error": sv2["error"], "transient_error": True}
        data = {
            "branch": sv2["branch"], "ahead": sv2["ahead"],
            "behind": sv2["behind"], "status": sv2["items"], "root": root.stdout,
            "upstream": sv2.get("upstream", ""),
        }
        if history:
            data["log"] = g.log(log_limit)
        return data


    def _on_refresh_done(self, data: dict, silent: bool = False):
        if silent:
            self._is_loading = False
        else:
            self._set_loading(False)

        if data.get("error"):
            # 刷新失败时保留上次成功读取的仓库快照。
            if data.get("transient_error") and self._snapshot:
                if not silent:
                    self._show_info_bar("error", "刷新失败", data["error"][:200])
                return
            self._init_btn.setVisible(bool(data.get("can_init")))
            self._empty.setText(data["error"])
            self._empty.setVisible(True)
            self._summary_lb.hide()
            self._set_status_text("")
            self._branch_lb.setText("")
            self._sync_panes()
            self._update_commit_availability()
            return

        self._repo_path = data.get("root", self._repo_path)
        self._empty.hide()
        self._sync_panes()
        self._render_content(data)

    def _preserve_scroll_pos(self):
        """刷新前保存滚动位置，渲染重建后恢复（避免列表刷新滚回顶部）"""
        self._saved_scroll_pos = self._scroll.verticalScrollBar().value()

    def _restore_scroll_pos(self):
        """内容重建完成后恢复滚动位置。

        延迟到事件循环下一次迭代：清空/重建后布局尚未定型，
        立即 setValue 会被后续布局重置；且需 clamp 到新内容的最大值。
        """
        pos = getattr(self, "_saved_scroll_pos", None)
        if pos is None:
            return
        self._saved_scroll_pos = None
        sb = self._scroll.verticalScrollBar()
        sb.setValue(min(pos, sb.maximum()))

    def _on_refresh_error(self, err: str, silent: bool = False):
        if not silent:
            self._set_loading(False)
        if silent and self._snapshot:
            # 后台轮询失败：保留旧内容，只记日志，不反复弹错误条
            logger.warning(f"[git-panel] 后台刷新失败: {err[:200]}")
            return
        if self._snapshot:
            self._show_info_bar("error", "刷新失败", err[:200])
            return
        self._init_btn.hide()
        self._empty.setText(f"加载失败: {err[:80]}")
        self._empty.setVisible(True)
        self._summary_lb.hide()
        self._sync_panes()
        logger.error(f"[git-panel] 数据加载失败: {err}")

    def _set_loading(self, loading: bool):
        self._is_loading = loading
        if loading:
            self._set_status_text("加载中…")
        else:
            self._set_status_text("")

    # ── 渲染内容 ──

    def _render_content(self, data: dict):
        """按快照增量更新；相同状态不重建模型与历史控件。"""
        self._snapshot.update(data)
        branch = data.get("branch", "")
        ahead, behind = data.get("ahead", 0), data.get("behind", 0)
        sync = f"{behind}↓ {ahead}↑" if ahead or behind else ""
        self._push_btn.setToolTip(f"推送（领先 {ahead} 个提交）")
        self._pull_btn.setToolTip(f"拉取（落后 {behind} 个提交）")
        items = data.get("status", [])
        self._changes_view.set_items(items)
        repo_name = os.path.basename(os.path.normpath(self._repo_path))
        self._repo_name.setText(repo_name or "源代码管理")
        self._repo_name.setToolTip(self._repo_path)
        self._branch_lb.setText(f"{branch}{'*' if items else ''}")
        self._branch_lb.setToolTip(f"{branch} · 点击管理分支")
        # 领先/落后状态：纯展示，无差异时隐藏；同步操作走「图」标题栏与更多菜单
        self._repo_sync.setText(sync)
        self._repo_sync.setToolTip(f"落后 {behind} · 领先 {ahead}" if sync else "")
        self._repo_sync.setVisible(bool(sync) and self._empty.isHidden())
        self._commit_input.setPlaceholderText(f"消息（Ctrl+Enter 提交到 {branch}）" if branch else "提交消息")
        self._update_commit_availability(items)
        # 有变更时或历史页不显示状态标签；变更页且工作区干净时居中显示。
        self._update_changes_summary()
        if "log" not in data:
            return
        fingerprint = repr((data["log"], branch, ahead, data.get("upstream")))
        if self._history_fingerprint == fingerprint:
            return
        self._history_fingerprint = fingerprint
        expanded = getattr(self, "_expanded_row", None)
        expanded_hash = expanded.info().get("hash") if expanded is not None else None
        self._preserve_scroll_pos()
        self._clear_history()
        self._render_history(data)
        if expanded_hash:
            for row in self._content.findChildren(_CommitRowWidget):
                if row.info().get("hash") == expanded_hash:
                    self._on_commit_row_expand(row)
                    break
        self._scroll_timer.start(0)

    def _update_commit_availability(self, items=None):
        """根据提交模式和快照启用主操作按钮。"""
        if items is None:
            items = self._snapshot.get("status", [])
        has_any = bool(items)
        has_staged = any(bool(item.get("staged")) for item in items)
        enabled = has_staged if self._commit_mode in {"commit", "commit_push"} else has_any
        if not self._repo_path or not self._empty.isHidden() or self._commit_busy or any(item["status"] in _CONFLICT_STATUS for item in items):
            enabled = False
        self._sync_primary = bool(not has_any and self._snapshot.get("upstream")
                                  and (self._snapshot.get("ahead") or self._snapshot.get("behind")))
        if self._sync_primary:
            counts = " ".join(f"{n}{arrow}" for key, arrow in (("behind", "↓"), ("ahead", "↑"))
                              if (n := self._snapshot.get(key)))
            self._commit_btn.setText(f"同步更改 {counts}")
            self._commit_btn.setIcon(FluentIcon.SYNC.icon(color=QColor("white")))
            self._commit_btn.setToolTip("从上游拉取，然后推送本地提交")
            enabled = not self._sync_busy and not self._commit_busy and self._empty.isHidden()
        else:
            self._commit_btn.setText(_COMMIT_MODE_LABELS[self._commit_mode])
            self._commit_btn.setIcon(FluentIcon.ACCEPT.icon(color=QColor("white")))
            self._commit_btn.setToolTip("提交更改")
        self._commit_drop.setVisible(not self._sync_primary)
        self._commit_sep.setVisible(not self._sync_primary)
        self._commit_btn.setEnabled(enabled)

    def _primary_action(self):
        if self._sync_primary:
            self._sync_changes()
        else:
            self._on_commit()

    def _render_history(self, data: dict):
        log = data.get("log", [])
        log_content = QWidget()
        ll = QVBoxLayout(log_content)
        ll.setContentsMargins(0, 0, 0, 0)
        ll.setSpacing(0)
        if log:
            if data.get("upstream") and data.get("ahead"):
                outgoing = QLabel(f"  ↑  传出更改   {data.get('branch', '')}", log_content)
                outgoing.setTextFormat(Qt.PlainText)
                outgoing.setFixedHeight(_ROW_H)
                outgoing.setProperty("keepColor", True)
                outgoing.setStyleSheet(f"color: {self._cached_tcs}; font-size: {max(11, self._cached_fs - 1)}px;")
                ll.addWidget(outgoing)
            max_lanes = _compute_lanes(log, branch_name=data.get("branch", ""))
            for item in log:
                row = _CommitRowWidget(item, graph_lanes=max_lanes, theme=self._theme_snapshot())
                row.expand_toggled.connect(self._on_commit_row_expand)
                row.detail_requested.connect(self._on_commit_detail)
                row.commit_action.connect(self._on_commit_row_action)
                ll.addWidget(row)
            # 返回条数打满请求上限 → 可能还有更早提交，展示「加载更多」
            if len(log) >= getattr(self, "_log_limit", 30):
                more_btn = QPushButton(f"加载更多（已显示 {len(log)} 条）", self)
                more_btn.setFixedHeight(26)
                more_btn.setCursor(Qt.PointingHandCursor)
                more_btn.setStyleSheet(
                    f"QPushButton {{ background: rgba(128,128,128,0.08); border: none; border-radius: 4px; "
                    f"color: {self._cached_tcs}; font-family: '{self._cached_ff}'; "
                    f"font-size: {max(self._cached_fs - 2, 10)}px; }}"
                    "QPushButton:hover { background: rgba(128,128,128,0.16); }"
                )
                more_btn.clicked.connect(self._on_load_more_commits)
                ll.addWidget(more_btn)
        else:
            no_log = QLabel("  无提交记录", log_content)
            no_log.setStyleSheet(
                f"background: transparent; color: {self._cached_tcs}; font-size: 12px; "
                "padding: 12px 16px;"
            )
            ll.addWidget(no_log)

        self._content_layout.addWidget(log_content)

        # 只对新建历史控件应用已捕获主题，不重复读取宿主上下文。
        self._retheme()

    # ── AI 生成提交描述 ──

    def _on_ai_generate(self):
        """根据暂存区 diff 由 AI 生成提交描述（异步，回填输入框）"""
        # 不以 _is_loading 拦截：AI 生成自行读取 git diff，与面板刷新无冲突；
        # 此前刷新窗口期点击会被静默丢弃，表现为「第一次点没反应」
        if not self._repo_path:
            return
        if getattr(self, "_ai_task_running", False):
            self._on_ai_cancel()  # 生成中再点同一按钮 = 停止
            return
        ctx = self._context_provider() if self._context_provider else {}
        main_widget = ctx.get("main_widget")
        if main_widget is None:
            self._show_info_bar("info", "AI 生成", "需要宿主环境（无法获取模型配置）")
            return
        repo = GitRepo(self._repo_path)
        override = resolve_model(
            load_plugin_text_config("commit_provider", ""),
            load_plugin_text_config("commit_model", ""),
        )
        llm = get_llm_config(
            override_provider=override[0] if override else None,
            override_model=override[1] if override else None,
        )
        if not llm:
            self._show_info_bar("info", "AI 生成", "未找到模型配置，请先在系统设置配置模型")
            return
        system = load_plugin_text_config("commit_prompt", DEFAULT_COMMIT_PROMPT)
        pool = getattr(main_widget, "_gen_thread_pool", None) or QThreadPool.globalInstance()
        services = ctx.get("services")
        token = object()
        self._ai_request = token
        self._ai_draft = self._commit_input.toPlainText()
        self._ai_task_running = True
        self._set_ai_running(True)

        def prepare():
            files = repo.staged_file_diffs(_AI_PER_FILE_LIMIT)
            prompt = GitPanelCard._build_commit_user_prompt(repo, files) if files else ""
            return [f["path"] for f in files], prompt

        def ready(result):
            if self._ai_request is not token:
                return
            paths, prompt = result
            if not paths:
                self._on_ai_cancel(notify=False)
                self._show_info_bar("info", "AI 生成", "暂存区为空，请先暂存要提交的文件")
                return
            self._ai_files = paths
            signals = _AISignals()
            self._ai_signals = signals
            signals.done.connect(self._on_ai_done)
            signals.error.connect(self._on_ai_error)
            signals.status.connect(self._on_ai_status)
            task = _AIGenerateTask(system, prompt, {**llm, **_COMMIT_AI_PARAMS}, signals, services=services)
            self._ai_task = task
            pool.start(task)

        def failed(message):
            if self._ai_request is token:
                self._on_ai_cancel(notify=False)
                self._show_info_bar("error", "读取暂存区失败", message)
        self._runner.submit(prepare, ready, failed)

    @staticmethod
    def _build_commit_user_prompt(repo, files) -> str:
        """拼装 AI 生成提交描述的 user 消息

        对齐 VSCode Copilot 的四层信息：
        0. 提交范围硬约束——声明本次提交仅含下列文件，工作区其余改动不在输入内
        1. 仓库详情（仓库名/分支名）——给模型定位上下文
        2. 变更文件清单（状态 + 增删行数）——即使大文件 diff 被截，也不漏文件
        3. 逐文件 diff（单文件超限才截断，带显式标记；按改动量降序）
        另附最近提交首行作风格参考（明确标注不可照抄）。
        """
        repo_name = os.path.basename(os.path.normpath(repo.cwd)) or repo.cwd
        branch = repo.branch() or "(detached)"
        total_add = sum(f["add"] for f in files)
        total_del = sum(f["del"] for f in files)

        # 总预算裁剪：装得下的才附 diff，装不下的降级为清单条目。
        # 不强制放入超大首文件（会把预算占满，挤掉信息密度更高的小文件 diff）；
        # 但若一个都装不下（单文件改动超大），至少截断首文件进预算，避免完全没有 diff 可读。
        included, used = [], 0
        for f in files:
            cost = len(f["diff"])
            if used + cost <= _AI_TOTAL_DIFF_BUDGET:
                included.append(f)
                used += cost
        if not included and files:
            head = dict(files[0])
            cut = max(_AI_TOTAL_DIFF_BUDGET - 200, 1000)
            head["diff"] = (
                head["diff"][:cut]
                + f"\n... [此文件 diff 因总预算截断，原始 {len(head['diff'])} 字符]\n"
            )
            head["truncated"] = True
            included = [head]
        included_paths = {f["path"] for f in included}
        omitted = len(files) - len(included_paths)

        # 范围硬约束置顶：模型看不到工作区，但会按仓库名/文件名「合理推测」，
        # 一旦推测出未暂存的改动就表现为描述越界（用户报的「提到了我没暂存的改动」）。
        # 显式声明提交集 = 下列文件，才压得住这种扩散。
        lines = [
            "# 提交范围（硬约束）",
            f"本次提交包含且仅包含下列 {len(files)} 个文件的暂存区快照。",
            "工作区里尚未暂存的改动、未跟踪文件、以及清单之外的任何内容都不属于本次提交："
            "不要描述、不要推测、不要提及，也不要因为仓库里还有其他改动而扩展描述范围。",
            "",
            "# 仓库详情",
            f"仓库名：{repo_name}",
            f"分支名：{branch}",
            "",
            f"# 变更文件（{len(files)} 个，+{total_add} −{total_del}）",
        ]
        for f in files:
            tags = []
            if f["truncated"]:
                tags.append("diff 已截断")
            if f["path"] not in included_paths:
                tags.append("diff 未包含")
            suffix = f"（{'；'.join(tags)}）" if tags else ""
            lines.append(f"  {f['status']} {f['path']}  (+{f['add']} −{f['del']}){suffix}")
        if omitted:
            lines.append(
                f"  ※ 其余 {omitted} 个文件因体积超限未附 diff，请根据文件清单概括其改动。"
            )

        # 风格样例：自己的提交优先，无则用仓库近期提交
        samples: list = []
        try:
            author = repo.user_name()
            samples = repo.recent_subjects(5, author) if author else []
            if not samples:
                samples = repo.recent_subjects(5)
        except Exception as e:  # 样例仅辅助，取不到不影响生成
            logger.debug(f"[git-panel] 获取近期提交失败: {e}")
        if samples:
            lines += ["", "# 最近提交（仅参考风格，不要照抄）"]
            lines += [f"  - {s}" for s in samples]

        lines += ["", "# 代码改动"]
        for f in included:
            lines += [f"## {f['path']} ({f['status']})", f["diff"].rstrip(), ""]
        return "\n".join(lines)

    def _on_ai_cancel(self, notify=True):
        """停止 AI 生成：打断后台 turn，按钮立即复位（迟到结果由任务侧静默丢弃）"""
        task = getattr(self, "_ai_task", None)
        if task is not None:
            task.cancel()
        self._ai_task = None
        self._ai_task_running = False
        self._ai_files = []
        self._set_ai_running(False)
        self._ai_request = self._ai_signals = None
        if notify:
            self._show_info_bar("info", "AI 生成", "已停止生成")

    def _set_ai_running(self, running: bool):
        """AI 按钮状态机：空闲=机器人图标；生成中=停止图标（点击可取消）"""
        if running:
            self._ai_btn.setIcon(FluentIcon.PAUSE)
            self._ai_btn.setToolTip("正在生成提交描述，点击停止")
        else:
            self._ai_btn.setIcon(FluentIcon.ROBOT)
            self._ai_btn.setToolTip("根据暂存区变更由 AI 生成提交描述（失败自动重试）")

    def _on_ai_done(self, message: str):
        if self.sender() is not self._ai_signals or self._ai_request is None:
            return
        self._ai_request = self._ai_signals = None
        self._ai_task_running = False
        self._ai_task = None
        self._set_ai_running(False)
        paths = list(getattr(self, "_ai_files", []) or [])
        self._ai_files = []
        if message:
            if self._commit_input.toPlainText() != self._ai_draft:
                self._show_info_bar("info", "提交消息已编辑，保留当前草稿", message)
                return
            self._commit_input.setPlainText(message)
            if paths:
                names = "、".join(os.path.basename(p) for p in paths[:3])
                more = (f" 等 {len(paths)} 个暂存文件" if len(paths) > 3
                        else f"（{len(paths)} 个暂存文件）")
                content = f"已生成，依据：{names}{more}；可编辑后提交"
            else:
                content = "已生成提交描述，可编辑后提交"
            self._show_info_bar("success", "AI 生成", content)
        else:
            self._show_info_bar("info", "AI 生成", "模型返回为空")

    def _on_ai_error(self, err: str):
        if self.sender() is not self._ai_signals or self._ai_request is None:
            return
        self._ai_request = self._ai_signals = None
        self._ai_task_running = False
        self._ai_task = None
        self._ai_files = []
        self._set_ai_running(False)
        self._show_info_bar("error", f"AI 生成失败（已重试 {_AI_MAX_ATTEMPTS} 次）", (err or "")[:80])

    def _on_ai_status(self, msg: str):
        """自动重试进度提示"""
        if self.sender() is self._ai_signals and self._ai_request is not None:
            self._show_info_bar("info", "AI 生成", msg)

    # ── Git 操作 ──

    def _apply_commit_bar_style(self):
        """提交条样式：整条实心蓝圆角（随深浅色取面板 accent），白字居中，跟主题字体"""
        ff, fs = self._cached_ff, self._cached_fs
        dark = isDarkTheme()
        bg = "#0078d4" if dark else "#005fb8"
        self._commit_bar.setStyleSheet(
            f"#commitBar {{ background: {bg}; border: none; border-radius: 3px; }}"
            f"#commitMain {{ background: transparent; border: none; color: white; "
            f"padding: 0px 12px; font-family: '{ff}'; font-size: {max(fs - 2, 11)}px; }}"
            "#commitMain:disabled { color: rgba(255,255,255,0.55); }"
            "#commitMain:hover { background: rgba(255,255,255,0.12); "
            "border-radius: 6px 0px 0px 6px; }"
            "#commitMain:pressed { background: rgba(255,255,255,0.22); }"
            "#commitDrop { background: transparent; border: none; border-radius: 0px; "
            "color: white; font-size: 14px; padding: 0px; }"
            "#commitDrop:hover { background: rgba(255,255,255,0.12); "
            "border-radius: 0px 6px 6px 0px; }"
            "#commitDrop:pressed { background: rgba(255,255,255,0.22); }"
        )
        self._commit_btn.setFont(_pixel_font(ff, max(10, fs - 2)))
        self._commit_drop.setFont(_pixel_font(ff, 12))

    def _show_commit_menu(self):
        """下拉箭头：菜单位于 ▾ 正下方，右缘对齐箭头右缘，宽度自适应内容"""
        menu = self._mode_menu
        menu.view.setMinimumWidth(0)  # 收缩到内容宽，勿撑满条宽
        menu.adjustSize()  # 先算准尺寸，否则 width()==0 对齐坐标偏
        g = self._commit_drop.mapToGlobal(QPoint(0, 0))
        x = g.x() + self._commit_drop.width() - menu.width()
        y = g.y() + self._commit_drop.height()
        menu.exec(QPoint(x, y))

    def _set_commit_mode(self, mode: str):
        """切换提交模式（下拉选择，主按钮文字与执行行为跟随）"""
        if mode not in _COMMIT_MODE_LABELS:
            return
        self._commit_mode = mode
        self._settings.setValue("commit_mode", mode)
        self._commit_btn.setText(_COMMIT_MODE_LABELS[mode])
        for act in self._mode_menu.actions():
            act.setChecked(act.text() == _COMMIT_MODE_LABELS[mode])
        self._update_commit_availability()

    def _on_commit(self):
        """按当前提交模式执行：普通提交 / 提交并推送 / 暂存全部并提交"""
        if self._sync_primary or not self._commit_btn.isEnabled():
            return
        msg = self._commit_input.toPlainText().strip()
        if not msg:
            self._show_info_bar("info", "提交信息不能为空", "")
            return
        mode = self._commit_mode
        if not self._repo_path:
            self._show_info_bar("info", "未获取到项目路径", "")
            return
        repo = GitRepo(self._repo_path)
        def commit():
            if mode == "stage_commit":
                result = repo.add_all()
                if not result.ok:
                    return result
            return repo.commit(msg)
        self._set_status_text("提交中…")
        self._commit_busy = True
        self._commit_btn.setEnabled(False)
        self._run_git_async(commit, lambda r: self._on_commit_done(r, mode))

    def _on_commit_done(self, result: Optional[GitResult] = None, mode: str = "commit"):
        self._commit_busy = False
        self._update_commit_availability()
        if result is not None:
            if result.ok:
                self._set_status_text("提交成功")
            else:
                self._set_status_text(f"提交失败: {result.stderr[:50]}")
                logger.error(f"[git-panel] commit 失败: {result.error_message}")
                self._status_timer.start(3000)
                return
        else:
            self._set_status_text("提交成功")
        self._commit_input.setPlainText("")
        if mode == "commit_push" and result is not None and result.ok:
            self._do_push()
            return
        self._async_refresh(0)

    def _on_stash_action(self, action: str, ref: str):
        """处理 stash 操作"""
        if action == "view":
            if not self._repo_path:
                return
            dialog = _StashDetailDialog(self._repo_path, ref, self,
                                        ff=self._cached_ff, fs=self._cached_fs)
            dialog.exec_()
            dialog.deleteLater()
            return
        if action == "drop":
            if not _confirm_ask("确认删除搁置", f"确定要删除 {ref} 吗？", self):
                return
        elif action == "pop":
            if not _confirm_ask("确认弹出搁置", f"确定要弹出 {ref} 吗？\n此操作会应用并删除该搁置。", self):
                return
        idx = 0
        m = re.search(r"stash@\{(\d+)\}", ref)
        if m:
            idx = int(m.group(1))
        g = GitRepo(self._repo_path)
        if action == "apply":
            fn = lambda: g.stash_apply(idx)
        elif action == "pop":
            fn = lambda: g.stash_pop(idx)
        else:
            fn = lambda: g.stash_drop(idx)
        self._set_status_text(f"{action} {ref}…")
        self._run_git_async(
            fn,
            lambda r: self._on_op_done(f"{action.capitalize()} 成功", r),
        )

    def _on_switch_branch(self, name: str):
        """切换分支"""
        self._set_status_text(f"切换到 {name}…")
        repo = GitRepo(self._repo_path)
        self._run_git_async(
            lambda: repo.branch_checkout(name),
            lambda r: self._on_op_done(f"已切换到 {name}", r),
        )

    def _on_delete_branch(self, name: str):
        """删除分支"""
        if not _confirm_ask("确认删除分支", f"确定要删除分支「{name}」吗？", self):
            return
        self._set_status_text(f"删除 {name}…")
        repo = GitRepo(self._repo_path)
        self._run_git_async(
            lambda: repo.branch_delete(name),
            lambda r: self._on_op_done(f"已删除 {name}", r),
        )

    def _on_create_branch(self):
        """创建新分支"""
        branch_name = _input_ask("新建分支", "输入分支名:", parent=self,
                             confirm_text="创建", cancel_text="取消")
        if not branch_name:
            return
        self._set_status_text(f"创建分支 {branch_name}…")
        repo = GitRepo(self._repo_path)
        self._run_git_async(
            lambda: repo.branch_create(branch_name),
            lambda r: self._on_op_done(f"已创建并切换到 {branch_name}", r),
        )

    def _on_stage_all(self):
        """全部暂存"""
        self._set_status_text("暂存中…")
        repo = GitRepo(self._repo_path)
        self._run_git_async(
            lambda: repo.add_all(),
            lambda r: self._on_op_done("已暂存所有修改", r),
        )

    def _on_unstage_all(self):
        """全部取消暂存"""
        self._set_status_text("取消暂存中…")
        repo = GitRepo(self._repo_path)
        self._run_git_async(
            lambda: repo.restore_staged(["."]),
            lambda r: self._on_op_done("已取消暂存所有修改", r),
        )

    def _on_discard_unstaged_all(self):
        """放弃所有未暂存修改（已跟踪恢复 + 未跟踪删除，已暂存不受影响）"""
        if not _confirm_ask(
            "确认放弃未暂存修改",
            "确定要放弃所有未暂存修改吗？\n"
            "已跟踪文件将恢复原状，未跟踪文件将被删除。\n"
            "已暂存内容不受影响。此操作不可恢复！",
            self,
        ):
            return
        self._set_status_text("放弃中…")
        repo = GitRepo(self._repo_path)
        self._run_git_async(
            lambda: repo.discard_unstaged_all(),
            lambda r: self._on_op_done("已放弃所有未暂存修改", r),
        )

    def _on_diff_request(self, path: str, staged: bool, status: str):
        """打开 Diff 预览对话框"""
        original = next((item.get("original_path", "") for item in self._snapshot.get("status", [])
                         if item["path"] == path and item["staged"] == staged), "")
        dialog = _DiffDialog(self._repo_path, path, staged, status, self,
                             ff=self._cached_ff, fs=self._cached_fs, original=original)
        repo, generation = GitRepo(self._repo_path), self._generation
        def apply_hunk(patch):
            if generation != self._generation:
                return
            message = "已取消暂存改动块" if staged else "已暂存改动块"
            self._run_git_async(lambda: repo.update_hunk(path, staged, patch),
                                lambda result: self._on_op_done(message, result))
        dialog.hunk_requested.connect(apply_hunk)
        dialog.exec_()
        dialog.deleteLater()

    def _on_commit_detail(self, hash_: str):
        """双击提交行：打开 Commit 详情对话框（完整 diff）"""
        if not self._repo_path:
            return
        dialog = _CommitDetailDialog(self._repo_path, hash_, self,
                                     ff=self._cached_ff, fs=self._cached_fs)
        dialog.exec_()
        dialog.deleteLater()

    def _on_commit_row_expand(self, row):
        """展开/收起提交的文件列表（同刻最多展开一行）"""
        prev = getattr(self, "_expanded_row", None)
        if prev is not None and prev is not row:
            prev.collapse()
            self._expanded_row = None
        if row.is_expanded():
            row.collapse()
            self._expanded_row = None
        else:
            files = _CommitFilesWidget(row.info(), theme=self._theme_snapshot())
            files.file_requested.connect(self._on_commit_file_diff)
            row.expand(files)
            self._expanded_row = row

    def _on_commit_file_diff(self, hash_: str, path: str):
        """点击展开列表中的文件：打开单文件 diff"""
        if not self._repo_path:
            return
        dialog = _CommitDetailDialog(self._repo_path, hash_, self, file_path=path,
                                     ff=self._cached_ff, fs=self._cached_fs)
        dialog.exec_()
        dialog.deleteLater()

    def _on_load_more_commits(self):
        """提交图「加载更多」：请求上限 +30 后全量刷新"""
        self._log_limit = getattr(self, "_log_limit", 30) + 30
        self._async_refresh()

    def _on_commit_row_action(self, action: str, hash_: str):
        """提交历史右键动作（checkout / revert / reset:soft|mixed|hard）"""
        if not self._repo_path or self._is_loading:
            return
        short = hash_[:7]
        g = GitRepo(self._repo_path)

        if action == "checkout":
            if not _confirm_ask(
                "检出此提交",
                f"确定检出 {short} 吗？\n将进入 detached HEAD 状态；切回分支用「分支」区的分支名即可。",
                self,
            ):
                return
            self._set_status_text("检出中…")
            self._run_git_async(
                lambda: g.checkout_commit(hash_),
                lambda r: self._on_op_done(f"已检出 {short}（detached HEAD）", r),
            )
        elif action == "revert":
            if not _confirm_ask(
                "还原此提交",
                f"确定还原 {short} 吗？\n将生成一条逆向提交（自动提交，不需手动输入信息）。",
                self,
            ):
                return
            self._set_status_text("还原中…")
            self._run_git_async(
                lambda: g.revert_commit(hash_),
                lambda r: self._on_op_done(f"已还原 {short}", r),
            )
        elif action.startswith("reset:"):
            mode = action.split(":", 1)[1]
            warn = {
                "soft": "之后的改动将全部保留在暂存区",
                "mixed": "之后的改动将全部保留在工作区（未暂存）",
                "hard": "之后的全部改动将被丢弃，不可恢复！",
            }[mode]
            if not _confirm_ask(
                "重置分支到此提交",
                f"确定把当前分支重置到 {short} 吗？（--{mode}）\n{warn}",
                self,
            ):
                return
            self._set_status_text("重置中…")
            self._run_git_async(
                lambda: g.reset_commit(hash_, mode),
                lambda r: self._on_op_done(f"已重置到 {short}（--{mode}）", r),
            )

    def _sync_changes(self):
        upstream = self._snapshot.get("upstream")
        if self._sync_busy or not upstream or not _confirm_ask("同步更改", f"从 {upstream} 拉取，然后推送本地提交？", self):
            return
        repo = GitRepo(self._repo_path)
        def sync():
            pulled = repo.pull_rebase()
            return repo.push() if pulled.ok else pulled
        self._set_sync_busy(True)
        self._set_status_text("同步中…")
        self._run_git_async(sync, lambda res: self._on_sync_done("同步完成", res))

    def _do_push(self):
        """推送本地提交到远程（无 upstream 时自动 --set-upstream）"""
        if not self._repo_path:
            return
        self._set_sync_busy(True)
        self._set_status_text("推送中…")
        repo = GitRepo(self._repo_path)
        self._run_git_async(
            repo.push,
            lambda r: self._on_sync_done("Push 完成", r),
        )

    def _do_pull(self):
        """拉取远程更新（rebase --autostash，失败回退普通 pull）"""
        if not self._repo_path:
            return
        self._set_sync_busy(True)
        self._set_status_text("拉取中…")
        repo = GitRepo(self._repo_path)
        self._run_git_async(
            repo.pull_rebase,
            lambda r: self._on_sync_done("Pull 完成", r),
        )

    def _do_fetch(self):
        """获取远程所有分支更新"""
        if not self._repo_path:
            return
        self._set_sync_busy(True)
        self._set_status_text("获取中…")
        repo = GitRepo(self._repo_path)
        self._run_git_async(
            repo.fetch,
            lambda r: self._on_sync_done("Fetch 完成", r),
        )

    def _set_sync_busy(self, busy: bool):
        """同步操作期间置灰三个按钮，防止重复触发"""
        self._sync_busy = busy
        self._update_commit_availability()
        for b in (self._push_btn, self._pull_btn, self._fetch_btn):
            b.setEnabled(not busy)

    def _on_sync_done(self, msg: str, result: GitResult):
        """同步操作完成：恢复按钮，统一走 _on_op_done 反馈并刷新"""
        self._set_sync_busy(False)
        self._on_op_done(msg, result)

    def _on_op_done(self, msg: str, result: Optional[GitResult] = None):
        """操作完成后的公共处理：InfoBar 反馈 + 检查 git 返回码"""
        if result is not None:
            if not result.ok:
                self._show_info_bar("error", "操作失败", result.error_message)
                logger.error(f"[git-panel] {msg} 失败: {result.error_message}")
                self._set_status_text(f"失败: {result.stderr[:50]}")
                self._status_timer.start(4000)
                return
        self._show_info_bar("success", msg, "")
        self._set_status_text(msg)
        self._status_timer.start(2000)
        self._async_refresh(0)

    # ── InfoBar 提示 ──

    def _show_info_bar(self, kind: str, title: str, content: str = ""):
        """在主程序窗口底部显示悬浮 InfoBar（success 6s / error 8s / info 不自动消失）

        InfoBar 不加入布局（避免占位），由 InfoBarManager 按 BOTTOM 位置
        悬浮定位在父窗口底部，带动画，自动/手动关闭后清理。
        parent 经 _dialog_parent 挂到主程序窗口（TabManagerWindow），
        无宿主环境（测试/独立运行）回退调用方顶层窗口。

        位置必须是 BOTTOM：TOP 中心位落在对话区第一条消息卡片上，
        推送/拉取完成的提示会把消息卡片遮住 6~8 秒；宿主全部 InfoBar
        （app/main_widget.py、能力池 ui.notify）都走 BOTTOM。
        """
        try:
            host = _dialog_parent(self)
            if kind == "success":
                bar = InfoBar.success(title, content, parent=host, duration=6000,
                                      position=InfoBarPosition.BOTTOM)
            elif kind == "error":
                bar = InfoBar.error(title, content, parent=host, duration=8000,
                                    position=InfoBarPosition.BOTTOM)
            else:
                bar = InfoBar.info(title, content, parent=host, duration=0,
                                   position=InfoBarPosition.BOTTOM)
            self._info_bar_layout.addWidget(bar)
            bar.closedSignal.connect(lambda: self._cleanup_info_bar(bar))
            bar.show()
        except Exception as e:
            logger.error(f"[git-panel] InfoBar 显示失败: {e}")

    def _cleanup_info_bar(self, bar):
        try:
            self._info_bar_layout.removeWidget(bar)
            bar.deleteLater()
        except RuntimeError:
            pass

    def _reset_status(self):
        if not self._is_loading:
            self._set_status_text("")

    def _run_git_async(self, fn, on_done):
        """写操作按顺序排队，刷新期间也接受请求。"""
        generation = self._generation
        def run():
            # fn 捕获创建时的 GitRepo；切项目不会把旧操作写到新项目。
            return fn()
        def done(result):
            if generation != self._generation:
                return
            on_done(result)
        def error(message):
            if generation == self._generation:
                self._on_worker_error(message)
        self._runner.submit(run, done, error)

    def _on_worker_error(self, err: str):
        """后台任务异常（非 GitResult 路径）：恢复同步按钮并反馈"""
        self._set_sync_busy(False)
        self._commit_busy = False
        self._update_commit_availability()
        logger.error(f"[git-panel] 后台操作异常: {err}")
        self._show_info_bar("error", "操作异常", err[:200])
        self._set_status_text("操作异常")
        self._status_timer.start(4000)

    # ── 关闭 ──

    def _on_close(self):
        self.setVisible(False)
        self.closed.emit()

    def _cleanup_worker(self):
        """不等待网络任务，队列对象自行存活至运行任务返回。"""
        self._disposed = True
        if self._ai_request is not None:
            self._on_ai_cancel(notify=False)
        timer = getattr(self, "_poll_timer", None)
        if timer is not None:
            timer.stop()
        debounce = getattr(self, "_refresh_debounce", None)
        if debounce is not None:
            debounce.stop()
        self._runner.dispose()

    def deleteLater(self):
        self._cleanup_worker()
        super().deleteLater()
