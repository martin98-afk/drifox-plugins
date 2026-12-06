# -*- coding: utf-8 -*-
"""music-player UI 入口。

播放器按需以浮动卡打开。工作台页会被宿主当成常驻导航项，和参考播放器
的「打开后再关闭」承载方式不一致，因此这里刻意只注册 ``default_visible=False``
的卡片，让 ``/music-player`` 成为临时入口。
"""

import sys
from pathlib import Path

from loguru import logger

_PLUGIN_ROOT = Path(__file__).resolve().parent.parent
if str(_PLUGIN_ROOT) not in sys.path:
    sys.path.insert(0, str(_PLUGIN_ROOT))

PLUGIN_NAME = "music-player"


def register_ui(registry):
    """注册按需打开的播放器卡片，命令入口由卡片注册器自动派生。"""
    prefix = "ui_plugin_music_player."
    for k in [k for k in sys.modules if k.startswith(prefix)]:
        del sys.modules[k]

    from .page import MusicPlayerPage

    registry.register_floating_card(
        plugin_name=PLUGIN_NAME,
        card_id="music-player",
        widget_class=MusicPlayerPage,
        container="right",
        title="音乐播放器",
        default_visible=False,
    )
    logger.info("[music-player] 已注册临时工作区播放器")


def unload_ui(*_args):
    try:
        from .page import MusicPlayerPage

        for page in list(MusicPlayerPage._instances):
            try:
                page.cleanup()
            except Exception:
                pass
    except Exception:
        pass
    logger.info("[music-player] 播放器已卸载")
