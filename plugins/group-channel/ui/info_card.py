# -*- coding: utf-8 -*-
"""右侧工作台「频道信息」动态 tab。

`container="right"` 的浮动卡由宿主作为工作台动态页签打开：点「频道信息」才出现，
tab × 关闭即摘除。卡片内嵌 ChannelInfoPanel，频道切换经 state 自动刷新。
"""

from __future__ import annotations

from typing import Any, Callable, Optional

from PyQt5.QtCore import Qt, pyqtSignal
from PyQt5.QtWidgets import QVBoxLayout, QWidget
from loguru import logger

from .info_panel import ChannelInfoPanel
from .theme import from_ctx

PLUGIN_NAME = "group-channel"


class ChannelInfoCard(QWidget):
    closed = pyqtSignal()

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setObjectName("gcInfoCard")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self._context_provider: Optional[Callable[[], dict]] = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.panel = ChannelInfoPanel(self)
        layout.addWidget(self.panel)

    def set_context_provider(self, provider: Callable[[], dict]) -> None:
        self._context_provider = provider
        self._apply_theme()

    def _apply_theme(self) -> None:
        ctx = {}
        if self._context_provider is not None:
            try:
                ctx = self._context_provider() or {}
            except Exception as e:  # noqa: BLE001
                logger.debug(f"[{PLUGIN_NAME}] 频道信息卡取上下文失败: {e}")
        self.panel.set_theme(from_ctx(ctx))

    def show_card(self) -> None:
        self._apply_theme()
        self.panel.reload()
        self.setVisible(True)

    def refresh_style(self) -> None:
        self._apply_theme()

    def closeEvent(self, event):  # noqa: N802
        self.closed.emit()
        super().closeEvent(event)
