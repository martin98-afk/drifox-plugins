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

from PyQt5.QtCore import QObject, QTimer, pyqtSignal, pyqtSlot
from loguru import logger

# 宿主把 ui/ 当顶层包加载， 会越界（attempted relative import beyond
# top-level package）。与 terminal 插件同做法：把插件根目录挂进 sys.path，
# 用唯一顶层包名 music_studio_core 做绝对导入。
import sys as _sys
from pathlib import Path as _Path

_PLUGIN_ROOT = str(_Path(__file__).resolve().parents[1])
if _PLUGIN_ROOT not in _sys.path:
    _sys.path.insert(0, _PLUGIN_ROOT)

from music_studio_core.providers import ProviderRegistry
from music_studio_core.store import Store
from .audio import AudioEngine

#: 预检可播放性的并发上限。实测 8 并发对 24 首约 6.6s，
#: 再高会触发平台限流（16 并发反而更慢）。
PRECHECK_WORKERS = 8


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
        try:
            self._audio.shutdown()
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
            if payload.get("status") == "ok" and payload.get("data", {}).get("url"):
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
