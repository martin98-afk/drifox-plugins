# -*- coding: utf-8 -*-
"""统一数据模型。

所有 Provider 适配器把各平台原始结构归一到这里，UI 只认这些类型。
字段命名与 web 前端 JS 侧保持一致（下划线风格），避免桥接层再做一次映射。
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional

from .net import https_url


@dataclass
class Artist:
    id: str = ""
    name: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class Album:
    id: str = ""
    name: str = ""
    cover: str = ""

    def to_dict(self) -> Dict[str, Any]:
        data = asdict(self)
        data["cover"] = https_url(self.cover)
        return data


@dataclass
class Track:
    """一首可播放曲目（或播客单集）。

    playable 三态：
      None  = 尚未探测
      True  = 探测到真实音频流
      False = 确认不可播，reason 说明原因
    """

    id: str
    provider: str
    title: str
    artists: List[Artist] = field(default_factory=list)
    album: Optional[Album] = None
    duration_ms: int = 0
    cover: str = ""
    stream_url: str = ""
    playable: Optional[bool] = None
    reason: str = ""
    # 播客单集专用：所属节目名
    podcast: str = ""
    # 平台原始字段，供调试与二次解析
    raw: Dict[str, Any] = field(default_factory=dict, repr=False)

    @property
    def artist_text(self) -> str:
        return " / ".join(a.name for a in self.artists if a.name)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "provider": self.provider,
            "title": self.title,
            "artists": [a.to_dict() for a in self.artists],
            "artist_text": self.artist_text,
            "album": self.album.to_dict() if self.album else None,
            "duration_ms": self.duration_ms,
            "cover": https_url(self.cover),
            "stream_url": self.stream_url,
            "playable": self.playable,
            "reason": self.reason,
            "podcast": self.podcast,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Track":
        """从持久化 / 前端回传的 dict 还原（raw 不参与往返）。"""
        artists = [
            Artist(id=str(a.get("id", "")), name=str(a.get("name", "")))
            for a in (data.get("artists") or [])
            if isinstance(a, dict)
        ]
        album_raw = data.get("album")
        album = None
        if isinstance(album_raw, dict):
            album = Album(
                id=str(album_raw.get("id", "")),
                name=str(album_raw.get("name", "")),
                cover=str(album_raw.get("cover", "")),
            )
        playable = data.get("playable")
        return cls(
            id=str(data.get("id", "")),
            provider=str(data.get("provider", "")),
            title=str(data.get("title", "")),
            artists=artists,
            album=album,
            duration_ms=int(data.get("duration_ms") or 0),
            cover=str(data.get("cover", "")),
            stream_url=str(data.get("stream_url", "")),
            playable=playable if isinstance(playable, bool) else None,
            reason=str(data.get("reason", "")),
            podcast=str(data.get("podcast", "")),
        )


@dataclass
class LyricLine:
    time_ms: int = 0
    text: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class Lyrics:
    """歌词整体。kind 区分四种状态，前端据此渲染不同占位。"""

    lines: List[LyricLine] = field(default_factory=list)
    # lrc / plain / instrumental / none / error
    kind: str = "none"
    message: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "lines": [ln.to_dict() for ln in self.lines],
            "kind": self.kind,
            "message": self.message,
        }


@dataclass
class Playlist:
    id: str
    provider: str
    name: str
    cover: str = ""
    track_count: int = 0
    description: str = ""
    creator: str = ""
    # 榜单 / 推荐歌单 / 播客节目，前端据此分组
    kind: str = "playlist"

    def to_dict(self) -> Dict[str, Any]:
        data = asdict(self)
        data["cover"] = https_url(self.cover)
        return data


@dataclass
class Podcast:
    id: str
    provider: str
    name: str
    cover: str = ""
    author: str = ""
    description: str = ""
    episode_count: int = 0

    def to_dict(self) -> Dict[str, Any]:
        data = asdict(self)
        data["cover"] = https_url(self.cover)
        return data


@dataclass
class ChartItem:
    """榜单条目：一个榜单 + 其前若干首曲目预览。"""

    id: str
    provider: str
    name: str
    cover: str = ""
    update_frequency: str = ""
    tracks: List[Track] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "provider": self.provider,
            "name": self.name,
            "cover": https_url(self.cover),
            "update_frequency": self.update_frequency,
            "tracks": [t.to_dict() for t in self.tracks],
        }


@dataclass
class ProviderResult:
    """所有异步接口的统一返回信封。

    前端按 status 分支：ok 渲染数据，empty 渲染空态，error 渲染重试按钮。
    """

    status: str = "ok"  # ok / empty / error
    data: Any = None
    message: str = ""
    # 降级说明（例如「QQ 音乐不支持播放，已回退网易云」）
    notice: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "status": self.status,
            "data": self.data,
            "message": self.message,
            "notice": self.notice,
        }

    @classmethod
    def ok(cls, data: Any, notice: str = "") -> "ProviderResult":
        if not data:
            return cls(status="empty", data=None, message="没有找到结果", notice=notice)
        return cls(status="ok", data=data, notice=notice)

    @classmethod
    def empty(cls, message: str = "没有找到结果") -> "ProviderResult":
        return cls(status="empty", data=None, message=message)

    @classmethod
    def error(cls, message: str) -> "ProviderResult":
        return cls(status="error", data=None, message=message)
