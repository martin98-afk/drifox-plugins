# -*- coding: utf-8 -*-
"""ip-switcher 仪表盘浮动卡片（对齐系统插件 UI 规范）

┌──────────────────────────────────────────┐
│ [🌐] IP自动换绑             [正常][×]  │  ← 头部：svg 图标 + 徽章(固定高) + 关闭
├──────────────────────────────────────────┤
│ 当前出口 IP                              │
│  103.216.72.14                           │  ← 大字等宽
│ [总换绑] [今日] [成功率] [代理池]         │  ← 统计格 ×4
│ [立即换 IP] [暂停自动]                   │  ← 操作按钮（上移）
├──────────────────────────────────────────┤
│ 换绑历史（占满剩余空间，ScrollArea）      │
│  ● 12:03 限流触发 · 98.xx → 103.x        │
│  ● 11:47 手动切换 · 45.xx → 98.xx        │
└──────────────────────────────────────────┘

设计约束：
- 主题色/字体 100% 走 context 注入（ctx.colors / font_family / font_size），
  不依赖 isDarkTheme()（浮动卡片背景偏暗，text 固定用 ctx 或白色 fallback）
- 图标用 宿主 UI SDK AppIcon（svg），不用 emoji
- 信号连接保存引用，销毁时断开（防 lambda 访问已删控件）
"""

import threading
import time
from typing import Callable, Optional

from PyQt5.QtCore import QEvent, QSize, Qt, QTimer, pyqtSignal
from PyQt5.QtGui import QFont
from PyQt5.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)
from drifox_zero.sdk import (
    AppIcon,
    CheckBox,
    IconWidget,
    StrongBodyLabel,
    TransparentToolButton,
    isDarkTheme,
)
from loguru import logger

from .config import get_config
from .proxy_pool import get_manager
from .state import SwitchEvent, get_state


# ── 主题色/字体辅助（对齐 system-cleaner 模式） ────────────


def _ctx_font(ctx: dict) -> tuple:
    ff = ctx.get("font_family", "Microsoft YaHei")
    fs = ctx.get("font_size", 14)
    return ff, fs


def _ctx_text_color(ctx: dict, secondary: bool = False) -> str:
    colors = ctx.get("colors", {}) or {}
    key = "text_secondary" if secondary else "text_primary"
    val = colors.get(key, "")
    if val:
        return val
    # fallback：浮动卡片背景偏暗，固定白色/浅色文字
    if isDarkTheme():
        return "rgba(255,255,255,0.55)" if secondary else "rgba(255,255,255,0.9)"
    return "rgba(0,0,0,0.45)" if secondary else "rgba(0,0,0,0.85)"


def _ctx_color(ctx: dict, key: str, fallback: str) -> str:
    return (ctx.get("colors", {}) or {}).get(key, "") or fallback


def _adjust_color(hex_color: str, amount: int) -> str:
    """简单地调亮/调暗一个 hex 颜色"""
    hex_color = hex_color.lstrip("#")
    if len(hex_color) != 6:
        return hex_color
    try:
        r = int(hex_color[0:2], 16)
        g = int(hex_color[2:4], 16)
        b = int(hex_color[4:6], 16)
        r = max(0, min(255, r + amount))
        g = max(0, min(255, g + amount))
        b = max(0, min(255, b + amount))
        return f"#{r:02x}{g:02x}{b:02x}"
    except ValueError:
        return hex_color


# ── 状态徽章映射（色值 + 标签） ──
_BADGE = {
    "ok": ("正常", "#22c55e"),
    "switching": ("限流切换中", "#eab308"),
    "starting": ("启动中", "#eab308"),
    "error": ("代理池异常", "#ef4444"),
    "paused": ("已暂停", "#6b7280"),
    "stopped": ("代理池未启动", "#9ca3af"),
}

# 历史条目触发类型 → 色点颜色（svg 风格：纯色圆点，不用 emoji）
_TRIGGER_COLOR = {"ratelimit": "#ef4444", "manual": "#3b82f6"}


