# -*- coding: utf-8 -*-
"""新建频道、选择模型、添加成员。

模型选择改成两级（服务商 → 模型），不再把所有服务商的全部模型平铺进一个
下拉框；成员行的模型入口是一个按钮，点开再选，避免挤掉描述与名字。
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from PyQt5.QtCore import QSize, Qt
from PyQt5.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from . import runtime
from .store import Channel, Member
from .theme import Theme, dialog_qss
from .widgets import Avatar

_model_tree_cache: Optional[List[Dict[str, Any]]] = None

_KIND_LABELS = {
    "assistant": "助手",
    "assistant_subagent": "助手子代理",
    "primary": "主智能体",
    "subagent": "子代理",
}


def _provider_tree() -> List[Dict[str, Any]]:
    global _model_tree_cache
    if _model_tree_cache is None:
        try:
            _model_tree_cache = runtime.provider_tree()
        except Exception:  # noqa: BLE001
            _model_tree_cache = []
    return _model_tree_cache


def _model_label(spec: str) -> str:
    """把 ``配置ID[:模型名]`` 压成按钮上能放下的短标签。"""
    spec = (spec or "").strip()
    if not spec:
        return "默认模型"
    config_id, _, model_name = spec.partition(":")
    if model_name:
        return model_name
    for provider in _provider_tree():
        if provider.get("id") == config_id:
            return str(provider.get("name") or config_id)
    return spec


def show_form(owner, dialog, accepted):
    """用临时滚动页替换当前卡片内容，结束后保留原列表的滚动位置。"""
    if getattr(owner, "_inline_form", None):
        dialog.deleteLater()
        return
    owner._inline_form = dialog
    root = owner.layout()
    previous = [root.itemAt(i).widget() for i in range(root.count())]
    previous = [widget for widget in previous if widget and not widget.isHidden()]
    for widget in previous:
        widget.hide()
    margins = root.contentsMargins()
    if isinstance(owner, QDialog):
        root.setContentsMargins(0, 0, 0, 0)
    page = QScrollArea(owner)
    page.viewport().setAutoFillBackground(False)
    page.setFrameShape(QFrame.NoFrame)
    page.setWidgetResizable(True)
    dialog.setModal(False)
    dialog.setWindowFlags(Qt.Widget)
    dialog.setObjectName("gcInlineForm")
    dialog.setAttribute(Qt.WA_StyledBackground, True)
    page.setWidget(dialog)
    root.addWidget(page, 1)
    page.show()

    def finish(result):
        owner._inline_form = None
        root.removeWidget(page)
        root.setContentsMargins(margins)
        page.hide()
        for widget in previous:
            widget.show()
        if result == QDialog.Accepted:
            accepted()
        page.deleteLater()

    dialog.finished.connect(finish)


def confirm_delete(owner, channel, accepted):
    dialog = QDialog(owner)
    dialog.setStyleSheet(dialog_qss(owner._theme))
    layout = QVBoxLayout(dialog)
    layout.addStretch(1)
    title = QLabel("删除频道", dialog)
    title.setObjectName("gcDialogTitle")
    layout.addWidget(title)
    message = QLabel(f"确定删除「{channel.name}」及其全部消息？此操作无法撤销。", dialog)
    message.setTextFormat(Qt.PlainText)
    message.setWordWrap(True)
    message.setObjectName("gcDialogDesc")
    layout.addWidget(message)
    cancel = QPushButton("取消", dialog)
    cancel.setObjectName("gcGhost")
    cancel.clicked.connect(dialog.reject)
    remove = QPushButton("确认删除", dialog)
    remove.setObjectName("gcDanger")
    remove.setAutoDefault(False)
    remove.setStyleSheet(f"color: {owner._theme.danger}; font-weight: 600;")
    remove.clicked.connect(dialog.accept)
    layout.addWidget(cancel)
    layout.addWidget(remove)
    layout.addStretch(1)
    show_form(owner, dialog, accepted)
    cancel.setFocus()


class ModelPickerDialog(QDialog):
    """服务商 → 模型两级选择；返回空串表示跟随默认。"""

    def __init__(self, theme: Theme, current: str = "", parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._theme = theme
        self._spec = (current or "").strip()
        self._providers = _provider_tree()
        self.setWindowTitle("选择模型")
        self.setModal(True)
        self.resize(660, 520)
        self.setStyleSheet(dialog_qss(theme))
        self._build()

    def _build(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 14)
        layout.setSpacing(10)

        title = QLabel("选择模型", self)
        title.setObjectName("gcDialogTitle")
        layout.addWidget(title)
        hint = QLabel("先选服务商实例，再选具体模型。留空表示跟随上一层设置。", self)
        hint.setObjectName("gcDialogDesc")
        layout.addWidget(hint)

        compact = self.parentWidget() is not None and self.parentWidget().width() < 600
        columns = QVBoxLayout() if compact else QHBoxLayout()
        hint.setWordWrap(True)
        columns.setSpacing(12)

        left = QVBoxLayout()
        left.setSpacing(6)
        left_label = QLabel("服务商", self)
        left_label.setObjectName("gcDialogLabel")
        self._provider_list = QListWidget(self)
        self._provider_list.setObjectName("gcPickerList")
        if not compact:
            self._provider_list.setFixedWidth(240)
        left.addWidget(left_label)
        left.addWidget(self._provider_list, 1)
        columns.addLayout(left)

        right = QVBoxLayout()
        right.setSpacing(6)
        right_label = QLabel("模型", self)
        right_label.setObjectName("gcDialogLabel")
        self._model_list = QListWidget(self)
        self._model_list.setObjectName("gcPickerList")
        right.addWidget(right_label)
        right.addWidget(self._model_list, 1)
        columns.addLayout(right, 1)
        layout.addLayout(columns, 1)

        if compact:
            layout.setContentsMargins(12, 12, 12, 12)
            for view in (self._provider_list, self._model_list):
                view.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Ignored)
                view.setMinimumHeight(56)
        buttons = QVBoxLayout() if compact else QHBoxLayout()
        follow = QPushButton("跟随默认", self)
        follow.setObjectName("gcGhost")
        follow.clicked.connect(self._accept_default)
        buttons.addWidget(follow)
        if not compact:
            buttons.addStretch(1)
        box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel, Qt.Horizontal, self)
        box.button(QDialogButtonBox.Ok).setText("确定")
        box.button(QDialogButtonBox.Cancel).setText("取消")
        box.accepted.connect(self.accept)
        box.rejected.connect(self.reject)
        buttons.addWidget(box)
        layout.addLayout(buttons)

        self._provider_list.currentRowChanged.connect(self._on_provider_changed)
        self._model_list.itemDoubleClicked.connect(lambda _item: self.accept())

        self._fill_providers()

    def _fill_providers(self) -> None:
        current_provider = self._spec.partition(":")[0] if self._spec else ""
        current_model = self._spec.partition(":")[2] if ":" in self._spec else ""
        # 服务商首项 = 跟随默认（当前会话）；模型层不再有空值项
        follow = QListWidgetItem("跟随默认（当前会话）")
        follow.setData(Qt.UserRole, None)
        self._provider_list.addItem(follow)
        target_row = 0
        for provider in self._providers:
            name = str(provider.get("name") or provider.get("id") or "")
            count = len(provider.get("models") or [])
            item = QListWidgetItem(f"{name}  ({count})")
            item.setData(Qt.UserRole, provider)
            self._provider_list.addItem(item)
            if provider.get("id") == current_provider:
                target_row = self._provider_list.count() - 1
        self._provider_list.setCurrentRow(target_row if current_provider else 0)
        if current_model:
            for row in range(self._model_list.count()):
                item = self._model_list.item(row)
                if item and item.data(Qt.UserRole) == self._spec:
                    self._model_list.setCurrentRow(row)
                    break

    def _on_provider_changed(self, row: int) -> None:
        self._model_list.clear()
        item = self._provider_list.item(row)
        provider = item.data(Qt.UserRole) if item is not None else None
        if not isinstance(provider, dict):
            # 跟随默认：模型层置灰不可用，完全沿用上一层设置
            self._model_list.setEnabled(False)
            return
        self._model_list.setEnabled(True)
        config_id = str(provider.get("id") or "")
        # 只列具体模型，跟随/默认语义由服务商首项表达
        is_current = bool(provider.get("is_current"))
        for model_name in provider.get("models") or []:
            label = f"{model_name}（当前）" if is_current else str(model_name)
            item = QListWidgetItem(label)
            item.setData(Qt.UserRole, f"{config_id}:{model_name}")
            self._model_list.addItem(item)

    def _accept_default(self) -> None:
        self._provider_list.setCurrentRow(0)
        self._spec = ""
        self.accept()

    def selected_spec(self) -> str:
        item = self._model_list.currentItem()
        if item is not None:
            value = item.data(Qt.UserRole)
            if value:
                return str(value)
        return self._spec if self._provider_list.currentRow() > 0 else ""


class _AgentPickRow(QWidget):
    def __init__(self, agent: Dict[str, str], parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.agent = agent
        layout = QHBoxLayout(self)
        layout.setContentsMargins(6, 4, 6, 4)
        layout.setSpacing(8)
        self.check = QCheckBox(self)
        layout.addWidget(self.check, 0, Qt.AlignTop)

        display = agent.get("display_name") or agent.get("name") or ""
        layout.addWidget(
            Avatar(
                display,
                30,
                image_path=agent.get("avatar") or "",
                parent=self,
            ),
            0,
            Qt.AlignTop,
        )
        col = QVBoxLayout()
        col.setSpacing(0)
        kind = _KIND_LABELS.get(agent.get("kind") or "", "智能体")
        name = QLabel(f"{display}  ·  {kind}", self)
        name.setObjectName("gcMemberName")
        col.addWidget(name)
        description = (agent.get("description") or "").strip()
        if description:
            desc = QLabel(description, self)
            desc.setObjectName("gcMemberDesc")
            desc.setWordWrap(True)
            col.addWidget(desc)
        layout.addLayout(col, 1)

    def is_checked(self) -> bool:
        return self.check.isChecked()


class AgentPickerDialog(QDialog):
    """从现有智能体里多选成员。"""

    def __init__(
        self,
        theme: Theme,
        agents: List[Dict[str, str]],
        existing: Optional[set] = None,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self._agents = agents
        self._rows: List[_AgentPickRow] = []
        self._existing = set(existing or set())
        self.setWindowTitle("添加成员")
        self.setModal(True)
        self.resize(560, 520)
        self.setStyleSheet(dialog_qss(theme))
        self._build(theme)

    def _build(self, theme: Theme) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 14)
        layout.setSpacing(10)
        title = QLabel("添加成员", self)
        title.setObjectName("gcDialogTitle")
        layout.addWidget(title)
        hint = QLabel("勾选要加入频道的智能体。已在频道里的不会重复出现。", self)
        hint.setWordWrap(True)
        hint.setObjectName("gcDialogDesc")
        layout.addWidget(hint)

        self._list = QListWidget(self)
        self._list.setObjectName("gcPickerList")
        self._list.setSelectionMode(QAbstractItemView.NoSelection)
        self._list.setFocusPolicy(Qt.NoFocus)
        for agent in self._agents:
            name = agent.get("name") or ""
            if name in self._existing:
                continue
            description = (agent.get("description") or "").strip()
            item = QListWidgetItem()
            item.setData(Qt.UserRole, agent)
            item.setSizeHint(QSize(0, 58 if description else 46))
            self._list.addItem(item)
            row = _AgentPickRow(agent, self._list)
            self._list.setItemWidget(item, row)
            self._rows.append(row)
        layout.addWidget(self._list, 1)

        box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel, Qt.Horizontal, self)
        box.button(QDialogButtonBox.Ok).setText("添加")
        box.button(QDialogButtonBox.Cancel).setText("取消")
        box.accepted.connect(self.accept)
        box.rejected.connect(self.reject)
        layout.addWidget(box)

    def selected_agents(self) -> List[Dict[str, str]]:
        return [row.agent for row in self._rows if row.is_checked()]


class _MemberRow(QFrame):
    def __init__(
        self,
        agent: Dict[str, str],
        theme: Theme,
        checked: bool = False,
        model: str = "",
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.agent = agent
        self._theme = theme
        self._model_spec = model or ""
        self.setObjectName("gcMemberRow")
        self._build(theme, checked)

    def _build(self, theme: Theme, checked: bool) -> None:
        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(10)

        self.check = QCheckBox(self)
        self.check.setChecked(checked)
        layout.addWidget(self.check, 0, Qt.AlignTop)

        display = self.agent.get("display_name") or self.agent.get("name") or ""
        avatar = Avatar(
            display,
            30,
            image_path=self.agent.get("avatar") or "",
            parent=self,
        )
        layout.addWidget(avatar, 0, Qt.AlignTop)

        text_col = QVBoxLayout()
        text_col.setSpacing(2)
        kind = _KIND_LABELS.get(self.agent.get("kind") or "", "智能体")
        name = QLabel(f"{display}  ·  {kind}", self)
        name.setObjectName("gcMemberName")
        text_col.addWidget(name)
        description = (self.agent.get("description") or "").strip()
        if description:
            desc = QLabel(description, self)
            desc.setObjectName("gcMemberDesc")
            desc.setWordWrap(True)
            text_col.addWidget(desc)
        layout.addLayout(text_col, 1)

        self.model_btn = QPushButton(self)
        self.model_btn.setObjectName("gcModelBtn")
        self.model_btn.setToolTip("为这个成员单独指定模型")
        self.model_btn.setMaximumWidth(168)
        self.model_btn.clicked.connect(self._pick_model)
        name.setWordWrap(True)
        text_col.addWidget(self.model_btn, 0, Qt.AlignLeft)
        self._refresh_model_text()

    def _refresh_model_text(self) -> None:
        self.model_btn.setText(_model_label(self._model_spec))

    def _pick_model(self) -> None:
        owner = self.parentWidget()
        while owner and not isinstance(owner, ChannelDialog):
            owner = owner.parentWidget()
        if not owner:
            return
        dialog = ModelPickerDialog(self._theme, self._model_spec, owner)

        def selected():
            self._model_spec = dialog.selected_spec()
            self._refresh_model_text()

        show_form(owner, dialog, selected)

    def is_checked(self) -> bool:
        return self.check.isChecked()

    def member(self) -> Member:
        return Member(
            agent=self.agent.get("agent") or self.agent.get("name") or "",
            name=self.agent.get("display_name") or self.agent.get("name") or "",
            model=self._model_spec,
            source=self.agent.get("source") or "agent",
            ref=self.agent.get("ref") or self.agent.get("name") or "",
            avatar=self.agent.get("avatar") or "",
        )


class ChannelDialog(QDialog):
    """新建频道：名称 + 成员勾选 + 成员模型。"""

    def __init__(
        self,
        theme: Theme,
        agents: List[Dict[str, str]],
        channel: Optional[Channel] = None,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self._theme = theme
        self._channel = channel
        self._rows: List[_MemberRow] = []
        self.setWindowTitle("编辑频道" if channel else "新建频道")
        self.setModal(True)
        self.resize(760, 640)
        self.setStyleSheet(dialog_qss(theme))
        self.setProperty("gc_theme", theme)
        self._build(agents)

    def _build(self, agents: List[Dict[str, str]]) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 16)
        layout.setSpacing(10)

        title = QLabel("编辑频道" if self._channel else "新建频道", self)
        title.setObjectName("gcDialogTitle")
        layout.addWidget(title)

        name_label = QLabel("频道名", self)
        name_label.setObjectName("gcDialogLabel")
        layout.addWidget(name_label)
        self.name_edit = QLineEdit(self)
        self.name_edit.setPlaceholderText("例如：产品方案评审")
        self.name_edit.setText(self._channel.name if self._channel else "")
        layout.addWidget(self.name_edit)

        member_label = QLabel("成员（勾选智能体，可为单个成员指定模型）", self)
        member_label.setWordWrap(True)
        member_label.setObjectName("gcDialogLabel")
        layout.addWidget(member_label)

        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        body = QWidget(scroll)
        body_layout = QVBoxLayout(body)
        body_layout.setContentsMargins(0, 0, 6, 0)
        body_layout.setSpacing(6)

        existing = {m.agent: m for m in (self._channel.members if self._channel else [])}
        if not agents:
            empty = QLabel("没有找到可用的智能体。请先在 DriFox 里配置智能体或子代理。", body)
            empty.setObjectName("gcDialogDesc")
            empty.setWordWrap(True)
            body_layout.addWidget(empty)
        for agent in agents:
            name = agent.get("name") or ""
            old = existing.get(name)
            row = _MemberRow(
                agent,
                self._theme,
                checked=old is not None,
                model=old.model if old else "",
                parent=body,
            )
            self._rows.append(row)
            body_layout.addWidget(row)
        body_layout.addStretch()
        scroll.setWidget(body)
        layout.addWidget(scroll, 1)

        buttons = QDialogButtonBox(
            QDialogButtonBox.Ok | QDialogButtonBox.Cancel, Qt.Horizontal, self
        )
        buttons.button(QDialogButtonBox.Ok).setText("保存")
        buttons.button(QDialogButtonBox.Cancel).setText("取消")
        buttons.accepted.connect(self._on_accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        self._hint = QLabel("", self)
        self._hint.setObjectName("gcDialogWarn")
        layout.addWidget(self._hint)

    def _on_accept(self) -> None:
        if not self.name_edit.text().strip():
            self._hint.setText("频道名不能为空")
            return
        if not self.selected_members():
            self._hint.setText("至少选择一个成员")
            return
        self.accept()

    def channel_name(self) -> str:
        return self.name_edit.text().strip()

    def selected_members(self) -> List[Member]:
        return [row.member() for row in self._rows if row.is_checked()]
