# -*- coding: utf-8 -*-
"""Audius 适配器（免版权电子乐）。

Audius 是去中心化音乐平台，官方开放 API 无需 key 即可搜索与**直接播放**
（stream 接口返回 302 到真实音频 CDN）。它的曲库以电子/独立音乐为主，
没有中文流行歌，但能保证「任何环境都有歌能听」，且音源稳定、无版权限制。

用途定位：兜底音源。当网易云外链对用户想听的歌不可播时，
至少还能在 Audius 里找到同风格的音乐。
"""

from __future__ import annotations

import urllib.parse
from typing import Any, Dict

from ..models import Album, Artist, ChartItem, Lyrics, Playlist, ProviderResult, Track
from ..net import HttpError, get_json, probe_audio
from .base import MusicProvider, pick, safe_int

# 官方推荐的公共 discovery provider。可用性可能变化，失败时前端会提示切换音源。
DISCOVERY = "https://discoveryprovider.audius.co"
APP_NAME = "DriFox"


class AudiusProvider(MusicProvider):
    id = "audius"
    name = "Audius"
    supports_stream = True

    def _api(self, path: str, params: Dict[str, Any] | None = None) -> Dict[str, Any]:
        merged = {"app_name": APP_NAME}
        if params:
            merged.update(params)
        url = f"{DISCOVERY}{path}?{urllib.parse.urlencode(merged)}"
        return get_json(url, timeout=15)

    def _track_from(self, item: Dict[str, Any]) -> Track:
        user = item.get("user") or {}
        artwork = item.get("artwork") or {}
        cover = str(artwork.get("480x480") or artwork.get("150x150") or "")
        duration = safe_int(item.get("duration")) * 1000
        return Track(
            id=str(item.get("id", "")),
            provider=self.id,
            title=str(item.get("title", "")),
            artists=[Artist(id=str(user.get("id", "")), name=str(user.get("name", "")))],
            album=Album(id="", name=str(item.get("genre", "") or ""), cover=cover),
            duration_ms=duration,
            cover=cover,
        )

    # ── 搜索 ──────────────────────────────────────────────
    def search(self, keyword: str, *, kind: str = "track", limit: int = 30, offset: int = 0) -> ProviderResult:
        keyword = (keyword or "").strip()
        if not keyword:
            return ProviderResult.empty("请输入搜索关键词")
        if kind != "track":
            return ProviderResult.empty("Audius 仅支持按曲目搜索")
        try:
            data = self._api("/v1/tracks/search", {"query": keyword, "limit": max(1, min(limit, 100))})
        except HttpError as e:
            return ProviderResult.error(f"Audius 搜索失败：{e}")
        tracks = [self._track_from(t) for t in data.get("data") or [] if isinstance(t, dict)]
        return ProviderResult.ok([t.to_dict() for t in tracks])

    # ── 详情 ──────────────────────────────────────────────
    def get_track_detail(self, track_id: str) -> ProviderResult:
        try:
            data = self._api(f"/v1/tracks/{urllib.parse.quote(str(track_id))}")
        except HttpError as e:
            return ProviderResult.error(f"取曲目详情失败：{e}")
        item = data.get("data")
        if not isinstance(item, dict):
            return ProviderResult.empty("曲目不存在")
        return ProviderResult.ok(self._track_from(item).to_dict())

    # ── 播放地址 ──────────────────────────────────────────
    def get_stream_url(self, track_id: str) -> ProviderResult:
        """Audius 的 stream 端点会 302 到 CDN，WebEngine 能直接跟随重定向。"""
        url = f"{DISCOVERY}/v1/tracks/{urllib.parse.quote(str(track_id))}/stream?app_name={APP_NAME}"
        ok, reason = probe_audio(url, timeout=12)
        if not ok:
            return ProviderResult.error(reason or "Audius 音源暂不可用")
        return ProviderResult.ok({"url": url, "provider": self.id})

    # ── 歌词 ──────────────────────────────────────────────
    def get_lyrics(self, track_id: str) -> ProviderResult:
        # Audius 无歌词接口，明确返回「无歌词」而非 error，前端显示占位
        return ProviderResult.ok(
            {"lines": [], "kind": "none", "message": "Audius 不提供歌词"}
        )

    # ── 榜单 ──────────────────────────────────────────────
    def get_charts(self, limit: int = 6) -> ProviderResult:
        """用 trending 曲目合成一个「趋势榜」。"""
        try:
            data = self._api("/v1/tracks/trending", {"limit": 20})
        except HttpError as e:
            return ProviderResult.error(f"Audius 趋势榜加载失败：{e}")
        tracks = [self._track_from(t) for t in data.get("data") or [] if isinstance(t, dict)]
        chart = ChartItem(
            id="trending",
            provider=self.id,
            name="Audius 趋势",
            cover=tracks[0].cover if tracks else "",
            update_frequency="实时更新",
            tracks=tracks[:12],
        )
        return ProviderResult.ok([chart.to_dict()])

    # ── 歌单 ──────────────────────────────────────────────
    def get_playlists(self, category: str = "", limit: int = 20) -> ProviderResult:
        try:
            data = self._api("/v1/playlists/trending", {"limit": max(1, min(limit, 50))})
        except HttpError as e:
            return ProviderResult.error(f"Audius 歌单加载失败：{e}")
        items = []
        for p in data.get("data") or []:
            if not isinstance(p, dict):
                continue
            artwork = p.get("artwork") or {}
            items.append(
                Playlist(
                    id=str(p.get("id", "")),
                    provider=self.id,
                    name=str(p.get("playlist_name", "")),
                    cover=str(artwork.get("480x480") or artwork.get("150x150") or ""),
                    track_count=safe_int(p.get("track_count")),
                    creator=str(pick(p, "user", "name", default="")),
                    description=str(p.get("description", "")),
                ).to_dict()
            )
        return ProviderResult.ok(items)

    def get_playlist_tracks(self, playlist_id: str, limit: int = 100) -> ProviderResult:
        try:
            data = self._api(f"/v1/playlists/{urllib.parse.quote(str(playlist_id))}/tracks")
        except HttpError as e:
            return ProviderResult.error(f"歌单曲目加载失败：{e}")
        tracks = [self._track_from(t) for t in data.get("data") or [] if isinstance(t, dict)]
        return ProviderResult.ok(
            {"name": "", "cover": tracks[0].cover if tracks else "", "tracks": [t.to_dict() for t in tracks[:limit]]}
        )

    # ── 播客 ──────────────────────────────────────────────
    def get_podcasts(self, limit: int = 12) -> ProviderResult:
        return ProviderResult.empty("Audius 没有播客内容")
