# -*- coding: utf-8 -*-
"""QWebChannel 桥：JS 侧唯一可调用的宿主接口。

设计要点：
1. **所有方法都是同步的**，但内部把阻塞工作（网络）丢到线程池，
   通过异步回调把结果送回 JS。JS 侧统一用 Promise 包装。
2. 每个方法返回 request id，JS 侧按 id 匹配 Promise resolve。
   这样多个并发请求不会串结果。
3. 播放本身在 JS 侧用 HTML5 Audio 完成，Python 不管音频，
   只负责「给出可播地址」与「记录状态」。
"""

from __future__ import annotations

import json
import threading
import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Callable, Dict, List, Optional

from PyQt5.QtCore import QObject, QTimer, QUrl, pyqtSignal, pyqtSlot
from loguru import logger

# 宿主把 ui/ 当顶层包加载， 会越界（attempted relative import beyond
# top-level package）。与 terminal 插件同做法：把插件根目录挂进 sys.path，
# 用唯一顶层包名 music_studio_core 做绝对导入。
import sys as _sys
from pathlib import Path as _Path

_PLUGIN_ROOT = str(_Path(__file__).resolve().parents[1])
if _PLUGIN_ROOT not in _sys.path:
    _sys.path.insert(0, _PLUGIN_ROOT)

from music_studio_core.net import fix_netease_cdn_host, https_url
from music_studio_core.providers import ProviderRegistry
from music_studio_core.store import Store
from music_studio_core.netease_auth import NeteaseAuth
from music_studio_core.stream_proxy import get_proxy, shutdown_proxy
from .audio import AudioEngine

#: 预检可播放性的并发上限。实测 8 并发对 24 首约 6.6s，
#: 再高会触发平台限流（16 并发反而更慢）。
PRECHECK_WORKERS = 8

#: 构建标记（改动取流/缓存逻辑时更新，便于确认宿主加载了新代码）
BUILD_TAG = "2026-12-07.2125-ats-fix"