class IPSwitcherCard(QWidget):
    """IP自动换绑仪表盘浮动卡片"""

    closed = pyqtSignal()
    # 跨线程回主线程通道：后台线程完成后 emit(callable)，主线程事件循环执行
    # ⚠️ 不能从后台线程调 QTimer.singleShot / 直接改控件（回调永不执行/崩溃）
    _sig_ui_task = pyqtSignal(object)

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._context_provider: Optional[Callable[[], dict]] = None
        self._is_busy = False
        self._state = get_state()
        self._config = get_config()
        # 统计异步抓取节流：一次只允许一个进行中
        self._stats_fetching = False

        # 缓存的上下文主题（供动态创建控件使用）
        self._cached_ff = "Microsoft YaHei"
        self._cached_fs = 14
        self._cached_tc = "rgba(255,255,255,0.9)"
        self._cached_tcs = "rgba(255,255,255,0.55)"
        self._cached_border = "rgba(128,128,128,0.15)"
        self._cached_accent = "#62a0ea"

        self._sig_ui_task.connect(self._run_ui_task)
        self._setup_ui()
        self._connect_signals()

    def _run_ui_task(self, fn):
        """主线程执行跨线程任务（AutoConnection 自动投递）"""
        try:
            fn()
        except Exception:
            logger.exception("[ip-switcher] UI 任务执行异常")

    # ── 拉模型上下文注入 ──

    def set_context_provider(self, provider: Callable[[], dict]):
        self._context_provider = provider

    def show_card(self):
        self._apply_latest_theme()
        self._apply_plugin_icon()
        self._refresh_all()
        self.setVisible(True)

    def _apply_plugin_icon(self):
        if self._context_provider is None or self._header_icon is None:
            return
        try:
            from PyQt5.QtGui import QIcon

            ctx = self._context_provider()
            icon_info = ctx.get("plugin_icon", {})
            theme = "dark" if isDarkTheme() else "light"
            icon_path = icon_info.get(theme, "")
            if icon_path:
                self._header_icon.setIcon(QIcon(icon_path))
        except Exception:
            pass

    # ── 主题（ctx.colors 注入，深浅模式适配） ──

    def _apply_latest_theme(self):
        ctx = None
        if self._context_provider is not None:
            try:
                ctx = self._context_provider()
            except Exception:
                ctx = None

        # 缓存上下文值（供动态创建的历史行使用）
        if ctx is not None:
            self._cached_ff, self._cached_fs = _ctx_font(ctx)
            self._cached_tc = _ctx_text_color(ctx)
            self._cached_tcs = _ctx_text_color(ctx, secondary=True)
            self._cached_border = _ctx_color(ctx, "border", "rgba(128,128,128,0.15)")
            self._cached_accent = _ctx_color(ctx, "accent", "#62a0ea")
        ff, fs = self._cached_ff, self._cached_fs
        tc, tcs = self._cached_tc, self._cached_tcs
        border_c = self._cached_border
        accent = self._cached_accent

        # 第 1 层：QFont 级联
        if ff:
            self.setFont(QFont(ff, fs if fs else 14))

        # 第 2 层：刷新所有 QLabel 颜色（保留 font-weight）
        for lb in self.findChildren(QLabel):
            try:
                ss = lb.styleSheet()
                if not ss:
                    continue
                import re

                new_ss = re.sub(r"color:\s*[^;]+;", f"color: {tc};", ss)
                lb.setStyleSheet(new_ss)
            except RuntimeError:
                pass

        # 关键控件专属样式
        try:
            self._header_title.setStyleSheet(
                f"color: {tc}; background: transparent; font-family: '{ff}';"
                f" font-size: {max(12, fs + 1)}px; font-weight: 600;"
            )
            self._header_title.setFont(QFont(ff, max(12, fs + 1)))
        except RuntimeError:
            pass
        try:
            self._ip_label.setStyleSheet(
                f"color: {tc}; background: transparent; font-family: '{ff}';"
                f" font-size: {fs + 6}px; font-weight: 600;"
            )
        except RuntimeError:
            pass
        try:
            self._badge_label.setStyleSheet(self._badge_style())
        except RuntimeError:
            pass
        try:
            self._ip_hint.setStyleSheet(
                f"color: {tcs}; background: transparent; font-family: '{ff}';"
                f" font-size: {max(10, fs - 2)}px;"
            )
        except RuntimeError:
            pass
        try:
            self._hist_hint.setStyleSheet(
                f"color: {tcs}; background: transparent; font-family: '{ff}';"
                f" font-size: {max(10, fs - 3)}px; letter-spacing: 2px;"
                f" padding: 10px 16px 4px;"
            )
        except RuntimeError:
            pass
        try:
            self._sep.setStyleSheet(f"background: {border_c}; max-height: 1px;")
        except RuntimeError:
            pass
        try:
            self._switch_btn.setStyleSheet(self._switch_btn_style(accent, fs, ff))
        except RuntimeError:
            pass
        try:
            self._auto_btn.setStyleSheet(self._auto_btn_style(fs, ff))
        except RuntimeError:
            pass
        try:
            if get_manager().is_running():
                self._pool_btn.setStyleSheet(self._stop_btn_style(fs, ff))
            else:
                self._pool_btn.setStyleSheet(self._auto_btn_style(fs, ff))
        except RuntimeError:
            pass
        try:
            self._wl_hint.setStyleSheet(
                f"color: {tcs}; background: transparent; font-family: '{ff}';"
                f" font-size: {max(10, fs - 3)}px; letter-spacing: 2px;"
                f" padding: 10px 16px 4px;"
            )
        except RuntimeError:
            pass
        # 统计格
        for cell, val_lb, name_lb in self._stat_cells:
            try:
                cell.setStyleSheet(
                    "background: rgba(128,128,128,0.08); border-radius: 6px;"
                )
                val_lb.setStyleSheet(
                    f"color: {tc}; background: transparent; font-family: '{ff}';"
                    f" font-size: {fs}px; font-weight: 600;"
                )
                name_lb.setStyleSheet(
                    f"color: {tcs}; background: transparent; font-family: '{ff}';"
                    f" font-size: {max(9, fs - 4)}px;"
                )
            except RuntimeError:
                pass

    # ── 徽章 ──

    def _badge_state(self):
        pool = self._state.pool_state()
        if pool == "starting":
            return _BADGE["starting"]
        if pool == "error":
            return _BADGE["error"]
        if pool == "stopped":
            return _BADGE["stopped"]
        if not self._state.is_auto_switch():
            return _BADGE["paused"]
        return _BADGE["ok"]

    def _badge_style(self) -> str:
        _, color = self._badge_state()
        ff, fs = self._cached_ff, self._cached_fs
        return (
            f"color: {color}; background: #22{color[1:]}; border: 1px solid #55{color[1:]};"
            f" border-radius: 11px; padding: 0 10px; font-family: '{ff}';"
            f" font-size: {max(10, fs - 2)}px;"
        )

    # ── 按钮样式（对齐 system-cleaner 渐变按钮） ──

    def _switch_btn_style(self, accent: str, fs: int, ff: str = "") -> str:
        font_qss = f"font-family: '{ff}';" if ff else ""
        return (
            f"QPushButton {{ background: qlineargradient("
            f"x1:0, y1:0, x2:1, y2:1, stop:0 {accent}, stop:1 {_adjust_color(accent, -20)}"
            f"); color: white; border: none; border-radius: 6px;"
            f" {font_qss} font-size: {max(10, fs - 2)}px; font-weight: 600; padding: 0 10px; }}"
            "QPushButton:hover { background: qlineargradient("
            f"x1:0, y1:0, x2:1, y2:1, stop:0 {_adjust_color(accent, 10)}, stop:1 {accent}"
            "); }"
            "QPushButton:disabled { background: rgba(128,128,128,0.3); color: rgba(255,255,255,0.5); }"
        )

    def _auto_btn_style(self, fs: int, ff: str = "") -> str:
        dark = isDarkTheme()
        bg = "rgba(255,255,255,0.08)" if dark else "rgba(0,0,0,0.06)"
        color = "rgba(255,255,255,0.85)" if dark else "rgba(0,0,0,0.85)"
        border = "rgba(255,255,255,0.12)" if dark else "rgba(0,0,0,0.12)"
        hover_bg = "rgba(255,255,255,0.14)" if dark else "rgba(0,0,0,0.10)"
        font_qss = f"font-family: '{ff}';" if ff else ""
        return (
            f"QPushButton {{ background: {bg}; color: {color};"
            f" border: 1px solid {border}; border-radius: 6px;"
            f" {font_qss} font-size: {max(10, fs - 2)}px; font-weight: 500; padding: 0 10px; }}"
            f"QPushButton:hover {{ background: {hover_bg}; }}"
        )

    def _stop_btn_style(self, fs: int, ff: str = "") -> str:
        """停止代理按钮（红色危险样式，提示停用代理池）"""
        font_qss = f"font-family: '{ff}';" if ff else ""
        return (
            f"QPushButton {{ background: rgba(239,68,68,0.10); color: #ef4444;"
            f" border: 1px solid rgba(239,68,68,0.45); border-radius: 6px;"
            f" {font_qss} font-size: {max(10, fs - 2)}px; font-weight: 600; padding: 0 10px; }}"
            "QPushButton:hover { background: rgba(239,68,68,0.22); }"
            "QPushButton:disabled { background: rgba(128,128,128,0.15);"
            " color: rgba(128,128,128,0.5); border: 1px solid rgba(128,128,128,0.2); }"
        )

    # ── UI 搭建 ──
    def _setup_ui(self):
        self.setMinimumSize(360, 320)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setStyleSheet("IPSwitcherCard { background: transparent; }")
        self._history_labels: list = []
        self._stat_cells: list = []

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self._build_header(root)

        self._sep = QFrame(self)
        self._sep.setFrameShape(QFrame.HLine)
        self._sep.setStyleSheet("background: rgba(128,128,128,0.15); max-height: 1px;")
        root.addWidget(self._sep)

        self._build_ip_section(root)
        self._build_stats_section(root)
        self._build_actions_section(root)
        self._build_opencode_section(root)
        self._build_history_section(root)

    def _build_header(self, root: QVBoxLayout):
        header = QWidget(self)
        header.setStyleSheet("background: transparent;")
        hly = QHBoxLayout(header)
        hly.setContentsMargins(16, 12, 16, 4)
        hly.setSpacing(8)

        self._header_icon = IconWidget(AppIcon.GLOBE, header)
        self._header_icon.setFixedSize(22, 22)
        hly.addWidget(self._header_icon)

        self._header_title = StrongBodyLabel("IP自动换绑", header)
        self._header_title.setStyleSheet(
            f"color: {self._cached_tc}; background: transparent;"
            f" font-family: '{self._cached_ff}';"
            f" font-size: {max(12, self._cached_fs + 1)}px; font-weight: 600;"
        )
        hly.addWidget(self._header_title)

        hly.addStretch(1)

        # 状态徽章（固定高度修复右上角高度异常）
        self._badge_label = QLabel("正常", header)
        self._badge_label.setFixedHeight(22)
        self._badge_label.setAlignment(Qt.AlignCenter)
        self._badge_label.setStyleSheet(self._badge_style())
        hly.addWidget(self._badge_label)

        close_btn = TransparentToolButton(AppIcon.CLOSE, header)
        close_btn.setFixedSize(24, 24)
        close_btn.setToolTip("关闭")
        close_btn.clicked.connect(self._on_close)
        hly.addWidget(close_btn)

        root.addWidget(header)

    def _build_ip_section(self, root: QVBoxLayout):
        ip_wrap = QWidget(self)
        ip_wrap.setStyleSheet("background: transparent;")
        ily = QVBoxLayout(ip_wrap)
        ily.setContentsMargins(16, 10, 16, 2)
        ily.setSpacing(0)
        self._ip_hint = QLabel("当前出口 IP", ip_wrap)
        self._ip_hint.setStyleSheet(
            f"color: {self._cached_tcs}; background: transparent;"
            f" font-size: {max(10, self._cached_fs - 2)}px;"
        )
        ily.addWidget(self._ip_hint)
        self._ip_label = QLabel("未使用", ip_wrap)
        self._ip_label.setTextFormat(Qt.PlainText)
        self._ip_label.setTextInteractionFlags(Qt.TextSelectableByMouse | Qt.TextSelectableByKeyboard)
        self._ip_label.setStyleSheet(
            f"color: {self._cached_tc}; background: transparent;"
            f" font-size: {self._cached_fs + 6}px; font-weight: 600;"
        )
        ily.addWidget(self._ip_label)
        root.addWidget(ip_wrap)

    def _build_stats_section(self, root: QVBoxLayout):
        stats = QWidget(self)
        stats.setStyleSheet("background: transparent;")
        sly = QHBoxLayout(stats)
        sly.setContentsMargins(16, 6, 16, 4)
        sly.setSpacing(8)
        self._stat_labels = {}
        for key, name in (
            ("total_switches", "总换绑"),
            ("today_switches", "今日"),
            ("success_rate", "成功率"),
            ("pool_size", "代理池"),
        ):
            cell = QFrame(stats)
            cell.setStyleSheet(
                "background: rgba(128,128,128,0.08); border-radius: 6px;"
            )
            cl = QVBoxLayout(cell)
            cl.setContentsMargins(6, 6, 6, 6)
            cl.setAlignment(Qt.AlignCenter)
            val = QLabel("0", cell)
            val.setAlignment(Qt.AlignCenter)
            val.setStyleSheet(
                f"color: {self._cached_tc}; background: transparent; font-weight: 600;"
            )
            name_lb = QLabel(name, cell)
            name_lb.setAlignment(Qt.AlignCenter)
            name_lb.setStyleSheet(
                f"color: {self._cached_tcs}; background: transparent;"
                f" font-size: {max(9, self._cached_fs - 4)}px;"
            )
            cl.addWidget(val)
            cl.addWidget(name_lb)
            self._stat_labels[key] = val
            self._stat_cells.append((cell, val, name_lb))
            sly.addWidget(cell, 1)
        root.addWidget(stats)

    def _build_actions_section(self, root: QVBoxLayout):
        """操作按钮（上移：统计格下方、白名单上方）"""
        btns = QWidget(self)
        btns.setStyleSheet("background: transparent;")
        bly = QHBoxLayout(btns)
        bly.setContentsMargins(16, 6, 16, 4)
        bly.setSpacing(8)
        self._switch_btn = QPushButton("立即换 IP", btns)
        self._switch_btn.setCursor(Qt.PointingHandCursor)
        self._switch_btn.setMinimumHeight(32)
        self._switch_btn.setStyleSheet(
            self._switch_btn_style(
                self._cached_accent, self._cached_fs, self._cached_ff
            )
        )
        self._switch_btn.clicked.connect(self._on_manual_switch)
        bly.addWidget(self._switch_btn, 1)
        self._auto_btn = QPushButton("暂停自动", btns)
        self._auto_btn.setCursor(Qt.PointingHandCursor)
        self._auto_btn.setMinimumHeight(32)
        self._auto_btn.setStyleSheet(
            self._auto_btn_style(self._cached_fs, self._cached_ff)
        )
        self._auto_btn.clicked.connect(self._on_toggle_auto)
        bly.addWidget(self._auto_btn, 1)
        self._pool_btn = QPushButton("停止代理", btns)
        self._pool_btn.setCursor(Qt.PointingHandCursor)
        self._pool_btn.setMinimumHeight(32)
        self._pool_btn.setStyleSheet(
            self._stop_btn_style(self._cached_fs, self._cached_ff)
        )
        self._pool_btn.setToolTip("停止代理池子进程，白名单请求将直连")
        self._pool_btn.clicked.connect(self._on_toggle_pool)
        bly.addWidget(self._pool_btn, 1)
        root.addWidget(btns)

    def _build_opencode_section(self, root: QVBoxLayout):
        """内置 opencode 免费模型区（只读展示，无需用户配置）"""
        wl = QWidget(self)
        wl.setStyleSheet("background: transparent;")
        wly = QHBoxLayout(wl)
        wly.setContentsMargins(16, 2, 16, 2)
        wly.setSpacing(8)

        self._wl_hint = QLabel("opencode 免费模型", wl)
        self._wl_hint.setStyleSheet(
            f"color: {self._cached_tcs}; background: transparent;"
            f" font-size: {max(10, self._cached_fs - 3)}px; letter-spacing: 2px;"
        )
        wly.addWidget(self._wl_hint)

        self._wl_label = QLabel("未发现", wl)
        self._wl_label.setStyleSheet(
            f"color: {self._cached_tcs}; background: transparent;"
            f" font-size: {max(10, self._cached_fs - 2)}px;"
        )
        self._wl_label.setWordWrap(True)
        wly.addWidget(self._wl_label, 1)
        root.addWidget(wl)

    def _build_history_section(self, root: QVBoxLayout):
        """换绑历史（占满剩余空间：ScrollArea + stretch）"""
        self._hist_hint = QLabel("换绑历史", self)
        self._hist_hint.setWordWrap(True)
        self._hist_hint.setStyleSheet(
            f"color: {self._cached_tcs}; background: transparent;"
            f" font-size: {max(10, self._cached_fs - 3)}px; letter-spacing: 2px;"
            f" padding: 10px 16px 2px;"
        )
        head = QHBoxLayout()
        head.setContentsMargins(0, 0, 16, 0)
        head.addWidget(self._hist_hint, 1)
        self._only_failed = CheckBox("只看失败", self)
        self._only_failed.toggled.connect(lambda _: self._render_history(self._state.history()))
        head.addWidget(self._only_failed)
        root.addLayout(head)

        self._scroll = QScrollArea(self)
        self._scroll.setWidgetResizable(True)
        self._scroll.setStyleSheet(
            "QScrollArea { background: transparent; border: none; }"
            "QScrollArea > QWidget > QWidget { background: transparent; }"
            "QScrollBar:vertical { width: 6px; background: transparent; }"
            "QScrollBar::handle:vertical {"
            " background: rgba(128,128,128,0.25); border-radius: 3px; min-height: 30px;"
            "}"
            "QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }"
        )
        self._history_box = QWidget(self._scroll)
        self._history_box.setStyleSheet("background: transparent;")
        self._history_layout = QVBoxLayout(self._history_box)
        self._history_layout.setContentsMargins(16, 0, 16, 8)
        self._history_layout.setSpacing(2)
        self._history_layout.setAlignment(Qt.AlignTop)
        self._scroll.setWidget(self._history_box)
        root.addWidget(self._scroll, 1)  # stretch=1 占满剩余

    # ── 信号连接 ──

    def _connect_signals(self):
        self._signal_conns = [
            (self._state.switched, lambda _ev: self._refresh_all()),
            (self._state.status_changed, lambda _f, _v: self._refresh_all()),
            (self._state.pool_state_changed, lambda _s: self._refresh_all()),
        ]
        for sig, slot in self._signal_conns:
            sig.connect(slot)

    def _disconnect_signals(self):
        """断开 state 信号（卡片销毁前调用，防 lambda 访问已删控件）"""
        for sig, slot in getattr(self, "_signal_conns", []):
            try:
                sig.disconnect(slot)
            except Exception:
                pass
        self._signal_conns = []

    # ── 刷新 ──

    def _refresh_all(self):
        # Qt 生命周期防护：卡片已被销毁时控件可能已 C++ 删除
        try:
            import sip

            if sip.isdeleted(self._badge_label):
                return
        except Exception:
            pass
        st = self._state
        # 徽章
        text, _ = self._badge_state()
        self._badge_label.setText(text)
        self._badge_label.setStyleSheet(self._badge_style())
        # 当前 IP
        self._ip_label.setText(st.current_ip())
        # 统计
        stats = st.stats()
        self._stat_labels["total_switches"].setText(str(stats["total_switches"]))
        self._stat_labels["today_switches"].setText(str(stats["today_switches"]))
        total = stats["total_switches"]
        success = stats["success_count"]
        rate = f"{int(success * 100 / total)}%" if total else "-"
        self._stat_labels["success_rate"].setText(rate)
        # 代理池运行状态 → 停止/启动按钮 + 立即换IP 联动（is_running 快速路径不阻塞）
        manager = get_manager()
        running = manager.is_running()
        self._pool_btn.setText("停止代理" if running else "启动代理")
        self._pool_btn.setToolTip(
            "停止代理池子进程，白名单请求将直连" if running else "启动代理池子进程"
        )
        if running:
            self._pool_btn.setStyleSheet(
                self._stop_btn_style(self._cached_fs, self._cached_ff)
            )
        else:
            self._pool_btn.setStyleSheet(
                self._auto_btn_style(self._cached_fs, self._cached_ff)
            )
        # 代理池未运行时不提供手动换 IP
        self._switch_btn.setEnabled(running and not self._is_busy)
        # 白名单
        self._refresh_opencode()
        # 只从本地事件历史取数，筛选不会触发请求。
        self._render_history(st.history())
        # 按钮
        self._auto_btn.setText("恢复自动" if not st.is_auto_switch() else "暂停自动")
        # 代理池大小：HTTP 请求异步抓取（不阻塞主线程）
        if running:
            self._fetch_pool_size_async()
        else:
            self._stat_labels["pool_size"].setText("—")

    def _fetch_pool_size_async(self):
        """后台线程取 /stats 的 pool_size，回主线程更新标签（节流防堆积）"""
        if self._stats_fetching:
            return
        self._stats_fetching = True

        def _work():
            pool_stats = None
            try:
                pool_stats = get_manager().get_stats()
            except Exception:
                pass
            # 回主线程（信号 AutoConnection）
            self._sig_ui_task.emit(lambda: self._apply_pool_size(pool_stats))

        threading.Thread(target=_work, daemon=True).start()

    def _apply_pool_size(self, pool_stats):
        self._stats_fetching = False
        try:
            import sip

            if sip.isdeleted(self._stat_labels["pool_size"]):
                return
            pool_size = pool_stats.get("pool_size", "-") if pool_stats else "-"
            self._stat_labels["pool_size"].setText(str(pool_size))
        except Exception:
            pass

    def _refresh_opencode(self):
        """展示系统内置 opencode 免费模型列表（只读）"""
        from .config import get_opencode_free_models

        models = get_opencode_free_models()
        if models:
            # 最多显示 4 个，多余折叠
            shown = "、".join(models[:4])
            more = f" 等{len(models)}项" if len(models) > 4 else ""
            self._wl_label.setText(shown + more)
            self._wl_label.setToolTip("\n".join(models))
        else:
            self._wl_label.setText("未发现（系统无 opencode 免费 provider）")
            self._wl_label.setToolTip("")

    # ── 历史渲染 ──

    def _render_history(self, events):
        while self._history_layout.count():
            item = self._history_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self._history_labels = []
        total = len(events)
        failures = [ev for ev in events if not ev.success]
        self._hist_hint.setText(f"换绑历史 · {total} 次 · {len(failures)} 次失败")
        if self._only_failed.isChecked():
            events = failures
        if not events:
            empty = QLabel("暂无失败记录" if total else "暂无换绑记录", self._history_box)
            empty.setAlignment(Qt.AlignCenter)
            empty.setStyleSheet(
                f"color: {self._cached_tcs}; background: transparent;"
                f" font-size: {max(10, self._cached_fs - 2)}px; padding: 30px;"
            )
            self._history_layout.addWidget(empty)
            return
        for ev in events:
            row = self._make_history_row(ev)
            self._history_layout.addWidget(row)
            self._history_labels.append(row)

    def _make_history_row(self, ev: SwitchEvent) -> QWidget:
        t = time.strftime("%H:%M", time.localtime(ev.timestamp))
        trigger = {"ratelimit": "限流触发", "startup": "启动", "manual": "手动切换"}.get(ev.trigger, "自动切换")
        color = _TRIGGER_COLOR.get(ev.trigger, "#9ca3af") if ev.success else "#e5484d"

        row = QWidget(self._history_box)
        row.setStyleSheet("background: transparent;")
        rly = QHBoxLayout(row)
        rly.setContentsMargins(0, 2, 0, 2)
        rly.setSpacing(8)

        # 色点（svg 风格：纯色圆点，不用 emoji）
        dot = QLabel("●", row)
        dot.setStyleSheet(f"color: {color}; background: transparent; font-size: 9px;")
        dot.setFixedWidth(10)
        rly.addWidget(dot)

        result = f"{ev.old_ip} → {ev.new_ip}" if ev.success else f"失败 · {ev.note or '未获得新地址'}"
        text = f"{t}  {trigger}  ·  {result}"
        lb = QLabel(row)
        lb.setTextFormat(Qt.PlainText)
        lb.setText(text)
        lb.setWordWrap(True)
        lb.setTextInteractionFlags(Qt.TextSelectableByMouse | Qt.TextSelectableByKeyboard)
        lb.setStyleSheet(
            f"color: {self._cached_tcs}; background: transparent;"
            f" font-family: '{self._cached_ff}'; font-size: {max(10, self._cached_fs - 2)}px;"
        )
        lb.setToolTip(
            f"时间: {time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(ev.timestamp))}\n"
            f"触发: {trigger}\n{ev.note or ''}"
        )
        rly.addWidget(lb, 1)
        return row

    # ── 操作 ──

    def _on_manual_switch(self):
        """手动换 IP：后台线程执行（rotate + 出口验证是 IO，不阻塞 UI）"""
        if self._is_busy:
            return
        self._is_busy = True
        self._switch_btn.setEnabled(False)
        self._switch_btn.setText("切换中…")

        def _work():
            new_ip = None
            try:
                # 后台线程直接执行（不再经 _switch_ip_threadsafe 派发主线程）
                from .ip_redirect import _do_switch_ip

                new_ip = _do_switch_ip(trigger="manual")
            except Exception:
                logger.exception("[ip-switcher] 手动换 IP 异常")
            finally:
                # 回主线程恢复按钮 + 刷新（信号 AutoConnection 投递主线程）
                self._sig_ui_task.emit(
                    lambda: self._after_manual_switch(new_ip)
                )

        threading.Thread(target=_work, daemon=True).start()

    def _after_manual_switch(self, new_ip: Optional[str]):
        if not self._is_busy:
            return
        self._is_busy = False
        self._switch_btn.setEnabled(True)
        self._switch_btn.setText("已切换" if new_ip else "切换失败")
        self._refresh_all()
        QTimer.singleShot(2000, self._reset_btn)

    def _reset_btn(self):
        # 无条件恢复（_after_manual_switch 已清 _is_busy，这里只负责还原按钮文字）
        self._is_busy = False
        self._switch_btn.setEnabled(True)
        self._switch_btn.setText("立即换 IP")

    def _on_toggle_auto(self):
        st = self._state
        st.set_auto_switch(not st.is_auto_switch())
        self._config.set("auto_switch", st.is_auto_switch())
        self._refresh_all()

    def _on_toggle_pool(self):
        """停止/启动代理池（停止：杀子进程；启动：后台线程拉起）"""
        manager = get_manager()
        st = self._state
        if manager.is_running():
            # ── 停止代理（terminate/wait 可能阻塞数秒 → 后台执行） ──
            self._pool_btn.setEnabled(False)
            self._pool_btn.setText("停止中…")
            logger.info("[ip-switcher] 手动停止代理池…")

            def _stop_work():
                try:
                    manager.stop()
                    st.set_pool_state("stopped")
                    # 持久化"手动停止"标记：热重载/重启后 lazy_start 不再自动拉起
                    self._config.set("pool_manual_stopped", True)
                    logger.info("[ip-switcher] 手动停止代理池")
                except Exception:
                    logger.exception("[ip-switcher] 停止代理池异常")
                finally:
                    self._sig_ui_task.emit(
                        lambda: (self._pool_btn.setEnabled(True), self._refresh_all())
                    )

            threading.Thread(target=_stop_work, daemon=True).start()
            return
        # ── 启动代理（后台，避免阻塞 UI） ──
        # 先触发刷新（set_pool_state 信号会同步 _refresh_all，覆盖按钮文字），
        # 再置灰 + 设「启动中…」，保证最终文字不被覆盖。
        st.set_pool_state("starting")
        self._pool_btn.setEnabled(False)
        self._pool_btn.setText("启动中…")
        # 清除"手动停止"标记：下次热重载/重启恢复自动拉起
        self._config.set("pool_manual_stopped", False)
        logger.info("[ip-switcher] 手动启动代理池…")

        def _boot():
            try:
                ok = manager.start(fetch_and_check=True)
                if ok:
                    manager.set_mode("sticky")
                    cur = manager.ensure_sticky_ip()
                    if cur:
                        st.set_current_ip(cur)
                    st.set_pool_state("ok")
                    logger.info("[ip-switcher] 代理池手动启动成功")
                else:
                    st.set_pool_state("error")
                    logger.error("[ip-switcher] 代理池手动启动失败")
            except Exception:
                logger.exception("[ip-switcher] 代理池手动启动异常")
                st.set_pool_state("error")
            finally:
                # 恢复按钮并刷新（信号 AutoConnection 投递主线程）
                self._sig_ui_task.emit(
                    lambda: (self._pool_btn.setEnabled(True), self._refresh_all())
                )

        threading.Thread(target=_boot, daemon=True).start()

    # ── 比例高度（与系统卡片一致） ──

    def sizeHint(self):
        base = super().sizeHint()
        win = self.window()
        if win and win.height() > 0:
            return QSize(max(base.width(), 200), int(win.height() * 0.85))
        return base

    def showEvent(self, event):
        super().showEvent(event)
        win = self.window()
        if win:
            win.installEventFilter(self)
            self.updateGeometry()

    def eventFilter(self, obj, event):
        if obj is self.window() and event.type() == QEvent.Resize:
            self.updateGeometry()
        return super().eventFilter(obj, event)

    # ── 生命周期 ──

    def deleteLater(self):
        self._disconnect_signals()
        super().deleteLater()

    def _on_close(self):
        self._disconnect_signals()
        self.setVisible(False)
        self.closed.emit()
