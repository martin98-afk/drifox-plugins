# -*- coding: utf-8 -*-
"""Provider 注册表。

UI 与桥接层只通过这里拿适配器，不直接 import 具体平台模块。
新增平台：实现 MusicProvider 子类 → 在 _FACTORIES 里加一行。
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from .base import MusicProvider
from .audius import AudiusProvider
from .bilibili import BilibiliProvider
from .archive import ArchiveProvider
from .meting import MetingProvider
from .netease import NeteaseProvider
from .qq import QQProvider

#: provider id → 工厂。工厂接收配置 dict，返回适配器实例。
_FACTORIES = {
    # 网易云：官方接口取元数据/歌词/榜单，播放走 Meting 节点
    # （官方外链对正版热门曲目一律不可播，实测周杰伦原唱 0/6）
    # 扫码登录拿到的 Cookie 优先于手填的：两者都在时以登录态为准，
    # 否则用户明明扫码成功，却还在用配置里那份过期 Cookie 发请求。
    "netease": lambda cfg: NeteaseProvider(
        cookie=str(cfg.get("netease_session_cookie") or cfg.get("netease_cookie") or "")
    ),
    # Meting 聚合：独立音源，播放成功率最高
    "meting": lambda cfg: MetingProvider("netease"),
    "bilibili": lambda cfg: BilibiliProvider(),
    "qq": lambda cfg: QQProvider(),
    "audius": lambda cfg: AudiusProvider(),
    "archive": lambda cfg: ArchiveProvider(),
}

#: 前端音源选择器展示顺序与描述
PROVIDER_META = [
    {"id": "meting", "name": "Meting 聚合", "stream": True, "note": "经公共节点取网易云音源，正版热门曲目可播率最高"},
    {"id": "netease", "name": "网易云音乐", "stream": True, "note": "官方接口，元数据与歌词最全；播放受版权限制"},
    {"id": "bilibili", "name": "B 站", "stream": True, "note": "搜视频抽音轨，正版歌曲翻唱/合集可播"},
    {"id": "qq", "name": "QQ 音乐", "stream": False, "note": "仅浏览搜索与榜单，播放需登录凭证"},
    {"id": "audius", "name": "Audius", "stream": True, "note": "免版权电子乐，全部可播"},
    {"id": "archive", "name": "Internet Archive", "stream": True, "note": "公共领域音频，全部可播"},
]


class ProviderRegistry:
    """按配置构造并缓存适配器实例。"""

    def __init__(self, config: Optional[Dict[str, Any]] = None) -> None:
        self._config = dict(config or {})
        self._instances: Dict[str, MusicProvider] = {}

    def update_config(self, config: Dict[str, Any]) -> None:
        """配置变更后重建实例（cookie 等会影响请求）。"""
        self._config = dict(config or {})
        self._instances.clear()

    def get(self, provider_id: str) -> Optional[MusicProvider]:
        provider_id = (provider_id or "").strip()
        if not provider_id:
            provider_id = str(self._config.get("default_provider") or "netease")
        if provider_id in self._instances:
            return self._instances[provider_id]
        factory = _FACTORIES.get(provider_id)
        if factory is None:
            return None
        try:
            instance = factory(self._config)
        except Exception:  # noqa: BLE001
            return None
        self._instances[provider_id] = instance
        return instance

    def default(self) -> MusicProvider:
        """默认音源。配置值非法时回退网易云。"""
        pid = str(self._config.get("default_provider") or "netease")
        provider = self.get(pid)
        if provider is not None:
            return provider
        return self.get("netease") or NeteaseProvider()

    def all_meta(self) -> List[Dict[str, Any]]:
        return [dict(m) for m in PROVIDER_META]

    def health_all(self) -> List[Dict[str, Any]]:
        """全部音源连通性自检，设置页展示用。"""
        results = []
        for meta in PROVIDER_META:
            provider = self.get(meta["id"])
            if provider is None:
                results.append({**meta, "status": "error", "message": "适配器不可用"})
                continue
            try:
                result = provider.health()
                results.append(
                    {
                        **meta,
                        "status": result.status,
                        "message": result.notice or result.message or "正常",
                    }
                )
            except Exception as e:  # noqa: BLE001
                results.append({**meta, "status": "error", "message": str(e)})
        return results
