# -*- coding: utf-8 -*-
"""网易云音乐适配器。

走的是公开 web 接口（music.163.com/api/*），不需要登录即可搜索、取详情、
取歌词、取榜单。播放走「外链通道」：

    https://music.163.com/song/media/outer/url?id=<id>.mp3

这条通道对**可免费播放**的曲目直接返回 audio/mpeg，对无版权/需付费的曲目
返回 200 + HTML 提示页。因此 is_playable 必须看 Content-Type，不能看状态码。

实测结论（2026-12）：
- 搜索 /api/search/get 可用，返回 songs 数组
- 详情 /api/v3/song/detail 可用，需 c=[{"id":..}] 形式
- 歌词 /api/song/lyric 可用，返回 lrc.lyric
- 榜单 /api/playlist/detail?id=<榜单id> 可用
- 播客搜索 type=1009 返回 djRadios
- 外链播放对热门新歌命中率低（版权限制），对老歌/独立音乐命中率高
"""

from __future__ import annotations

import json
import urllib.parse
from typing import Any, Dict, List, Optional

from loguru import logger

from ..models import Album, Artist, ChartItem, LyricLine, Lyrics, Playlist, Podcast, ProviderResult, Track
from ..net import HttpError, fix_netease_cdn_host, get_json, https_url, parse_lrc, probe_audio
from .base import MusicProvider, pick, safe_int
from .meting import MetingProvider

BASE = "https://music.163.com"
# 榜单 id → 展示名。这几个是网易云长期稳定的公开榜单。
CHART_IDS = [
    ("19723756", "飙升榜", "每天更新"),
    ("3779629", "新歌榜", "每天更新"),
    ("2884035", "原创榜", "每周四更新"),
    ("3778678", "热歌榜", "每周四更新"),
]
# 播客发现关键词。网易云没有可用的匿名「热门电台」接口
# （djradio/recommend、djradio/hot 匿名下均 400），
# 改用搜索接口 type=1009 按主题词取电台，实测每词返回 30 条。
PODCAST_KEYWORDS = ["音乐", "知识", "情感", "脱口秀", "故事"]


