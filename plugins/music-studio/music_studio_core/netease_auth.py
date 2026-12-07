# -*- coding: utf-8 -*-
"""网易云扫码登录：二维码取码 → 轮询状态 → 拿到 Cookie → 读账号歌单。

为什么要自己实现：
    网易云没有公开的个人歌单 API 文档，但网页端扫码登录的三步链路
    至今可用（实测 2026-12）：
      1. POST /api/login/qrcode/unikey   取 unikey
      2. POST /api/login/qrcode/client/login?key=…  轮询
         801=等待扫码 / 802=已扫码待确认 / 803=成功（Set-Cookie）
      3. GET  /api/user/playlist?uid=…   账号歌单
         GET  /api/song/like?uid=…       喜欢的音乐 id 列表
    登录态就是 Cookie（MUSIC_U 等），与手动填 Cookie 等价。

设计约束：
    - 只用标准库，不引入二维码库：二维码位图由前端画（页面里已有 Canvas），
      Python 只负责给出 `https://music.163.com/login?codekey=<unikey>`。
    - Cookie 落盘到插件数据目录的 auth.json，不进 config_schema
      （配置项会被写进宿主设置、也更容易被截图/日志带出来）。
    - 所有方法同步阻塞，由桥放进线程池调用。
"""

from __future__ import annotations

import json
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from http.cookies import SimpleCookie
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from loguru import logger

BASE = "https://music.163.com"
UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
)

#: 轮询状态码
WAITING = 801
SCANNED = 802
SUCCESS = 803
EXPIRED = 800

#: Cookie 里真正代表登录态的键
AUTH_KEYS = ("MUSIC_U", "__csrf", "MUSIC_A_T", "MUSIC_R_T")


def _opener() -> urllib.request.OpenerDirector:
    """不走系统代理：本机开了代理时访问网易云会 502。"""
    return urllib.request.build_opener(urllib.request.ProxyHandler({}))


def _auth_path() -> Path:
    """登录态文件路径（绝对路径）。

    resolve 只为拿到稳定路径；基准目录交给 `_data_root()` 决定，
    这里不改写——宿主自己按 cwd 解析 `.drifox`，插件必须与宿主一致，
    否则会读写到另一个目录（表现为「登录成功了但界面永远未登录」）。
    """
    try:
        from .store import _data_root

        root = _data_root()
    except Exception:  # noqa: BLE001
        root = Path.home() / ".drifox" / "plugin_data" / "music-studio"
    try:
        root = root.expanduser().resolve()
    except Exception:  # noqa: BLE001
        pass
    try:
        root.mkdir(parents=True, exist_ok=True)
    except Exception:  # noqa: BLE001
        pass
    return root / "auth.json"


