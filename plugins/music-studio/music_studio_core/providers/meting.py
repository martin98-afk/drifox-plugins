# -*- coding: utf-8 -*-
"""Meting 公共节点适配器。

为什么需要它：
网易云官方外链通道（`/song/media/outer/url`）对**正版热门曲目**一律返回
HTML 提示页——实测周杰伦原唱 6 首全部不可播。这不是代码问题，是版权限制。

Meting 是一套开源的音乐 API 聚合服务，公共节点会代取各平台音源并
302 到真实 CDN 直链。实测（2026-12）：
    met.liiiu.cn        → 30 条，title/author/url/pic 齐全，音源可播
    api.qijieya.cn      → 30 条，字段名不同（name/artist），音源可播
    metingapi.nanorocky.top → 403
    api.amarea.cn       → 空结果

支持 server：netease / tencent / kugou。

接口形态（type 参数）：
    search   → JSON 数组
    song     → 单对象或单元素数组
    url      → 302 跳转到 CDN 直链（不读 body）
    lrc      → text/plain 的 LRC 原文
    playlist → JSON 数组

设计：本适配器只做「搜索 + 播放地址 + 歌词」，元数据（封面/时长/专辑）
尽量复用官方接口的结果，Meting 只补它独有的「能播的地址」。
"""

from __future__ import annotations

import json
import urllib.parse
from typing import Any, Dict, List

from ..models import Album, Artist, LyricLine, Lyrics, ProviderResult, Track
from ..net import HttpError, parse_lrc, probe_audio_url, request
from .base import MusicProvider, pick, safe_int

#: 公共节点。按实测稳定性排序，逐个降级。
NODES = [
    "https://met.liiiu.cn/meting/api",
    "https://api.qijieya.cn/meting/",
    "https://api.amarea.cn/meting/",
]

#: Meting 的 server 参数 → 展示名
SERVER_NAMES = {
    "netease": "网易云音乐",
    "tencent": "QQ 音乐",
    "kugou": "酷狗音乐",
}


def _host(node: str) -> str:
    try:
        return urllib.parse.urlparse(node).hostname or node
    except Exception:  # noqa: BLE001
        return node


