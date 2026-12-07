# -*- coding: utf-8 -*-
"""HTTP 与文本工具。

宿主打包环境不保证有 requests/httpx（实测 _internal 里没有），
所以网络一律走标准库 urllib。这里集中处理三件容易出问题的事：

1. 系统代理：本地/内网直连场景代理会导致连接重置，默认显式装空 ProxyHandler。
2. 平台鉴权：网易云、QQ 的公开接口都校验 Referer/UA，缺了返回 HTML 错误页。
3. 可播放性判定：外链地址对不可播曲目返回 HTML 页面而非 404，
   必须看 Content-Type 才能判断，不能只看状态码。
"""

from __future__ import annotations

import gzip
import json
import re
import socket
import urllib.error
import urllib.parse
import urllib.request
import zlib
from typing import Any, Dict, Optional, Tuple

DEFAULT_UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
)

# 全局 opener：空代理 + 系统证书链
_OPENER = urllib.request.build_opener(
    urllib.request.ProxyHandler({}),
)


class HttpError(Exception):
    """网络层失败，message 直接展示给用户。"""


def _decode_body(raw: bytes, headers: Dict[str, str]) -> bytes:
    encoding = (headers.get("Content-Encoding") or "").lower()
    if encoding == "gzip":
        try:
            return gzip.decompress(raw)
        except OSError:
            return raw
    if encoding == "deflate":
        try:
            return zlib.decompress(raw)
        except zlib.error:
            try:
                return zlib.decompress(raw, -zlib.MAX_WBITS)
            except zlib.error:
                return raw
    return raw


def request(
    url: str,
    *,
    headers: Optional[Dict[str, str]] = None,
    timeout: float = 12.0,
    method: str = "GET",
    data: Optional[bytes] = None,
) -> Tuple[int, bytes, Dict[str, str]]:
    """发一次请求，返回 (状态码, 原始字节, 响应头小写化)。

    非 2xx 不抛异常：调用方要按状态码区分「接口拒绝」与「网络不通」。
    """
    hdrs = {"User-Agent": DEFAULT_UA}
    if headers:
        hdrs.update(headers)
    req = urllib.request.Request(url, headers=hdrs, data=data, method=method)
    try:
        with _OPENER.open(req, timeout=timeout) as resp:
            body = _decode_body(resp.read(), {k: v for k, v in resp.headers.items()})
            return resp.status, body, {k.lower(): v for k, v in resp.headers.items()}
    except urllib.error.HTTPError as e:
        # 4xx/5xx 也读 body，平台常在 body 里给错误原因
        try:
            raw = e.read()
        except Exception:  # noqa: BLE001
            raw = b""
        return e.code, raw, {k.lower(): v for k, v in (e.headers or {}).items()}
    except (urllib.error.URLError, socket.timeout, TimeoutError) as e:
        reason = getattr(e, "reason", e)
        raise HttpError(f"网络请求失败：{reason}") from e
    except Exception as e:  # noqa: BLE001
        raise HttpError(f"网络请求失败：{e}") from e


def get_json(
    url: str,
    *,
    headers: Optional[Dict[str, str]] = None,
    timeout: float = 12.0,
) -> Dict[str, Any]:
    """请求并解析 JSON。解析失败时抛出带片段的消息，便于定位反爬页面。

    编码按响应头 charset 识别：QQ 音乐部分接口声明 gb2312，
    直接按 utf-8 解码会得到乱码字符串（json 能解析但内容是垃圾）。
    """
    status, body, resp_headers = request(url, headers=headers, timeout=timeout)
    if status >= 400:
        raise HttpError(f"接口返回 {status}：{body[:120].decode('utf-8', errors='replace')}")
    text = decode_body(body, resp_headers.get("content-type", ""))
    try:
        return json.loads(text)
    except json.JSONDecodeError as e:
        raise HttpError(f"接口返回非 JSON（可能被风控）：{text[:120]}") from e


