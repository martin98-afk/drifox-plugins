# -*- coding: utf-8 -*-
"""PixelTeamStudioCard — 像素智能体团队工作室浮动卡片

功能：
- 实时可视化全部智能体团队（竖排卡片列表）与成员像素小人
- 团队卡片头部：激活标 + 团队名 + 成员数/忙碌徽章 + run_id 缩写
- 快捷建团（模板菜单）/ 双击智能体加入激活团队 / 拖拽加入指定团队
- 成员格：双击切到成员窗口、右键菜单、拖出移除（窗口保留）
- 头部统计栏（团队数/成员数/忙碌数）+ 手动刷新
- 5 秒轮询刷新（与主程序上下文圆环同源）

设计约束（闭包）：
- 数据访问走 ui/team_data.py 的公开能力
- 不直接导入 app.core / app.widgets
"""

from typing import Callable, Optional

import time

from PyQt5.QtCore import QEvent, Qt, QTimer, pyqtSignal
from PyQt5.QtGui import QIcon, QPainter, QPen, QColor
from PyQt5.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSplitter,
    QVBoxLayout,
    QWidget,
)
from loguru import logger
from drifox_zero.sdk import (
    AppIcon,
    IconWidget,
    LineEdit,
    TransparentToolButton,
)

from . import team_data
from .action_pane import ActionPane
from .palette import make_palette, rgba
from .widgets import AgentTile, FlowLayout, TeamPanel, TrashZone, parse_drag_mime

REFRESH_MS = 5000
ANIM_MS = 150
BUSY_STATES = ("busy", "streaming", "thinking")


