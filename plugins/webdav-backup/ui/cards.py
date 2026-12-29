# -*- coding: utf-8 -*-
"""webdav-backup 卡片组件 — 备份中心卡（full 覆盖对话区）

布局参考 cron-tasks / autoloop cards.py（design_tokens 配色 + CardWidget 分组）。
线程纪律：所有网络/文件 IO 经 QThread + _Worker(QObject)，信号 queued 回主线程渲染；
worker 内禁止触碰任何 UI 对象。
"""

from __future__ import annotations

import traceback
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, List, Optional

from loguru import logger
from PyQt5.QtCore import QObject, QThread, Qt, QTimer, pyqtSignal
from PyQt5.QtGui import QIcon
from PyQt5.QtWidgets import (
    QFrame,
    QScrollArea,
    QHBoxLayout,
    QLabel,
    QVBoxLayout,
    QWidget,
)
from drifox_zero.sdk import (
    BodyLabel,
    CaptionLabel,
    CheckBox,
    CardWidget,
    AppIcon,
    IconWidget,
    LineEdit,
    PrimaryPushButton,
    PushButton,
    StrongBodyLabel,
    TransparentToolButton,
    isDarkTheme,
)
from drifox_zero.sdk import CardSeparator

from webdavbackup_core import config as cfg_mod
from webdavbackup_core import engine

# 主程序设计令牌缺失时回退到硬编码主题色（插件自包含保证）
try:
    from drifox_zero.sdk import Colors, font_size_css
except Exception:
    Colors = None

    def font_size_css(px: int) -> str:  # type: ignore[misc]
        return f"font-size: {px}px;"


try:
    from drifox_zero.sdk import get_font_family_css
except Exception:
    def get_font_family_css() -> str:  # type: ignore[misc]
        return "font-family: 'Microsoft YaHei';"


def _color(name: str, light: str, dark: str = "") -> str:
    """取设计令牌色；不可用时按当前主题返回硬编码色"""
    if Colors is not None:
        return getattr(Colors, name)
    return dark if (dark and isDarkTheme()) else light


FONT_CSS = get_font_family_css()


# ============================================================
#  样式辅助
# ============================================================


def _hero_title_css() -> str:
    return f"color: {_color('TEXT_PRIMARY', 'rgba(0,0,0,0.9)', 'rgba(255,255,255,0.9)')}; {font_size_css(20)} {FONT_CSS}; font-weight: 600;"


def _section_title_css() -> str:
    return f"color: {_color('TEXT_PRIMARY', 'rgba(0,0,0,0.9)', 'rgba(255,255,255,0.9)')}; {font_size_css(13)} {FONT_CSS}; font-weight: 600;"


def _caption_css() -> str:
    return f"color: {_color('TEXT_SECONDARY', 'rgba(0,0,0,0.55)', 'rgba(255,255,255,0.6)')}; {font_size_css(12)} {FONT_CSS};"


def _name_css() -> str:
    return f"color: {_color('TEXT_PRIMARY', 'rgba(0,0,0,0.9)', 'rgba(255,255,255,0.9)')}; {font_size_css(13)} {FONT_CSS};"


def _make_section_card() -> CardWidget:
    card = CardWidget()
    card.setBorderRadius(12)
    return card


def _format_size(n: int) -> str:
    if n >= 1048576:
        return f"{n / 1048576:.1f} MB"
    if n >= 1024:
        return f"{n / 1024:.1f} KB"
    return f"{n} B"


def _format_time(iso: str) -> str:
    if not iso:
        return ""
    try:
        return datetime.fromisoformat(iso).strftime("%Y-%m-%d %H:%M")
    except ValueError:
        return iso.replace("T", " ")[:16]


# ============================================================
#  异步 Worker（QObject + QThread 范式；信号跨线程自动 queued）
# ============================================================


class _Worker(QObject):
    finished = pyqtSignal(object)
    error = pyqtSignal(str)

    def __init__(self, fn: Callable[[], Any], parent=None):
        super().__init__(parent)
        self._fn = fn

    def run(self):
        try:
            self.finished.emit(self._fn())
        except Exception as e:  # 兜底：engine 层已屏障，此处防御未来回归
            logger.error(f"[webdav-backup] worker 异常: {e}\n{traceback.format_exc()}")
            self.error.emit(str(e))


