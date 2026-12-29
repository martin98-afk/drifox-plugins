# -*- coding: utf-8 -*-
"""网易云网页登录窗：内嵌网易云登录页，登录后自动取 Cookie。

为什么不用扫码接口：
    扫码链路（/api/login/qrcode/*）在部分账号上返回 code=8821
    「需要行为验证码验证」——纯 API 请求没有浏览器行为特征，会被风控拦。
    网页版登录走完整浏览器环境，人机验证交给用户自己过，登录后 Cookie
    直接可见，不再受这套风控影响。

为什么不用 cookieStore.cookieAdded：
    DriFox 0.8 起插件网页视图走 Servo，没有 QWebEngineProfile/QWebEngineCookieStore。
    改为定时调 page().getCookies(url) 轮询：Servo 侧走 site_data_manager 的
    CookieSource::HTTP，能读到 MUSIC_U 这类 HttpOnly cookie（实测通过）。
    登录页是 SPA，登录成功后 URL 不变，只能靠 cookie 出现判定完成。

关闭时的坑（旧宿主有过 WebEngine 崩溃记录）：
    含网页视图的窗口在**可见状态**直接销毁会走 Chromium 绑定层销毁链。
    统一先 hide + setParent(None)，再让父级回收。
"""
from __future__ import annotations

import shutil
from typing import Dict, List

from loguru import logger

LOGIN_URL = "https://music.163.com/#/login"
#: 登录态的关键 cookie
AUTH_COOKIE = "MUSIC_U"
#: profile 存储目录名（旧版 Chromium 登录窗的遗留目录，仅用于清理）
PROFILE_DIR = "login_profile"
#: 轮询间隔（毫秒）。扫码需要用户操作，1.5s 一次足够且开销可忽略。
_POLL_INTERVAL_MS = 1500
#: 接受 cookie 的域名（去掉前导点后比较）
_COOKIE_DOMAINS = {"music.163.com", "163.com"}


def _cookie_text(cookies: Dict[str, str]) -> str:
    return "; ".join(f"{k}={v}" for k, v in cookies.items() if k and v)


def merge_login_cookies(cookies: Dict[str, str], items) -> bool:
    """把 page().getCookies 回调结果并入 cookies，返回是否已拿到登录态。"""
    for item in items or []:
        if not isinstance(item, dict):
            continue
        domain = str(item.get("domain") or "").lower().lstrip(".")
        if domain not in _COOKIE_DOMAINS:
            continue
        name = str(item.get("name") or "")
        value = str(item.get("value") or "")
        if not name or not value:
            continue
        cookies[name] = value
    return AUTH_COOKIE in cookies


def clear_profile() -> List[str]:
    """删除登录窗遗留的 Chromium profile 目录，返回删掉的条目名。

    Servo 视图使用临时 profile，不再在此落 cookie；此函数只清理旧版本
    残留，避免用户磁盘上留有无用的登录态数据。
    """
    from music_studio_core.store import _data_root

    root = _data_root() / PROFILE_DIR
    if not root.exists():
        return []
    removed: List[str] = []
    for entry in sorted(root.iterdir()):
        try:
            if entry.is_dir():
                shutil.rmtree(entry)
            else:
                entry.unlink()
            removed.append(entry.name)
        except Exception as e:  # noqa: BLE001
            logger.warning(f"[music-studio] 清理登录 profile 失败 {entry.name}: {e}")
    if removed:
        logger.info(f"[music-studio] 已清理登录 profile: {removed}")
    return removed