class NeteaseAuth:
    """扫码登录与会话管理。"""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._cookie = ""
        self._uid = ""
        self._nickname = ""
        self._load()

    # ── 持久化 ────────────────────────────────────────────
    def _load(self) -> None:
        path = _auth_path()
        if not path.exists():
            return
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            return
        self._cookie = str(data.get("cookie") or "")
        self._uid = str(data.get("uid") or "")
        self._nickname = str(data.get("nickname") or "")

    def _save(self) -> None:
        path = _auth_path()
        payload = {"cookie": self._cookie, "uid": self._uid, "nickname": self._nickname}
        try:
            tmp = path.with_suffix(".tmp")
            tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
            tmp.replace(path)
        except Exception as e:  # noqa: BLE001
            logger.warning(f"[music-studio] 保存登录态失败: {e}")

    # ── 状态 ──────────────────────────────────────────────
    @property
    def cookie(self) -> str:
        with self._lock:
            return self._cookie

    @property
    def uid(self) -> str:
        with self._lock:
            return self._uid

    def status(self) -> Dict[str, Any]:
        """给前端展示：是否已登录 + 昵称 + uid。"""
        with self._lock:
            logged = bool(self._cookie)
            return {
                "logged_in": logged,
                "uid": self._uid,
                "nickname": self._nickname,
            }

    def set_cookie(self, cookie: str, uid: str = "", nickname: str = "") -> Dict[str, Any]:
        """直接写入登录态 Cookie（网页登录窗拿到的整串）。"""
        cookie = (cookie or "").strip()
        if not cookie:
            return {"ok": False, "error": "没有可用的 Cookie"}
        if not any(f"{k}=" in cookie for k in AUTH_KEYS):
            return {"ok": False, "error": "Cookie 里没有登录态（MUSIC_U）"}
        with self._lock:
            self._cookie = cookie
            if uid:
                self._uid = str(uid)
            if nickname:
                self._nickname = str(nickname)
        profile = self._fetch_profile()
        with self._lock:
            if profile.get("uid"):
                self._uid = str(profile["uid"])
            if profile.get("nickname"):
                self._nickname = str(profile["nickname"])
        self._save()
        logger.info(f"[music-studio] 已保存登录态 uid={self._uid or '?'}")
        return {"ok": True, "uid": self._uid, "nickname": self._nickname}

    def logout(self) -> None:
        with self._lock:
            self._cookie = ""
            self._uid = ""
            self._nickname = ""
        self._save()

    def _apply_cookie_header(self, set_cookie_headers: List[str]) -> str:
        """把响应的 Set-Cookie 合并成 Cookie 头，只保留登录相关键。"""
        jar: Dict[str, str] = {}
        for raw in set_cookie_headers or []:
            try:
                jar_cookie = SimpleCookie()
                jar_cookie.load(raw)
            except Exception:  # noqa: BLE001
                continue
            for key, morsel in jar_cookie.items():
                if morsel.value:
                    jar[key] = morsel.value
        # 保留原有非登录键（如 NMTID），避免影响风控
        for pair in (self._cookie or "").split(";"):
            pair = pair.strip()
            if not pair or "=" not in pair:
                continue
            key, value = pair.split("=", 1)
            if key in AUTH_KEYS and key in jar:
                continue
            jar.setdefault(key, value)
        if not any(k in jar for k in AUTH_KEYS):
            return ""
        return "; ".join(f"{k}={v}" for k, v in jar.items())

    # ── 扫码流程 ──────────────────────────────────────────
    def create_qr(self) -> Dict[str, Any]:
        """申请一个登录二维码 key。"""
        opener = _opener()
        body = urllib.parse.urlencode({"type": 1}).encode()
        req = urllib.request.Request(
            f"{BASE}/api/login/qrcode/unikey",
            data=body,
            headers={
                "User-Agent": UA,
                "Referer": "https://music.163.com/",
                "Content-Type": "application/x-www-form-urlencoded",
            },
        )
        try:
            with opener.open(req, timeout=15) as resp:
                data = json.loads(resp.read().decode("utf-8", "replace"))
        except Exception as e:  # noqa: BLE001
            return {"ok": False, "error": f"申请二维码失败：{e}"}
        key = str(data.get("unikey") or "")
        if not key:
            logger.warning(f"[music-studio] 申请二维码失败，响应: {str(data)[:200]}")
            return {"ok": False, "error": "申请二维码失败：响应里没有 unikey"}
        logger.info(f"[music-studio] 已申请登录二维码 key={key}")
        url = f"https://music.163.com/login?codekey={urllib.parse.quote(key)}"
        # 本地画码：不把登录链接送去第三方图片服务
        svg = ""
        try:
            from . import qrcode_min

            svg = qrcode_min.to_svg(qrcode_min.encode(url, "M"), 180)
        except Exception as e:  # noqa: BLE001
            logger.warning(f"[music-studio] 生成登录二维码失败: {e}")
        return {"ok": True, "key": key, "url": url, "svg": svg}

    def poll_qr(self, key: str) -> Dict[str, Any]:
        """轮询一次扫码状态。返回 {state, message, ...}。

        state: waiting / scanned / ok / expired / error
        """
        if not key:
            return {"ok": False, "state": "error", "message": "缺少二维码 key"}
        opener = _opener()
        body = urllib.parse.urlencode({"key": key, "type": 1}).encode()
        req = urllib.request.Request(
            f"{BASE}/api/login/qrcode/client/login",
            data=body,
            headers={
                "User-Agent": UA,
                "Referer": "https://music.163.com/",
                "Content-Type": "application/x-www-form-urlencoded",
            },
        )
        try:
            with opener.open(req, timeout=15) as resp:
                data = json.loads(resp.read().decode("utf-8", "replace"))
                set_cookies = resp.headers.get_all("Set-Cookie") or []
        except Exception as e:  # noqa: BLE001
            return {"ok": False, "state": "error", "message": f"查询扫码状态失败：{e}"}

        code = int(data.get("code") or 0)
        if code != getattr(self, "_last_poll_code", None):
            self._last_poll_code = code
            logger.info(f"[music-studio] 扫码状态 code={code} msg={data.get('message') or ''}")
        if code == WAITING:
            return {"ok": True, "state": "waiting", "message": "等待扫码"}
        if code == SCANNED:
            return {"ok": True, "state": "scanned", "message": "已扫码，请在手机上确认"}
        if code == EXPIRED or code < 0:
            return {"ok": True, "state": "expired", "message": "二维码已过期，请刷新"}
        if code != SUCCESS:
            return {
                "ok": True,
                "state": "error",
                "message": str(data.get("message") or f"登录失败（{code}）"),
            }

        cookie = self._apply_cookie_header(set_cookies)
        if not cookie:
            logger.warning(
                f"[music-studio] 登录成功但 Cookie 里没有登录态键，"
                f"收到 {len(set_cookies or [])} 个 Set-Cookie"
            )
            return {"ok": False, "state": "error", "message": "登录成功但没有拿到 Cookie"}
        logger.info(
            f"[music-studio] 已取得登录态，Cookie 键: "
            f"{[p.split('=')[0] for p in cookie.split(';') if '=' in p]}"
        )

        with self._lock:
            self._cookie = cookie
        profile = self._fetch_profile()
        with self._lock:
            self._uid = str(profile.get("uid") or "")
            self._nickname = str(profile.get("nickname") or "")
        self._save()
        logger.info(f"[music-studio] 网易云登录成功 uid={self._uid or '?'}")
        return {
            "ok": True,
            "state": "ok",
            "message": "登录成功",
            "uid": self._uid,
            "nickname": self._nickname,
        }

    # ── 账号数据 ──────────────────────────────────────────
    def _get(self, path: str, params: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        url = f"{BASE}{path}"
        if params:
            url = f"{url}?{urllib.parse.urlencode(params)}"
        headers = {"User-Agent": UA, "Referer": "https://music.163.com/"}
        cookie = self.cookie
        if cookie:
            headers["Cookie"] = cookie
        req = urllib.request.Request(url, headers=headers)
        with _opener().open(req, timeout=20) as resp:
            return json.loads(resp.read().decode("utf-8", "replace"))

    def _fetch_profile(self) -> Dict[str, Any]:
        """取当前账号 uid 与昵称。

        两个接口都试：nuser/account/get 与 user/account/get 在不同登录方式
        下可用性不一致（实测扫码登录只有其中一路稳定返回 profile）。
        uid 拿不到会让后续「读歌单」直接失败，所以这里必须容错到位。
        """
        for path in ("/api/nuser/account/get", "/api/user/account/get"):
            try:
                data = self._get(path)
            except Exception:  # noqa: BLE001
                continue
            profile = data.get("profile") or data.get("account") or {}
            if isinstance(profile, dict) and profile:
                uid = profile.get("userId") or profile.get("id") or ""
                if uid:
                    return {
                        "uid": str(uid),
                        "nickname": str(profile.get("nickname") or profile.get("userName") or ""),
                    }
        logger.warning("[music-studio] 未能从账号接口取到 uid")
        self._last_poll_code = None  # 允许下次状态变化重新打日志
        return {}

    def _ensure_uid(self) -> str:
        """uid 缺失时补取一次（登录成功但 profile 接口瞬时失败时兜底）。"""
        uid = self.uid
        if uid:
            return uid
        profile = self._fetch_profile()
        uid = str(profile.get("uid") or "")
        if uid:
            with self._lock:
                self._uid = uid
                self._nickname = str(profile.get("nickname") or self._nickname)
            self._save()
        return uid

    def fetch_playlists(self) -> Tuple[bool, Any]:
        """账号歌单列表（含「我喜欢的音乐」）。"""
        if not self.cookie:
            return False, "尚未登录"
        uid = self._ensure_uid()
        if not uid:
            return False, "登录态有效但取不到账号信息，请重新登录"
        try:
            data = self._get("/api/user/playlist", {"uid": uid, "limit": 1000, "offset": 0})
        except Exception as e:  # noqa: BLE001
            return False, f"取歌单失败：{e}"
        raw = data.get("playlist") or []
        items = []
        for pl in raw:
            if not isinstance(pl, dict):
                continue
            items.append(
                {
                    "id": str(pl.get("id", "")),
                    "provider": "netease",
                    "name": str(pl.get("name", "")),
                    "cover": str(pl.get("coverImgUrl", "")),
                    "track_count": int(pl.get("trackCount") or 0),
                    "creator": str((pl.get("creator") or {}).get("nickname", "")),
                    "description": str(pl.get("description") or ""),
                    "subscribed": bool(pl.get("subscribed")),
                }
            )
        return True, items

    def fetch_liked_ids(self) -> Tuple[bool, Any]:
        """「我喜欢的音乐」曲目 id 列表。

        /api/song/like 对多数账号返回空 ids（实测 uid=343464700 返回 0 条，
        但歌单里明明有 799 首）。真正可靠的是账号自带的「喜欢的音乐」
        歌单（subscribed=False 且 name 以「喜欢的音乐」结尾），
        从里面读 trackIds。两路都试，谁有数据用谁。
        """
        if not self.cookie:
            return False, "尚未登录"
        uid = self._ensure_uid()
        if not uid:
            return False, "登录态有效但取不到账号信息，请重新登录"

        # 1) 先走接口（部分账号可用）
        try:
            data = self._get("/api/song/like", {"uid": uid})
            ids = [str(i) for i in (data.get("ids") or []) if i]
            if ids:
                return True, ids
        except Exception as e:  # noqa: BLE001
            logger.info(f"[music-studio] song/like 不可用，改用歌单: {e}")

        # 2) 回退到「喜欢的音乐」歌单
        ok, playlists = self.fetch_playlists()
        if not ok or not isinstance(playlists, list):
            return False, str(playlists)
        target = None
        for pl in playlists:
            name = str(pl.get("name") or "")
            if name.endswith("喜欢的音乐") and not pl.get("subscribed"):
                target = pl
                break
        if target is None:
            return True, []
        try:
            detail = self._get("/api/playlist/detail", {"id": str(target["id"])})
            # 注意字段是 result 不是 playlist（后者恒为空）
            result = detail.get("result") or {}
            tracks = result.get("tracks") or []
            ids = [str(t.get("id")) for t in tracks if isinstance(t, dict) and t.get("id")]
            logger.info(f"[music-studio] 从「{target['name']}」读到 {len(ids)} 首")
            return True, ids
        except Exception as e:  # noqa: BLE001
            return False, f"读取喜欢的音乐失败：{e}"
