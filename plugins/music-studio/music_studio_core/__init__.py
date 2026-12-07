# -*- coding: utf-8 -*-
"""music-studio 插件的核心层。

只放与 UI 无关的逻辑：数据模型、网络、平台适配器、本地存储。
UI 层（ui/）与 Web 前端（web/）都通过 core 暴露的接口工作。
"""

from .models import (
    Album,
    Artist,
    ChartItem,
    LyricLine,
    Lyrics,
    Playlist,
    Podcast,
    ProviderResult,
    Track,
)
from .providers import PROVIDER_META, ProviderRegistry
from .store import FAVORITES_ID, Store

__all__ = [
    "Album",
    "Artist",
    "ChartItem",
    "LyricLine",
    "Lyrics",
    "Playlist",
    "Podcast",
    "ProviderResult",
    "Track",
    "ProviderRegistry",
    "PROVIDER_META",
    "Store",
    "FAVORITES_ID",
]
