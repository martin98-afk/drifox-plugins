# -*- coding: utf-8 -*-
"""downloader UI 入口：注册下载器浮动卡。"""

import sys
from pathlib import Path

from loguru import logger

_PLUGIN_ROOT = Path(__file__).resolve().parent.parent
if str(_PLUGIN_ROOT) not in sys.path:
    sys.path.insert(0, str(_PLUGIN_ROOT))

PLUGIN_NAME = "downloader"


def register_ui(registry):
    """注册下载器卡片（挂在右侧容器，/downloader 或侧边栏插件列表打开）。"""
    # 热重载：清本插件 ui 子模块缓存，避免旧 __pycache__ 持有旧类
    prefix = "ui_plugin_downloader."
    for k in [k for k in sys.modules if k.startswith(prefix)]:
        del sys.modules[k]

    from .card import DownloaderCard

    registry["ui.slots"](
        "register",
        slot="card:floating",
        entry_id="downloader",
        widget_class=DownloaderCard,
        container="right",
        title="下载器",
        default_visible=False,
    )
    logger.info("[downloader] UI components registered")


def unload_ui(*_args):
    logger.info("[downloader] UI components unloaded")
