# -*- coding: utf-8 -*-
"""B 站音源适配器（搜视频抽音轨）。

B 站不在 Meting 支持范围，官方「音频区」接口已降级（search_type=audio → code:-1200），
唯一可行路径是「搜视频 → 取 cid → 取 DASH 音频流」：

    search:   x/web-interface/wbi/search/type?search_type=video  → bvid
    pagelist: x/player/pagelist?bvid=…                            → [{cid, part, duration}]
    playurl:  x/player/playurl?bvid=…&cid=…&fnval=16             → dash.audio[].baseUrl

实测（2026-12）：
- 搜索无需签名，连打不触发风控
- **`x/web-interface/view` 会 412 风控**，因此 cid 一律从 pagelist 取（更轻且可用）
- 音频是标准 fMP4，支持 Range 206，不防盗链
- baseUrl 有效期约 120 分钟，因此不缓存地址，每次播放现取

音质取舍：优先取最高码率（id 30280 = 192k，30232 = 132k，30216 = 64k）。
"""

from __future__ import annotations

import re
import urllib.parse
from typing import Any, Dict, List, Optional

from ..models import Album, Artist, ChartItem, Lyrics, ProviderResult, Track
from ..net import HttpError, get_json, probe_audio
from .base import MusicProvider, safe_int

SEARCH_API = "https://api.bilibili.com/x/web-interface/wbi/search/type"
PAGELIST_API = "https://api.bilibili.com/x/player/pagelist"
PLAYURL_API = "https://api.bilibili.com/x/player/playurl"

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    ),
    "Referer": "https://www.bilibili.com/",
    "Origin": "https://www.bilibili.com",
}

#: 音频流 id → 音质名。数字越大越好。
AUDIO_QUALITY = {30216: "64K", 30232: "132K", 30280: "192K", 30250: "杜比全景声", 30251: "Hi-Res"}

_TAG_RE = re.compile(r"<[^>]+>")
_ENTITY = {"&amp;": "&", "&lt;": "<", "&gt;": ">", "&quot;": '"', "&#39;": "'"}


def _strip_html(text: str) -> str:
    """搜索结果的 title 带 <em class="keyword"> 高亮标签，去掉标签与常见实体。"""
    cleaned = _TAG_RE.sub("", str(text or ""))
    for k, v in _ENTITY.items():
        cleaned = cleaned.replace(k, v)
    return cleaned.strip()


def _fix_pic(url: str) -> str:
    """B 站封面可能是 //i0.hdslb.com/... 协议相对地址。"""
    u = str(url or "").strip()
    if u.startswith("//"):
        return "https:" + u
    return u


def _parse_duration(value: Any) -> int:
    """B 站时长有 'mm:ss' 与秒数两种形态，统一成毫秒。"""
    if isinstance(value, (int, float)):
        return int(value) * 1000
    text = str(value or "").strip()
    if not text:
        return 0
    if ":" in text:
        parts = text.split(":")
        try:
            if len(parts) == 2:
                return (int(parts[0]) * 60 + int(parts[1])) * 1000
            if len(parts) == 3:
                return (int(parts[0]) * 3600 + int(parts[1]) * 60 + int(parts[2])) * 1000
        except ValueError:
            return 0
    return safe_int(text) * 1000


