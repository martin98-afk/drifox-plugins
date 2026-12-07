# -*- coding: utf-8 -*-
"""MusicProvider 抽象基类。

平台差异全部收敛在子类里，UI 与桥接层只依赖本接口。
新增平台只需实现这个类并在 registry 注册，前端无需改动。
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any, Dict, List, Optional

from ..models import ChartItem, Lyrics, Playlist, Podcast, ProviderResult, Track


class MusicProvider(ABC):
    """音乐平台适配器。

    约定：
    - 所有方法都是**同步阻塞**的，由上层 worker 线程调用，禁止直接在主线程跑。
    - 失败一律返回 ProviderResult.error(...)，不向调用方抛异常，
      这样前端总能拿到可渲染的 status。
    - 不支持的能力返回 ProviderResult.empty 并在 message 说明原因，
      不要静默返回空列表（前端无法区分「没结果」和「没实现」）。
    """

    #: 平台标识，与 manifest 的 default_provider 选项值一致
    id: str = ""
    #: 展示名
    name: str = ""
    #: 是否支持真实播放（False 表示只能浏览元数据）
    supports_stream: bool = True

    # ── 搜索 ──────────────────────────────────────────────
    @abstractmethod
    def search(self, keyword: str, *, kind: str = "track", limit: int = 30, offset: int = 0) -> ProviderResult:
        """搜索。

        Args:
            kind: track / artist / album / playlist / podcast
        """

    # ── 曲目与播放 ────────────────────────────────────────
    @abstractmethod
    def get_track_detail(self, track_id: str) -> ProviderResult:
        """取单曲详情（含封面、时长、专辑）。"""

    @abstractmethod
    def get_stream_url(self, track_id: str) -> ProviderResult:
        """取可播放地址。不可播时返回 error 并说明原因。"""

    @abstractmethod
    def get_lyrics(self, track_id: str) -> ProviderResult:
        """取歌词（Lyrics 对象）。"""

    # ── 市场 ──────────────────────────────────────────────
    @abstractmethod
    def get_charts(self, limit: int = 6) -> ProviderResult:
        """榜单列表（每个榜单带前若干曲目预览）。"""

    @abstractmethod
    def get_playlists(self, category: str = "", limit: int = 20) -> ProviderResult:
        """推荐 / 分类歌单。"""

    @abstractmethod
    def get_podcasts(self, limit: int = 12) -> ProviderResult:
        """热门播客节目。"""

    def get_playlist_tracks(self, playlist_id: str, limit: int = 100) -> ProviderResult:
        """歌单详情曲目。默认不支持，子类按需覆写。"""
        return ProviderResult.empty(f"{self.name} 暂不支持歌单详情")

    def get_album_tracks(self, album_id: str, limit: int = 100) -> ProviderResult:
        """专辑详情曲目。默认不支持，子类按需覆写。"""
        return ProviderResult.empty(f"{self.name} 暂不支持专辑详情")

    def get_podcast_episodes(self, podcast_id: str, limit: int = 50) -> ProviderResult:
        """播客单集列表。默认不支持，子类按需覆写。"""
        return ProviderResult.empty(f"{self.name} 暂不支持播客单集")

    # ── 用户歌单（平台侧） ─────────────────────────────────
    def get_user_playlists(self) -> ProviderResult:
        """平台账号下的歌单。需要登录凭证，默认不支持。

        本地歌单不走这里，由 core/store.py 管理。
        """
        return ProviderResult.empty(f"{self.name} 需要登录凭证，暂未接入账号歌单")

    # ── 喜欢（平台侧） ────────────────────────────────────
    def like(self, track_id: str, on: bool = True) -> ProviderResult:
        """平台侧红心。默认不支持，本地喜欢由 store 管理。"""
        return ProviderResult.empty(f"{self.name} 需要登录凭证，喜欢仅保存在本地")

    # ── 工具 ──────────────────────────────────────────────
    def stream_headers(self) -> Dict[str, str]:
        """播放该平台音源时 WebEngine 请求需要附加的头（如 Referer）。"""
        return {}

    def health(self) -> ProviderResult:
        """连通性自检，设置页「测试连接」用。"""
        try:
            result = self.search("test", limit=1)
        except Exception as e:  # noqa: BLE001
            return ProviderResult.error(f"{self.name} 连接失败：{e}")
        if result.status == "error":
            return result
        return ProviderResult.ok({"provider": self.id, "name": self.name}, notice=f"{self.name} 可用")


def to_track_dicts(tracks: List[Track]) -> List[Dict[str, Any]]:
    return [t.to_dict() for t in tracks]


def to_lyrics_dict(lyrics: Lyrics) -> Dict[str, Any]:
    return lyrics.to_dict()


def to_playlist_dicts(items: List[Playlist]) -> List[Dict[str, Any]]:
    return [p.to_dict() for p in items]


def to_podcast_dicts(items: List[Podcast]) -> List[Dict[str, Any]]:
    return [p.to_dict() for p in items]


def to_chart_dicts(items: List[ChartItem]) -> List[Dict[str, Any]]:
    return [c.to_dict() for c in items]


def safe_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def pick(data: Optional[Dict[str, Any]], *path: str, default: Any = None) -> Any:
    """按路径安全取值：pick(obj, "a", "b") == obj.get("a", {}).get("b")。"""
    cur: Any = data
    for key in path:
        if not isinstance(cur, dict):
            return default
        cur = cur.get(key)
        if cur is None:
            return default
    return cur