_CHARSET_RE = re.compile(r"charset=([\w-]+)", re.IGNORECASE)


def decode_body(raw: bytes, content_type: str = "") -> str:
    """按 Content-Type 的 charset 解码，缺省 utf-8，失败回退 gb18030。

    gb18030 是 gb2312/gbk 的超集，用它兜底能覆盖国内平台的旧接口。
    """
    candidates: list[str] = []
    m = _CHARSET_RE.search(content_type or "")
    if m:
        candidates.append(m.group(1))
    candidates.extend(["utf-8", "gb18030"])
    for enc in candidates:
        try:
            return raw.decode(enc)
        except (UnicodeDecodeError, LookupError):
            continue
    return raw.decode("utf-8", errors="replace")


def probe_audio_url(
    url: str,
    *,
    headers: Optional[Dict[str, str]] = None,
    timeout: float = 10.0,
) -> Tuple[bool, str, str]:
    """探测音频地址是否真的可播。

    平台对无版权/需付费曲目返回的是 200 + HTML 提示页，所以必须看
    Content-Type 与首字节。用 Range 只取前 2KB，避免整首下载。

    Returns:
        (可播, 原因, 最终地址)。可播时原因为空串。
    """
    probe_headers = {"Range": "bytes=0-2047"}
    if headers:
        probe_headers.update(headers)
    req = urllib.request.Request(url, headers={"User-Agent": DEFAULT_UA, **probe_headers}, method="GET")
    try:
        with _OPENER.open(req, timeout=timeout) as resp:
            status = int(resp.status)
            body = resp.read(2048)
            resp_headers = {k.lower(): v for k, v in resp.headers.items()}
            final_url = str(resp.geturl() or url)
    except urllib.error.HTTPError as e:
        status = int(e.code)
        try:
            body = e.read(2048)
        except Exception:  # noqa: BLE001
            body = b""
        resp_headers = {k.lower(): v for k, v in (e.headers or {}).items()}
        final_url = str(e.geturl() or url)
    except (urllib.error.URLError, socket.timeout, TimeoutError) as e:
        reason = getattr(e, "reason", e)
        return False, f"网络请求失败：{reason}", url
    except Exception as e:  # noqa: BLE001
        return False, f"网络请求失败：{e}", url

    ctype = (resp_headers.get("content-type") or "").lower()
    if status in (403, 401):
        return False, "需要登录或会员权限", final_url
    if status == 404:
        return False, "音源不存在或已下架", final_url
    if status >= 400:
        return False, f"音源返回 {status}", final_url
    if not ctype.startswith("audio/"):
        if "html" in ctype:
            return False, "无版权或需付费，平台未提供音频流", final_url
        # B 站的 DASH 音轨是 fMP4 封装，Content-Type 是 video/mp4，
        # 但内容只有音轨。按 MIME 一刀切会把 B 站全部判成不可播。
        if ctype.startswith("video/mp4") or ctype.startswith("application/octet-stream"):
            return True, "", final_url
        return False, f"非音频响应（{ctype or '未知类型'}）", final_url
    if len(body) < 512:
        return False, "音频流为空", final_url
    return True, "", final_url


def probe_audio(url: str, *, headers: Optional[Dict[str, str]] = None, timeout: float = 10.0) -> Tuple[bool, str]:
    """探测音频地址是否真的可播，并限制读取量避免下载整首歌。"""
    ok, reason, _ = probe_audio_url(url, headers=headers, timeout=timeout)
    return ok, reason


def resolve_audio_url(url: str, *, headers: Optional[Dict[str, str]] = None, timeout: float = 10.0) -> str:
    """跟随音源 302 并返回最终 CDN 地址。"""
    ok, reason, final_url = probe_audio_url(url, headers=headers, timeout=timeout)
    if not ok:
        raise HttpError(reason)
    return final_url


