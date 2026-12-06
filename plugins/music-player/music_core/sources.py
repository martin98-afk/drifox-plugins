# -*- coding: utf-8 -*-
"""music-player 音源层：B站 + Meting 三源 + 榜单/电台/热门。

B站（免会员可播，首选）：
  search   → x/web-interface/wbi/search/type?search_type=video
  pagelist → x/player/pagelist?bvid=          （分P列表）
  view     → x/web-interface/view?bvid=       （P1 的 cid）
  playurl  → x/player/playurl?bvid=&cid=&fnval=16  → dash.audio[].baseUrl

Meting 公共节点：netease / tencent / kugou（kuwo、baidu 实测搜不到，已砍）
三种响应形态：search/playlist → JSON 数组；lrc → text/plain；url → 302 跳转
"""

from __future__ import annotations

import json
import re
import urllib.parse
import urllib.request
from typing import Any, Dict, List, Optional

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) DrifoxMusicPlayer/1.0"
BILI_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36",
    "Referer": "https://www.bilibili.com/",
}

SEARCH_API = "https://api.bilibili.com/x/web-interface/wbi/search/type"
VIEW_API = "https://api.bilibili.com/x/web-interface/view"
PAGELIST_API = "https://api.bilibili.com/x/player/pagelist"
PLAYURL_API = "https://api.bilibili.com/x/player/playurl"

NODES = [
    "https://met.liiiu.cn/meting/api",
    "https://api.qijieya.cn/meting/",
    "https://metingapi.nanorocky.top/",
    "https://api.amarea.cn/meting/",
]
METING_SERVERS = ["netease", "tencent", "kugou"]

ALL_SERVERS = ["bilibili", "netease", "tencent", "kugou"]
SERVER_LABEL = {
    "bilibili": "B站",
    "netease": "网易云",
    "tencent": "QQ",
    "kugou": "酷狗",
}

_BILI_RE = re.compile(r"(BV[A-Za-z0-9]{10})", re.IGNORECASE)
_METING_RE = re.compile(r"[?&]id=([^&#]+)", re.IGNORECASE)


def _fetch(url: str, headers: Optional[Dict[str, str]] = None,
           timeout: float = 12.0, read_body: bool = True) -> Optional[Any]:
    try:
        hdrs = {"User-Agent": UA}
        if headers:
            hdrs.update(headers)
        req = urllib.request.Request(url, headers=hdrs)
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            if not read_body:
                return resp.geturl()
            raw = resp.read()
            for enc in ("utf-8", "gbk", "latin-1"):
                try:
                    return raw.decode(enc)
                except UnicodeDecodeError:
                    continue
            return raw.decode("utf-8", errors="replace")
    except Exception:
        return None


def _json(url: str, headers: Optional[Dict[str, str]] = None) -> Optional[Any]:
    body = _fetch(url, headers)
    if not body:
        return None
    try:
        return json.loads(body)
    except Exception:
        return None


# ── 通用清洗 ────────────────────────────────────────────

def strip_html(s: str) -> str:
    s = re.sub(r"<[^>]*>", "", str(s or ""))
    for a, b in (("&amp;", "&"), ("&quot;", '"'), ("&#39;", "'"),
                 ("&lt;", "<"), ("&gt;", ">")):
        s = s.replace(a, b)
    return s.strip()


def fix_pic(u: str) -> str:
    s = str(u or "").strip()
    if s.startswith("//"):
        return "https:" + s
    if s.lower().startswith("http://"):
        return "https://" + s[7:]
    return s


def parse_duration(v: Any) -> int:
    """'4:30' / '1:02:03' → 秒。"""
    if isinstance(v, (int, float)):
        return int(v)
    parts = str(v or "").split(":")
    try:
        nums = [int(x) for x in parts]
    except Exception:
        return 0
    total = 0
    for n in nums:
        total = total * 60 + n
    return total


# ── B站 ────────────────────────────────────────────────

