# -*- coding: utf-8 -*-
"""QQ 音乐适配器（仅浏览）。

QQ 音乐的搜索与榜单接口匿名可用，但**播放地址需要登录凭证**
（vkey 接口匿名返回 retcode=104009 invalidq，purl 为空）。
因此本适配器 supports_stream=False：能搜、能看榜单，点播放时明确告知原因。

这样处理而不是伪造播放能力，是为了让「不可播放」这个状态对用户可见、
可解释，而不是点了没反应。
"""

from __future__ import annotations

import urllib.parse
from typing import Any, Dict, List

from ..models import Album, Artist, ChartItem, Lyrics, Playlist, ProviderResult, Track
from ..net import HttpError, get_json
from .base import MusicProvider, pick, safe_int

# 榜单 topid → 名称。QQ 音乐公开榜单 id 长期稳定。
CHART_IDS = [
    ("4", "流行指数榜", "每天更新"),
    ("26", "热歌榜", "每周更新"),
    ("62", "飙升榜", "每天更新"),
    ("27", "新歌榜", "每天更新"),
]

HEADERS = {
    "Referer": "https://y.qq.com/",
    "Origin": "https://y.qq.com",
}


class QQProvider(MusicProvider):
    id = "qq"
    name = "QQ 音乐"
    supports_stream = False

    # ── 归一化 ────────────────────────────────────────────
    def _track_from_song(self, song: Dict[str, Any]) -> Track:
        """QQ 音乐有两套结构：new_json=1 用 singer/album，老结构用 singer/album 但嵌套不同。"""
        singers_raw = song.get("singer") or []
        artists = [
            Artist(id=str(s.get("mid") or s.get("id") or ""), name=str(s.get("name", "")))
            for s in singers_raw
            if isinstance(s, dict)
        ]
        album_raw = song.get("album") or {}
        album = None
        cover = ""
        if isinstance(album_raw, dict) and album_raw:
            album_mid = str(album_raw.get("mid") or album_raw.get("id") or "")
            cover = f"https://y.gtimg.cn/music/photo_new/T002R300x300M000{album_mid}.jpg" if album_mid else ""
            album = Album(id=album_mid, name=str(album_raw.get("name", "")), cover=cover)
        interval = safe_int(song.get("interval"))
        return Track(
            id=str(song.get("mid") or song.get("songmid") or ""),
            provider=self.id,
            title=str(song.get("title") or song.get("songname") or ""),
            artists=artists,
            album=album,
            duration_ms=interval * 1000,
            cover=cover,
            # 明确标记不可播，前端直接置灰
            playable=False,
            reason="QQ 音乐播放需要登录凭证，当前仅支持浏览与跳转",
        )

    # ── 搜索 ──────────────────────────────────────────────
    def search(self, keyword: str, *, kind: str = "track", limit: int = 30, offset: int = 0) -> ProviderResult:
        keyword = (keyword or "").strip()
        if not keyword:
            return ProviderResult.empty("请输入搜索关键词")
        if kind not in ("track", "album", "playlist"):
            return ProviderResult.empty(f"QQ 音乐暂不支持按{kind}搜索")
        # t：0 单曲 / 2 专辑 / 3 歌单
        t_map = {"track": 0, "album": 2, "playlist": 3}
        page = offset // max(1, limit) + 1
        url = (
            "https://c.y.qq.com/soso/fcgi-bin/client_search_cp"
            f"?format=json&p={page}&n={max(1, min(limit, 50))}"
            f"&w={urllib.parse.quote(keyword)}&cr=1&new_json=1&t={t_map.get(kind, 0)}"
        )
        try:
            data = get_json(url, headers=HEADERS)
        except HttpError as e:
            return ProviderResult.error(f"搜索失败：{e}")

        body = data.get("data") or {}
        if kind == "track":
            songs = pick(body, "song", "list", default=[]) or []
            return ProviderResult.ok([self._track_from_song(s).to_dict() for s in songs if isinstance(s, dict)])
        if kind == "album":
            albums = pick(body, "album", "list", default=[]) or []
            items = [
                {
                    "id": str(a.get("albumMID") or a.get("albumMid") or ""),
                    "provider": self.id,
                    "name": str(a.get("albumName", "")),
                    "cover": f"https://y.gtimg.cn/music/photo_new/T002R300x300M000{a.get('albumMID', '')}.jpg",
                    "artist": str(a.get("singerName", "")),
                }
                for a in albums
                if isinstance(a, dict)
            ]
            return ProviderResult.ok(items)
        # 歌单
        lists = pick(body, "playlist", "list", default=[]) or []
        items = [
            Playlist(
                id=str(p.get("dissid", "")),
                provider=self.id,
                name=str(p.get("dissname", "")),
                cover=str(p.get("imgurl", "")),
                track_count=safe_int(p.get("song_count")),
                creator=str(p.get("creator", {}).get("name", "") if isinstance(p.get("creator"), dict) else ""),
            ).to_dict()
            for p in lists
            if isinstance(p, dict)
        ]
        return ProviderResult.ok(items)

    # ── 详情 ──────────────────────────────────────────────
    def get_track_detail(self, track_id: str) -> ProviderResult:
        try:
            url = (
                "https://c.y.qq.com/v8/fcg-bin/fcg_play_single_song.fcg"
                f"?songmid={urllib.parse.quote(str(track_id))}&format=json&platform=yqq"
            )
            data = get_json(url, headers=HEADERS)
        except HttpError as e:
            return ProviderResult.error(f"取歌曲详情失败：{e}")
        songs = data.get("data") or []
        if not songs:
            return ProviderResult.empty("歌曲不存在")
        return ProviderResult.ok(self._track_from_song(songs[0]).to_dict())

    # ── 播放地址 ──────────────────────────────────────────
    def get_stream_url(self, track_id: str) -> ProviderResult:
        return ProviderResult.error(
            "QQ 音乐播放地址需要登录凭证（vkey 接口匿名返回 invalidq）。"
            "可改用网易云音源搜索同一首歌。"
        )

    # ── 歌词 ──────────────────────────────────────────────
    def get_lyrics(self, track_id: str) -> ProviderResult:
        return ProviderResult.error("QQ 音乐歌词接口需要登录凭证")

    # ── 榜单 ──────────────────────────────────────────────
    def get_charts(self, limit: int = 6) -> ProviderResult:
        charts: List[ChartItem] = []
        errors: List[str] = []
        for topid, name, freq in CHART_IDS[: max(1, limit)]:
            try:
                url = (
                    "https://c.y.qq.com/v8/fcg-bin/fcg_v8_toplist_cp.fcg"
                    f"?topid={topid}&format=json&page=detail&type=top&song_begin=0&song_num=8"
                )
                data = get_json(url, headers=HEADERS)
            except HttpError as e:
                errors.append(f"{name}: {e}")
                continue
            tracks = []
            for entry in data.get("songlist") or []:
                song = entry.get("data") if isinstance(entry, dict) else None
                if isinstance(song, dict):
                    tracks.append(self._track_from_song(song))
            charts.append(
                ChartItem(
                    id=topid,
                    provider=self.id,
                    name=str(data.get("topinfo", {}).get("ListName") or name),
                    cover="",
                    update_frequency=freq,
                    tracks=tracks,
                )
            )
        if not charts:
            return ProviderResult.error("；".join(errors) or "榜单加载失败")
        return ProviderResult.ok([c.to_dict() for c in charts])

    # ── 歌单 ──────────────────────────────────────────────
    def get_playlists(self, category: str = "", limit: int = 20) -> ProviderResult:
        try:
            url = (
                "https://c.y.qq.com/splcloud/fcgi-bin/fcg_get_diss_by_tag.fcg"
                f"?format=json&categoryId=10000000&sortId=5&sin=0&ein={max(1, min(limit, 50))}"
            )
            data = get_json(url, headers=HEADERS)
        except HttpError as e:
            return ProviderResult.error(f"歌单加载失败：{e}")
        lists = pick(data, "data", "list", default=[]) or []
        items = [
            Playlist(
                id=str(p.get("dissid", "")),
                provider=self.id,
                name=str(p.get("dissname", "")),
                cover=str(p.get("imgurl", "")),
                track_count=safe_int(p.get("listennum")),
                creator=str(p.get("creator", {}).get("name", "") if isinstance(p.get("creator"), dict) else ""),
            ).to_dict()
            for p in lists
            if isinstance(p, dict)
        ]
        return ProviderResult.ok(items)

    # ── 播客 ──────────────────────────────────────────────
    def get_podcasts(self, limit: int = 12) -> ProviderResult:
        return ProviderResult.empty("QQ 音乐播客（听书）接口需要登录凭证，暂未接入")

    def health(self) -> ProviderResult:
        result = self.search("test", limit=1)
        if result.status == "error":
            return result
        return ProviderResult.ok(
            {"provider": self.id, "name": self.name},
            notice="QQ 音乐可用（仅浏览：搜索与榜单；播放需登录凭证）",
        )