# ============================================================
#  云端备份行
# ============================================================


class CloudFileRow(QFrame):
    """单条云端备份：文件名 + 大小/时间 + 恢复/删除（两段式内联确认）"""

    restore_clicked = pyqtSignal(str)
    delete_clicked = pyqtSignal(str)

    _CONFIRM_MS = 3000

    def __init__(self, item: dict, parent=None):
        super().__init__(parent)
        self._name: str = item.get("name", "")
        self._confirming: Optional[str] = None  # "restore" | "delete"
        self._confirm_timer = QTimer(self)
        self._confirm_timer.setSingleShot(True)
        self._confirm_timer.timeout.connect(self._reset_buttons)

        self.setStyleSheet("QFrame { background: transparent; }")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(4, 6, 4, 6)
        lay.setSpacing(8)

        info = QVBoxLayout()
        info.setSpacing(2)
        name = QLabel(self._name)
        name.setTextFormat(Qt.PlainText)
        name.setToolTip(self._name)
        name.setWordWrap(True)
        name.setStyleSheet(_name_css())
        meta_parts = []
        if item.get("size"):
            meta_parts.append(_format_size(int(item["size"])))
        if item.get("modified"):
            meta_parts.append(_format_time(str(item["modified"])))
        meta = QLabel(" · ".join(meta_parts) if meta_parts else "")
        meta.setStyleSheet(_caption_css())
        info.addWidget(name)
        if meta_parts:
            info.addWidget(meta)
        lay.addLayout(info, 1)

        self._restore_btn = PushButton("恢复")
        self._restore_btn.setFixedHeight(30)
        self._restore_btn.clicked.connect(lambda: self._on_restore())
        lay.addWidget(self._restore_btn, 0, Qt.AlignVCenter)

        self._delete_btn = PushButton("删除")
        self._delete_btn.setToolTip("删除此备份")
        self._delete_btn.setFixedHeight(30)
        self._delete_style = self._delete_btn.styleSheet()
        self._delete_btn.clicked.connect(lambda: self._on_delete())
        lay.addWidget(self._delete_btn, 0, Qt.AlignVCenter)

    # ── 两段式确认 ──────────────────────────────────────

    def _on_restore(self):
        if self._confirming == "restore":
            self._confirming = None
            self._reset_buttons()
            self.restore_clicked.emit(self._name)
            return
        self._confirming = "restore"
        self._restore_btn.setText("确认恢复？")
        self._delete_btn.setEnabled(False)
        self._confirm_timer.start(self._CONFIRM_MS)

    def _on_delete(self):
        if self._confirming == "delete":
            self._confirming = None
            self._reset_buttons()
            self.delete_clicked.emit(self._name)
            return
        self._confirming = "delete"
        self._restore_btn.setEnabled(False)
        self._delete_btn.setToolTip("再次点击确认删除")
        self._delete_btn.setText("确认删除？")
        self._delete_btn.setStyleSheet(
            "QPushButton { background: #bc3047; color: white; border-radius: 5px; padding: 3px 8px; }"
        )
        self._confirm_timer.start(self._CONFIRM_MS)

    def _reset_buttons(self):
        self._confirming = None
        self._restore_btn.setText("恢复")
        self._restore_btn.setEnabled(True)
        self._delete_btn.setEnabled(True)
        self._delete_btn.setToolTip("删除此备份")
        self._delete_btn.setText("删除")
        self._delete_btn.setStyleSheet(self._delete_style)

    def set_busy(self, busy: bool):
        self._confirm_timer.stop()
        self._restore_btn.setEnabled(not busy)
        self._delete_btn.setEnabled(not busy)
        if not busy:
            self._reset_buttons()


# ============================================================
#  卡片内的恢复收尾指引
# ============================================================