_LRC_TIME = re.compile(r"\[(\d{1,3}):(\d{1,2})(?:[.:](\d{1,3}))?\]")
_LRC_META = re.compile(r"^\[(ti|ar|al|by|offset|length|re|ve):", re.IGNORECASE)


def parse_lrc(text: str) -> Tuple[list, str]:
    """解析 LRC 文本。

    Returns:
        ([(time_ms, line_text), ...] 按时间升序, 状态)
        状态取值：lrc / plain / instrumental / none
    """
    if not text or not text.strip():
        return [], "none"

    lines = []
    plain_lines = []
    for raw in text.splitlines():
        raw = raw.strip()
        if not raw:
            continue
        if _LRC_META.match(raw):
            continue
        stamps = list(_LRC_TIME.finditer(raw))
        if not stamps:
            plain_lines.append(raw)
            continue
        lyric = _LRC_TIME.sub("", raw).strip()
        for m in stamps:
            minute = int(m.group(1))
            second = int(m.group(2))
            frac = m.group(3) or "0"
            # 毫秒位数不定：2 位是厘秒、3 位是毫秒
            if len(frac) == 1:
                ms = int(frac) * 100
            elif len(frac) == 2:
                ms = int(frac) * 10
            else:
                ms = int(frac[:3])
            lines.append((minute * 60000 + second * 1000 + ms, lyric))

    if lines:
        lines.sort(key=lambda x: x[0])
        # 纯音乐常见形态：只有极少数空行时间戳
        if len(lines) <= 1 and not any(t for _, t in lines):
            return [], "instrumental"
        return lines, "lrc"

    # 没有任何时间戳：可能是纯文本歌词
    if plain_lines:
        joined = "\n".join(plain_lines)
        if "纯音乐" in joined or "instrumental" in joined.lower():
            return [], "instrumental"
        return [], "plain"
    return [], "none"


def format_duration(ms: int) -> str:
    """毫秒转 mm:ss。"""
    if not ms or ms < 0:
        return "0:00"
    total = int(ms // 1000)
    return f"{total // 60}:{total % 60:02d}"


def qs(params: Dict[str, Any]) -> str:
    """构造查询串（跳过 None 值）。"""
    clean = {k: v for k, v in params.items() if v is not None}
    return urllib.parse.urlencode(clean)

def https_url(url: str) -> str:
    """把 http 图片地址升到 https。

    WebEngine 页面是 https/file 上下文，直接加载 http 资源会被
    Chromium 以「invalid referrer」为由取消（混合内容拦截）。
    网易云/QQ 的图片 CDN 都支持 https，升级后即可正常加载。
    """
    if not url:
        return ""
    if url.startswith("http://"):
        return "https://" + url[len("http://"):]
    return url


#: 网易云 CDN 里会返回 403 的节点前缀。这些 host 上的 path 一模一样，
#: 只换 host 就能拿到 200，所以按 host 白名单做原地替换。
#: 实测（2026-12）：m704/m804 的 40 条抽样 0 可用（X-AUTH-MSG: auth failed
#: - origin failed），m701/m702/m801/m802 全部 200。
_NETEASE_BAD_HOSTS = (
    "m704.music.126.net",
    "m804.music.126.net",
)
_NETEASE_GOOD_HOST = "m701.music.126.net"


def fix_netease_cdn_host(url: str) -> str:
    """把网易云失效 CDN 节点换成可用节点，其余 URL 原样返回。

    网易云播放地址接口会返回一批落在 m704/m804 的链接，这些节点对
    所有请求回 403（即使登录态有效、同一 path 换 host 立刻 206）。
    这是节点侧的问题，与账号、Cookie、Referer 都无关。
    """
    if not url:
        return url
    try:
        parsed = urllib.parse.urlsplit(url)
    except ValueError:
        return url
    if parsed.hostname not in _NETEASE_BAD_HOSTS:
        return url
    return urllib.parse.urlunsplit(
        (parsed.scheme, _NETEASE_GOOD_HOST, parsed.path, parsed.query, parsed.fragment)
    )