class MetingProvider(MusicProvider):
    """Meting 聚合音源。

    id 保持 `meting`，但通过 `server` 区分实际平台，
    这样 UI 里可以显示「Meting · 网易云」这类来源标签。
    """

    id = "meting"
    name = "Meting 聚合"
    supports_stream = True

    def __init__(self, server: str = "netease") -> None:
        self._server = server if server in SERVER_NAMES else "netease"

    @property
    def server(self) -> str:
        return self._server

    def stream_headers(self) -> Dict[str, str]:
        # Meting 节点不校验 Referer，302 后的 CDN 也不需要
        return {}

    # ── 节点请求 ──────────────────────────────────────────
    def _query(self, **params: Any) -> str:
        params.setdefault("server", self._server)
        return urllib.parse.urlencode({k: v for k, v in params.items() if v is not None})

    def _fetch_json(self, **params: Any) -> Any:
        """逐个节点试，返回第一个非空结果。"""
        errors: List[str] = []
        qs = self._query(**params)
        for node in NODES:
            url = f"{node}?{qs}"
            try:
                status, body, _ = request(url, timeout=12)
                if status >= 400:
                    errors.append(f"{_host(node)} → HTTP {status}")
                    continue
                data = json.loads(body.decode("utf-8", errors="replace"))
                if isinstance(data, list) and data:
                    return data
                if isinstance(data, dict) and (data.get("title") or data.get("url") or data.get("name")):
                    return data
                errors.append(f"{_host(node)} → 空结果")
            except (HttpError, json.JSONDecodeError) as e:
                errors.append(f"{_host(node)} → {e}")
        raise HttpError("所有 Meting 节点均不可用：" + "；".join(errors))

    def _fetch_text(self, **params: Any) -> str:
        errors: List[str] = []
        qs = self._query(**params)
        for node in NODES:
            url = f"{node}?{qs}"
            try:
                status, body, _ = request(url, timeout=12)
                if status >= 400:
                    errors.append(f"{_host(node)} → HTTP {status}")
                    continue
                text = body.decode("utf-8", errors="replace")
                if text.strip():
                    return text
                errors.append(f"{_host(node)} → 空")
            except HttpError as e:
                errors.append(f"{_host(node)} → {e}")
        raise HttpError("所有 Meting 节点均不可用：" + "；".join(errors))

    # ── 归一化 ────────────────────────────────────────────
    def _track_from(self, item: Dict[str, Any]) -> Track:
        """Meting 各节点字段名不统一：title/name、author/artist。"""
        title = str(item.get("title") or item.get("name") or "")
        author = str(item.get("author") or item.get("artist") or "")
        pic = str(item.get("pic") or "")
        # 有的节点把 id 藏在 url 里
        tid = str(item.get("id") or "")
        if not tid:
            m = urllib.parse.parse_qs(urllib.parse.urlparse(str(item.get("url") or "")).query)
            tid = (m.get("id") or [""])[0]
        dur = safe_int(item.get("dur"))
        # dur 可能是毫秒也可能是秒
        if dur and dur < 10000:
            dur = dur * 1000
        return Track(
            id=tid,
            provider=self.id,
            title=title,
            artists=[Artist(name=author)] if author else [],
            album=Album(name=str(item.get("album") or ""), cover=pic),
            duration_ms=dur,
            cover=pic,
            raw={"server": self._server},
        )

    # ── 搜索 ──────────────────────────────────────────────
    def search(self, keyword: str, *, kind: str = "track", limit: int = 30, offset: int = 0) -> ProviderResult:
        keyword = (keyword or "").strip()
        if not keyword:
            return ProviderResult.empty("请输入搜索关键词")
        if kind != "track":
            return ProviderResult.empty("Meting 仅支持按曲目搜索")
        try:
            data = self._fetch_json(type="search", id=keyword, limit=max(1, min(limit, 100)))
        except HttpError as e:
            return ProviderResult.error(f"Meting 搜索失败：{e}")
        items = data if isinstance(data, list) else [data]
        tracks = [self._track_from(x) for x in items if isinstance(x, dict)]
        tracks = [t for t in tracks if t.title]
        return ProviderResult.ok([t.to_dict() for t in tracks])

    # ── 详情 ──────────────────────────────────────────────
    def get_track_detail(self, track_id: str) -> ProviderResult:
        try:
            data = self._fetch_json(type="song", id=str(track_id))
        except HttpError as e:
            return ProviderResult.error(f"取曲目详情失败：{e}")
        item = data[0] if isinstance(data, list) and data else data
        if not isinstance(item, dict):
            return ProviderResult.empty("曲目不存在")
        return ProviderResult.ok(self._track_from(item).to_dict())

    # ── 播放地址 ──────────────────────────────────────────
    def get_stream_url(self, track_id: str) -> ProviderResult:
        """Meting 的 type=url 会 302 到 CDN 直链。

        这里只做「哪个节点能给出可播地址」的探测，把最终直链交给播放器。
        注意：不跟随 302 取 body（那是整首音频），只探测头部。
        """
        qs = self._query(type="url", id=str(track_id))
        errors: List[str] = []
        for node in NODES:
            url = f"{node}?{qs}"
            ok, reason, resolved = probe_audio_url(url, timeout=12)
            if ok:
                return ProviderResult.ok({"url": resolved, "provider": self.id})
            errors.append(f"{_host(node)} → {reason}")
        return ProviderResult.error("该曲目在 Meting 节点上不可播：" + "；".join(errors))

    # ── 歌词 ──────────────────────────────────────────────
    def get_lyrics(self, track_id: str) -> ProviderResult:
        try:
            text = self._fetch_text(type="lrc", id=str(track_id))
        except HttpError as e:
            return ProviderResult.error(f"取歌词失败：{e}")
        pairs, kind = parse_lrc(text)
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

    # ── 市场 ──────────────────────────────────────────────
    def get_charts(self, limit: int = 6) -> ProviderResult:
        return ProviderResult.empty("Meting 不提供榜单，请切换到平台音源查看")

    def get_playlists(self, category: str = "", limit: int = 20) -> ProviderResult:
        return ProviderResult.empty("Meting 不提供歌单列表")

    def get_podcasts(self, limit: int = 12) -> ProviderResult:
        return ProviderResult.empty("Meting 不支持播客")

    def health(self) -> ProviderResult:
        try:
            data = self._fetch_json(type="search", id="test", limit=1)
        except HttpError as e:
            return ProviderResult.error(f"Meting 节点不可用：{e}")
        items = data if isinstance(data, list) else [data]
        if not items:
            return ProviderResult.error("Meting 节点返回空结果")
        return ProviderResult.ok(
            {"provider": self.id, "server": self._server},
            notice=f"Meting（{SERVER_NAMES.get(self._server, self._server)}）可用",
        )