class _RestoreGuide(QFrame):
    """以备份中心内页展示恢复收尾步骤；只在用户点击后打开文件夹。"""

    def __init__(self, result: dict, parent):
        super().__init__(parent)
        self._script = str(result.get("finish_script") or "")
        self.viewLayout = QVBoxLayout(self)
        self.viewLayout.setContentsMargins(18, 14, 18, 14)
        self.viewLayout.setSpacing(10)
        title = StrongBodyLabel("恢复需要手动收尾", self)
        self.viewLayout.addWidget(title)

        applied = int(result.get("applied", 0) or 0)
        pending_n = len(result.get("pending", []) or [])
        summary = BodyLabel(
            f"已成功覆盖 {applied} 个文件；另有 {pending_n} 个正被 DriFox 占用，需要你在退出后手动完成。",
            self,
        )
        summary.setWordWrap(True)
        self.viewLayout.addWidget(summary)

        self.viewLayout.addSpacing(6)
        script_name = Path(self._script).name if self._script else "restore-<时间戳>.bat"
        for idx, text in enumerate(
            (
                "完全退出 DriFox，确认进程已结束。",
                f"双击运行 {script_name}，看到 Done 提示后按任意键关闭窗口。",
                "重新打开 DriFox，恢复的数据即生效。",
            ),
            start=1,
        ):
            row = QHBoxLayout()
            row.setSpacing(8)
            step_no = CaptionLabel(str(idx), self)
            step_no.setFixedSize(20, 20)
            step_no.setAlignment(Qt.AlignCenter)
            step_no.setStyleSheet(
                f"border-radius: 10px;"
                f"color: {_color('BUTTON_TEXT_ON_ACCENT', '#ffffff', '#1A1F2B')};"
                f"background: {_color('SYSTEM_ACCENT', '#2878dc', '#66c6ff')};"
                f"{font_size_css(12)} {FONT_CSS};"
            )
            row.addWidget(step_no, 0, Qt.AlignTop)
            body = BodyLabel(text, self)
            body.setTextFormat(Qt.PlainText)
            body.setWordWrap(True)
            row.addWidget(body, 1)
            self.viewLayout.addLayout(row)

        if self._script:
            self.viewLayout.addSpacing(6)
            path_label = CaptionLabel(self._script, self)
            path_label.setTextFormat(Qt.PlainText)
            path_label.setWordWrap(True)
            path_label.setStyleSheet(
                f"background: {_color('HOVER_BG', 'rgba(0,0,0,0.04)', 'rgba(255,255,255,0.08)')};"
                f"border-radius: 6px; padding: 8px 10px;"
                f"color: {_color('TEXT_SECONDARY', 'rgba(0,0,0,0.7)', 'rgba(255,255,255,0.75)')};"
                f"{font_size_css(12)} {FONT_CSS};"
            )
            path_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
            self.viewLayout.addWidget(path_label)

        rollback = str(result.get("rollback_dir") or "")
        if rollback:
            note = CaptionLabel(
                f"同一目录下另有覆盖前旧文件副本（{Path(rollback).name}），确认恢复无误后可自行删除。",
                self,
            )
            note.setWordWrap(True)
            note.setStyleSheet(_caption_css())
            self.viewLayout.addWidget(note)

        self.viewLayout.addStretch(1)
        actions = QHBoxLayout()
        actions.addStretch(1)
        self.cancelButton = PushButton("稍后再说", self)
        self.cancelButton.clicked.connect(lambda: parent._toggle_guide(False))
        actions.addWidget(self.cancelButton)
        self.yesButton = PrimaryPushButton("打开所在文件夹", self)
        actions.addWidget(self.yesButton)
        self.viewLayout.addLayout(actions)
        self.yesButton.clicked.connect(self._reveal)

    def _reveal(self):
        if self._script:
            engine.reveal_path(Path(self._script))


# ============================================================
#  主卡片
# ============================================================


