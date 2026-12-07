# -*- coding: utf-8 -*-
"""Internet Archive 适配器（公共领域音频）。

archive.org 的 advancedsearch 与 metadata 接口完全开放、无需 key，
曲库是公共领域录音（古典、爵士、民间音乐、历史广播）。
音源直接是 mp3 直链，播放最稳定，不受任何版权限制。

用途定位：最可靠的兜底音源。当其他平台都不可播时，这里一定有能听的东西。
"""

from __future__ import annotations

import urllib.parse
from typing import Any, Dict, List

from ..models import Album, Artist, ChartItem, Lyrics, Playlist, ProviderResult, Track
from ..net import HttpError, get_json, probe_audio
from .base import MusicProvider, safe_int

SEARCH = "https://archive.org/advancedsearch.php"
META = "https://archive.org/metadata"
DOWNLOAD = "https://archive.org/download"

# 音频文件扩展名优先级（mp3 兼容性最好，WebEngine 直接能播）
AUDIO_EXTS = (".mp3", ".ogg", ".m4a", ".flac")


class ArchiveProvider(MusicProvider):
    id = "archive"
    name = "Internet Archive"
    supports_stream = True

    def _search_items(self, query: str, limit: int) -> List[Dict[str, Any]]:
        params = {
            "q": query,
            "fl[]": ["identifier", "title", "creator", "year", "downloads"],
            "rows": max(1, min(limit, 50)),
            "page": 1,
            "output": "json",
            "sort[]": "downloads desc",
        }
        # fl[] 与 sort[] 需要重复键，urlencode 不支持，手工拼
        base = [
            ("q", query),
            ("rows", str(params["rows"])),
            ("page", "1"),
            ("output", "json"),
            ("sort[]", "downloads desc"),
        ]
        for f in params["fl[]"]:
            base.append(("fl[]", f))
        url = f"{SEARCH}?{urllib.parse.urlencode(base)}"
        data = get_json(url, timeout=15)
        return (data.get("response") or {}).get("docs") or []

    def _item_files(self, identifier: str) -> List[Dict[str, Any]]:
        data = get_json(f"{META}/{urllib.parse.quote(identifier)}", timeout=15)
        files = data.get("files") or []
        audio = []
        for f in files:
            if not isinstance(f, dict):
                continue
            name = str(f.get("name", ""))
            if not name.lower().endswith(AUDIO_EXTS):
                continue
            # 只要 VBR mp3 或普通 mp3，跳过 64kbps 的低质衍生文件
            fmt = str(f.get("format", ""))
            if "64Kbps" in fmt or "Speex" in fmt:
                continue
            audio.append(f)
        return audio

    def _track_from(self, identifier: str, title: str, creator: str, file_name: str, length: str = "") -> Track:
        stream = f"{DOWNLOAD}/{urllib.parse.quote(identifier)}/{urllib.parse.quote(file_name)}"
        # length 可能是 "mm:ss" 或秒数
        duration_ms = 0
        if length:
            if ":" in length:
                parts = length.split(":")
                try:
                    if len(parts) == 2:
                        duration_ms = (int(parts[0]) * 60 + float(parts[1])) * 1000
                    elif len(parts) == 3:
                        duration_ms = (int(parts[0]) * 3600 + int(parts[1]) * 60 + float(parts[2])) * 1000
                except (ValueError, IndexError):
                    duration_ms = 0
            else:
                duration_ms = safe_int(float(length) if length.replace(".", "").isdigit() else 0) * 1000
        return Track(
            id=f"{identifier}/{file_name}",
            provider=self.id,
            title=title,
            artists=[Artist(name=creator or "Unknown")],
            album=Album(id=identifier, name=identifier, cover=f"https://archive.org/services/img/{identifier}"),
            duration_ms=int(duration_ms),
            cover=f"https://archive.org/services/img/{identifier}",
            stream_url=stream,
        )

    # ── 搜索 ──────────────────────────────────────────────
    def search(self, keyword: str, *, kind: str = "track", limit: int = 30, offset: int = 0) -> ProviderResult:
        keyword = (keyword or "").strip()
        if not keyword:
            return ProviderResult.empty("请输入搜索关键词")
        if kind != "track":
            return ProviderResult.empty("Internet Archive 仅支持按曲目搜索")
        query = f'({keyword}) AND mediatype:(audio)'
        try:
            docs = self._search_items(query, max(1, min(limit, 12)))
        except HttpError as e:
            return ProviderResult.error(f"Archive 搜索失败：{e}")

        tracks: List[Track] = []
        for doc in docs:
            identifier = str(doc.get("identifier", ""))
            if not identifier:
                continue
            try:
                files = self._item_files(identifier)
            except HttpError:
                continue
            # 每个条目只取前 3 个音频文件，避免一次搜索拉爆
            for f in files[:3]:
                tracks.append(
                    self._track_from(
                        identifier,
                        str(f.get("title") or f.get("name", "")),
                        str(doc.get("creator", "")),
                        str(f.get("name", "")),
                        str(f.get("length", "")),
                    )
                )
            if len(tracks) >= limit:
                break
        return ProviderResult.ok([t.to_dict() for t in tracks[:limit]])

    # ── 详情 ──────────────────────────────────────────────
    def get_track_detail(self, track_id: str) -> ProviderResult:
        if "/" not in track_id:
            return ProviderResult.empty("曲目 ID 格式不正确")
        identifier, file_name = track_id.split("/", 1)
        try:
            data = get_json(f"{META}/{urllib.parse.quote(identifier)}", timeout=15)
        except HttpError as e:
            return ProviderResult.error(f"取曲目详情失败：{e}")
        meta = data.get("metadata") or {}
        for f in data.get("files") or []:
            if isinstance(f, dict) and str(f.get("name", "")) == file_name:
                return ProviderResult.ok(
                    self._track_from(
                        identifier,
                        str(f.get("title") or file_name),
                        str(meta.get("creator", "")),
                        file_name,
                        str(f.get("length", "")),
                    ).to_dict()
                )
        return ProviderResult.empty("曲目不存在")

    # ── 播放地址 ──────────────────────────────────────────
    def get_stream_url(self, track_id: str) -> ProviderResult:
        if "/" not in track_id:
            return ProviderResult.error("曲目 ID 格式不正确")
        identifier, file_name = track_id.split("/", 1)
        url = f"{DOWNLOAD}/{urllib.parse.quote(identifier)}/{urllib.parse.quote(file_name)}"
        ok, reason = probe_audio(url)
        if not ok:
            return ProviderResult.error(reason or "音源不可用")
        return ProviderResult.ok({"url": url, "provider": self.id})

    # ── 歌词 ──────────────────────────────────────────────
    def get_lyrics(self, track_id: str) -> ProviderResult:
        return ProviderResult.ok({"lines": [], "kind": "none", "message": "Internet Archive 不提供歌词"})

    # ── 榜单 ──────────────────────────────────────────────
    def get_charts(self, limit: int = 6) -> ProviderResult:
        """用「下载量最高的音频」合成一个热门榜。"""
        try:
            docs = self._search_items("mediatype:(audio)", 10)
        except HttpError as e:
            return ProviderResult.error(f"Archive 热门榜加载失败：{e}")
        tracks: List[Track] = []
        for doc in docs[:5]:
            identifier = str(doc.get("identifier", ""))
            if not identifier:
                continue
            try:
                files = self._item_files(identifier)
            except HttpError:
                continue
            for f in files[:2]:
                tracks.append(
                    self._track_from(
                        identifier,
                        str(f.get("title") or f.get("name", "")),
                        str(doc.get("creator", "")),
                        str(f.get("name", "")),
                        str(f.get("length", "")),
                    )
                )
        chart = ChartItem(
            id="popular",
            provider=self.id,
            name="Archive 热门音频",
            cover=tracks[0].cover if tracks else "",
            update_frequency="按下载量",
            tracks=tracks[:12],
        )
        return ProviderResult.ok([chart.to_dict()])

    # ── 歌单 ──────────────────────────────────────────────
    def get_playlists(self, category: str = "", limit: int = 20) -> ProviderResult:
        """用「音频合集」当歌单。"""
        try:
            docs = self._search_items("mediatype:(audio) AND collection:(audio_music)", max(1, min(limit, 20)))
        except HttpError as e:
            return ProviderResult.error(f"Archive 合集加载失败：{e}")
        items = [
            Playlist(
                id=str(d.get("identifier", "")),
                provider=self.id,
                name=str(d.get("title", "")),
                cover=f"https://archive.org/services/img/{d.get('identifier', '')}",
                creator=str(d.get("creator", "")),
                kind="collection",
            ).to_dict()
            for d in docs
            if isinstance(d, dict)
        ]
        return ProviderResult.ok(items)

    def get_playlist_tracks(self, playlist_id: str, limit: int = 100) -> ProviderResult:
        try:
            files = self._item_files(playlist_id)
            data = get_json(f"{META}/{urllib.parse.quote(playlist_id)}", timeout=15)
        except HttpError as e:
            return ProviderResult.error(f"合集曲目加载失败：{e}")
        meta = data.get("metadata") or {}
        tracks = [
            self._track_from(
                playlist_id,
                str(f.get("title") or f.get("name", "")),
                str(meta.get("creator", "")),
                str(f.get("name", "")),
                str(f.get("length", "")),
            )
            for f in files[:limit]
        ]
        return ProviderResult.ok(
            {
                "name": str(meta.get("title", "")),
                "cover": f"https://archive.org/services/img/{playlist_id}",
                "tracks": [t.to_dict() for t in tracks],
            }
        )

    # ── 播客 ──────────────────────────────────────────────
    def get_podcasts(self, limit: int = 12) -> ProviderResult:
        return ProviderResult.empty("Internet Archive 没有播客节目，可用「合集」浏览历史广播")