class NeteaseProvider(MusicProvider):
    id = "netease"
    name = "网易云音乐"
    supports_stream = True

    def __init__(self, cookie: str = "") -> None:
        self._cookie = (cookie or "").strip()

    # ── 内部 ──────────────────────────────────────────────
    def _headers(self) -> Dict[str, str]:
        h = {
            "Referer": "https://music.163.com/",
            "Origin": "https://music.163.com",
        }
        if self._cookie:
            h["Cookie"] = self._cookie
        return h

    def stream_headers(self) -> Dict[str, str]:
        # WebEngine 请求音源时必须带 Referer，否则 403
        return {"Referer": "https://music.163.com/"}

    def _api(self, path: str, params: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        url = f"{BASE}{path}"
        if params:
            url = f"{url}?{urllib.parse.urlencode(params)}"
        return get_json(url, headers=self._headers())

    # ── 归一化 ────────────────────────────────────────────
    def _track_from_song(self, song: Dict[str, Any]) -> Track:
        """把搜索/榜单返回的 song 结构转成 Track。

        网易云有两套字段名：老接口用 artists/album/duration，
        新接口（v3）用 ar/al/dt。这里都兼容。
        """
        artists_raw = song.get("artists") or song.get("ar") or []
        artists = [
            Artist(id=str(a.get("id", "")), name=str(a.get("name", "")))
            for a in artists_raw
            if isinstance(a, dict)
        ]
        album_raw = song.get("album") or song.get("al") or {}
        album = None
        cover = ""
        if isinstance(album_raw, dict) and album_raw:
            cover = str(album_raw.get("picUrl") or album_raw.get("blurPicUrl") or "")
            album = Album(
                id=str(album_raw.get("id", "")),
                name=str(album_raw.get("name", "")),
                cover=cover,
            )
        duration = safe_int(song.get("duration") or song.get("dt"))
        return Track(
            id=str(song.get("id", "")),
            provider=self.id,
            title=str(song.get("name", "")),
            artists=artists,
            album=album,
            duration_ms=duration,
            cover=cover,
            raw={"fee": song.get("fee"), "status": song.get("status")},
        )

    def _fill_covers(self, tracks: List[Track]) -> None:
        """批量补封面。

        /api/search/get 的 album 字段不含 picUrl，只有 /api/v3/song/detail
        才带 al.picUrl。一次请求补全整批，失败静默（封面缺失不该阻断搜索）。
        """
        need = [t for t in tracks if not t.cover and t.id]
        if not need:
            return
        try:
            c = json.dumps([{"id": t.id} for t in need], ensure_ascii=False)
            data = self._api("/api/v3/song/detail", {"c": c})
        except HttpError:
            return
        by_id = {}
        for song in data.get("songs") or []:
            if isinstance(song, dict):
                by_id[str(song.get("id", ""))] = song
        for track in need:
            song = by_id.get(track.id)
            if not song:
                continue
            al = song.get("al") or {}
            pic = str(al.get("picUrl") or "")
            if pic:
                track.cover = pic
                if track.album is not None:
                    track.album.cover = pic

    # ── 搜索 ──────────────────────────────────────────────
    def search(self, keyword: str, *, kind: str = "track", limit: int = 30, offset: int = 0) -> ProviderResult:
        keyword = (keyword or "").strip()
        if not keyword:
            return ProviderResult.empty("请输入搜索关键词")
        # 网易云 type：1 单曲 / 10 专辑 / 100 歌手 / 1000 歌单 / 1009 电台
        type_map = {"track": 1, "album": 10, "artist": 100, "playlist": 1000, "podcast": 1009}
        api_type = type_map.get(kind, 1)
        try:
            # 用 cloudsearch 而不是 search/get：带登录态（MUSIC_U）请求
            # 旧接口会被账号级风控拦下，稳定返回 code=405「操作频繁」，
            # 而 HTTP 状态码仍是 200，看起来就像「搜索没有结果」。
            # cloudsearch 在同样的登录态下正常返回（实测 2026-12：五类
            # 搜索单曲/专辑/歌手/歌单/电台全部 code=200）。两者结果字段
            # 名一致（songs/albums/artists/playlists/djRadios），解析不变。
            data = self._api(
                "/api/cloudsearch/pc",
                {"s": keyword, "type": api_type, "limit": max(1, min(limit, 100)), "offset": max(0, offset)},
            )
        except HttpError as e:
            return ProviderResult.error(f"搜索失败：{e}")

        # 业务码为 200 才是成功。405 这类风控码以前被当成「无结果」，
        # 用户看到的是「搜不到东西」而不是「被限流」，无法判断该等还是该改条件。
        biz_code = safe_int(data.get("code"))
        if biz_code and biz_code != 200:
            msg = str(pick(data, "msg", "message", default="") or "")
            return ProviderResult.error(f"搜索被网易云拒绝（{biz_code}）{'：' + msg if msg else ''}")

        result = data.get("result") or {}
        if api_type == 1:
            songs = result.get("songs") or []
            tracks = [self._track_from_song(s) for s in songs if isinstance(s, dict)]
            # 搜索接口返回的 album 只有 id/name，没有 picUrl（封面全空）。
            # 用批量详情接口补一次封面，否则搜索结果列表全是灰块。
            self._fill_covers(tracks)
            return ProviderResult.ok([t.to_dict() for t in tracks])
        if api_type == 1009:
            radios = result.get("djRadios") or []
            podcasts = [
                Podcast(
                    id=str(r.get("id", "")),
                    provider=self.id,
                    name=str(r.get("name", "")),
                    cover=str(r.get("picUrl", "")),
                    author=str(pick(r, "dj", "nickname", default="")),
                    description=str(r.get("desc", "")),
                    episode_count=safe_int(r.get("programCount")),
                )
                for r in radios
                if isinstance(r, dict)
            ]
            return ProviderResult.ok([p.to_dict() for p in podcasts])
        if api_type == 1000:
            lists = result.get("playlists") or []
            items = [
                Playlist(
                    id=str(p.get("id", "")),
                    provider=self.id,
                    name=str(p.get("name", "")),
                    cover=str(p.get("coverImgUrl", "")),
                    track_count=safe_int(p.get("trackCount")),
                    creator=str(pick(p, "creator", "nickname", default="")),
                    description=str(p.get("description", "")),
                )
                for p in lists
                if isinstance(p, dict)
            ]
            return ProviderResult.ok([i.to_dict() for i in items])
        if api_type == 100:
            artists = result.get("artists") or []
            items = [
                {
                    "id": str(a.get("id", "")),
                    "provider": self.id,
                    "name": str(a.get("name", "")),
                    "cover": https_url(str(a.get("picUrl", ""))),
                    "album_size": safe_int(a.get("albumSize")),
                }
                for a in artists
                if isinstance(a, dict)
            ]
            return ProviderResult.ok(items)
        if api_type == 10:
            albums = result.get("albums") or []
            items = [
                {
                    "id": str(a.get("id", "")),
                    "provider": self.id,
                    "name": str(a.get("name", "")),
                    "cover": https_url(str(a.get("picUrl", ""))),
                    "artist": str(pick(a, "artist", "name", default="")),
                }
                for a in albums
                if isinstance(a, dict)
            ]
            return ProviderResult.ok(items)
        return ProviderResult.empty("不支持的搜索类型")

    # ── 详情 ──────────────────────────────────────────────
    def get_track_detail(self, track_id: str) -> ProviderResult:
        try:
            c = json.dumps([{"id": str(track_id)}], ensure_ascii=False)
            data = self._api("/api/v3/song/detail", {"c": c})
        except HttpError as e:
            return ProviderResult.error(f"取歌曲详情失败：{e}")
        songs = data.get("songs") or []
        if not songs:
            return ProviderResult.empty("歌曲不存在或已下架")
        return ProviderResult.ok(self._track_from_song(songs[0]).to_dict())

    def get_tracks_detail(self, track_ids: List[str]) -> ProviderResult:
        """批量取曲目详情。账号歌单 / 喜欢的音乐用得上。

        v3/song/detail 的 c 参数是 JSON 数组，一次几十首；
        批量拉比逐首请求快一个数量级。
        """
        ids = [str(i) for i in (track_ids or []) if str(i or "").strip()]
        if not ids:
            return ProviderResult.empty("没有曲目")
        try:
            c = json.dumps([{"id": i} for i in ids], ensure_ascii=False)
            data = self._api("/api/v3/song/detail", {"c": c})
        except HttpError as e:
            return ProviderResult.error(f"取歌曲详情失败：{e}")
        songs = data.get("songs") or []
        if not songs:
            return ProviderResult.empty("曲目不存在或已下架")
        return ProviderResult.ok([self._track_from_song(s).to_dict() for s in songs if isinstance(s, dict)])

    # ── 播放地址 ──────────────────────────────────────────
    def get_stream_url(self, track_id: str) -> ProviderResult:
        """取播放地址。

        顺序：
        1. 有登录态 → 官方 /api/song/enhance/player/url。能拿到账号音质上限
           （实测登录后返回 FLAC 无损），这是 Meting 匿名节点给不了的。
        2. 官方失败或无登录态 → Meting 聚合，覆盖官方外链不授权的曲目。
        3. 官方外链兜底。

        注意官方接口返回的 URL 有两个坑，都在 net 层统一修正：
        - host 可能落在 m704/m804，这两个节点对所有请求回 403；
        - scheme 是 http，而宿主 .app 的 ATS 默认拦明文请求。
        """
        last_reason = ""
        if self._cookie:
            result = self._stream_via_account(str(track_id))
            if result.status == "ok":
                return result
            last_reason = result.message

        try:
            meting = MetingProvider("netease")
            fallback = meting.get_stream_url(str(track_id))
            if fallback.status == "ok":
                data = dict(fallback.data or {})
                data["provider"] = self.id
                data["via"] = "meting"
                return ProviderResult.ok(data, notice="经 Meting 节点播放")
            last_reason = fallback.message or last_reason
        except Exception as exc:  # noqa: BLE001
            last_reason = str(exc)

        url = f"{BASE}/song/media/outer/url?id={urllib.parse.quote(str(track_id))}.mp3"
        ok, reason = probe_audio(url, headers=self._headers(), timeout=8)
        if ok:
            return ProviderResult.ok({"url": url, "provider": self.id, "via": "outer"})
        return ProviderResult.error(reason or last_reason or "该曲目暂无可播放音源")

    def _stream_via_account(self, track_id: str) -> ProviderResult:
        """用登录态取官方播放地址。

        逐级降码率：320k 拿不到就退 192k / 128k，尽量让同一首歌有声音，
        而不是因为拿不到无损就整首放弃。返回的 URL 已修好节点与 scheme。
        """
        for br in (320000, 192000, 128000):
            params = urllib.parse.urlencode({"ids": json.dumps([track_id]), "br": br})
            try:
                data = self._api(f"/api/song/enhance/player/url?{params}")
            except HttpError as exc:
                return ProviderResult.error(f"取播放地址失败：{exc}")
            items = data.get("data") or []
            if not items or not isinstance(items[0], dict):
                continue
            item = items[0]
            raw = str(item.get("url") or "")
            if not raw:
                continue
            return ProviderResult.ok(
                {
                    "url": https_url(fix_netease_cdn_host(raw)),
                    "provider": self.id,
                    "via": "account",
                    "br": safe_int(item.get("br")) or br,
                    "format": str(item.get("type") or ""),
                }
            )
        return ProviderResult.error("登录态下该曲目无可播放音源")

    # ── 歌词 ──────────────────────────────────────────────
    def get_lyrics(self, track_id: str) -> ProviderResult:
        try:
            data = self._api("/api/song/lyric", {"id": str(track_id), "lv": -1, "kv": -1, "tv": -1})
        except HttpError as e:
            return ProviderResult.error(f"取歌词失败：{e}")
        lrc_text = str(pick(data, "lrc", "lyric", default="") or "")
        # 无 lrc 时退回翻译歌词的时间轴（部分外语歌只有 tlyric）
        if not lrc_text.strip():
            lrc_text = str(pick(data, "tlyric", "lyric", default="") or "")
        pairs, kind = parse_lrc(lrc_text)
        lyrics = Lyrics(
            lines=[LyricLine(time_ms=t, text=s) for t, s in pairs],
            kind=kind,
            message={
                "none": "暂无歌词",
                "plain": "该曲目只有纯文本歌词，无时间轴",
                "instrumental": "纯音乐，请欣赏",
            }.get(kind, ""),
        )
        return ProviderResult.ok(lyrics.to_dict())

    # ── 榜单 ──────────────────────────────────────────────
    def get_charts(self, limit: int = 6) -> ProviderResult:
        charts: List[ChartItem] = []
        errors: List[str] = []
        for cid, name, freq in CHART_IDS[: max(1, limit)]:
            try:
                data = self._api("/api/playlist/detail", {"id": cid})
            except HttpError as e:
                errors.append(f"{name}: {e}")
                continue
            result = data.get("result") or {}
            tracks_raw = (result.get("tracks") or [])[:8]
            tracks = [self._track_from_song(t) for t in tracks_raw if isinstance(t, dict)]
            charts.append(
                ChartItem(
                    id=cid,
                    provider=self.id,
                    name=name,
                    cover=str(result.get("coverImgUrl", "")),
                    update_frequency=freq,
                    tracks=tracks,
                )
            )
        if not charts:
            return ProviderResult.error("；".join(errors) or "榜单加载失败")
        return ProviderResult.ok([c.to_dict() for c in charts])

    # ── 歌单 ──────────────────────────────────────────────
    def get_playlists(self, category: str = "", limit: int = 20) -> ProviderResult:
        """分类歌单。category 为空取「全部」热门。"""
        try:
            data = self._api(
                "/api/playlist/list",
                {"cat": category or "全部", "order": "hot", "limit": max(1, min(limit, 50)), "offset": 0},
            )
        except HttpError as e:
            return ProviderResult.error(f"歌单加载失败：{e}")
        playlists = data.get("playlists") or []
        items = [
            Playlist(
                id=str(p.get("id", "")),
                provider=self.id,
                name=str(p.get("name", "")),
                cover=str(p.get("coverImgUrl", "")),
                track_count=safe_int(p.get("trackCount")),
                creator=str(pick(p, "creator", "nickname", default="")),
                description=str(p.get("description", "")),
            )
            for p in playlists
            if isinstance(p, dict)
        ]
        return ProviderResult.ok([i.to_dict() for i in items])

    def get_playlist_tracks(self, playlist_id: str, limit: int = 100) -> ProviderResult:
        try:
            data = self._api("/api/playlist/detail", {"id": str(playlist_id)})
        except HttpError as e:
            return ProviderResult.error(f"歌单详情加载失败：{e}")
        result = data.get("result") or {}
        tracks_raw = (result.get("tracks") or [])[: max(1, limit)]
        tracks = [self._track_from_song(t) for t in tracks_raw if isinstance(t, dict)]
        return ProviderResult.ok(
            {
                "name": str(result.get("name", "")),
                "cover": str(result.get("coverImgUrl", "")),
                "tracks": [t.to_dict() for t in tracks],
            }
        )

    def get_album_tracks(self, album_id: str, limit: int = 100) -> ProviderResult:
        """读取专辑详情，让专辑成为可直接播放的内容单元。"""
        try:
            # /api/album?id=... 是不存在的旧写法。v1 路径可匿名返回完整曲目，
            # 旧路径作为兼容回退，部分专辑仍只在旧接口返回。
            data = self._api(f"/api/v1/album/{urllib.parse.quote(str(album_id))}")
            if not (data.get("songs") or (data.get("album") or {}).get("songs")):
                data = self._api(f"/api/album/{urllib.parse.quote(str(album_id))}")
        except HttpError as e:
            return ProviderResult.error(f"专辑详情加载失败：{e}")
        album = data.get("album") or {}
        tracks_raw = (data.get("songs") or album.get("songs") or [])[: max(1, limit)]
        tracks = [self._track_from_song(t) for t in tracks_raw if isinstance(t, dict)]
        if not tracks:
            return ProviderResult.empty("专辑暂无曲目")
        return ProviderResult.ok(
            {
                "id": str(album.get("id") or album_id),
                "name": str(album.get("name", "")),
                "cover": str(album.get("picUrl", "")),
                "artist": str(pick(album, "artist", "name", default="")),
                "publish_time": str(album.get("publishTime", "")),
                "tracks": [t.to_dict() for t in tracks],
            }
        )

    # ── 播客 ──────────────────────────────────────────────
    def get_podcasts(self, limit: int = 12) -> ProviderResult:
        """热门播客。

        网易云的「推荐电台 / 热门电台」接口匿名访问一律 400，
        唯一稳定来源是搜索接口 type=1009。按主题词各取一批，
        合并去重后按节目数降序，得到「热门播客」的近似结果。
        """
        seen: Dict[str, Podcast] = {}
        errors: List[str] = []
        for kw in PODCAST_KEYWORDS:
            try:
                # 同 search()：旧 /api/search/get 在登录态下会被风控成 405，
                # 这里一并走 cloudsearch，避免发现页整块播客变空。
                data = self._api("/api/cloudsearch/pc", {"s": kw, "type": 1009, "limit": 20, "offset": 0})
            except HttpError as e:
                errors.append(f"{kw}: {e}")
                continue
            if safe_int(data.get("code")) not in (0, 200):
                errors.append(f"{kw}: 接口拒绝（{data.get('code')}）")
                continue
            radios = pick(data, "result", "djRadios", default=[]) or []
            for r in radios:
                if not isinstance(r, dict):
                    continue
                pid = str(r.get("id", ""))
                if not pid or pid in seen:
                    continue
                seen[pid] = Podcast(
                    id=pid,
                    provider=self.id,
                    name=str(r.get("name", "")),
                    cover=str(r.get("picUrl", "")),
                    author=str(pick(r, "dj", "nickname", default="")),
                    description=str(r.get("desc", "")),
                    episode_count=safe_int(r.get("programCount")),
                )
        items = sorted(seen.values(), key=lambda p: p.episode_count, reverse=True)[: max(1, limit)]
        if not items:
            return ProviderResult.error("；".join(errors) or "播客加载失败")
        return ProviderResult.ok([p.to_dict() for p in items])

    def get_podcast_episodes(self, podcast_id: str, limit: int = 50) -> ProviderResult:
        """电台节目列表。返回的单集带外链播放地址（电台节目通常可免费播）。

        注意接口名是 byradio；`/api/dj/program` 匿名下返回 404。
        """
        try:
            data = self._api(
                "/api/dj/program/byradio",
                {"radioId": str(podcast_id), "limit": max(1, min(limit, 100)), "offset": 0, "asc": False},
            )
        except HttpError as e:
            return ProviderResult.error(f"节目列表加载失败：{e}")
        programs = data.get("programs") or []
        tracks: List[Track] = []
        for p in programs:
            if not isinstance(p, dict):
                continue
            main = p.get("mainSong") or {}
            radio = p.get("radio") or {}
            artists = [Artist(name=str(pick(radio, "name", default="") or "播客"))]
            cover = str(pick(p, "coverUrl", default="") or radio.get("picUrl", ""))
            tracks.append(
                Track(
                    id=str(main.get("id", "")),
                    provider=self.id,
                    title=str(p.get("name", "")),
                    artists=artists,
                    album=Album(id=str(radio.get("id", "")), name=str(radio.get("name", "")), cover=cover),
                    duration_ms=safe_int(main.get("duration") or p.get("duration")),
                    cover=cover,
                    podcast=str(radio.get("name", "")),
                )
            )
        return ProviderResult.ok([t.to_dict() for t in tracks])
