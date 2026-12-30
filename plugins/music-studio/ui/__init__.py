# -*- coding: utf-8 -*-
"""music-studio UI 组件入口。"""

import sys

from loguru import logger

PLUGIN_NAME = "music-studio"
CARD_ID = "music-studio"


def register_ui(registry):
    """注册音乐工作室卡片。

    形态：container="right" 的浮动卡。宿主把它挂成工作台的动态 tab
    （见 UIPluginRegistry._show_floating_card_in_workbench），
    点侧栏 / 命令 /music-studio 打开，关 tab 即摘除，不常驻。

    热重载兼容：清理 sys.modules 里残留的子模块，避免旧的 .pyc 缓存。
    """
    prefix = f"ui_plugin_{PLUGIN_NAME.replace('-', '_')}."
    for key in [k for k in sys.modules if k.startswith(prefix)]:
        del sys.modules[key]

    from .card import MusicCard

    registry["ui.slots"](
        "register",
        slot="card:floating",
        entry_id=CARD_ID,
        widget_class=MusicCard,
        container="right",
        title="音乐工作室",
        default_visible=False,
        metadata={
            # 卡片不进侧栏常驻区，收进「插件扩展」弹窗，避免占位
            "sidebar_group": "custom",
        },
    )
    logger.info(f"[{PLUGIN_NAME}] UI components registered")