class WebDavBackupCard(QFrame):
    """WebDAV 备份中心卡"""

    closed = pyqtSignal()

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._context_provider: Optional[Callable[[], dict]] = None
        self._thread: Optional[QThread] = None
        self._worker: Optional[_Worker] = None
        self._busy = False
        self._refresh_pending = False
        self._dispose_pending = False
        self._rows: List[CloudFileRow] = []
        self._scheduler_connected = False

        self._setup_ui()
        self._refresh_info_only()

    # ── 上下文注入（由 UIPluginRegistry 调用） ──────────

    def set_context_provider(self, provider: Callable[[], dict]):
        self._context_provider = provider

    def show_card(self):
        self._apply_plugin_icon()
        if not self._scheduler_connected:
            try:
                from webdavbackup_core.scheduler import BackupScheduler

                BackupScheduler.get_instance().backup_finished.connect(self._on_scheduler_result)
                self._scheduler_connected = True
            except Exception as e:
                logger.warning(f"[webdav-backup] 连接调度器信号失败: {e}")
        self._refresh_scope_ui()
        self.refresh_all()
        self.setVisible(True)

    def _apply_plugin_icon(self):
        if self._context_provider is None or self._header_icon is None:
            return
        try:
            ctx = self._context_provider()
            icon_info = ctx.get("plugin_icon", {})
            theme = "dark" if isDarkTheme() else "light"
            icon_path = icon_info.get(theme, "")
            if icon_path:
                self._header_icon.setIcon(QIcon(icon_path))
        except Exception:
            pass

    # ── 界面搭建 ────────────────────────────────────────

    def _setup_ui(self):
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setStyleSheet("WebDavBackupCard { background: transparent; }")

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 20, 16)
        root.setSpacing(14)

        # ── Hero header ──
        hero = QHBoxLayout()
        hero.setSpacing(12)
        self._header_icon = IconWidget(AppIcon.CLOUD)
        self._header_icon.setFixedSize(40, 40)
        hero.addWidget(self._header_icon, 0, Qt.AlignVCenter)

        titles = QVBoxLayout()
        titles.setSpacing(2)
        self._title_label = StrongBodyLabel("WebDAV 备份")
        self._title_label.setStyleSheet(_hero_title_css())
        self._subtitle_label = CaptionLabel("正在读取配置…")
        self._subtitle_label.setStyleSheet(_caption_css())
        titles.addWidget(self._title_label)
        titles.addWidget(self._subtitle_label)
        hero.addLayout(titles, 1)

        close_btn = TransparentToolButton(AppIcon.CLOSE)
        close_btn.setFixedSize(32, 32)
        close_btn.clicked.connect(self._on_close)
        hero.addWidget(close_btn, 0, Qt.AlignVCenter)
        root.addLayout(hero)

        # ── 工具条：立即备份 / 测试连接 / 刷新列表（恢复后追加「重启 DriFox」） ──
        ops = _make_section_card()
        ops_lay = QVBoxLayout(ops)
        ops_lay.setContentsMargins(16, 14, 16, 14)
        ops_lay.setSpacing(10)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(10)
        self._backup_btn = PrimaryPushButton(AppIcon.CLOUD, "立即备份")
        self._backup_btn.setFixedHeight(34)
        self._backup_btn.clicked.connect(self._on_backup)
        btn_row.addWidget(self._backup_btn)

        self._test_btn = PushButton(AppIcon.SYNC, "测试连接")
        self._test_btn.setFixedHeight(34)
        self._test_btn.clicked.connect(self._on_test)
        btn_row.addWidget(self._test_btn)

        self._refresh_btn = PushButton(AppIcon.SYNC, "刷新列表")
        self._refresh_btn.setFixedHeight(34)
        self._refresh_btn.clicked.connect(self.refresh_all)
        btn_row.addWidget(self._refresh_btn)

        # 测试结果靠右显示，不挤占按钮行左段
        self._test_result = CaptionLabel("")
        self._test_result.setStyleSheet(_caption_css())
        btn_row.addStretch(1)
        btn_row.addWidget(self._test_result)

        # 恢复完成后显示（走主程序重启逻辑：拉起新进程 + 优雅退出）
        self._restart_btn = PrimaryPushButton(AppIcon.SYNC, "重启 DriFox")
        self._restart_btn.setFixedHeight(34)
        self._restart_btn.clicked.connect(self._on_restart)
        self._restart_btn.hide()
        btn_row.addWidget(self._restart_btn)

        ops_lay.addLayout(btn_row)

        self._summary_label = CaptionLabel("")
        self._summary_label.setStyleSheet(_caption_css())
        self._summary_label.setWordWrap(True)
        ops_lay.addWidget(self._summary_label)
        root.addWidget(ops)

        # ── 左右分栏：左云端备份列表 / 右备份选项 ──
        self._split_panel = QWidget(self)
        split = QHBoxLayout(self._split_panel)
        split.setContentsMargins(0, 0, 0, 0)
        split.setSpacing(14)
        split.addWidget(self._build_list_card(), 115)
        split.addWidget(self._build_scope_card(), 85)
        root.addWidget(self._split_panel, 1)
        self._guide = QScrollArea(self)
        self._guide.setFrameShape(QFrame.NoFrame)
        self._guide.setWidgetResizable(True)
        self._guide.hide()
        root.addWidget(self._guide, 1)
        self._steps_btn = PushButton("查看收尾步骤", self)
        self._steps_btn.clicked.connect(lambda: self._toggle_guide(True))
        self._steps_btn.hide()
        btn_row.addWidget(self._steps_btn)

        # ── 状态行 ──
        self._status_label = CaptionLabel("")
        self._status_label.setStyleSheet(_caption_css() + "background: rgba(68,139,220,0.10); border-radius: 7px; padding: 8px;")
        self._status_label.setTextFormat(Qt.PlainText)
        self._status_label.setWordWrap(True)
        root.addWidget(self._status_label)

    # ── 云端备份卡（左栏） ───────────────────────────────

    def _build_list_card(self) -> QWidget:
        card = _make_section_card()
        lay = QVBoxLayout(card)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(8)

        head = QHBoxLayout()
        title = StrongBodyLabel("云端备份")
        title.setStyleSheet(_section_title_css())
        head.addWidget(title)
        head.addStretch(1)
        self._count_label = CaptionLabel("")
        self._count_label.setStyleSheet(_caption_css())
        head.addWidget(self._count_label)
        lay.addLayout(head)
        self._search = LineEdit(card)
        self._search.setPlaceholderText("筛选文件名中的日期或关键词")
        self._search.setClearButtonEnabled(True)
        self._search.textChanged.connect(self._filter_rows)
        lay.addWidget(self._search)
        lay.addWidget(CardSeparator())

        from drifox_zero.sdk import ScrollArea

        self._list_scroll = ScrollArea(self)
        self._list_scroll.setWidgetResizable(True)
        self._list_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._list_scroll.setStyleSheet(
            "ScrollArea { background: transparent; border: none; }"
            "ScrollArea > QWidget > QWidget { background: transparent; }"
            "QScrollBar:vertical { width: 6px; background: transparent; }"
        )
        self._list_container = QWidget()
        self._list_lay = QVBoxLayout(self._list_container)
        self._list_lay.setContentsMargins(0, 4, 0, 4)
        self._list_lay.setSpacing(2)
        self._list_lay.addStretch(1)
        self._list_scroll.setWidget(self._list_container)
        self._list_scroll.setMinimumHeight(180)
        lay.addWidget(self._list_scroll, 1)

        self._empty_label = CaptionLabel("暂无云端备份")
        self._empty_label.setAlignment(Qt.AlignCenter)
        self._empty_label.setStyleSheet(_caption_css())
        lay.addWidget(self._empty_label)
        return card

    # ── 备份范围卡（右栏） ──────────────────────────────

    def _build_scope_card(self) -> QWidget:
        card = _make_section_card()
        lay = QVBoxLayout(card)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(8)

        head = QHBoxLayout()
        title = StrongBodyLabel("备份范围")
        title.setStyleSheet(_section_title_css())
        head.addWidget(title)
        head.addStretch(1)
        self._scope_hint = CaptionLabel("")
        self._scope_hint.setStyleSheet(_caption_css())
        head.addWidget(self._scope_hint)
        lay.addLayout(head)

        self._scope_checks: dict = {}
        checks_lay = QVBoxLayout()
        checks_lay.setSpacing(2)
        for field, dirname in cfg_mod.INCLUDE_FIELDS.items():
            cb = CheckBox(f"{cfg_mod.INCLUDE_LABELS[dirname]} ({dirname})")
            cb.setMinimumHeight(28)  # 防容器高度不足时行被压扁重叠
            cb.toggled.connect(self._on_scope_changed)
            checks_lay.addWidget(cb)
            self._scope_checks[field] = (cb, dirname)
        lay.addLayout(checks_lay)

        extra_label = CaptionLabel("额外包含（清单外目录，逗号分隔）")
        extra_label.setStyleSheet(_caption_css())
        lay.addWidget(extra_label)
        self._scope_extra = LineEdit()
        self._scope_extra.setPlaceholderText("如：memory, gateway")
        self._scope_extra.setClearButtonEnabled(True)
        self._scope_extra.editingFinished.connect(self._on_scope_changed)
        lay.addWidget(self._scope_extra)

        hint = CaptionLabel("勾选即存。数据目录根部散文件（app.config / *.db）始终包含。")
        hint.setStyleSheet(_caption_css())
        hint.setWordWrap(True)
        lay.addWidget(hint)
        lay.addStretch(1)

        self._scope_hint_timer = QTimer(self)
        self._scope_hint_timer.setSingleShot(True)
        self._scope_hint_timer.timeout.connect(lambda: self._scope_hint.setText(""))

        self._refresh_scope_ui()
        return card

    def _refresh_scope_ui(self):
        """从配置回显勾选（仅构造/显示时调用，不覆盖用户编辑中状态）"""
        try:
            cfg = cfg_mod.load_config()
        except Exception:
            return
        dirs = cfg.get("include_dirs", set())
        for cb, dirname in self._scope_checks.values():
            cb.blockSignals(True)
            cb.setChecked(dirname in dirs)
            cb.blockSignals(False)
        self._scope_extra.blockSignals(True)
        self._scope_extra.setText(", ".join(cfg.get("include_extra", [])))
        self._scope_extra.blockSignals(False)

    def _on_scope_changed(self, *args):
        """勾选/额外项变更：合并写存储（只落范围键，不碰账号密码）"""
        try:
            from drifox_zero.sdk import caps_for

            values = {f: cb.isChecked() for f, (cb, _) in self._scope_checks.items()}
            values["include_extra"] = self._scope_extra.text().strip()
            save = caps_for("plugin.config.write", plugin=cfg_mod.PLUGIN_NAME, surface="ui")
            if not save or not save(values):
                raise RuntimeError("备份范围未写入")
            from datetime import datetime

            self._scope_hint.setText(f"已保存 {datetime.now().strftime('%H:%M:%S')}")
            self._scope_hint_timer.start(3000)
            self._refresh_info_only()
        except Exception as e:
            self._scope_hint.setText(f"保存失败: {e}")

    # ── 数据与渲染 ──────────────────────────────────────

    def _refresh_info_only(self):
        """同步读本地配置与 state（无网络），更新摘要行与副标题"""
        try:
            cfg = cfg_mod.load_config()
            state = cfg_mod.load_state()
            if not cfg_mod.is_configured(cfg):
                self._subtitle_label.setText("未配置：请先在 设置 → 插件 → WebDAV 备份 完成配置")
                self._set_actions_enabled(False)
                self._summary_label.setText(
                    "支持坚果云 / Nextcloud 等 WebDAV 网盘。坚果云需使用「应用密码」"
                    "（网页端 账户信息 → 安全选项 → 添加）。"
                )
            else:
                self._subtitle_label.setText(f"服务器：{cfg.get('server_url', '')}")
                self._set_actions_enabled(not self._busy)
                parts = []
                parts.append("自动备份 开" if cfg.get("auto_backup") else "自动备份 关")
                parts.append(f"每 {cfg.get('interval_hours', 24)} 小时")
                parts.append(f"保留 {cfg.get('keep_versions', 10)} 份")
                parts.append("已启用加密" if (cfg.get("encryption_password") or "").strip() else "未加密")
                parts.append(f"范围：{cfg_mod.describe_scope(cfg)}")
                last_at = state.get("last_backup_at", "")
                if last_at:
                    status = state.get("last_backup_status", "")
                    mark = "成功" if status == "success" else "失败"
                    parts.append(f"上次备份 {mark} {_format_time(str(last_at))}")
                warn = str(state.get("last_backup_warning") or "")
                if warn:
                    head = warn[:60] + "…" if len(warn) > 60 else warn
                    parts.append(f"⚠ {head}")
                self._summary_label.setText(" · ".join(parts))
        except Exception as e:
            self._subtitle_label.setText(f"读取配置失败: {e}")

    def refresh_all(self):
        """摘要 + 云端列表一起刷新"""
        self._refresh_info_only()
        cfg = cfg_mod.load_config()
        if not cfg_mod.is_configured(cfg):
            self._render_list([])
            self._set_status("尚未配置 WebDAV，配置后即可备份")
            return
        self._set_status("正在获取云端备份列表…")
        self._run_async(lambda: engine.run_list(), self._on_list_done)

    def _render_list(self, items: List[dict]):
        # 清旧行（含同步断开信号，避免 queued 回调打到已销毁行）
        for row in self._rows:
            try:
                row.restore_clicked.disconnect()
                row.delete_clicked.disconnect()
            except (TypeError, RuntimeError):
                pass
            row.setParent(None)
            row.deleteLater()
        self._rows.clear()

        # 移除末尾 stretch 再加行，最后补回
        while self._list_lay.count() > 1:
            item = self._list_lay.takeAt(1)
            w = item.widget()
            if w is not None:
                w.deleteLater()
        for it in items:
            row = CloudFileRow(it)
            row.restore_clicked.connect(self._on_restore)
            row.delete_clicked.connect(self._on_delete)
            self._list_lay.insertWidget(self._list_lay.count() - 1, row)
            self._rows.append(row)

        self._filter_rows(self._search.text())

    def _filter_rows(self, text: str):
        query = text.strip().casefold()
        count = 0
        for row in self._rows:
            matched = query in row._name.casefold()
            if not matched and not self._busy:
                row._reset_buttons()
            row.setVisible(matched)
            count += int(matched)
        total = len(self._rows)
        self._empty_label.setText("没有匹配项，请调整筛选" if total else "暂无云端备份")
        self._empty_label.setVisible(not count)
        self._list_scroll.setVisible(bool(count))
        self._count_label.setText(f"{count} / {total} 份" if query else f"{total} 份")

    # ── 异步执行 ────────────────────────────────────────

    def _run_async(self, fn: Callable[[], Any], on_done: Callable[[Any], None]):
        if self._busy:
            self._set_status("有操作进行中，请稍候…")
            return
        self._busy = True
        self._set_actions_enabled(False)
        self._thread = QThread(self)
        self._worker = _Worker(fn)
        self._worker.moveToThread(self._thread)
        self._thread.started.connect(self._worker.run)
        self._worker.finished.connect(on_done)
        self._worker.error.connect(self._on_worker_error)
        self._worker.finished.connect(self._thread.quit)
        self._worker.error.connect(self._thread.quit)
        self._thread.finished.connect(self._worker.deleteLater)
        self._thread.finished.connect(self._thread.deleteLater)
        self._thread.finished.connect(self._on_worker_done)
        self._thread.start()

    def _on_worker_done(self):
        # 等旧线程退出后再发起刷新，防止忙碌状态吞掉后续请求或清掉新线程。
        self._thread = None
        self._worker = None
        self._busy = False
        if self._dispose_pending:
            super().deleteLater()
            return
        self._refresh_info_only()
        if self._refresh_pending:
            self._refresh_pending = False
            self.refresh_all()

    def _on_worker_error(self, err: str):
        if self._test_result.text() == "测试中…":
            self._test_result.setText("测试失败，请检查连接后重试")
        self._set_status(f"操作失败: {err}")

    # ── 操作 ────────────────────────────────────────────

    def _on_backup(self):
        self._set_status("正在备份，视数据量可能需要几十秒…")
        self._run_async(lambda: engine.run_backup(), self._on_backup_done)

    def _on_backup_done(self, result: dict):
        ok = bool(result.get("ok"))
        self._set_status(("✓ " if ok else "✗ ") + str(result.get("message", "")))
        if ok:
            self._refresh_pending = True

    def _on_test(self):
        self._test_result.setText("测试中…")
        self._run_async(lambda: engine.run_test(), self._on_test_done)

    def _on_test_done(self, result: dict):
        self._test_result.setText(("✓ " if result.get("ok") else "✗ ") + str(result.get("message", "")))

    def _on_list_done(self, result: dict):
        items = result.get("items", []) if isinstance(result, dict) else []
        if result.get("ok"):
            self._render_list(items)
            self._set_status(f"云端共 {len(items)} 份备份")
        else:
            self._render_list([])
            self._empty_label.setText("未能加载备份，请检查连接后刷新")
            self._set_status(f"获取列表失败: {result.get('message', '')}")

    def _on_restore(self, name: str):
        if not self._confirm_encrypted_ok(name):
            return
        self._set_status(f"正在恢复 {name}，完成后需重启 DriFox…")
        self._run_async(lambda: engine.run_restore(name), self._on_restore_done)

    def _confirm_encrypted_ok(self, name: str) -> bool:
        """加密包在未设密码时提前拦截，避免白下载一次"""
        if not name.endswith(".dvp"):
            return True
        cfg = cfg_mod.load_config()
        if (cfg.get("encryption_password") or "").strip():
            return True
        self._set_status("该备份包已加密：请先在 设置 → 插件 → WebDAV 备份 填写备份加密密码")
        return False

    def _on_restore_done(self, result: dict):
        ok = bool(result.get("ok"))
        self._set_status(str(result.get("message", "")))
        if not ok:
            return
        pending = bool(result.get("finish_script"))
        self._restart_btn.setVisible(not pending)
        if pending:
            self._guide.setWidget(_RestoreGuide(result, self))
        self._toggle_guide(pending)
        if not pending:
            self._steps_btn.hide()

    def _toggle_guide(self, active: bool):
        self._guide.setVisible(active)
        self._split_panel.setVisible(not active)
        self._steps_btn.setVisible(not active and self._restart_btn.isHidden())
        if active:
            self._guide.verticalScrollBar().setValue(0)

    def _on_delete(self, name: str):
        self._set_status(f"正在删除 {name}…")

        def _do_delete():
            from webdavbackup_core.webdav import WebDAVError

            try:
                cfg = cfg_mod.load_config()
                client = engine._make_client(cfg)
                client.delete(f"{engine._remote_dir(cfg)}/{name}")
                return {"ok": True, "message": f"已删除 {name}"}
            except WebDAVError as e:
                return {"ok": False, "message": str(e)}

        self._run_async(_do_delete, self._on_delete_done)

    def _on_delete_done(self, result: dict):
        ok = bool(result.get("ok"))
        self._set_status(("✓ " if ok else "✗ ") + str(result.get("message", "")))
        if ok:
            self._refresh_pending = True

    # ── 调度器联动（信号来自后台线程，queued 到主线程） ──

    def _on_scheduler_result(self, result: dict):
        ok = bool(result.get("ok"))
        self._set_status(("✓ " if ok else "✗ ") + f"自动备份：{result.get('message', '')}")
        if self._busy:
            self._refresh_pending = True
        else:
            self.refresh_all()

    # ── 杂项 ────────────────────────────────────────────

    def _set_actions_enabled(self, enabled: bool):
        for b in (self._backup_btn, self._test_btn, self._refresh_btn):
            b.setEnabled(enabled)
        for row in self._rows:
            row.set_busy(not enabled)

    def _on_restart(self):
        """重启：优先主程序官方逻辑，主程序不可用时自包含拉起新进程"""
        try:
            from webdavbackup_core.host_compat import restart_app

            ok, err = restart_app()
            if not ok:
                self._set_status(f"重启失败：{err}（请手动退出后重新打开 DriFox）")
        except Exception as e:
            self._set_status(f"重启失败: {e}（请手动重启）")

    def _set_status(self, text: str):
        self._status_label.setText(text)

    def _on_close(self):
        self.closed.emit()

    def deleteLater(self):  # noqa: D102
        if self._busy:
            self._dispose_pending = True
            self.hide()
            return
        super().deleteLater()