def bili_search(keyword: str, limit: int = 20, page: int = 1) -> List[Dict[str, Any]]:
    kw = (keyword or "").strip()
    if not kw:
        return []
    per = max(1, min(50, int(limit or 20)))
    url = (
        f"{SEARCH_API}?search_type=video&keyword={urllib.parse.quote(kw)}"
        f"&page={max(1, int(page or 1))}&page_size={per}"
    )
    data = _json(url, BILI_HEADERS)
    rows = ((data or {}).get("data") or {}).get("result") or []
    out: List[Dict[str, Any]] = []
    for it in rows[:per]:
        bvid = str(it.get("bvid") or "").strip()
        if not bvid:
            continue
        out.append(
            {
                "id": bvid,
                "title": strip_html(it.get("title")) or "未命名",
                "artist": str(it.get("author") or "").strip(),
                "album": "",
                "pic": fix_pic(it.get("pic")),
                "url": "",
                "lrc": "",
                "dur": parse_duration(it.get("duration")),
                "source": "bilibili",
            }
        )
    return out


def bili_parts(bvid: str) -> List[Dict[str, Any]]:
    bid = str(bvid or "").strip()
    if not bid:
        return []
    data = _json(f"{PAGELIST_API}?bvid={urllib.parse.quote(bid)}", BILI_HEADERS)
    rows = (data or {}).get("data") or []
    out = []
    for p in rows:
        cid = int(p.get("cid") or 0)
        if cid <= 0:
            continue
        out.append(
            {
                "cid": cid,
                "page": int(p.get("page") or 0),
                "part": str(p.get("part") or "").strip(),
                "dur": int(p.get("duration") or 0),
            }
        )
    return out


def bili_first_cid(bvid: str) -> int:
    """取 P1 的 cid（view 接口）。"""
    bid = str(bvid or "").strip()
    if not bid:
        return 0
    data = _json(f"{VIEW_API}?bvid={urllib.parse.quote(bid)}", BILI_HEADERS)
    return int(((data or {}).get("data") or {}).get("cid") or 0)


