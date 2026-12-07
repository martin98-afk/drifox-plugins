# -*- coding: utf-8 -*-
"""音乐播放器卡片：WebEngine 宿主 + 宿主主题桥接。

形态：container="right" 的浮动卡 → 宿主把它挂成工作台的动态 tab，
点侧栏/命令打开，关 tab 即移除。不常驻、不占编码区。

生命周期（对应验收标准 1）：
  构造    → 只建骨架，不加载 WebEngine（工作台会预挂载所有插件页）
  首次显示 → 懒建 WebEngine + 桥
  关闭 tab → closed 信号 → 停播 + 销毁 WebEngine + 关线程池
"""

from __future__ import annotations

import json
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

        # 独立 off-the-record profile：不污染宿主默认 profile 的缓存与 cookie
        profile = QWebEngineProfile(f"{PLUGIN_NAME}-{id(self)}", self)
        profile.setHttpCacheType(QWebEngineProfile.MemoryHttpCache)
        profile.setPersistentCookiesPolicy(QWebEngineProfile.NoPersistentCookies)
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

        bridge = MusicBridge(self._load_plugin_config(), page)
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

    def _release_if_orphaned(self) -> None:
        """真正无父时才释放（关 tab / 卸载）。"""
        if not self._booted:
            return
        try:
            if self.parent() is None:
                self.release()
        except RuntimeError:
            # wrapper 已析构，无需再释放
            pass

    def hideEvent(self, event) -> None:  # noqa: N802
        """隐藏时不暂停。

        早期实现里在这里调 __pauseForHide，结果一播放就没声：工作台的
        QStackedWidget 在切页、面板收起、甚至首次布局时都会给子页发
        hideEvent，播放刚起来就被暂停。
        「切走不停播」也是更符合直觉的行为（编码时听歌不该因为切个 tab 断掉）。
        真正需要停播的场景只有关闭 tab / 插件卸载，走 release()。
        """
        super().hideEvent(event)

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
