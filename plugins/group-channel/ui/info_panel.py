# -*- coding: utf-8 -*-
"""频道信息面板：成员、群聊设置、主动发起、删除频道。

同一份组件同时用于卡片内抽屉与右侧工作台页；两者都订阅共享选中态，
频道切换时各自刷新，互不持有对方实例。
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Optional

from PyQt5.QtCore import Qt, pyqtSignal
from PyQt5.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QFileDialog,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)
from loguru import logger

from . import runtime, state
from .dialogs import AgentPickerDialog, ModelPickerDialog, show_form, confirm_delete
from .store import Channel, Member, get_store
from .theme import Theme, from_ctx
from .widgets import MemberLine

PLUGIN_NAME = "group-channel"


def _fallback_theme() -> Theme:
    try:
        from drifox_zero.sdk import isDarkTheme

        dark = bool(isDarkTheme())
    except Exception:  # noqa: BLE001
        dark = True
    return from_ctx({"is_dark": dark})


def _model_text(spec: str) -> str:
    spec = (spec or "").strip()
    if not spec:
        return "默认模型"
    config_id, _, model_name = spec.partition(":")
    return model_name or config_id


class ChannelInfoPanel(QWidget):
    """右侧频道信息抽屉 / 工作台页共用的设置面板。"""

    changed = pyqtSignal()

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setObjectName("gcInfoPanel")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self._theme = _fallback_theme()
        self._channel: Optional[Channel] = None
        self._status_label: Optional[QLabel] = None
        self.setStyleSheet(self._theme.style())
        self._build()
        state.subscribe(self._on_state_channel)
        state.subscribe_refresh(self._on_channels_changed)
        state.subscribe_speaker(self._on_active_speaker)
        self._load_current()

    # ── 宿主接口 ─────────────────────────────────────────
    def set_theme(self, theme: Theme) -> None:
        self._theme = theme
        self.setStyleSheet(theme.style())

    def set_channel(self, channel: Optional[Channel]) -> None:
        if getattr(self, "_inline_form", None) and getattr(channel, "id", None) != getattr(self._channel, "id", None):
            self._inline_form.reject()
        self._channel = channel
        self._rebuild()

    def reload(self) -> None:
        self._load_current()

    # ── 状态同步 ─────────────────────────────────────────
    def _load_current(self) -> None:
        channel_id = state.current_channel_id()
        channel = get_store().get_channel(channel_id) if channel_id else None
        if channel is None:
            channels = get_store().list_channels()
            channel = channels[0] if channels else None
        self.set_channel(channel)

    def _on_state_channel(self, _channel_id: str) -> None:
        self._load_current()

    def _on_channels_changed(self) -> None:
        self._load_current()

    # ── 构建 ─────────────────────────────────────────────
    def _build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 12)
        root.setSpacing(10)

        scroll = QScrollArea(self)
        scroll.setObjectName("gcInfoScroll")
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._body = QWidget(scroll)
        self._body.setObjectName("gcInfoBody")
        self._body_layout = QVBoxLayout(self._body)
        self._body_layout.setContentsMargins(0, 0, 0, 0)
        self._body_layout.setSpacing(8)
        scroll.setWidget(self._body)
        root.addWidget(scroll, 1)

    def _clear(self) -> None:
        while self._body_layout.count():
            item = self._body_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
            else:
                sub = item.layout()
                if sub is not None:
                    self._clear_layout(sub)

    @staticmethod
    def _clear_layout(layout) -> None:
        while layout.count():
            item = layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
            else:
                sub = item.layout()
                if sub is not None:
                    ChannelInfoPanel._clear_layout(sub)

    def _section(self, text: str) -> QVBoxLayout:
        card = QFrame(self._body)
        card.setObjectName("gcSettingsGroup")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(12, 10, 12, 12)
        layout.setSpacing(8)
        label = QLabel(text, card)
        label.setObjectName("gcPanelSection")
        layout.addWidget(label)
        self._body_layout.addWidget(card)
        return layout

    def _label(self, text: str) -> QLabel:
        label = QLabel(text, self._body)
        label.setObjectName("gcPanelLabel")
        return label

    def _divider(self) -> QFrame:
        line = QFrame(self._body)
        line.setObjectName("gcDivider")
        line.setFixedHeight(1)
        return line

    def _spin(self, low: int, high: int, value: int) -> QSpinBox:
        box = QSpinBox(self._body)
        box.setObjectName("gcSpin")
        box.setRange(low, high)
        box.setValue(max(low, min(high, int(value or 0))))
        box.setButtonSymbols(QSpinBox.NoButtons)
        return box

    def _rebuild(self) -> None:
        self._clear()
        self._status_label = None
        channel = self._channel
        if channel is None:
            hint = QLabel("当前没有频道", self._body)
            hint.setObjectName("gcPanelLabel")
            hint.setWordWrap(True)
            self._body_layout.addWidget(hint)
            self._body_layout.addStretch(1)
            return

        members = self._section(f"频道成员 · {len(channel.members)}")
        fs = self._theme.font_size
        avatar_size = max(42, int(fs * 2.1))
        remove_size = max(22, int(fs * 1.5))
        for member in channel.members:
            line = MemberLine(
                member.agent,
                member.display_name(),
                _model_text(member.model),
                lambda m=member: self._pick_member_model(m),
                lambda m=member: self._remove_member(m),
                avatar=member.avatar or "",
                avatar_size=avatar_size,
                remove_size=remove_size,
                parent=self._body,
            )
            members.addWidget(line)
        add = QPushButton("+ 添加成员", self._body)
        add.setObjectName("gcAddMember")
        add.clicked.connect(self._add_members)
        members.addWidget(add)

        workspace = self._section("项目工具")

        workspace.addWidget(self._label("工作目录"))
        workdir_row = QHBoxLayout()
        workdir_row.setSpacing(6)
        workdir_edit = QLineEdit(self._body)
        workdir_edit.setObjectName("gcPathEdit")
        workdir_edit.setText(channel.workdir)
        workdir_edit.setClearButtonEnabled(True)
        workdir_edit.setCursorPosition(0)
        workdir_edit.setPlaceholderText("留空继承当前项目目录")
        workdir_edit.setToolTip(channel.workdir or "跟随当前窗口的项目目录")
        workdir_edit.textChanged.connect(
            lambda value: workdir_edit.setToolTip(value or "跟随当前窗口的项目目录")
        )
        workdir_edit.editingFinished.connect(
            lambda: self._save(workdir=workdir_edit.text().strip())
        )
        workdir_row.addWidget(workdir_edit, 1)
        browse = QPushButton("浏览", self._body)
        browse.setObjectName("gcPathBrowse")
        browse.setFixedWidth(54)
        browse.clicked.connect(lambda: self._browse_workdir(workdir_edit))
        workdir_row.addWidget(browse)
        workspace.addLayout(workdir_row)

        workspace.addWidget(self._label("工具权限"))
        seg = QHBoxLayout()
        seg.setSpacing(0)
        self._tool_group = QButtonGroup(workspace.parentWidget())
        self._tool_group.setExclusive(True)
        for index, (value, text) in enumerate(
            (("off", "关闭"), ("read", "只读"), ("write", "写入"))
        ):
            btn = QPushButton(text, self._body)
            btn.setObjectName("gcSegBtn")
            btn.setCheckable(True)
            btn.setChecked(channel.tool_mode == value)
            self._tool_group.addButton(btn, index)
            btn.clicked.connect(lambda _checked, v=value: self._save(tool_mode=v))
            seg.addWidget(btn)
        workspace.addLayout(seg)
        if not runtime.allow_tools():
            off_hint = QLabel("全局「允许成员使用工具」未开启，此处设置暂不生效", self._body)
            off_hint.setObjectName("gcPanelLabel")
            off_hint.setWordWrap(True)
            workspace.addWidget(off_hint)

        chat = self._section("群聊设置")
        rounds_row = QHBoxLayout()
        rounds_row.setSpacing(8)
        rounds_row.addWidget(self._label("单次回复上限"))
        rounds = self._spin(1, 12, channel.effective_max_rounds())
        rounds.valueChanged.connect(lambda value: self._save(max_rounds=value))
        rounds_row.addWidget(rounds, 1)
        chat.addLayout(rounds_row)

        chars_row = QHBoxLayout()
        chars_row.setSpacing(6)
        chars_row.addWidget(self._label("回复字数"))
        min_box = self._spin(0, 2000, channel.reply_min_chars)
        max_box = self._spin(0, 2000, channel.reply_max_chars)
        min_box.valueChanged.connect(lambda value: self._save(reply_min_chars=value))
        max_box.valueChanged.connect(lambda value: self._save(reply_max_chars=value))
        chars_row.addWidget(min_box, 1)
        dash = QLabel("–", self._body)
        dash.setObjectName("gcPanelLabel")
        chars_row.addWidget(dash)
        chars_row.addWidget(max_box, 1)
        chat.addLayout(chars_row)

        chat.addWidget(self._label("频道模型"))
        model_row = QHBoxLayout()
        model_row.setSpacing(6)
        model_btn = QPushButton(_model_text(channel.model_override), self._body)
        model_btn.setObjectName("gcGhost")
        model_btn.setToolTip("频道级模型；成员自己的指定优先")
        model_btn.clicked.connect(self._pick_channel_model)
        model_row.addWidget(model_btn, 1)
        if channel.model_override:
            clear = QPushButton("默认", self._body)
            clear.setObjectName("gcGhost")
            clear.clicked.connect(self._clear_channel_model)
            model_row.addWidget(clear)
        chat.addLayout(model_row)

        proactive_row = QHBoxLayout()
        proactive_row.setSpacing(8)
        self._proactive_check = QCheckBox("主动发起", self._body)
        self._proactive_check.setObjectName("gcCheck")
        self._proactive_check.setChecked(channel.proactive_enabled)
        self._proactive_check.toggled.connect(self._on_proactive_toggled)
        proactive_row.addWidget(self._proactive_check)
        self._interval_spin = self._spin(
            1,
            1440,
            channel.proactive_interval_minutes,
        )
        self._interval_spin.setSuffix(" 分钟")
        self._interval_spin.valueChanged.connect(
            lambda value: self._save(proactive_interval_minutes=value)
        )
        self._interval_spin.setEnabled(channel.proactive_enabled)
        self._proactive_check.toggled.connect(self._interval_spin.setEnabled)
        proactive_row.addWidget(self._interval_spin, 1)
        chat.addLayout(proactive_row)

        self._status_label = QLabel(self._proactive_text(), self._body)
        self._status_label.setObjectName("gcPanelLabel")
        self._status_label.setWordWrap(True)
        chat.addWidget(self._status_label)

        self._body_layout.addStretch(1)
        self._body_layout.addWidget(self._divider())
        delete = QPushButton("删除频道", self._body)
        delete.setObjectName("gcDanger")
        delete.setFixedWidth(140)
        delete.clicked.connect(self._delete_channel)
        self._body_layout.addWidget(delete, 0, Qt.AlignRight)

    # ── 设置保存 ─────────────────────────────────────────
    def _save(self, **settings: Any) -> None:
        if self._channel is None:
            return
        updated = get_store().update_channel(self._channel.id, **settings)
        if updated is not None:
            self._channel = updated
            self.refresh_status()
            self.changed.emit()

    def _browse_workdir(self, edit: QLineEdit) -> None:
        current = edit.text().strip() or runtime.project_directory({})
        selected = QFileDialog.getExistingDirectory(self, "选择频道工作目录", current)
        if not selected:
            return
        edit.setText(selected)
        edit.setCursorPosition(0)
        self._save(workdir=selected)

    def _on_proactive_toggled(self, checked: bool) -> None:
        if self._channel is None:
            return
        next_at = datetime.now().replace(microsecond=0).isoformat() if checked else ""
        self._save(proactive_enabled=checked, next_proactive_at=next_at)

    def _proactive_text(self) -> str:
        channel = self._channel
        if channel is None:
            return ""
        if not channel.proactive_enabled:
            return "主动发起已关闭"
        next_at = (channel.next_proactive_at or "").strip()
        if not next_at:
            return f"每隔 {channel.proactive_interval_minutes} 分钟发起一次"
        return f"下次主动发起：{next_at.replace('T', ' ')[5:16]}"

    def refresh_status(self, active_speaker: str = "") -> None:
        if self._status_label is None or self._channel is None:
            return
        base = self._proactive_text()
        if active_speaker:
            base += f"  ·  {active_speaker} 正在回复"
        self._status_label.setText(base)

    def _on_active_speaker(self, name: str) -> None:
        self.refresh_status(name or "")

    # ── 成员操作 ─────────────────────────────────────────
    def _agents(self) -> List[Dict[str, str]]:
        try:
            return runtime.list_agents()
        except Exception as e:  # noqa: BLE001
            logger.warning(f"[{PLUGIN_NAME}] 枚举成员失败: {e}")
            return []

    def _add_members(self) -> None:
        if self._channel is None:
            return
        existing = {m.key() for m in self._channel.members}
        dialog = AgentPickerDialog(self._theme, self._agents(), existing, self)
        show_form(self, dialog, lambda: self._apply_members(dialog))

    def _apply_members(self, dialog) -> None:
        additions = [
            Member(
                agent=agent.get("agent") or agent.get("name") or "",
                name=agent.get("display_name") or agent.get("name") or "",
                source=agent.get("source") or "agent",
                ref=agent.get("ref") or agent.get("name") or "",
                avatar=agent.get("avatar") or "",
            )
            for agent in dialog.selected_agents()
        ]
        if not additions:
            return
        members = list(self._channel.members) + additions
        updated = get_store().update_channel(self._channel.id, members=members)
        if updated is not None:
            self._channel = updated
            state.notify_channels_changed()
            self._rebuild()
            self.changed.emit()

    def _remove_member(self, member: Member) -> None:
        if self._channel is None:
            return
        members = [m for m in self._channel.members if m.key() != member.key()]
        updated = get_store().update_channel(self._channel.id, members=members)
        if updated is not None:
            self._channel = updated
            state.notify_channels_changed()
            self._rebuild()
            self.changed.emit()

    def _pick_member_model(self, member: Member) -> None:
        if self._channel is None:
            return
        dialog = ModelPickerDialog(self._theme, member.model, self)
        show_form(self, dialog, lambda: self._apply_member_model(member, dialog))

    def _apply_member_model(self, member, dialog) -> None:
        spec = dialog.selected_spec()
        for item in self._channel.members:
            if item.key() == member.key():
                item.model = spec
        updated = get_store().update_channel(
            self._channel.id, members=list(self._channel.members)
        )
        if updated is not None:
            self._channel = updated
            self._rebuild()
            self.changed.emit()

    def _pick_channel_model(self) -> None:
        if self._channel is None:
            return
        dialog = ModelPickerDialog(self._theme, self._channel.model_override, self)
        show_form(self, dialog, lambda: self._apply_channel_model(dialog))

    def _apply_channel_model(self, dialog) -> None:
        self._save(model_override=dialog.selected_spec())
        # 按钮文本在 _rebuild 里生成，_save 只写库不刷新控件
        self._rebuild()

    def _clear_channel_model(self) -> None:
        self._save(model_override="")
        self._rebuild()

    def _delete_channel(self) -> None:
        channel = self._channel
        if channel is None:
            return
        confirm_delete(self, channel, lambda: self._confirm_delete(channel))

    def _confirm_delete(self, channel) -> None:
        get_store().delete_channel(channel.id)
        state.set_current_channel("")
        channels = get_store().list_channels()
        state.set_current_channel(channels[0].id if channels else "")
        state.notify_channels_changed()
        self._load_current()
