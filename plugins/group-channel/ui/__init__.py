# -*- coding: utf-8 -*-
"""群聊频道 UI 注册：标题栏「频道」列表 + 全屏聊天页 + 工作台右侧频道信息卡。"""

from __future__ import annotations

import sys
from pathlib import Path

from loguru import logger

from . import runtime, state  # noqa: F401 - 子模块别名，供静态检查器解析相对导入

PLUGIN_NAME = "group-channel"
CARD_ID = "group-channel"
INFO_CARD_ID = runtime.INFO_CARD_ID


def _icons() -> dict:
    root = Path(__file__).resolve().parent.parent
    out = {}
    for theme, name in (("light", "icon.svg"), ("dark", "icon_dark.svg")):
        path = root / name
        if path.exists():
            out[f"icon_{theme}"] = str(path)
    return out


def register_ui(registry) -> None:
    """热重载时宿主会重新调用本函数。"""
    prefix = f"ui_plugin_{PLUGIN_NAME.replace('-', '_')}."
    for key in [key for key in sys.modules if key.startswith(prefix)]:
        del sys.modules[key]

    runtime.set_host_registry(registry)

    from .card import ChannelPage

    metadata = {
        "full_card": True,
        "hide_sidebar": True,
        **_icons(),
    }
    registry["ui.slots"](
        "register",
        slot="card:floating",
        entry_id=CARD_ID,
        widget_class=ChannelPage,
        container="full",
        title="群聊频道",
        default_visible=False,
        metadata=metadata,
    )

    from .channel_list import ChannelList

    registry["ui.slots"](
        "register",
        slot="titlebar:list",
        entry_id=CARD_ID,
        label="频道",
        widget_factory=lambda parent, context: ChannelList(parent, context),
        card_id=CARD_ID,
        priority=20,
    )

    # right 容器卡 → 宿主工作台动态 tab：点「频道信息」才出现，关闭即摘 tab
    from .info_card import ChannelInfoCard

    registry["ui.slots"](
        "register",
        slot="card:floating",
        entry_id=INFO_CARD_ID,
        widget_class=ChannelInfoCard,
        container="right",
        title="频道信息",
        default_visible=False,
        metadata=_icons(),
    )

    logger.info(
        "[group-channel] 已注册标题栏「频道」列表、全屏聊天页与工作台右侧频道信息卡"
    )
