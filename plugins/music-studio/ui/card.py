# -*- coding: utf-8 -*-
"""音乐播放器卡片：WebEngine 宿主 + 宿主主题桥接。

形态：container="right" 的浮动卡 → 宿主把它挂成工作台的动态 tab，
点侧栏/命令打开，关 tab 即移除。不常驻、不占编码区。

生命周期：
  构造     → 只建骨架，不加载 WebEngine（工作台会预挂载所有插件页）
  首次显示 → 懒建 WebEngine + 桥
  关闭 tab → 宿主只 setParent(None)，实例仍在 registry 缓存里。
             后台播放开启（默认）：保留 WebEngine 与音频，重开瞬时恢复；
             关闭：停播 + 销毁 WebEngine + 关线程池。
  插件卸载 → 宿主 deleteLater，析构时释放。
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any, Callable, Dict, Optional

from PyQt5.QtCore import QSize, Qt, QTimer, QUrl, pyqtSignal
from PyQt5.QtGui import QColor, QFont, QFontInfo
from PyQt5.QtWidgets import QLabel, QStackedLayout, QVBoxLayout, QWidget
from loguru import logger

PLUGIN_NAME = "music-studio"
CARD_ID = "music-studio"

_WEB_DIR = Path(__file__).resolve().parents[1] / "web"
_INDEX_HTML = _WEB_DIR / "index.html"

#: 模块级单例。QWebEngineProfile 同名并发创建会互相打断存储，
#: 且卡片重建时若旧 profile 未释放，Qt 会警告并退回 off-the-record。
_PROFILE = None

#: HTTP 缓存上限。封面是大头（实测 61MB），超了让 Chromium 自己淘汰。
_HTTP_CACHE_LIMIT = 96 * 1024 * 1024
#: 本进程是否已清理过旧缓存
_CACHE_PURGED = False




def _profile_root() -> Path:
    """WebEngine 缓存与本地存储目录，落在插件数据目录下。

    必须 resolve 成绝对路径：宿主/预览进程的 cwd 不同，相对路径会让
    「同一个 profile 名」落到不同目录，缓存与 localStorage 又会丢。
    """
    try:
        from music_studio_core.store import _data_root

        root = _data_root() / "webengine"
    except Exception:  # noqa: BLE001
        root = Path.home() / ".drifox" / "plugin_data" / PLUGIN_NAME / "webengine"
    try:
        root = root.expanduser().resolve()
    except Exception:  # noqa: BLE001
        pass
    try:
        root.mkdir(parents=True, exist_ok=True)
    except Exception:  # noqa: BLE001
        pass
    return root


def _shared_profile(parent) -> Any:
    """取（或建）插件唯一的持久 profile。

    三条必须同时成立，否则缓存/历史都会丢：
    1. profile 名字固定，不能用实例 id；
    2. 落在插件数据目录，不写宿主 Application Support 根；
    3. HTTP 缓存走磁盘，封面才不会每次重下。
    """
    global _PROFILE
    from PyQt5.QtWebEngineWidgets import QWebEngineProfile

    existing = _PROFILE
    if existing is not None:
        try:
            from PyQt5 import sip

            if not sip.isdeleted(existing):
                return existing
        except Exception:  # noqa: BLE001
            return existing

    from PyQt5.QtWidgets import QApplication

    root = _profile_root()
    owner = QApplication.instance() or parent
    profile = QWebEngineProfile(PLUGIN_NAME, owner)
    profile.setPersistentStoragePath(str(root / "storage"))
    profile.setCachePath(str(root / "cache"))
    profile.setHttpCacheType(QWebEngineProfile.DiskHttpCache)
    profile.setHttpCacheMaximumSize(_HTTP_CACHE_LIMIT)
    # cookie 仍不落盘：播放不需要登录态，减少敏感信息驻留。
    profile.setPersistentCookiesPolicy(QWebEngineProfile.NoPersistentCookies)
    _PROFILE = profile
    logger.info(f"[{PLUGIN_NAME}] WebEngine profile 存储于 {root}")
    return profile


def _as_bool(value, default: bool = True) -> bool:
    """配置里的布尔可能以字符串形式落盘（"false" / "0"），直接 bool() 会判成真。"""
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    text = str(value).strip().lower()
    if text in ("", "0", "false", "no", "off", "none"):
        return False
    if text in ("1", "true", "yes", "on"):
        return True
    return default


def purge_stale_cache(max_age_days: int = 14) -> int:
    """清理登录 profile 里长期不用的缓存文件，返回删除的字节数。

    播放器主 profile 的 HTTP 缓存交给 Chromium 自己按上限淘汰
    （见 _HTTP_CACHE_LIMIT）；登录 profile 是一次性登录页留下的，
    没人管，每次登录还会新增 GPUCache，需要主动清。

    只删缓存类目录，不碰 Cookies / Local Storage —— 删了会丢登录态。
    """
    root = _profile_root().parent / "login_profile"
    if not root.exists():
        return 0
    cache_dirs = ("GPUCache", "Cache", "Code Cache", "blob_storage", "Service Worker")
    cutoff = time.time() - max_age_days * 86400
    removed = 0
    for name in cache_dirs:
        target = root / name
        if not target.is_dir():
            continue
        for path in target.rglob("*"):
            try:
                if not path.is_file():
                    continue
                stat = path.stat()
                if stat.st_mtime > cutoff:
                    continue
                removed += stat.st_size
                path.unlink()
            except Exception:  # noqa: BLE001
                continue
    if removed:
        logger.info(f"[{PLUGIN_NAME}] 已清理登录缓存 {removed / 1024 / 1024:.1f}MB")
    return removed


class MusicCard(QWidget):
    """工作台内的音乐播放器页。"""

    closed = pyqtSignal()

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._context_provider: Optional[Callable[[], dict]] = None
        self._context: Dict[str, Any] = {}
        self._view = None
        self._page = None
        self._channel = None
        self._bridge = None
        self._booted = False
        self._config: Dict[str, Any] = {}
        self._config_ts = 0.0
        #: 后台播放关闭时，因隐藏而自动暂停；重新显示要续播
        self._paused_by_hide = False
        self._theme_timer: Optional[QTimer] = None

        self.setObjectName("musicPlayerCard")
        self.setAttribute(Qt.WA_StyledBackground, True)

        layout = QVBoxLayout(self)
        # 工作台外框自行绘制 1px 描边，页面及其 WebEngine 子控件留在描边内，
        # 否则 WebEngine 会盖住外框左右下三边的描边（上边由标题栏分隔）。
        layout.setContentsMargins(1, 0, 1, 1)
        layout.setSpacing(0)

        # 未加载时的占位（首次显示前 / WebEngine 不可用时）
        self._placeholder = QLabel("正在准备播放器…", self)
        self._placeholder.setAlignment(Qt.AlignCenter)
        self._placeholder.setWordWrap(True)
        layout.addWidget(self._placeholder)

    # ── 宿主注入 ──────────────────────────────────────────
    def set_context_provider(self, provider: Callable[[], dict]) -> None:
        """宿主注入的上下文拉取函数（主题色/字体/窗口）。"""
        self._context_provider = provider

    def set_context(self, context: Dict[str, Any]) -> None:
        """兼容推模型注入。"""
        self._context = dict(context or {})

    def _ctx(self) -> Dict[str, Any]:
        provider = self._context_provider
        if callable(provider):
            try:
                ctx = provider()
                if isinstance(ctx, dict):
                    self._context = ctx
            except Exception:  # noqa: BLE001
                pass
        return self._context or {}

    # ── 显示入口（宿主调用） ──────────────────────────────
    def show_card(self) -> None:
        """宿主在卡片被激活时调用：确保 WebEngine 已就绪并刷新主题。"""
        self._ensure_view()
        self.setVisible(True)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        # 首次真正可见才建 WebEngine：工作台会预挂载所有插件页，
        # 构造期建 WebEngine 会白付 100~500ms 主线程开销。
        if not self._booted:
            self._ensure_view()
            # 每进程清一次旧缓存：登录 profile 的一次性资源没人回收
            global _CACHE_PURGED
            if not _CACHE_PURGED:
                _CACHE_PURGED = True
                try:
                    purge_stale_cache()
                except Exception as e:  # noqa: BLE001
                    logger.warning(f"[{PLUGIN_NAME}] 清理缓存失败: {e}")
        # 回到页签时重读配置：设置卡改了「后台播放」要立即生效，
        # 不能等下次重建 WebEngine（它可能再也不会重建）。
        self._refresh_config(0)
        self._resume_if_paused_by_hide()
        self._push_theme()

    # ── WebEngine 装配 ────────────────────────────────────
    def _ensure_view(self) -> None:
        if self._view is not None:
            return
        try:
            from PyQt5.QtWebChannel import QWebChannel
            from PyQt5.QtWebEngineWidgets import QWebEnginePage, QWebEngineProfile, QWebEngineSettings, QWebEngineView
        except ImportError as e:
            self._placeholder.setText(f"当前环境缺少 QtWebEngine，无法加载播放器。\n{e}")
            logger.warning(f"[{PLUGIN_NAME}] QtWebEngine 不可用: {e}")
            return

        if not _INDEX_HTML.exists():
            self._placeholder.setText(f"播放器资源缺失：{_INDEX_HTML}")
            logger.error(f"[{PLUGIN_NAME}] 找不到 {_INDEX_HTML}")
            return

        from .bridge import MusicBridge

        # 固定名字的持久 profile：封面 HTTP 缓存与 localStorage（搜索历史）
        # 必须跨会话复用。早期用 f"{PLUGIN_NAME}-{id(self)}" 做名字，每次构造
        # 都是全新存储目录——实测同名 profile 跨进程能读到 localStorage，
        # 换名字读到 null，表现为「搜索历史每次都清空、封面每次重新下载」。
        profile = _shared_profile(self)
        settings = profile.settings()
        settings.setAttribute(QWebEngineSettings.PlaybackRequiresUserGesture, False)
        settings.setAttribute(QWebEngineSettings.JavascriptCanOpenWindows, False)
        settings.setAttribute(QWebEngineSettings.LocalContentCanAccessRemoteUrls, True)
        settings.setAttribute(QWebEngineSettings.LocalContentCanAccessFileUrls, True)

        # 音源请求必须带 Referer，否则网易云 CDN 返回 403
        interceptor = _make_interceptor(profile, self)
        if interceptor is not None:
            profile.setUrlRequestInterceptor(interceptor)
            self._interceptor = interceptor

        view = QWebEngineView(self)
        view.setAcceptDrops(False)

        document_url = QUrl.fromLocalFile(str(_INDEX_HTML))

        class _LocalPage(QWebEnginePage):
            """只允许导航到本地播放器页面，挡住外部跳转。"""

            def acceptNavigationRequest(self, url, nav_type, is_main_frame):  # noqa: N802
                if not is_main_frame:
                    return True
                if url == document_url:
                    return True
                # 外链一律交给系统浏览器，不在内嵌页里打开
                if url.scheme() in ("http", "https"):
                    from PyQt5.QtGui import QDesktopServices

                    QDesktopServices.openUrl(url)
                return False

        page = _LocalPage(profile, view)
        view.setPage(page)

        config = self._load_plugin_config()
        self._config = dict(config)
        bridge = MusicBridge(config, page)
        channel = QWebChannel(page)
        channel.registerObject("music", bridge)
        page.setWebChannel(channel)

        self._bridge = bridge
        self._channel = channel
        self._page = page
        self._view = view
        self._profile = profile

        # 桥的异步结果由 QWebChannel 直接把 resultReady 信号投递给 JS
        # （web/bridge.js 里 bridge.resultReady.connect(window.__musicResolve)），
        # 这里不再二次转投：两条路径会重复执行同一请求的 resolve。

        view.loadFinished.connect(self._on_load_finished)
        view.setUrl(document_url)

        # 挂进布局。占位 label 可能在上一轮 release 后已被删除，
        # 所以先判存活再决定 replace 还是直接 add。
        layout = self.layout()
        if layout is not None:
            placeholder = self._placeholder
            alive = False
            if placeholder is not None:
                try:
                    from PyQt5 import sip

                    alive = not sip.isdeleted(placeholder)
                except Exception:  # noqa: BLE001
                    alive = False
            if alive and layout.indexOf(placeholder) >= 0:
                layout.replaceWidget(placeholder, view)
                placeholder.hide()
                placeholder.deleteLater()
            else:
                layout.addWidget(view)
            self._placeholder = None
        self._booted = True
        logger.info(f"[{PLUGIN_NAME}] WebEngine 已加载 {document_url.toString()}")

    def _load_plugin_config(self) -> Dict[str, Any]:
        """读插件配置（config_schema 三级链）。能力不可用时用默认值。"""
        defaults = {
            "default_provider": "netease",
            "search_limit": 30,
            "precheck_playable": False,
            "precheck_workers": 8,
            "volume": 70,
            "netease_cookie": "",
            "background_play": True,
        }
        try:
            ctx = self._ctx()
            pool = ctx.get("capabilities") or {}
            reader = pool.get("plugin.config.read")
            if reader is None:
                from app.plugins.sdk import caps_for

                reader = caps_for("plugin.config.read", plugin=PLUGIN_NAME, surface="ui")
            if callable(reader):
                values = reader() or {}
                if isinstance(values, dict):
                    defaults.update({k: v for k, v in values.items() if v not in (None, "")})
        except Exception as e:  # noqa: BLE001
            logger.warning(f"[{PLUGIN_NAME}] 读配置失败，使用默认值: {e}")
        return defaults

    def _on_load_finished(self, ok: bool) -> None:
        if not ok:
            self._placeholder.setText("播放器页面加载失败，请检查插件文件完整性。")
            logger.warning(f"[{PLUGIN_NAME}] 页面加载失败")
            return
        self._push_theme()

    # ── 主题 ──────────────────────────────────────────────
    def _theme_payload(self) -> Dict[str, Any]:
        ctx = self._ctx()
        colors = ctx.get("colors") or {}
        is_dark = bool(ctx.get("is_dark", True))
        fallback = QFontInfo(self.font())
        family = str(ctx.get("font_family") or fallback.family() or "Microsoft YaHei")
        size = int(ctx.get("font_size") or fallback.pixelSize() or 14)
        return {
            "dark": is_dark,
            "font_family": family,
            "font_size": size,
            "accent": str(colors.get("accent") or ("#4f8cff" if is_dark else "#2f6fe4")),
            "text_primary": str(colors.get("text_primary") or ("rgba(255,255,255,0.92)" if is_dark else "rgba(0,0,0,0.88)")),
            "text_secondary": str(colors.get("text_secondary") or ("rgba(255,255,255,0.55)" if is_dark else "rgba(0,0,0,0.5)")),
            "border": str(colors.get("border") or ("rgba(255,255,255,0.12)" if is_dark else "rgba(0,0,0,0.1)")),
            "card_bg": str(colors.get("card_bg") or ("#1b1f24" if is_dark else "#ffffff")),
        }

    def _push_theme(self) -> None:
        if self._view is None:
            return
        payload = json.dumps(json.dumps(self._theme_payload(), ensure_ascii=False))
        self._view.page().runJavaScript(
            f"(function(){{var t={payload};if(window.__applyHostTheme){{window.__applyHostTheme(JSON.parse(t));}}}})();"
        )

    def refresh_theme(self) -> None:
        """宿主主题切换时调用。"""
        self._push_theme()

    def on_project_changed(self, **kwargs) -> None:  # noqa: ARG002
        """切项目不影响播放器，但保持协议完整。"""
        return

    # ── 关闭与释放（验收标准 1） ──────────────────────────
    def request_close(self) -> None:
        """卡片内部关闭按钮调用：通知宿主摘 tab。"""
        self.closed.emit()

    def release(self) -> None:
        """释放音频与所有资源。宿主摘 tab 后由 registry 调用，或析构时调用。

        顺序很重要：先让 JS 停播并清定时器，再销毁 WebEngine，
        否则 WebEngine 销毁时音频线程可能仍在跑。
        """
        view = self._view
        if view is not None:
            try:
                # 同步停播：暂停 + 清空 src，释放解码器
                view.page().runJavaScript(
                    "(function(){try{"
                    "if(window.__shutdownPlayer){window.__shutdownPlayer();}"
                    "}catch(e){}})();"
                )
            except Exception:  # noqa: BLE001
                pass
            # 给 JS 一个事件循环周期执行停播，再销毁
            try:
                from PyQt5.QtCore import QCoreApplication, QEventLoop

                loop = QEventLoop()
                QTimer.singleShot(60, loop.quit)
                loop.exec_()
            except Exception:  # noqa: BLE001
                pass

        if self._bridge is not None:
            try:
                self._bridge.shutdown()
            except Exception:  # noqa: BLE001
                pass
            self._bridge = None

        if self._page is not None:
            try:
                self._page.deleteLater()
            except Exception:  # noqa: BLE001
                pass
            self._page = None

        if view is not None:
            try:
                view.stop()
                view.setUrl(QUrl("about:blank"))
                layout = self.layout()
                if layout is not None:
                    layout.removeWidget(view)
                view.setParent(None)
                view.deleteLater()
            except Exception:  # noqa: BLE001
                pass
            self._view = None

        self._channel = None
        self._booted = False
        logger.info(f"[{PLUGIN_NAME}] 播放器已释放")

    def closeEvent(self, event) -> None:  # noqa: N802
        self.release()
        super().closeEvent(event)

    def event(self, ev) -> bool:  # noqa: N802
        """父树被摘除时释放资源。

        宿主关闭工作台卡片 tab 走的是 panel.close_card_tab → widget.setParent(None)，
        不会触发 closeEvent / deleteLater，所以「关 tab 停播」必须挂在
        ParentChange 上。只处理「从有父到无父」这一个方向：挂载时也会发
        ParentChange（None → panel），那种情况不能释放。
        """
        from PyQt5.QtCore import QEvent

        if ev.type() == QEvent.ParentChange and self._booted:
            # ParentChange 事件发出时 parent() 可能还是旧值，延后一拍再判断，
            # 否则「换父」会被误判成「摘除」而提前释放。
            QTimer.singleShot(0, self._release_if_orphaned)
        return super().event(ev)

    def _refresh_config(self, max_age_s: float = 1.5) -> None:
        """重读插件配置（节流）。

        后台播放开启时 WebEngine 不会重建，_ensure_view 里那次读到的配置
        会一直是旧值——用户在设置卡关掉「后台播放」，却要重启宿主才生效。
        这里做带节流的懒读：平时不打扰配置链，隐藏/显示时才查一次。
        """
        now = time.monotonic()
        if now - self._config_ts < max_age_s:
            return
        self._config_ts = now
        try:
            self._config = self._load_plugin_config()
        except Exception:  # noqa: BLE001
            pass

    def _background_play(self) -> bool:
        """后台播放开关：关 tab / 切走后是否继续放。

        默认开启。宿主对卡片实例做全局缓存（见 UIPluginRegistry
        ._card_widget_instances），关 tab 只 setParent(None)，widget 仍在。
        开启时若按时释放，重开要重建 WebEngine、重跑整份前端状态，
        表现为「每次点开都在重新加载」；保留实例则秒开且队列、搜索、
        滚动位置都还在。
        """
        self._refresh_config()
        return _as_bool(self._config.get("background_play", True), True)

    def _release_if_orphaned(self) -> None:
        """真正无父时才释放（关 tab / 卸载）。

        后台播放开启时不释放：音频继续、界面保活，重开瞬时恢复。
        关闭时维持旧行为（停播 + 销毁 WebEngine）。
        """
        if not self._booted:
            return
        if self._background_play():
            return
        try:
            if self.parent() is None:
                self.release()
        except RuntimeError:
            # wrapper 已析构，无需再释放
            pass

    def _pause_if_hidden(self) -> None:
        """后台播放关闭时，切走后暂停（延后判定，避开布局期的瞬时 hide）。"""
        if not self._booted or self._background_play():
            return
        try:
            if self.isVisible():
                return
        except RuntimeError:
            return
        bridge = self._bridge
        if bridge is None:
            return
        if not bridge.audio_is_playing():
            # 本来就没在放，不要留「需要续播」的标记，
            # 否则下次显示会凭空开始播放。
            return
        self._paused_by_hide = True
        try:
            bridge.audio_pause()
        except Exception:  # noqa: BLE001
            self._paused_by_hide = False

    def _resume_if_paused_by_hide(self) -> None:
        """切回来时续上——用户只是切了个页，不该要他手动再点一次播放。"""
        if not self._paused_by_hide:
            return
        self._paused_by_hide = False
        bridge = self._bridge
        if bridge is None:
            return
        try:
            bridge.audio_resume()
        except Exception:  # noqa: BLE001
            pass

    def hideEvent(self, event) -> None:  # noqa: N802
        """隐藏时按后台播放开关决定是否暂停。

        不能在这里同步暂停：工作台的 QStackedWidget 在切页、面板收起、
        甚至首次布局时都会给子页发 hideEvent，同步暂停会让「一播放就没声」。
        延后一拍再确认是否真的不可见，只有确实被藏起来才暂停。
        """
        super().hideEvent(event)
        if not self._booted or self._background_play():
            return
        QTimer.singleShot(150, self._pause_if_hidden)

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(420, 640)


def _make_interceptor(profile, parent) -> Any:
    """构造请求拦截器：给音源/封面请求补 Referer 与 UA。

    网易云 CDN 校验 Referer，缺失返回 403；QQ 图片同样。
    """
    try:
        from PyQt5.QtWebEngineCore import QWebEngineUrlRequestInterceptor
    except ImportError:
        return None

    class _Interceptor(QWebEngineUrlRequestInterceptor):
        def interceptRequest(self, info):  # noqa: N802
            try:
                url = info.requestUrl().toString()
            except Exception:  # noqa: BLE001
                return
            # http 目标不要加 https Referer：Chromium 视为「安全→不安全」降级，
            # 直接取消请求（日志里刷 invalid referrer），封面反而加载不出来。
            if url.startswith("http://"):
                return
            try:
                if "music.126.net" in url or "music.163.com" in url:
                    info.setHttpHeader(b"Referer", b"https://music.163.com/")
                elif "y.qq.com" in url or "qq.com" in url or "gtimg.cn" in url:
                    info.setHttpHeader(b"Referer", b"https://y.qq.com/")
                elif "archive.org" in url:
                    info.setHttpHeader(b"Referer", b"https://archive.org/")
            except Exception:  # noqa: BLE001
                pass

    return _Interceptor(parent)