class _EmptySpriteRow(QWidget):
    """空状态插画：几个 idle 像素小人排队等待组队（复用 sprites 绘制，风格统一）"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._frame = 0
        self._names = ("leader", "plan", "build", "review", "explore")
        self.setFixedSize(5 * 60 + 40, 78)

    def advance(self):
        self._frame += 1
        self.update()

    def paintEvent(self, event):
        from .sprites import draw_pixel_sprite

        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, False)
        # 依次错开呼吸相位，像在排队聊天
        for i, name in enumerate(self._names):
            bounce = 1 if ((self._frame + i * 3) // 8) % 2 == 0 else 0
            draw_pixel_sprite(painter, 20 + i * 60, 14, 3, name, bounce)
        # 地面线
        painter.setPen(QPen(QColor(128, 128, 140, 70), 1))
        painter.drawLine(8, 64, self.width() - 8, 64)
        painter.end()


class PixelTeamStudioCard(QWidget):
    """像素智能体团队工作室浮动卡片"""

    closed = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._context_provider: Optional[Callable[[], dict]] = None
        self._palette: Optional[dict] = None
        self._panels: dict = {}  # run_id -> TeamPanel（竖排显示）
        self._agent_tiles: dict = {}  # agent_name -> AgentTile
        self._header_icon: Optional[IconWidget] = None
        self._status_label: Optional[QLabel] = None
        self._stats_label: Optional[QLabel] = None
        self._empty_hint: Optional[QLabel] = None
        self._teams_scroll: Optional[QScrollArea] = None
        self._title: Optional[QLabel] = None
        self._teams_title: Optional[QLabel] = None
        self._shelf_title: Optional[QLabel] = None
        self._empty_host: Optional[QWidget] = None
        self._empty_sprites: Optional["_EmptySpriteRow"] = None
        # 隐藏保护：添加成员/建团后短暂窗口内拒绝被切 tab 隐藏（monotonic 截止时刻）
        self._suppress_hide_until: float = 0.0
        self._setup_ui()

        self._refresh_timer = QTimer(self)
        self._refresh_timer.setInterval(REFRESH_MS)
        self._refresh_timer.timeout.connect(self._refresh)

        self._anim_timer = QTimer(self)
        self._anim_timer.setInterval(ANIM_MS)
        self._anim_timer.timeout.connect(self._advance_anim)
        self._anim_timer.timeout.connect(self._advance_empty_sprites)

        # 状态消息淡出：临时消息 N 秒后清空，恢复默认空状态
        self._status_timer = QTimer(self)
        self._status_timer.setSingleShot(True)
        self._status_timer.setInterval(5000)
        self._status_timer.timeout.connect(lambda: self._set_status(""))

    # ── 拉模型上下文注入 ──

    def set_context_provider(self, provider: Callable[[], dict]):
        self._context_provider = provider

    def show_card(self):
        self._apply_latest_theme()
        self._apply_plugin_icon()
        self._refresh()
        self._refresh_timer.start()
        self._anim_timer.start()
        self.setVisible(True)

    def hide_card(self):
        """CardManager 隐藏卡片时调用（切 tab 投影 / 互斥）

        两种情况不隐藏：
        1. 添加成员/建团后的保护窗口内（spawn 后切 tab 触发 sync）
        2. 纯切 tab 投影（卡片上下文 tab_sync_in_progress）——工作室
           卡片常驻所有 tab，切到成员窗口后仍在，方便继续管理。
        用户主动关闭（_on_close）不受拦截。
        """
        if self._suppress_hide_until > time.monotonic():
            logger.debug("[pixel-team-studio] 保护窗口内拦截隐藏（添加成员/建团）")
            return
        try:
            if self._context_provider and self._context_provider().get("tab_sync_in_progress"):
                logger.debug("[pixel-team-studio] 拦截切 tab 投影隐藏（卡片常驻）")
                return
        except Exception:  # noqa: BLE001
            pass
        self.setVisible(False)

    def _apply_plugin_icon(self):
        if self._context_provider is None or self._header_icon is None:
            return
        try:
            from drifox_zero.sdk import isDarkTheme

            ctx = self._context_provider()
            icon_info = ctx.get("plugin_icon", {})
            theme = "dark" if isDarkTheme() else "light"
            icon_path = icon_info.get(theme, "")
            if icon_path:
                self._header_icon.setIcon(QIcon(icon_path))
        except Exception:  # noqa: BLE001
            pass

    def eventFilter(self, obj, event):
        """拖拽进行时浮出垃圾桶（仅 remove 型），结束隐藏"""
        if event.type() in (QEvent.DragEnter, QEvent.DragMove):
            mime = event.mimeData()
            if mime is not None and mime.hasFormat("application/x-pixel-agent"):
                try:
                    import json as _json

                    data = _json.loads(bytes(mime.data("application/x-pixel-agent")).decode("utf-8"))
                except Exception:  # noqa: BLE001
                    data = None
                if data and data.get("action") == "remove" and not self._trash_zone.isVisible():
                    self._trash_zone.setVisible(True)
        elif event.type() in (QEvent.Drop, QEvent.DragLeave):
            # 拖拽结束可能无 Leave 事件，靠 Drop/DragLeave 兼带隐藏；
            # QTimer 兑底：拖拽取消时也能收回
            QTimer.singleShot(400, self._maybe_hide_trash)
        return super().eventFilter(obj, event)

    def _maybe_hide_trash(self):
        """无拖拽进行时收回垃圾桶（QDrag.exec_ 阻塞期间 mouseButtons 仍报告左键）"""
        if not QApplication.mouseButtons() & Qt.LeftButton and self._trash_zone.isVisible():
            self._trash_zone.setVisible(False)

    def _panel_drag_enter(self, event):
        """空白区拖拽悬停：仅接受 add 型（AgentTile），remove 交给原目标"""
        data = parse_drag_mime(event.mimeData())
        if data and data.get("action") == "add":
            event.acceptProposedAction()
        else:
            event.ignore()

    def _panel_drop(self, event):
        """空白区松手：卡内输入框命名团队，创建并加入该成员"""
        data = parse_drag_mime(event.mimeData())
        if not data or data.get("action") != "add":
            event.ignore()
            return
        event.acceptProposedAction()
        agent = data.get("agent_name", "")
        QTimer.singleShot(0, lambda: self._on_blank_drop_create_team(agent))

    def _on_blank_drop_create_team(self, agent_name: str):
        """空白区 drop 建团：卡内输入框确认团队名，创建团队并加入首个成员"""
        if not agent_name:
            return
        self._present(
            "新建团队", "创建", lambda label: self._create_with_label(agent_name, label),
            hint=f"将加入首个成员「{agent_name}」", editor=self._actions.name, value=f"{agent_name} 团队",
        )

    def _create_with_label(self, agent_name, label):
        run_id = team_data.create_team_with_label(agent_name, label)
        if run_id:
            self._set_status(f"已创建团队「{label}」并加入 {agent_name}")
            self._suppress_hide_until = time.monotonic() + 5.0
        else:
            self._set_status("创建团队失败：请确认主窗口已就绪")
        self._refresh()

    def _apply_latest_theme(self):
        ctx = {}
        try:
            if self._context_provider is not None:
                ctx = self._context_provider() or {}
        except Exception:  # noqa: BLE001
            ctx = {}
        self._palette = make_palette(ctx)

        pal = self._palette
        font_css = pal["font_css"]
        fs = pal["font_size"]
        # 根级默认样式（组件内部由各自 apply_palette 管理，不再全局暴力覆盖）
        self.setStyleSheet(
            "PixelTeamStudioCard { background: transparent; }"
            "QLabel { background: transparent; }"
        )
        # cards 层自有 label 逐个上色
        for lbl, color, size, weight in (
            (self._title, pal["text"], max(fs + 2, 15), "bold"),
            (self._stats_label, pal["accent"], max(fs - 2, 11), "600"),
            (self._status_label, pal["text_secondary"], max(fs - 3, 10), "normal"),
            (self._teams_title, pal["text_secondary"], max(fs - 2, 11), "600"),
            (self._shelf_title, pal["text_secondary"], max(fs - 2, 11), "600"),
            (self._empty_hint, pal["text_secondary"], max(fs - 1, 12), "normal"),
        ):
            if lbl is not None:
                lbl.setStyleSheet(
                    f"color: {rgba(color)}; font-size: {size}px; font-weight: {weight}; "
                    f"{font_css} background: transparent;"
                )
        # 面板/垃圾桶/成员格跟随主题
        self._apply_panel_style()
        if self._empty_sprites is not None:
            self._empty_sprites.setStyleSheet("background: transparent;")
        for panel in self._panels.values():
            panel.apply_palette(pal)
        self._trash_zone.apply_palette(pal)
        for tile in self._agent_tiles.values():
            tile.apply_palette(pal)
        self._apply_new_team_btn_style()
        self._actions.apply_palette(pal)

    # ── 界面搭建 ──

    def _setup_ui(self):
        self.setMinimumWidth(600)
        self.setMinimumHeight(0)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setStyleSheet("PixelTeamStudioCard { background: transparent; }")

        root = QVBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 12)
        root.setSpacing(0)

        # ── 背景面板（跟随文字亮度自洽深浅 + 圆角边框）──
        self._panel = QFrame(self)
        self._panel.setObjectName("ptsPanel")
        # 空白区接受 add 拖放：松手 → 卡内命名 → 新建团队并加入（团队面板外的广域目标）
        self._panel.setAcceptDrops(True)
        self._panel.dragEnterEvent = self._panel_drag_enter
        self._panel.dragMoveEvent = self._panel_drag_enter
        self._panel.dropEvent = self._panel_drop
        root.addWidget(self._panel, 1)

        ply = QVBoxLayout(self._panel)
        ply.setContentsMargins(16, 12, 16, 12)
        ply.setSpacing(8)

        # ── 头部：图标 + 标题 + 统计 + 状态 + 刷新/关闭 ──
        header = QWidget(self._panel)
        header.setStyleSheet("background: transparent;")
        hly = QHBoxLayout(header)
        hly.setContentsMargins(0, 0, 0, 0)
        hly.setSpacing(8)

        self._header_icon = IconWidget(AppIcon.ROBOT, header)
        self._header_icon.setFixedSize(22, 22)
        hly.addWidget(self._header_icon)

        self._title = QLabel("像素团队工作室", header)
        self._title.setObjectName("ptsTitle")
        hly.addWidget(self._title)

        self._stats_label = QLabel("", header)
        self._stats_label.setObjectName("ptsStats")
        hly.addWidget(self._stats_label)
        hly.addStretch(1)

        refresh_btn = TransparentToolButton(AppIcon.SYNC, header)
        refresh_btn.setFixedSize(28, 28)
        refresh_btn.setToolTip("立即刷新")
        refresh_btn.clicked.connect(self._on_manual_refresh)
        hly.addWidget(refresh_btn)

        close_btn = TransparentToolButton(AppIcon.CLOSE, header)
        close_btn.setFixedSize(28, 28)
        close_btn.clicked.connect(self._on_close)
        hly.addWidget(close_btn)
        ply.addWidget(header)
        self._status_label = QLabel(self._panel, objectName="ptsStatus")
        self._status_label.setTextFormat(Qt.PlainText)
        self._status_label.setWordWrap(True)
        self._status_label.hide()
        ply.addWidget(self._status_label)

        # ── 团队区标题行 + 新建按钮 ──
        tabs_row = QWidget(self._panel)
        tabs_row.setStyleSheet("background: transparent;")
        trly = QHBoxLayout(tabs_row)
        trly.setContentsMargins(0, 0, 0, 0)
        trly.setSpacing(8)

        self._teams_title = QLabel("◆ 智能体团队（⭐ 激活 · 双击小人切会话 · 拖拽加成员）", tabs_row)
        self._teams_title.setObjectName("ptsTeamsTitle")
        trly.addWidget(self._teams_title)
        trly.addStretch(1)

        self._new_team_btn = QPushButton("＋ 新建团队", tabs_row)
        self._new_team_btn.setCursor(Qt.PointingHandCursor)
        self._new_team_btn.setFixedHeight(28)
        self._new_team_btn.clicked.connect(self._on_new_team_clicked)
        trly.addWidget(self._new_team_btn)
        ply.addWidget(tabs_row)

        # ── 主体：上下可拖拽分割（上=团队区/空状态，下=智能体库）──
        splitter = QSplitter(Qt.Vertical, self._panel)
        splitter.setObjectName("ptsSplitter")
        splitter.setHandleWidth(6)
        splitter.setChildrenCollapsible(False)

        # 上半部容器：团队面板区与空状态提示互斥切换
        top_host = QWidget(splitter)
        top_host.setStyleSheet("background: transparent;")
        tly = QVBoxLayout(top_host)
        tly.setContentsMargins(0, 0, 0, 0)
        tly.setSpacing(0)

        # ── 团队面板区（竖排列表，滚动）──
        self._teams_scroll = QScrollArea(top_host)
        self._teams_scroll.setWidgetResizable(True)
        self._teams_scroll.setFrameShape(QFrame.NoFrame)
        self._teams_scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        teams_host = QWidget()
        teams_host.setStyleSheet("background: transparent;")
        self._teams_layout = QVBoxLayout(teams_host)
        self._teams_layout.setContentsMargins(0, 0, 0, 0)
        self._teams_layout.setSpacing(10)
        self._teams_layout.addStretch(1)
        self._teams_scroll.setWidget(teams_host)
        tly.addWidget(self._teams_scroll, 1)

        # 无团队提示（有团队时与滚动区互斥隐藏）：像素小人排队插画 + 文案
        empty_host = QWidget(self._panel)
        empty_v = QVBoxLayout(empty_host)
        empty_v.setContentsMargins(0, 0, 0, 0)
        empty_v.addStretch(1)
        self._empty_sprites = _EmptySpriteRow(empty_host)
        empty_v.addWidget(self._empty_sprites, 0, Qt.AlignHCenter)
        self._empty_hint = QLabel(
            "还没有团队\n\n点击右上角「＋ 新建团队」从模板创建，\n"
            "或从下方智能体库双击小人 / 拖拽小人快速组建",
            self._panel,
        )
        self._empty_hint.setAlignment(Qt.AlignCenter)
        self._empty_hint.setWordWrap(True)
        empty_v.addWidget(self._empty_hint)
        empty_v.addStretch(1)
        self._empty_host = empty_host
        tly.addWidget(empty_host, 1)

        splitter.addWidget(top_host)

        # ── 下半部：智能体库 + 垃圾桶 ──
        bottom = QWidget(splitter)
        bottom.setMinimumHeight(120)
        bottom.setStyleSheet("background: transparent;")
        bly = QHBoxLayout(bottom)
        bly.setContentsMargins(0, 0, 0, 0)
        bly.setSpacing(10)

        shelf_host = QWidget(bottom)
        shelf_host.setStyleSheet("background: transparent;")
        sly = QVBoxLayout(shelf_host)
        sly.setContentsMargins(0, 0, 0, 0)
        sly.setSpacing(6)
        search_row = QHBoxLayout()
        self._shelf_title = QLabel("智能体库", shelf_host)
        self._shelf_title.setObjectName("ptsShelfTitle")
        search_row.addWidget(self._shelf_title)
        self._agent_search = LineEdit(shelf_host)
        self._agent_search.setClearButtonEnabled(True)
        self._agent_search.setAccessibleName("搜索智能体")
        self._agent_search.setStyleSheet("""
            QLineEdit { background: rgba(118, 134, 168, 0.1); color: palette(window-text);
                padding: 5px 24px 5px 10px; border: 1px solid rgba(118, 134, 168, 0.35);
                border-radius: 8px; }
            QLineEdit:focus { border: 1px solid #518BDB; }
        """)
        self._agent_search.setPlaceholderText("搜索名称或描述 · 双击加入，拖动指定团队")
        self._agent_search.textChanged.connect(self._filter_agents)
        search_row.addWidget(self._agent_search, 1)
        sly.addLayout(search_row)
        self._agent_empty = QLabel("没有匹配的智能体，请更换关键词", shelf_host)
        self._agent_empty.setAlignment(Qt.AlignCenter)
        self._agent_empty.setStyleSheet("color: palette(window-text); background: rgba(118,134,168,0.12); padding: 6px; border-radius: 8px;")
        self._agent_empty.hide()
        sly.addWidget(self._agent_empty)

        self._shelf_scroll = QScrollArea(shelf_host)
        self._shelf_scroll.setWidgetResizable(True)
        self._shelf_scroll.setFrameShape(QFrame.NoFrame)
        self._shelf_scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        shelf_host2 = QWidget()
        shelf_host2.setStyleSheet("background: transparent;")
        # 流式布局：角色多时自动换行，滚动区竖向伸展（高度自适应，不再单行溢出）
        self._shelf_layout = FlowLayout(shelf_host2, margin=0, spacing=8)
        shelf_host2.setLayout(self._shelf_layout)
        self._shelf_scroll.setWidget(shelf_host2)
        sly.addWidget(self._shelf_scroll, 1)
        bly.addWidget(shelf_host, 1)

        # 垃圾桶：平时隐藏（省空间），拖拽进行时浮现（拖出面板释放也可移除）
        self._trash_zone = TrashZone(self._palette)
        self._trash_zone._on_remove = self._request_remove
        self._trash_zone.setVisible(False)
        bly.addWidget(self._trash_zone, 0, Qt.AlignBottom)
        splitter.addWidget(bottom)

        # 初始高度：智能体库给足一行完整小人卡（标题+112px），余量全归团队区
        # setSizes 首帧按容器高度等比压缩，给大权重让库区实际落点接近 170px
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 0)
        splitter.setSizes([1000, 170])
        self._splitter = splitter
        self._tabs_row = tabs_row
        self._actions = ActionPane(self._panel)
        self._actions.closed.connect(self._return_to_teams)
        ply.addWidget(splitter, 1)
        ply.addWidget(self._actions, 1)

        # 全局拖拽监听：拖起 remove 型像素小人时浮出垃圾桶
        QApplication.instance().installEventFilter(self)

    # ── 背景面板/分隔线主题 ──

    def _apply_panel_style(self):
        if self._palette is None:
            return
        pal = self._palette
        self._panel.setStyleSheet(
            f"QFrame#ptsPanel {{ background: {rgba(pal['panel_bg'])}; "
            f"border: 1px solid {rgba(pal['panel_border'])}; border-radius: 14px; }}"
            f"QSplitter#ptsSplitter::handle:vertical {{ background: {rgba(pal['panel_border'])}; border-radius: 3px; }}"
            f"QSplitter#ptsSplitter::handle:vertical:hover {{ background: {rgba(pal['accent'], 150)}; }}"
            f"QLabel {{ background: transparent; }}"
            + self._scrollbar_qss(pal)
        )
        self.update()

    @staticmethod
    def _scrollbar_qss(pal: dict) -> str:
        """像素风细滚动条（与 8-bit 视觉统一，替代系统默认粗条）"""
        handle = rgba(pal["text_secondary"], 90)
        handle_hover = rgba(pal["accent"], 160)
        return (
            f"QScrollBar:vertical {{ background: transparent; width: 8px; margin: 0; }}"
            f"QScrollBar::handle:vertical {{ background: {handle}; border-radius: 4px; "
            f"min-height: 24px; }}"
            f"QScrollBar::handle:vertical:hover {{ background: {handle_hover}; }}"
            f"QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical "
            f"{{ height: 0; }}"
            f"QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical "
            f"{{ background: transparent; }}"
            f"QScrollBar:horizontal {{ background: transparent; height: 8px; margin: 0; }}"
            f"QScrollBar::handle:horizontal {{ background: {handle}; border-radius: 4px; "
            f"min-width: 24px; }}"
            f"QScrollBar::handle:horizontal:hover {{ background: {handle_hover}; }}"
            f"QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal "
            f"{{ width: 0; }}"
            f"QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal "
            f"{{ background: transparent; }}"
        )

    # ── 团队面板区 ──

    def _sync_teams(self, teams: list):
        """按 run_id diff 团队面板（竖排显示，无则新建，离开则移除）"""
        current_ids = set(self._panels.keys())
        new_ids = {t["run_id"] for t in teams}
        for rid in current_ids - new_ids:
            panel = self._panels.pop(rid)
            self._teams_layout.removeWidget(panel)
            panel.deleteLater()
        for team in teams:
            rid = team["run_id"]
            panel = self._panels.get(rid)
            if panel is None:
                panel = TeamPanel(self._palette)
                panel._on_add = self._on_add_member
                panel._on_remove = self._request_remove
                panel._on_activate = self._on_member_activated
                panel._on_message = self._prompt_member_message
                panel._on_member_menu = self._member_menu
                panel.actions_requested.connect(self._team_menu)
                self._panels[rid] = panel
                self._teams_layout.insertWidget(self._teams_layout.count() - 1, panel)
            panel.set_team(rid, team.get("label", ""), team.get("is_active", False), len(team["members"]))
            panel.sync_members(team.get("members", []))
        if self._empty_hint is not None and self._empty_host is not None:
            has_teams = bool(teams)
            self._empty_host.setVisible(not has_teams)
            self._teams_scroll.setVisible(has_teams)

    def _apply_new_team_btn_style(self):
        if self._palette is None:
            return
        pal = self._palette
        nb = getattr(self, "_new_team_btn", None)
        if nb is not None:
            nb.setStyleSheet(
                f"QPushButton {{ border: 1px solid {rgba(pal['accent'], 220)}; border-radius: 8px; "
                f"background: {rgba(pal['accent'], 30)}; color: {rgba(pal['text'])}; "
                f"padding: 0 14px; font-size: 12px; font-weight: 600; }}"
                f"QPushButton:hover {{ background: {rgba(pal['accent'], 60)}; }}"
                f"QPushButton:pressed {{ background: {rgba(pal['accent'], 90)}; }}"
            )

    # ── 新建团队 ──

    def _present(self, *args, **kwargs):
        if not self.isVisible():
            return
        self._set_status("")
        self._tabs_row.hide()
        self._splitter.hide()
        self._actions.apply_palette(self._palette or make_palette())
        self._actions.present(*args, **kwargs)

    def _return_to_teams(self):
        self._tabs_row.show()
        self._splitter.show()

    def hideEvent(self, event):
        if not self._actions.isHidden():
            self._actions.dismiss()
        self._set_status("")
        super().hideEvent(event)

    def _on_new_team_clicked(self):
        templates = [t for t in team_data.list_templates() if t.get("name")]
        if not templates:
            self._set_status("没有可用团队模板。也可以拖动智能体到空白处新建团队。")
            return
        self._present(
            "选择团队模板", "创建团队", lambda row: self._create_template(templates[row]["name"]),
            choices=[(f"{t['name']}  ·  {t.get('agent_count', 0)} 个角色", t.get("description", ""))
                     for t in templates],
        )

    def _create_template(self, name):
        count = team_data.create_team_from_template(name)
        if count > 0:
            self._set_status(f"已创建团队「{name}」({count} 个成员会话)")
            self._suppress_hide_until = time.monotonic() + 5.0
        else:
            self._set_status("创建团队失败：请确认主窗口已就绪")
        self._refresh()

    # ── 智能体库双击：加入激活团队 ──

    def _on_agent_activated(self, agent_name: str):
        active = team_data.get_active_team()
        if not active:
            # 无激活团队：在卡内选择团队，一步到位不再只提示
            self._pick_team_and_add(agent_name)
            return
        self._on_add_member(agent_name, active["run_id"], active["label"])

    def _pick_team_and_add(self, agent_name: str):
        """在卡内选择团队（仅列非空有效 run_id 的团队），选中即加入"""
        teams = [t for t in team_data.get_teams() if t.get("run_id")]
        if not teams:
            self._set_status("还没有团队：请先「＋ 新建团队」")
            return
        def add(row):
            team = teams[row]
            self._on_add_member(agent_name, team["run_id"], team.get("label", ""))

        self._present(
            f"将 {agent_name} 加入团队", "加入", add,
            choices=[(f"{t.get('label', '?')}  ·  {len(t.get('members', []))} 名成员", "") for t in teams],
        )

    def _team_menu(self, run_id, label, count):
        if not count:
            self._set_status("团队暂无成员")
            return
        actions = [self._on_broadcast_team, self._on_dissolve_team]
        self._present(
            label or run_id[:8], "继续", lambda row: actions[row](run_id, label),
            choices=[(f"广播给 {count} 名成员", "编辑消息后再发送"), ("解散团队", "会话将保留，下一步需要确认")],
        )

    def _member_menu(self, window_id, name):
        actions = [
            lambda: self._on_member_activated(window_id),
            lambda: self._prompt_member_message(window_id, name),
            lambda: self._request_remove(window_id, name),
        ]
        self._present(
            name, "继续", lambda row: actions[row](),
            choices=[("切到该成员会话", ""), ("给成员发消息", ""), ("移除成员", "会话将保留，下一步需要确认")],
        )

    def _prompt_member_message(self, window_id, name):
        self._present(
            f"给 {name} 发消息", "发送", lambda text: self._on_member_message(window_id, text),
            hint="仅发送到该成员会话，不切换窗口。", editor=self._actions.message,
        )

    def _on_broadcast_team(self, run_id: str, team_label: str):
        if run_id:
            self._present(
                f"广播到「{team_label or run_id[:8]}」", "发送", lambda text: self._broadcast(run_id, text),
                hint="消息将逐个发送给当前团队的所有成员。", editor=self._actions.message,
            )

    def _broadcast(self, run_id, text):
        ok = team_data.broadcast_to_team(run_id, text)
        self._set_status(f"广播完成：{ok} 个成员已送达" if ok else "广播失败：无可用成员会话")

    def _on_dissolve_team(self, run_id: str, team_label: str):
        label = team_label or run_id[:8]
        self._present(
            f"确定解散「{label}」？", "确认解散", lambda _: self._dissolve(run_id, label),
            hint="所有成员将移出团队，会话保留为普通对话。",
        )

    def _dissolve(self, run_id, label):
        ok = team_data.dissolve_team(run_id)
        self._set_status(f"已解散「{label}」：{ok} 个成员移除" if ok else "解散失败：无可用成员")
        self._refresh()

    # ── 成员操作 ──

    def _on_member_activated(self, window_id: str):
        """双击成员格：切到该成员会话"""
        if team_data.switch_to_window(window_id):
            self._set_status("已切换到成员会话")
        else:
            self._set_status("切换失败：成员会话可能已关闭")

    def _on_member_message(self, window_id: str, text: str):
        """右键发消息：直接送到成员会话（不切当前会话）"""
        ok = team_data.send_member_message(window_id, text)
        preview = text if len(text) <= 18 else text[:17] + "…"
        self._set_status(f"已发送「{preview}」到成员会话" if ok else "发送失败：成员会话可能已关闭/忙")

    def _on_add_member(self, agent_name: str, run_id: str, team_label: str):
        """拖放/双击添加成员（run_id/team_label 由目标团队面板注入）"""
        if not agent_name or not run_id:
            return
        ok = team_data.add_member(agent_name, run_id, team_label)
        self._set_status(f"已添加成员 {agent_name} 到「{team_label or run_id[:8]}」" if ok else f"添加成员 {agent_name} 失败")
        if ok:
            self._suppress_hide_until = time.monotonic() + 2.5
        self._refresh()

    def _request_remove(self, window_id, name=""):
        if not window_id or not self._actions.isHidden():
            return
        if not name:
            tile = next((p._tiles[window_id] for p in self._panels.values() if window_id in p._tiles), None)
            if tile is None:
                self._set_status("成员列表已更新，请重新选择。")
                return
            name = tile.agent_name
        self._present(
            f"移除 {name}？", "确认移除", lambda _: self._on_remove_member(window_id),
            hint="会话将保留为普通对话。",
        )

    def _on_remove_member(self, window_id: str):
        ok = team_data.remove_member(window_id)
        self._set_status("成员已移出团队" if ok else "移除成员失败")
        self._refresh()

    # ── 刷新 ──

    def _on_manual_refresh(self):
        self._refresh()
        self._set_status("已刷新")

    def _set_status(self, text: str, sticky: bool = False):
        if self._status_label is None:
            return
        if text and not self.isVisible():
            return
        self._status_label.setText(text)
        self._status_label.setVisible(bool(text))
        if sticky or not text:
            self._status_timer.stop()
        else:
            self._status_timer.start()  # 临时消息 5s 后淡出

    def _refresh(self):
        if not self.isVisible():
            return
        try:
            teams = team_data.get_teams()
            self._sync_teams(teams)

            # 更新每个团队面板内成员的状态/上下文 + 统计忙碌数
            total_members = 0
            total_busy = 0
            for team in teams:
                panel = self._panels.get(team["run_id"])
                if panel is None:
                    continue
                busy = 0
                for m in team.get("members", []):
                    wid = m.get("window_id", "")
                    if not wid:
                        continue
                    state = team_data.get_member_state(m)
                    ctx = team_data.get_member_context(m)
                    tasks = team_data.get_member_task_count(m)
                    panel.update_tile_state(wid, state, tasks, ctx.get("percent", 0))
                    if state in BUSY_STATES:
                        busy += 1
                total_members += len(team.get("members", []))
                total_busy += busy
                panel.set_busy_count(busy)
            if self._stats_label is not None:
                self._stats_label.setText(
                    f"· {len(teams)} 团队 · {total_members} 成员 · {total_busy} 忙碌"
                )

            self._sync_agents()
        except Exception as e:  # noqa: BLE001
            logger.warning(f"[pixel-team-studio] 刷新失败: {e}")

    def _sync_agents(self):
        """智能体库 diff 刷新（角色增删时重建，静态则复用 tile 保持动画）"""
        agents = team_data.list_agents()
        current_names = set(self._agent_tiles.keys())
        new_names = {a["name"] for a in agents}
        changed = current_names != new_names
        for name in current_names - new_names:
            tile = self._agent_tiles.pop(name)
            self._shelf_layout.removeWidget(tile)
            tile.deleteLater()
        for a in agents:
            name = a["name"]
            tile = self._agent_tiles.get(name)
            if tile is None:
                tile = AgentTile(name, a.get("description", ""), self._palette)
                tile.activated.connect(self._on_agent_activated)
                self._agent_tiles[name] = tile
                self._shelf_layout.insertWidget(self._shelf_layout.count(), tile)
            elif tile._description != a.get("description", ""):
                tile.set_description(a.get("description", ""))
                changed = True
        if changed or not agents:
            self._filter_agents()

    def _filter_agents(self, *_):
        words = self._agent_search.text().casefold().split()
        count = 0
        for name, tile in self._agent_tiles.items():
            text = f"{name} {tile._description}".casefold()
            match = all(word in text for word in words)
            tile.setVisible(match)
            count += int(match)
        self._shelf_title.setText(f"智能体库 {count}/{len(self._agent_tiles)}")
        self._agent_empty.setText("没有匹配的智能体，请更换关键词" if self._agent_tiles else "当前没有可用智能体")
        self._agent_empty.setVisible(count == 0)
        self._shelf_layout.invalidate()

    def _advance_anim(self):
        if not self.isVisible():
            return
        for panel in self._panels.values():
            for tile in panel._tiles.values():
                tile.advance_bounce()

    def _advance_empty_sprites(self):
        if self.isVisible() and self._empty_host is not None and self._empty_host.isVisible():
            if self._empty_sprites is not None:
                self._empty_sprites.advance()

    # ── 关闭 ──

    def _on_close(self):
        # 用户主动关闭：解除隐藏保护（否则 closed→hide_card 会被拦截）
        self._suppress_hide_until = 0.0
        self._refresh_timer.stop()
        self._anim_timer.stop()
        self.setVisible(False)
        self.closed.emit()

    def deleteLater(self):
        try:
            self._refresh_timer.stop()
            self._anim_timer.stop()
        except RuntimeError:
            pass