class MusicBridge(QObject):
    """暴露给 JS 的桥对象（window.qt.music）。"""

    #: 异步结果回传：JS 侧注册 onResult 监听
    resultReady = pyqtSignal(str, str)
    #: 主程序主题变化时通知前端
    themeChanged = pyqtSignal(str)
    #: 音频状态推送（JSON 字符串）：position/duration/state/finished/error
    audioEvent = pyqtSignal(str)

    def __init__(self, config: Dict[str, Any], parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self._config = dict(config or {})
        self._store = Store()
        # 网易云登录：登录态是账号级 Cookie，存 auth.json
        self._login_dialog = None
        self._login_card = None
        self._login_timer = None
        self._auth = NeteaseAuth()
        self._apply_auth_cookie()
        self._registry = ProviderRegistry(self._config)
        self._pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="music-api")
        self._precheck_pool = ThreadPoolExecutor(
            max_workers=max(1, int(self._config.get("precheck_workers") or PRECHECK_WORKERS)),
            thread_name_prefix="music-precheck",
        )
        self._closed = False
        self._lock = threading.Lock()
        self._seq = 0
        # 播放地址在同一会话内短缓存，避免上一首/下一首反复探测公共节点。
        self._stream_cache: Dict[str, tuple[float, Dict[str, Any]]] = {}
        self._stream_cache_ttl = 300.0
        # 音频后端：QMediaPlayer（WebEngine 的 HTML5 Audio 在打包宿主里不出声）
        self._audio = AudioEngine(self)
        # 本地流代理：修正上游 MIME，让 AVFoundation 能认 B 站音频
        self._proxy = get_proxy()
        self._audio.positionChanged.connect(self._on_audio_position)
        self._audio.stateChanged.connect(self._on_audio_state)
        self._audio.finished.connect(self._on_audio_finished)
        self._audio.errorOccurred.connect(self._on_audio_error)
        self._audio.set_volume(int(self._config.get("volume") or 70))

    # ── 音频事件 → JS ─────────────────────────────────────
    def _emit_audio(self, payload: Dict[str, Any]) -> None:
        if self._closed:
            return
        try:
            self.audioEvent.emit(json.dumps(payload, ensure_ascii=False))
        except RuntimeError:
            with self._lock:
                self._closed = True

    def _on_audio_position(self, pos: int, dur: int) -> None:
        self._emit_audio({"type": "position", "position": pos, "duration": dur})

    def _on_audio_state(self, state: str) -> None:
        self._emit_audio({"type": "state", "state": state})

    def _on_audio_finished(self) -> None:
        self._emit_audio({"type": "finished"})

    def _on_audio_error(self, message: str) -> None:
        self._emit_audio({"type": "error", "message": message})

    # ── 网易云登录 ────────────────────────────────────────
    def _apply_auth_cookie(self) -> None:
        """把登录态 Cookie 注入配置，供 provider 工厂读取。"""
        cookie = self._auth.cookie
        if cookie:
            self._config["netease_session_cookie"] = cookie

    def _reload_registry(self) -> None:
        """登录态变化后重建 provider，让新 Cookie 立即生效。"""
        self._apply_auth_cookie()
        try:
            self._registry.update_config(self._config)
        except Exception:  # noqa: BLE001
            pass

    @pyqtSlot(result=str)
    def netease_status(self) -> str:
        data = self._auth.status()
        data["ok"] = True
        return json.dumps(data, ensure_ascii=False)

    @pyqtSlot(result=str)
    def netease_qr_create(self) -> str:
        """申请登录二维码。

        必须走线程池：这是同步网络请求，直接在 GUI 线程里跑会把整个界面
        卡住；而前端每 2 秒轮询一次，卡顿会叠加成「扫码后没反应」。
        桥方法统一返回 request id，结果经 resultReady 回传。
        """
        rid = self._next_id()
        self._run_async(rid, lambda: self._auth.create_qr())
        return rid

    @pyqtSlot(str, result=str)
    def netease_qr_poll(self, key: str) -> str:
        """轮询扫码状态（同样走线程池）。"""
        rid = self._next_id()

        def work() -> Dict[str, Any]:
            result = self._auth.poll_qr(key)
            if result.get("state") == "ok":
                # 登录成功：重建 provider，让新 Cookie 立刻生效
                self._reload_registry()
            result.setdefault("ok", False)
            return result

        self._run_async(rid, work)
        return rid

    @pyqtSlot(result=str)
    def netease_login_window(self) -> str:
        """用主程序内置浏览器打开网易云登录页（异步，结果经 resultReady 回传）。

        登录页开在 system-browser 插件的工作台标签里（内置浏览器），
        登录态写进它的持久 profile；本插件轮询该页 getCookies，拿到
        MUSIC_U 即完成登录。内置浏览器不可用时回退到自带弹窗。

        为什么不能用模态 exec_()：
            exec_() 在 GUI 线程里开嵌套事件循环，QWebChannel 把本方法
            的返回值送回 JS 依赖主循环，嵌套期间可能送不出去，JS 侧
            就永远等不到，表现为「点登录没反应」。
            这里立即返回 request id，登录完成时再回传结果。
        """
        rid = self._next_id()

        def save_session(cookie: str) -> Dict[str, Any]:
            result = self._auth.set_cookie(cookie)
            if not result.get("ok"):
                raise ValueError(result.get("error") or "登录失败")
            self._reload_registry()
            return {"uid": result.get("uid", ""), "nickname": result.get("nickname", "")}

        def show_login() -> None:
            if self._closed:
                return
            if self._login_card is not None or self._login_timer is not None:
                self._emit(rid, {"ok": False, "error": "登录窗口已打开"})
                return
            if self._start_browser_login(rid, save_session):
                return
            self._open_login_dialog(rid, save_session)

        # 先返回请求编号，再开窗。创建失败也能回到发起登录的页面。
        QTimer.singleShot(0, show_login)
        return rid

    def _open_login_dialog(self, rid: str, save_session) -> None:
        """自带弹窗回退路径（内置浏览器不可用时）。"""
        try:
            from PyQt5.QtWidgets import QApplication
            from .login_window import open_login_window

            if self._login_dialog is not None:
                self._login_dialog.raise_()
                self._emit(rid, {"ok": False, "error": "登录窗口已打开"})
                return

            def done(cookie: str) -> None:
                self._login_dialog = None
                if not cookie:
                    self._emit(rid, {"ok": False, "error": "已取消"})
                    return
                # set_cookie 会联网取账号资料，必须让 GUI 线程先处理关窗与重绘。
                self._run_async(rid, lambda: save_session(cookie))

            self._login_dialog = open_login_window(QApplication.activeWindow(), done)
        except Exception as e:  # noqa: BLE001
            logger.warning(f"[music-studio] 打开登录窗失败: {e}")
            self._emit(rid, {"ok": False, "error": f"无法打开网易云登录窗口：{e}"})

    def _start_browser_login(self, rid: str, save_session) -> bool:
        """在内置浏览器新标签打开登录页并轮询 cookie；不可用返回 False。

        直接调 system-browser 插件的 open_browser_tab：与侧栏「浏览器」
        开的是同一种工作台页签（同一持久 profile），不依赖外链拦截开关。
        """
        module = _sys.modules.get("ui_plugin_system_browser.browser_window")
        open_tab = getattr(module, "open_browser_tab", None)
        if not callable(open_tab):
            return False
        from .login_window import _POLL_INTERVAL_MS, LOGIN_URL, _cookie_text, merge_login_cookies

        try:
            card = open_tab(LOGIN_URL)
        except Exception as e:  # noqa: BLE001
            logger.warning(f"[music-studio] 内置浏览器打开登录页失败: {e}")
            return False
        if card is None:
            return False

        cookies: Dict[str, str] = {}
        #: pending_since：上一次 getCookies 的发出时刻（0 表示没有在途请求）。
        #: 回调丢失时 5 秒后允许重发，避免轮询永久卡死。
        state = {"done": False, "pending_since": 0.0}

        def card_view():
            try:
                getter = getattr(card, "_current_view", None)
                view = getter() if callable(getter) else getattr(card, "_view", None)
                if view is not None:
                    return view
            except Exception:  # noqa: BLE001
                pass
            return None

        def close_card() -> None:
            try:
                closer = getattr(card, "_close_card", None)
                if callable(closer):
                    closer()
            except Exception as e:  # noqa: BLE001
                logger.info(f"[music-studio] 关闭登录浏览器标签失败: {e}")

        poll = QTimer(self)
        poll.setInterval(_POLL_INTERVAL_MS)

        def finish(payload: Dict[str, Any], cookie: str = "") -> None:
            if state["done"]:
                return
            state["done"] = True
            poll.stop()
            poll.deleteLater()
            if self._login_timer is poll:
                self._login_timer = None
            if self._login_card is card:
                self._login_card = None
            if cookie:
                self._run_async(rid, lambda: save_session(cookie))
            else:
                self._emit(rid, payload)

        def collect(items) -> None:  # noqa: ANN001
            state["pending_since"] = 0.0
            if state["done"] or not items:
                return
            if merge_login_cookies(cookies, items):
                logger.info(f"[music-studio] 内置浏览器登录成功，Cookie 键: {list(cookies.keys())}")
                finish({}, cookie=_cookie_text(cookies))
                close_card()

        def tick() -> None:
            if state["done"]:
                return
            if self._closed:
                finish({"ok": False, "error": "插件已关闭"})
                return
            view = card_view()
            if view is None:
                # 页签关闭后卡片会被 deleteLater，destroyed 信号兜底取消
                return
            now = time.monotonic()
            if state["pending_since"] and now - state["pending_since"] < 5.0:
                return
            target = view.url()
            if not target.isValid() or target.scheme() not in ("http", "https"):
                target = QUrl(LOGIN_URL)
            state["pending_since"] = now
            try:
                view.page().getCookies(target, collect)
            except Exception as e:  # noqa: BLE001
                state["pending_since"] = 0.0
                logger.warning(f"[music-studio] 读取内置浏览器 cookie 失败: {e}")

        def on_destroyed(*_args) -> None:
            finish({"ok": False, "error": "已取消"})

        poll.timeout.connect(tick)
        card.destroyed.connect(on_destroyed)
        self._login_card = card
        self._login_timer = poll
        poll.start()
        return True

    @pyqtSlot(result=str)
    def netease_logout(self) -> str:
        self._auth.logout()
        self._config.pop("netease_session_cookie", None)
        self._reload_registry()
        # 只清 auth.json 不够：登录窗把 MUSIC_U 存在 Chromium profile 的
        # Cookies 库里。不清掉的话用户再点「登录网易云」，页面一打开就是
        # 已登录状态，表现为「退出后一点又直接登上了」。
        try:
            from .login_window import clear_profile

            clear_profile()
        except Exception as e:  # noqa: BLE001
            logger.warning(f"[music-studio] 清理登录 profile 失败: {e}")
        # 内置浏览器用持久 profile：不清掉网易云 cookie 的话，再点登录
        # 会直接以已登录状态自动登回去。
        self._clear_browser_login_cookies()
        return json.dumps({"ok": True}, ensure_ascii=False)

    def _browser_module(self):
        return _sys.modules.get("ui_plugin_system_browser.browser_window")

    def _clear_browser_cookies_via_cards(self) -> bool:
        """通过打开的内置浏览器页签清站点数据；找到页签返回 True。"""
        module = self._browser_module()
        cards_fn = getattr(module, "browser_cards", None)
        if not callable(cards_fn):
            return False
        try:
            cards = list(cards_fn() or [])
        except Exception:  # noqa: BLE001
            return False
        cleared = False
        for card in cards:
            try:
                getter = getattr(card, "_current_view", None)
                view = getter() if callable(getter) else getattr(card, "_view", None)
            except Exception:  # noqa: BLE001
                view = None
            if view is None:
                continue
            cleared = True

            def on_sites(items, _view=view):
                for item in items or []:
                    name = str((item or {}).get("name") or "")
                    if "163.com" in name.lower():
                        try:
                            _view.page().clearSiteData(name)
                        except Exception:  # noqa: BLE001
                            pass

            try:
                view.page().siteData(on_sites)
            except Exception:  # noqa: BLE001
                pass
        return cleared

    def _browser_cookie_jar_path(self):
        from music_studio_core.store import _data_root

        return _data_root().parent.parent / "cache" / "system-browser" / "profile" / "cookie_jar.json"

    def _purge_browser_cookie_jar(self) -> None:
        """没有打开的浏览器页签时，直接删 cookie_jar.json 里的网易云条目。

        该文件只在 Servo 宿主退出时写入，所以只在确认宿主空闲退出后调用。
        """
        path = self._browser_cookie_jar_path()
        if not path.exists():
            return
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            cookies_map = data.get("cookies_map")
            if not isinstance(cookies_map, dict):
                return
            removed = [host for host in list(cookies_map) if "163.com" in str(host).lower()]
            if not removed:
                return
            for host in removed:
                cookies_map.pop(host, None)
            tmp = path.with_suffix(".tmp")
            tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
            tmp.replace(path)
            logger.info(f"[music-studio] 已清理内置浏览器网易云 cookie: {removed}")
        except Exception as e:  # noqa: BLE001
            logger.warning(f"[music-studio] 清理内置浏览器 cookie 文件失败: {e}")

    def _clear_browser_login_cookies(self) -> None:
        """退出登录时清内置浏览器里的网易云登录态。"""
        if self._clear_browser_cookies_via_cards():
            return
        # 无打开的页签：宿主可能还在 5 秒空闲复用窗口内，先清一次，
        # 6 秒后（宿主已退出）再确认补一次，避免退出时又写回旧 jar。
        self._purge_browser_cookie_jar()
        QTimer.singleShot(6000, self._retry_clear_browser_login_cookies)

    def _retry_clear_browser_login_cookies(self) -> None:
        if self._closed or self._auth.cookie or self._login_card is not None:
            return
        if self._clear_browser_cookies_via_cards():
            return
        self._purge_browser_cookie_jar()

    @pyqtSlot(result=str)
    def netease_account_playlists(self) -> str:
        """账号歌单列表（需登录）。"""
        rid = self._next_id()
        self._run_async(rid, lambda: self._netease_playlists_payload())
        return rid

    def _netease_playlists_payload(self) -> Dict[str, Any]:
        ok, data = self._auth.fetch_playlists()
        if not ok:
            logger.info(f"[music-studio] 读账号歌单失败: {data}")
            return {"status": "error", "message": str(data)}
        count = len(data) if isinstance(data, list) else 0
        logger.info(f"[music-studio] 读到账号歌单 {count} 个")
        return {"status": "ok", "data": data, "message": ""}

    @pyqtSlot(result=str)
    def netease_account_liked(self) -> str:
        """我的喜欢：拉 id 列表再批量补详情，返回完整曲目。"""
        rid = self._next_id()
        self._run_async(rid, lambda: self._netease_liked_payload())
        return rid

    def _netease_liked_payload(self) -> Dict[str, Any]:
        ok, data = self._auth.fetch_liked_ids()
        if not ok:
            logger.info(f"[music-studio] 读我喜欢失败: {data}")
            return {"status": "error", "message": str(data)}
        ids: List[str] = list(data or [])
        if not ids:
            return {"status": "empty", "message": "还没有喜欢的音乐"}
        provider = self._registry.get("netease")
        tracks: List[Dict[str, Any]] = []
        # v3/song/detail 一次能补几十首，分批避免 URL 过长
        for i in range(0, len(ids), 50):
            chunk = ids[i : i + 50]
            try:
                result = provider.get_tracks_detail(chunk) if hasattr(provider, "get_tracks_detail") else None
            except Exception:  # noqa: BLE001
                result = None
            if result is None:
                continue
            if getattr(result, "status", "") == "ok":
                tracks.extend(result.data or [])
        if not tracks:
            return {"status": "empty", "message": "喜欢的音乐详情拉取失败"}
        return {"status": "ok", "data": tracks, "message": ""}

    # ── 播放控制（JS 调用） ────────────────────────────────
    @pyqtSlot(str, int, result=str)
    def audio_play(self, url: str, start_ms: int = 0) -> str:
        """加载并播放音源地址。"""
        return self.audio_play_with_headers(url, "{}", start_ms)

    @pyqtSlot(str, str, int, result=str)
    def audio_play_with_headers(self, url: str, headers_json: str = "{}", start_ms: int = 0) -> str:
        """加载并播放音源地址，同时附加平台所需请求头。"""
        try:
            try:
                headers = json.loads(headers_json or "{}")
            except (TypeError, ValueError):
                headers = {}
            if not isinstance(headers, dict):
                headers = {}
            self._audio.play_url(url, headers=headers, start_ms=int(start_ms or 0))
            return json.dumps({"ok": True}, ensure_ascii=False)
        except Exception as e:  # noqa: BLE001
            logger.warning(f"[music-studio] audio_play 失败: {e}")
            return json.dumps({"ok": False, "error": str(e)}, ensure_ascii=False)

    @pyqtSlot(result=str)
    def audio_resume(self) -> str:
        self._audio.resume()
        return json.dumps({"ok": True}, ensure_ascii=False)

    @pyqtSlot(result=str)
    def audio_pause(self) -> str:
        self._audio.pause()
        return json.dumps({"ok": True}, ensure_ascii=False)

    @pyqtSlot(result=str)
    def audio_stop(self) -> str:
        self._audio.stop()
        return json.dumps({"ok": True}, ensure_ascii=False)

    @pyqtSlot(int, result=str)
    def audio_seek(self, ms: int) -> str:
        self._audio.seek(int(ms))
        return json.dumps({"ok": True}, ensure_ascii=False)

    @pyqtSlot(int, result=str)
    def audio_set_volume(self, volume: int) -> str:
        """volume: 0~100。"""
        self._audio.set_volume(int(volume))
        return json.dumps({"ok": True, "volume": self._audio.volume}, ensure_ascii=False)

    @pyqtSlot(bool, result=str)
    def audio_set_muted(self, muted: bool) -> str:
        self._audio.set_muted(bool(muted))
        return json.dumps({"ok": True, "muted": self._audio.muted}, ensure_ascii=False)

    def audio_is_playing(self) -> bool:
        """给卡片按后台播放开关决定是否暂停用，不走 JSON。"""
        try:
            return self._audio.is_playing()
        except Exception:  # noqa: BLE001
            return False

    @pyqtSlot(result=str)
    def audio_status(self) -> str:
        """当前播放状态快照（前端初始化时对齐用）。"""
        return json.dumps(
            {
                "ok": True,
                "data": {
                    "position": self._audio.position(),
                    "duration": self._audio.duration(),
                    "volume": self._audio.volume,
                    "muted": self._audio.muted,
                    "playing": self._audio.is_playing(),
                },
            },
            ensure_ascii=False,
        )

    # ── 生命周期 ──────────────────────────────────────────
    def shutdown(self) -> None:
        """关闭时调用：取消排队任务，拒绝新请求。"""
        with self._lock:
            self._closed = True
        if self._login_dialog is not None:
            self._login_dialog.reject()
        if self._login_timer is not None:
            try:
                self._login_timer.stop()
                self._login_timer.deleteLater()
            except Exception:  # noqa: BLE001
                pass
            self._login_timer = None
        self._login_card = None
        try:
            self._audio.shutdown()
        except Exception:  # noqa: BLE001
            pass
        # 代理是模块级单例，插件卸载时一并停掉，避免端口与线程残留
        try:
            shutdown_proxy()
        except Exception:  # noqa: BLE001
            pass
        for pool in (self._pool, self._precheck_pool):
            try:
                pool.shutdown(wait=False, cancel_futures=True)
            except TypeError:
                # Python < 3.9 没有 cancel_futures
                pool.shutdown(wait=False)
            except Exception:  # noqa: BLE001
                pass

    # ── 异步执行框架 ──────────────────────────────────────
    def _next_id(self) -> str:
        with self._lock:
            self._seq += 1
            return f"r{self._seq}"

    def _emit(self, request_id: str, payload: Dict[str, Any]) -> None:
        """把结果序列化后发给 JS。已关闭则丢弃（避免回调到已销毁的页面）。

        注意：插件卸载 / 卡片销毁时 C++ 侧的 QObject 可能先被删除，
        此时 emit 会抛 RuntimeError（wrapped C/C++ object has been deleted）。
        这属于正常竞态，静默丢弃即可，不要当异常上报。
        """
        if self._closed:
            return
        try:
            self.resultReady.emit(request_id, json.dumps(payload, ensure_ascii=False))
        except RuntimeError:
            with self._lock:
                self._closed = True
        except Exception:  # noqa: BLE001
            logger.warning(f"[music-studio] 回传结果失败: {traceback.format_exc()}")

    def _run_async(self, request_id: str, fn: Callable[[], Any], *, pool=None) -> None:
        """在线程池跑 fn，结果经 resultReady 回传。

        fn 返回值会被包成 {ok: True, data: ...}；抛异常则 {ok: False, error: msg}。
        """
        target_pool = pool or self._pool

        def work() -> None:
            try:
                data = fn()
                self._emit(request_id, {"ok": True, "data": data})
            except Exception as e:  # noqa: BLE001
                logger.warning(f"[music-studio] 请求 {request_id} 失败: {e}")
                self._emit(request_id, {"ok": False, "error": str(e)})

        try:
            target_pool.submit(work)
        except RuntimeError:
            # 池已关闭
            self._emit(request_id, {"ok": False, "error": "插件已关闭"})

    # ── 初始化 ────────────────────────────────────────────
    @pyqtSlot(result=str)
    def bootstrap(self) -> str:
        """前端启动时拉一次全量初始数据（同步返回，数据都在本地）。"""
        try:
            state = self._store.load_state()
            playlists = self._store.playlists()
            favorites = self._store.favorite_keys()
            return json.dumps(
                {
                    "ok": True,
                    "data": {
                        "providers": self._registry.all_meta(),
                        "default_provider": str(self._config.get("default_provider") or "netease"),
                        "state": state,
                        "playlists": playlists,
                        "favorites": favorites,
                        "config": {
                            "precheck": bool(self._config.get("precheck_playable", False)),
                            "search_limit": int(self._config.get("search_limit") or 30),
                            "volume": int(self._config.get("volume") or 70),
                        },
                        # 构建标记：宿主里跑的是新代码还是旧实例，一眼可辨
                        "build": BUILD_TAG,
                    },
                },
                ensure_ascii=False,
            )
        except Exception as e:  # noqa: BLE001
            logger.warning(f"[music-studio] bootstrap 失败: {e}")
            return json.dumps({"ok": False, "error": str(e)}, ensure_ascii=False)

    # ── 搜索 ──────────────────────────────────────────────
    @pyqtSlot(str, str, str, result=str)
    def search(self, provider_id: str, keyword: str, kind: str = "track") -> str:
        """搜索。返回 request id，结果经 resultReady 回传。"""
        rid = self._next_id()
        provider = self._registry.get(provider_id) or self._registry.default()
        limit = int(self._config.get("search_limit") or 30)

        def work() -> Any:
            result = provider.search(keyword, kind=kind, limit=limit)
            return result.to_dict()

        self._run_async(rid, work)
        return rid

    @pyqtSlot(str, str, result=str)
    def get_track_detail(self, provider_id: str, track_id: str) -> str:
        rid = self._next_id()
        provider = self._registry.get(provider_id) or self._registry.default()
        self._run_async(rid, lambda: provider.get_track_detail(track_id).to_dict())
        return rid

    # ── 播放地址 ──────────────────────────────────────────
    @pyqtSlot(str, str, result=str)
    def resolve_stream(self, provider_id: str, track_id: str) -> str:
        """取可播地址，并缓存短时间内的成功/失败结果。"""
        rid = self._next_id()
        provider = self._registry.get(provider_id) or self._registry.default()
        key = f"{provider.id}:{track_id}"
        now = time.monotonic()
        cached = self._stream_cache.get(key)
        if cached and cached[1].get("status") == "ok" and now - cached[0] < self._stream_cache_ttl:
            QTimer.singleShot(0, lambda: self._emit(rid, {"ok": True, "data": cached[1]}))
            return rid

        def work() -> Dict[str, Any]:
            result = provider.get_stream_url(track_id)
            payload = result.to_dict()
            payload["stream_headers"] = provider.stream_headers()
            if payload.get("status") == "ok":
                data = payload.get("data") or {}
                url = data.get("url") or ""
                if url:
                    # 先换掉网易云失效节点：m704/m804 对所有请求回 403，
                    # 同一 path 换 host 立刻 206。必须在 https 升级前做，
                    # 这两个步骤各自独立，缺一个都会变成「取到了 URL 却播不了」。
                    url = fix_netease_cdn_host(url)
                    # 必须升到 https：宿主是 .app bundle，Info.plist 没有
                    # NSAppTransportSecurity 例外，ATS 默认拦明文 HTTP。
                    # AVFoundation 拿到 http:// URL 直接报 -1022 而不发起请求，
                    # 表现为「音源明明可用，宿主内一首也播不了」。命令行进程
                    # 没有 bundle 约束，所以独立脚本测永远通过，掩盖这个问题。
                    url = https_url(url)
                    data["url"] = url
                    # B 站 CDN 返回 application/octet-stream，AVFoundation 按 MIME
                    # 判容器会直接 InvalidMedia。代理把它改写成 audio/mp4，
                    # 非白名单域名原样返回（见 stream_proxy 模块注释）。
                    proxied = self._proxy.register(url, "audio/mp4")
                    if proxied != url:
                        data["url"] = proxied
                        # 目标站已由代理侧补齐请求头，播放器这层不再需要
                        payload["stream_headers"] = {}
                    with self._lock:
                        self._stream_cache[key] = (time.monotonic(), payload)
            return payload

        self._run_async(rid, work)
        return rid

    @pyqtSlot(str, str, result=str)
    def get_album_tracks(self, provider_id: str, album_id: str) -> str:
        """读取专辑曲目，前端用同一套播放队列渲染。"""
        rid = self._next_id()
        provider = self._registry.get(provider_id) or self._registry.default()
        self._run_async(rid, lambda: provider.get_album_tracks(album_id).to_dict())
        return rid

    # ── 歌词 ──────────────────────────────────────────────
    @pyqtSlot(str, str, result=str)
    def get_lyrics(self, provider_id: str, track_id: str) -> str:
        rid = self._next_id()
        provider = self._registry.get(provider_id) or self._registry.default()
        self._run_async(rid, lambda: provider.get_lyrics(track_id).to_dict())
        return rid

    # ── 市场 ──────────────────────────────────────────────
    @pyqtSlot(str, result=str)
    def get_charts(self, provider_id: str) -> str:
        rid = self._next_id()
        provider = self._registry.get(provider_id) or self._registry.default()
        self._run_async(rid, lambda: provider.get_charts().to_dict())
        return rid

    @pyqtSlot(str, str, result=str)
    def get_playlists(self, provider_id: str, category: str = "") -> str:
        rid = self._next_id()
        provider = self._registry.get(provider_id) or self._registry.default()
        self._run_async(rid, lambda: provider.get_playlists(category).to_dict())
        return rid

    @pyqtSlot(str, result=str)
    def get_podcasts(self, provider_id: str) -> str:
        rid = self._next_id()
        provider = self._registry.get(provider_id) or self._registry.default()
        self._run_async(rid, lambda: provider.get_podcasts().to_dict())
        return rid

    @pyqtSlot(str, str, result=str)
    def get_playlist_tracks(self, provider_id: str, playlist_id: str) -> str:
        rid = self._next_id()
        provider = self._registry.get(provider_id) or self._registry.default()
        self._run_async(rid, lambda: provider.get_playlist_tracks(playlist_id).to_dict())
        return rid

    @pyqtSlot(str, str, result=str)
    def get_video_parts(self, provider_id: str, video_id: str) -> str:
        """取视频分 P 列表（B 站专用，其他音源返回 empty）。"""
        rid = self._next_id()
        provider = self._registry.get(provider_id) or self._registry.default()
        lister = getattr(provider, "list_parts", None)
        if not callable(lister):
            self._emit(rid, {"ok": True, "data": {"status": "empty", "data": None, "message": "该音源不支持分 P"}})
            return rid
        self._run_async(rid, lambda: lister(video_id).to_dict())
        return rid

    @pyqtSlot(str, str, result=str)
    def get_podcast_episodes(self, provider_id: str, podcast_id: str) -> str:
        rid = self._next_id()
        provider = self._registry.get(provider_id) or self._registry.default()
        self._run_async(rid, lambda: provider.get_podcast_episodes(podcast_id).to_dict())
        return rid

    # ── 可播放性预检 ──────────────────────────────────────
    @pyqtSlot(str, result=str)
    def precheck_tracks(self, tracks_json: str) -> str:
        """批量探测曲目可播性。

        输入 [{"provider","id"}...]，返回 {key: {"playable":bool,"reason":str}}。
        并发执行，整体结果一次性回传（前端按 key 更新行状态）。
        """
        rid = self._next_id()
        try:
            items: List[Dict[str, Any]] = json.loads(tracks_json)
        except json.JSONDecodeError:
            self._emit(rid, {"ok": False, "error": "参数格式错误"})
            return rid

        # 去重，避免同一首歌重复探测
        seen: Dict[str, Dict[str, Any]] = {}
        for item in items:
            if not isinstance(item, dict):
                continue
            key = f"{item.get('provider', '')}:{item.get('id', '')}"
            if key and key not in seen:
                seen[key] = item

        def work() -> Dict[str, Any]:
            results: Dict[str, Any] = {}

            def probe(key: str, item: Dict[str, Any]) -> None:
                provider = self._registry.get(str(item.get("provider", "")))
                if provider is None:
                    results[key] = {"playable": False, "reason": "未知音源"}
                    return
                try:
                    r = provider.get_stream_url(str(item.get("id", "")))
                    if r.status == "ok":
                        results[key] = {"playable": True, "reason": ""}
                    else:
                        results[key] = {"playable": False, "reason": r.message or "不可播放"}
                except Exception as e:  # noqa: BLE001
                    results[key] = {"playable": False, "reason": str(e)}

            futures = [self._precheck_pool.submit(probe, k, v) for k, v in seen.items()]
            for f in futures:
                try:
                    f.result(timeout=25)
                except Exception:  # noqa: BLE001
                    pass
            return results

        self._run_async(rid, work)
        return rid

    # ── 歌单与喜欢（本地） ─────────────────────────────────
    @pyqtSlot(result=str)
    def get_playlists_local(self) -> str:
        try:
            return json.dumps({"ok": True, "data": self._store.playlists()}, ensure_ascii=False)
        except Exception as e:  # noqa: BLE001
            return json.dumps({"ok": False, "error": str(e)}, ensure_ascii=False)

    @pyqtSlot(str, result=str)
    def create_playlist(self, name: str) -> str:
        try:
            pl = self._store.create_playlist(name)
            return json.dumps({"ok": True, "data": pl}, ensure_ascii=False)
        except Exception as e:  # noqa: BLE001
            return json.dumps({"ok": False, "error": str(e)}, ensure_ascii=False)

    @pyqtSlot(str, str, result=str)
    def rename_playlist(self, playlist_id: str, name: str) -> str:
        ok = self._store.rename_playlist(playlist_id, name)
        return json.dumps({"ok": ok}, ensure_ascii=False)

    @pyqtSlot(str, result=str)
    def delete_playlist(self, playlist_id: str) -> str:
        ok = self._store.delete_playlist(playlist_id)
        return json.dumps({"ok": ok}, ensure_ascii=False)

    @pyqtSlot(str, str, result=str)
    def add_to_playlist(self, playlist_id: str, track_json: str) -> str:
        try:
            track = json.loads(track_json)
        except json.JSONDecodeError:
            return json.dumps({"ok": False, "error": "曲目数据格式错误"}, ensure_ascii=False)
        result = self._store.add_track(playlist_id, track)
        return json.dumps(result, ensure_ascii=False)

    @pyqtSlot(str, str, result=str)
    def remove_from_playlist(self, playlist_id: str, track_json: str) -> str:
        try:
            track = json.loads(track_json)
        except json.JSONDecodeError:
            return json.dumps({"ok": False, "error": "曲目数据格式错误"}, ensure_ascii=False)
        ok = self._store.remove_track(playlist_id, track)
        return json.dumps({"ok": ok}, ensure_ascii=False)

    @pyqtSlot(str, result=str)
    def toggle_favorite(self, track_json: str) -> str:
        try:
            track = json.loads(track_json)
        except json.JSONDecodeError:
            return json.dumps({"ok": False, "error": "曲目数据格式错误"}, ensure_ascii=False)
        result = self._store.toggle_favorite(track)
        return json.dumps(result, ensure_ascii=False)

    @pyqtSlot(str, str, result=str)
    def add_tracks_to_playlist(self, playlist_id: str, tracks_json: str) -> str:
        """批量加曲目（整张专辑 / 整个歌单）。只落盘一次。"""
        try:
            tracks = json.loads(tracks_json)
        except json.JSONDecodeError:
            return json.dumps({"ok": False, "error": "曲目数据格式错误"}, ensure_ascii=False)
        if not isinstance(tracks, list):
            return json.dumps({"ok": False, "error": "曲目数据格式错误"}, ensure_ascii=False)
        result = self._store.add_tracks(playlist_id, [t for t in tracks if isinstance(t, dict)])
        return json.dumps(result, ensure_ascii=False)

    @pyqtSlot(str, str, str, result=str)
    def save_as_playlist(self, name: str, tracks_json: str, source_key: str = "") -> str:
        """把整张专辑 / 平台歌单存成本地歌单（我的音乐里可见）。

        source_key 用来去重：同一张专辑重复收藏会复用已有歌单并补齐曲目，
        不会堆一串同名歌单。
        """
        try:
            tracks = json.loads(tracks_json)
        except json.JSONDecodeError:
            return json.dumps({"ok": False, "error": "曲目数据格式错误"}, ensure_ascii=False)
        if not isinstance(tracks, list) or not tracks:
            return json.dumps({"ok": False, "error": "没有可保存的曲目"}, ensure_ascii=False)
        result = self._store.create_playlist_with_tracks(
            name, [t for t in tracks if isinstance(t, dict)], source_key=str(source_key or "")
        )
        return json.dumps(result, ensure_ascii=False)

    @pyqtSlot(str, bool, result=str)
    def set_tracks_favorite(self, tracks_json: str, favorite: bool = True) -> str:
        """批量喜欢 / 取消喜欢。只落盘一次。"""
        try:
            tracks = json.loads(tracks_json)
        except json.JSONDecodeError:
            return json.dumps({"ok": False, "error": "曲目数据格式错误"}, ensure_ascii=False)
        if not isinstance(tracks, list):
            return json.dumps({"ok": False, "error": "曲目数据格式错误"}, ensure_ascii=False)
        result = self._store.set_favorites(
            [t for t in tracks if isinstance(t, dict)], bool(favorite)
        )
        return json.dumps(result, ensure_ascii=False)

    @pyqtSlot(result=str)
    def favorite_keys(self) -> str:
        return json.dumps({"ok": True, "data": self._store.favorite_keys()}, ensure_ascii=False)

    # ── 播放状态持久化 ────────────────────────────────────
    @pyqtSlot(str, result=str)
    def save_state(self, state_json: str) -> str:
        """保存播放状态。前端在暂停/切歌/调音量/关闭时调用。"""
        try:
            state = json.loads(state_json)
        except json.JSONDecodeError:
            return json.dumps({"ok": False}, ensure_ascii=False)
        ok = self._store.save_state(state)
        return json.dumps({"ok": ok}, ensure_ascii=False)

    @pyqtSlot(result=str)
    def load_state(self) -> str:
        return json.dumps({"ok": True, "data": self._store.load_state()}, ensure_ascii=False)

    # ── 设置 ──────────────────────────────────────────────
    @pyqtSlot(result=str)
    def provider_health(self) -> str:
        """音源连通性自检（设置面板用）。"""
        rid = self._next_id()
        self._run_async(rid, lambda: self._registry.health_all())
        return rid

    @pyqtSlot(result=str)
    def open_external(self, url: str = "") -> str:
        """在系统浏览器打开链接（用于「去平台播放」兜底）。"""
        from PyQt5.QtCore import QUrl
        from PyQt5.QtGui import QDesktopServices

        if not url.startswith(("http://", "https://")):
            return json.dumps({"ok": False, "error": "非法链接"}, ensure_ascii=False)
        ok = QDesktopServices.openUrl(QUrl(url))
        return json.dumps({"ok": bool(ok)}, ensure_ascii=False)