def _pick_best_audio(dash: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """从 dash 里挑最高码率的音频流。

    注意 dash.audio 是数组，dash.dolby.audio 也是数组，
    而 dash.flac.audio 是对象——形状不一致，统一归一。
    """
    candidates: List[Dict[str, Any]] = []

    def add(obj: Any) -> None:
        if isinstance(obj, list):
            for item in obj:
                if isinstance(item, dict):
                    candidates.append(item)
        elif isinstance(obj, dict):
            candidates.append(obj)

    add(dash.get("audio"))
    dolby = dash.get("dolby") or {}
    if isinstance(dolby, dict):
        add(dolby.get("audio"))
    flac = dash.get("flac") or {}
    if isinstance(flac, dict):
        add(flac.get("audio"))

    usable = [c for c in candidates if c.get("baseUrl") or (c.get("backupUrl") or [None])[0]]
    if not usable:
        return None
    # 码率优先，其次 id 大（音质档位高）
    usable.sort(key=lambda c: (safe_int(c.get("bandwidth")), safe_int(c.get("id"))), reverse=True)
    return usable[0]


class BilibiliProvider(MusicProvider):
    id = "bilibili"
    name = "B 站"
    supports_stream = True

    # ── 内部 ──────────────────────────────────────────────
    def _api(self, url: str) -> Dict[str, Any]:
        data = get_json(url, headers=HEADERS, timeout=15)
        code = data.get("code")
        if code not in (0, None):
            raise HttpError(f"B 站接口返回 {code}：{data.get('message') or ''}")
        return data

    def _cid_of(self, bvid: str) -> Optional[Dict[str, Any]]:
        """取分 P 列表。

        不用 `x/web-interface/view`：该接口实测 412 风控，
        pagelist 更轻且稳定可用。
        """
        data = self._api(f"{PAGELIST_API}?bvid={urllib.parse.quote(bvid)}")
        pages = data.get("data") or []
        if not isinstance(pages, list) or not pages:
            return None
        first = pages[0]
        if not isinstance(first, dict):
            return None
        return {
            "cid": safe_int(first.get("cid")),
            "part": str(first.get("part") or ""),
            "duration": safe_int(first.get("duration")) * 1000,
        }

    # ── 搜索 ──────────────────────────────────────────────
    def search(self, keyword: str, *, kind: str = "track", limit: int = 30, offset: int = 0) -> ProviderResult:
        keyword = (keyword or "").strip()
        if not keyword:
            return ProviderResult.empty("请输入搜索关键词")
        if kind != "track":
            return ProviderResult.empty("B 站仅支持按视频搜索")
        page = offset // max(1, limit) + 1
        url = (
            f"{SEARCH_API}?search_type=video"
            f"&keyword={urllib.parse.quote(keyword)}"
            f"&page={page}&page_size={max(1, min(limit, 50))}"
        )
        try:
            data = self._api(url)
        except HttpError as e:
            return ProviderResult.error(f"B 站搜索失败：{e}")

        body = data.get("data") or {}
        items = body.get("result") or []
        tracks: List[Track] = []
        for item in items:
            if not isinstance(item, dict):
                continue
            bvid = str(item.get("bvid") or "").strip()
            if not bvid:
                continue
            tracks.append(
                Track(
                    id=bvid,
                    provider=self.id,
                    title=_strip_html(item.get("title")) or "未命名",
                    artists=[Artist(name=str(item.get("author") or "").strip())],
                    album=Album(name="B 站视频"),
                    duration_ms=_parse_duration(item.get("duration")),
                    cover=_fix_pic(item.get("pic")),
                )
            )
        return ProviderResult.ok([t.to_dict() for t in tracks])

    # ── 分 P ──────────────────────────────────────────────
    def list_parts(self, bvid: str) -> ProviderResult:
        """列出视频的所有分 P。

        多 P 视频（合集/演唱会）只有第一 P 能被播放，用户看不到其余内容。
        搜索结果里没有分 P 信息，必须单独查 pagelist。
        """
        try:
            data = self._api(f"{PAGELIST_API}?bvid={urllib.parse.quote(str(bvid))}")
        except HttpError as e:
            return ProviderResult.error(f"取分 P 列表失败：{e}")
        pages = data.get("data") or []
        if not isinstance(pages, list) or not pages:
            return ProviderResult.empty("该视频没有分 P 信息")
        items = [
            {
                "cid": safe_int(pg.get("cid")),
                "page": safe_int(pg.get("page")),
                "title": str(pg.get("part") or f"P{safe_int(pg.get('page'))}"),
                "duration_ms": safe_int(pg.get("duration")) * 1000,
            }
            for pg in pages
            if isinstance(pg, dict) and safe_int(pg.get("cid")) > 0
        ]
        return ProviderResult.ok(items)

    # ── 详情 ──────────────────────────────────────────────
    def get_track_detail(self, track_id: str) -> ProviderResult:
        info = self._cid_of(str(track_id))
        if info is None:
            return ProviderResult.empty("视频不存在或已下架")
        return ProviderResult.ok(
            Track(
                id=str(track_id),
                provider=self.id,
                title=info["part"] or str(track_id),
                duration_ms=info["duration"],
                album=Album(name="B 站视频"),
            ).to_dict()
        )

    # ── 播放地址 ──────────────────────────────────────────
    def get_stream_url(self, track_id: str) -> ProviderResult:
        """取播放地址。

        track_id 支持两种形式：
          BV1xx...        → 取第一 P
          BV1xx...:12345  → 取指定 cid 的那一 P
        """
        raw = str(track_id or "").strip()
        if not raw:
            return ProviderResult.error("视频 ID 为空")

        bvid, _, cid_part = raw.partition(":")
        cid = safe_int(cid_part) if cid_part else 0

        if cid <= 0:
            try:
                info = self._cid_of(bvid)
            except HttpError as e:
                return ProviderResult.error(f"取视频信息失败：{e}")
            if info is None or not info["cid"]:
                return ProviderResult.error("视频不存在或已下架")
            cid = info["cid"]

        url = (
            f"{PLAYURL_API}?bvid={urllib.parse.quote(bvid)}"
            f"&cid={cid}&fnval=16&fourk=1"
        )
        try:
            data = self._api(url)
        except HttpError as e:
            return ProviderResult.error(f"取音频流失败：{e}")

        dash = (data.get("data") or {}).get("dash") or {}
        audio = _pick_best_audio(dash if isinstance(dash, dict) else {})
        if audio is None:
            return ProviderResult.error("该视频没有可用的音频流")

        stream_url = str(audio.get("baseUrl") or (audio.get("backupUrl") or [""])[0])
        if not stream_url:
            return ProviderResult.error("音频流地址为空")

        ok, reason = probe_audio(stream_url, headers=HEADERS, timeout=12)
        if not ok:
            return ProviderResult.error(reason or "B 站音频流不可用")
        return ProviderResult.ok(
            {
                "url": stream_url,
                "provider": self.id,
                "quality": AUDIO_QUALITY.get(safe_int(audio.get("id")), ""),
            }
        )

    # ── 歌词 ──────────────────────────────────────────────
    def get_lyrics(self, track_id: str) -> ProviderResult:
        # B 站视频没有结构化歌词。明确返回「无歌词」，前端显示占位而不是报错。
        return ProviderResult.ok(
            {"lines": [], "kind": "none", "message": "B 站视频不提供歌词"}
        )

    # ── 市场 ──────────────────────────────────────────────
    def get_charts(self, limit: int = 6) -> ProviderResult:
        """用「音乐区热门」合成榜单。"""
        url = (
            f"{SEARCH_API}?search_type=video"
            f"&keyword={urllib.parse.quote('音乐')}"
            "&page=1&page_size=12&order=click"
        )
        try:
            data = self._api(url)
        except HttpError as e:
            return ProviderResult.error(f"B 站热门加载失败：{e}")
        body = data.get("data") or {}
        items = body.get("result") or []
        tracks: List[Track] = []
        for item in items:
            if not isinstance(item, dict):
                continue
            bvid = str(item.get("bvid") or "")
            if not bvid:
                continue
            tracks.append(
                Track(
                    id=bvid,
                    provider=self.id,
                    title=_strip_html(item.get("title")),
                    artists=[Artist(name=str(item.get("author") or ""))],
                    duration_ms=_parse_duration(item.get("duration")),
                    cover=_fix_pic(item.get("pic")),
                )
            )
        chart = ChartItem(
            id="bili-hot",
            provider=self.id,
            name="B 站音乐热门",
            cover=tracks[0].cover if tracks else "",
            update_frequency="按播放量",
            tracks=tracks,
        )
        return ProviderResult.ok([chart.to_dict()])

    def get_playlists(self, category: str = "", limit: int = 20) -> ProviderResult:
        return ProviderResult.empty("B 站不支持歌单浏览，可用搜索")

    def get_podcasts(self, limit: int = 12) -> ProviderResult:
        return ProviderResult.empty("B 站没有播客分类")

    def health(self) -> ProviderResult:
        result = self.search("音乐", limit=1)
        if result.status == "error":
            return result
        return ProviderResult.ok(
            {"provider": self.id, "name": self.name},
            notice="B 站可用（搜视频抽音轨）",
        )