def _pick_best_audio(dash: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """从 dash 挑音轨，码率优先。

    dash.audio[] 与 dash.dolby.audio 是数组，dash.flac.audio 是对象，形状不一致。
    flac/dolby 匿名时是 {display:true, audio:null}，判据看 audio 是否为对象。
    """
    cands: List[Dict[str, Any]] = []

    def first_of(o):
        if isinstance(o, list):
            for x in o:
                if isinstance(x, dict) and (x.get("baseUrl") or (x.get("backupUrl") or [None])[0]):
                    return x
            return None
        if isinstance(o, dict) and (o.get("baseUrl") or (o.get("backupUrl") or [None])[0]):
            return o
        return None

    def push(o, kind):
        a = first_of(o)
        if a:
            url = a.get("baseUrl") or (a.get("backupUrl") or [""])[0]
            if url:
                cands.append(
                    {
                        "url": str(url),
                        "id": int(a.get("id") or 0),
                        "bandwidth": int(a.get("bandwidth") or 0),
                        "kind": kind,
                    }
                )

    for a in (dash.get("audio") or []):
        push(a, "aac")
    push(dash.get("flac", {}).get("audio") if isinstance(dash.get("flac"), dict) else None, "flac")
    push(dash.get("dolby", {}).get("audio") if isinstance(dash.get("dolby"), dict) else None, "dolby")
    if not cands:
        return None
    cands.sort(key=lambda x: x["bandwidth"], reverse=True)
    return cands[0]


def bili_audio_url(bvid: str, cid: int = 0) -> str:
    bid = str(bvid or "").strip()
    if not bid:
        return ""
    c = int(cid or 0) or bili_first_cid(bid)
    if c <= 0:
        return ""
    url = (
        f"{PLAYURL_API}?bvid={urllib.parse.quote(bid)}&cid={c}"
        f"&fnval=16&fnver=0&fourk=1"
    )
    data = _json(url, BILI_HEADERS)
    dash = ((data or {}).get("data") or {}).get("dash") or {}
    best = _pick_best_audio(dash)
    return best["url"] if best else ""


# ── Meting ─────────────────────────────────────────────

def _extract_id(url: str) -> str:
    m = re.search(r"[?&]id=([^&]+)", str(url or ""))
    return urllib.parse.unquote(m.group(1)) if m else ""


def parse_link(url: str) -> Dict[str, str]:
    """识别可导入的单曲或歌单链接。

    支持 Meting 的 ``?server=&type=&id=`` 形式和 B 站 BV 链接。返回
    ``kind``、``source``、``id``，识别失败时返回空字典。
    """
    raw = str(url or "").strip()
    if not raw:
        return {}
    parsed = urllib.parse.urlparse(raw)
    if parsed.hostname in {"music.163.com", "y.music.163.com"} and parsed.fragment.startswith("/"):
        parsed = parsed._replace(path=urllib.parse.urlsplit(parsed.fragment).path,
                                 query=urllib.parse.urlsplit(parsed.fragment).query)
    query = urllib.parse.parse_qs(parsed.query)
    server = str((query.get("server") or [""])[0]).lower()
    kind = str((query.get("type") or [""])[0]).lower()
    ident = str((query.get("id") or [""])[0]).strip()
    if server in METING_SERVERS and ident and kind in {"song", "playlist", "url", "lrc"}:
        return {"kind": "playlist" if kind == "playlist" else "song", "source": server, "id": ident}
    bid = _BILI_RE.search(raw)
    if bid:
        return {"kind": "song", "source": "bilibili", "id": bid.group(1)}
    # 常见平台分享地址只带数字 id，按路径语义推断平台与歌单。
    path = parsed.path.lower()
    numeric_id = str((query.get("id") or [""])[0]).strip()
    if numeric_id and "163.com" in parsed.netloc:
        if "playlist" in path:
            return {"kind": "playlist", "source": "netease", "id": numeric_id}
        if "song" in path:
            return {"kind": "song", "source": "netease", "id": numeric_id}
    digits = re.search(r"(?:song|track|playlist|album)[^0-9]*(\d+)", path)
    if digits:
        source = "netease" if "163.com" in parsed.netloc else ""
        if source:
            return {
                "kind": "playlist" if "playlist" in path else "song",
                "source": source,
                "id": digits.group(1),
            }
    return {}


def import_link(url: str, source: str = "") -> List[Dict[str, Any]]:
    """从单曲/歌单链接解析曲目，失败时返回空列表。"""
    info = parse_link(url)
    if not info:
        return []
    srv = info["source"]
    if srv == "bilibili":
        bid = info["id"]
        data = _json(f"{VIEW_API}?bvid={urllib.parse.quote(bid)}", BILI_HEADERS)
        item = ((data or {}).get("data") or {})
        if not item:
            return []
        return [{
            "id": bid,
            "title": strip_html(item.get("title")) or "未命名",
            "artist": str(item.get("owner", {}).get("name") or "").strip(),
            "album": "",
            "pic": fix_pic(item.get("pic")),
            "url": "",
            "lrc": "",
            "dur": int(item.get("duration") or 0),
            "source": "bilibili",
            "cid": int(item.get("cid") or 0),
        }]
    if info["kind"] == "playlist":
        return meting_playlist(info["id"], srv)
    for node in NODES:
        data = _json(node + "?" + urllib.parse.urlencode({"server": srv, "type": "song", "id": info["id"]}))
        if isinstance(data, list):
            data = next(iter(data), None)
        if isinstance(data, dict) and (data.get("title") or data.get("name")):
            return [_normalize(data, srv)]
    return []


def _normalize(item: Dict[str, Any], server: str) -> Dict[str, Any]:
    raw_url = str(item.get("url") or "").strip()
    tid = str(item.get("id") or "").strip() or _extract_id(raw_url)
    return {
        "id": tid,
        "title": str(item.get("title") or item.get("name") or "").strip(),
        "artist": str(item.get("author") or item.get("artist") or "").strip(),
        "album": str(item.get("album") or "").strip(),
        "pic": fix_pic(item.get("pic")),
        "url": raw_url,
        "lrc": str(item.get("lrc") or "").strip(),
        "dur": 0,
        "source": server,
    }


def meting_search(keyword: str, server: str = "netease",
                  limit: int = 20) -> List[Dict[str, Any]]:
    kw = (keyword or "").strip()
    if not kw:
        return []
    srv = server if server in METING_SERVERS else "netease"
    q = urllib.parse.quote(kw)
    for node in NODES:
        body = _fetch(f"{node}?server={srv}&type=search&id={q}")
        if not body:
            continue
        try:
            data = json.loads(body)
        except Exception:
            continue
        if not isinstance(data, list):
            continue
        tracks = [_normalize(x, srv) for x in data if isinstance(x, dict)]
        tracks = [t for t in tracks if t["title"]]
        if tracks:
            return tracks[:limit]
    return []


def meting_stream_url(track_id: str, server: str = "netease", direct: str = "") -> str:
    """拿 CDN 直链。优先用搜索时节点给的 url（已带 id），否则按 id 重拼。"""
    direct = str(direct or "").strip()
    tid = str(track_id or "").strip() or _extract_id(direct)
    if not tid and not direct:
        return ""
    srv = server if server in METING_SERVERS else "netease"
    cands = [direct] if direct else []
    for node in NODES:
        cands.append(f"{node}?server={srv}&type=url&id={urllib.parse.quote(tid)}")
    for url in cands:
        final = _fetch(url, read_body=False)
        if final and final.startswith("http") and final != url:
            return final
    return cands[0] if cands else ""


def meting_lyric(track_id: str, server: str = "netease", lrc_url: str = "") -> str:
    lrc_url = str(lrc_url or "").strip()
    if lrc_url:
        body = _fetch(lrc_url)
        if body and "[" in body:
            return body
    tid = str(track_id or "").strip()
    if not tid:
        return ""
    srv = server if server in METING_SERVERS else "netease"
    for node in NODES:
        body = _fetch(f"{node}?server={srv}&type=lrc&id={urllib.parse.quote(tid)}")
        if body and "[" in body:
            return body
    return ""


def meting_playlist(playlist_id: str, server: str = "netease") -> List[Dict[str, Any]]:
    pid = str(playlist_id or "").strip()
    if not pid:
        return []
    srv = server if server in METING_SERVERS else "netease"
    for node in NODES:
        body = _fetch(f"{node}?server={srv}&type=playlist&id={urllib.parse.quote(pid)}")
        if not body:
            continue
        try:
            data = json.loads(body)
        except Exception:
            continue
        if isinstance(data, list):
            tracks = [_normalize(x, srv) for x in data if isinstance(x, dict)]
            tracks = [t for t in tracks if t["title"]]
            if tracks:
                return tracks
    return []


# ── 统一入口 ────────────────────────────────────────────

def search(keyword: str, server: str = "bilibili",
           limit: int = 20) -> List[Dict[str, Any]]:
    """跨源搜索。server=bilibili 走 B站，其余走 Meting。"""
    srv = server if server in ALL_SERVERS else "bilibili"
    if srv == "bilibili":
        tracks = bili_search(keyword, limit)
        if tracks:
            return tracks
        # B站没结果时回落网易云
        return meting_search(keyword, "netease", limit)
    tracks = meting_search(keyword, srv, limit)
    if tracks:
        return tracks
    if srv != "netease":
        return meting_search(keyword, "netease", limit)
    return []


def stream_url(track: Dict[str, Any]) -> str:
    """按曲目来源取可播地址。"""
    src = str(track.get("source") or "netease")
    if src == "bilibili":
        cid = int(track.get("cid") or 0)
        return bili_audio_url(track.get("id", ""), cid)
    return meting_stream_url(
        track.get("id", ""), src, track.get("url", "")
    )


def lyric(track: Dict[str, Any]) -> str:
    src = str(track.get("source") or "netease")
    if src == "bilibili":
        return ""
    return meting_lyric(track.get("id", ""), src, track.get("lrc", ""))