def open_login_window(player, on_done=None):
    """用当前播放器的布局承载登录页，不启动额外窗口或嵌套事件循环。"""
    try:
        from PyQt5.QtCore import Qt, QTimer, QUrl
        from PyQt5.QtGui import QKeySequence
        from PyQt5.QtWidgets import QHBoxLayout, QLabel, QPushButton, QShortcut, QVBoxLayout, QWidget
        from PyQt5.QtWebEngineWidgets import QWebEngineView
    except ImportError as e:
        raise RuntimeError("当前宿主无法加载内嵌浏览器") from e

    owner = player.parentWidget()
    if owner is None or owner.layout() is None or not player.isVisible():
        raise RuntimeError("播放器页面不可用")

    class LoginPanel(QWidget):
        def reject(self):
            on_finished()

        def hideEvent(self, event):
            super().hideEvent(event)
            # 切走页签就取消轮询，避免完成后在另一个窗口显示结果。
            self.reject()

        def resizeEvent(self, event):
            super().resizeEvent(event)
            # 登录网站为固定宽度，窄卡片按可用宽度适配。
            view.setZoomFactor(min(1.0, max(0.35, self.width() / 900)))

    dialog = LoginPanel(owner)
    dialog.setObjectName("musicLoginPanel")
    dialog.setAccessibleName("登录网易云音乐")
    layout = QVBoxLayout(dialog)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(0)

    bar = QHBoxLayout()
    bar.setContentsMargins(12, 10, 12, 10)
    dialog.setStyleSheet("""
        QWidget#musicLoginPanel { background: palette(window); }
        QLabel { color: palette(window-text); font-size: 13px; }
        QPushButton { background: #e2edff; color: #173c76; border-radius: 6px; padding: 6px; }
        QPushButton:hover, QPushButton:focus { background: #cddfff; }
    """)
    instruction = "在本页登录或用网易云音乐 App 扫码，完成后会自动返回播放器。"
    tip = QLabel(instruction)
    tip.setWordWrap(True)
    bar.addWidget(tip, 1)
    retry_btn = QPushButton("重试")
    retry_btn.setFixedWidth(64)
    retry_btn.hide()
    bar.addWidget(retry_btn, 0)
    cancel_btn = QPushButton("取消")
    cancel_btn.setFixedWidth(64)
    cancel_btn.setToolTip("取消并返回播放器 (Esc)")
    escape = QShortcut(QKeySequence(Qt.Key_Escape), dialog)
    escape.setContext(Qt.WidgetWithChildrenShortcut)
    escape.activated.connect(dialog.reject)
    bar.addWidget(cancel_btn, 0)
    layout.addLayout(bar)

    view = QWebEngineView(dialog)
    layout.addWidget(view, 1)

    cookies: Dict[str, str] = {}
    result: Dict[str, str] = {"cookie": ""}
    #: 已结束标记，挡住 finished 之后的迟到 cookie 回调
    finished = {"done": False}

    def collect(items) -> None:  # noqa: ANN001
        if finished["done"] or not items:
            return
        if merge_login_cookies(cookies, items):
            result["cookie"] = _cookie_text(cookies)
            logger.info(f"[music-studio] 网页登录成功，Cookie 键: {list(cookies.keys())}")
            on_finished()

    poll = QTimer(dialog)
    poll.setInterval(_POLL_INTERVAL_MS)

    def check_cookies() -> None:
        if finished["done"]:
            return
        # 用当前页面地址查 cookie：登录页可能被重定向到 passport 域，
        # 写死 music.163.com 会漏掉重定向后写入的登录态。
        target = view.url()
        if not target.isValid() or target.scheme() not in ("http", "https"):
            target = QUrl(LOGIN_URL)
        try:
            view.page().getCookies(target, collect)
        except Exception as e:  # noqa: BLE001
            logger.warning(f"[music-studio] 读取登录 cookie 失败: {e}")

    poll.timeout.connect(check_cookies)

    cancel_btn.clicked.connect(dialog.reject)

    def on_finished() -> None:
        if finished["done"]:
            return
        finished["done"] = True
        poll.stop()
        # 先隐藏页面，再交给父级回收：可见状态直接销毁曾是崩溃点。
        view.hide()
        view.setParent(None)
        view.deleteLater()
        dialog.hide()
        owner.layout().removeWidget(dialog)
        dialog.deleteLater()
        player.show()
        if callable(on_done):
            on_done(result["cookie"])

    def on_loaded(ok: bool) -> None:
        if finished["done"]:
            return
        retry_btn.setVisible(not ok)
        tip.setText(instruction if ok else "登录页加载失败，请检查网络后重试。")
        if ok:
            poll.start()

    def retry():
        poll.stop()
        retry_btn.hide()
        tip.setText("正在加载登录页…")
        view.setUrl(QUrl(LOGIN_URL))

    retry_btn.clicked.connect(retry)
    view.loadFinished.connect(on_loaded)
    view.setUrl(QUrl(LOGIN_URL))
    owner.layout().addWidget(dialog, 1)
    player.hide()
    dialog.show()
    cancel_btn.setFocus()
    return dialog
