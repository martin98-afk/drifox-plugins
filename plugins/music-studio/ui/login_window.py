# -*- coding: utf-8 -*-
"""网易云网页登录窗：内嵌网易云登录页，登录后自动取 Cookie。

为什么不用扫码接口：
    扫码链路（/api/login/qrcode/*）在部分账号上返回 code=8821
    「需要行为验证码验证」——纯 API 请求没有浏览器行为特征，会被风控拦。
    网页版登录走完整浏览器环境，人机验证交给用户自己过，登录后 Cookie
    直接可见，不再受这套风控影响。

关键设计：
    - 独立 QWebEngineProfile（名字固定、cookie 持久化），与播放器页面
      那个 profile 隔离：播放器 profile 用 NoPersistentCookies，登录态
      留不住。
    - 登录成功不靠猜 URL：监听 cookieStore.cookieAdded，出现 MUSIC_U
      即视为登录完成，收集当时全部 cookie 拼成请求头交给调用方。
    - 模态对话框阻塞到完成；取消返回空串。

关闭时的坑（宿主有过 WebEngine 崩溃记录）：
    含 QWebEngineView 的窗口在**可见状态**直接销毁会走 Chromium 绑定层
    销毁链。统一先 hide + setParent(None)，再让父级回收。
"""

from __future__ import annotations

import shutil
from typing import Dict, List

from loguru import logger

LOGIN_URL = "https://music.163.com/#/login"
#: 登录态的关键 cookie
AUTH_COOKIE = "MUSIC_U"
#: profile 存储目录名（落在插件数据目录下）
PROFILE_DIR = "login_profile"


def _cookie_text(cookies: Dict[str, str]) -> str:
    return "; ".join(f"{k}={v}" for k, v in cookies.items() if k and v)


def clear_profile() -> List[str]:
    """删除登录窗的持久化 profile 目录，返回删掉的条目名。

    退出登录必须连这里一起清：登录窗用的是 ForcePersistentCookies，
    MUSIC_U 会落在这个 Chromium profile 的 Cookies 库里。只清 auth.json
    的话库里还留着登录态，用户下次点「登录网易云」，页面一打开就是已登录
    状态，表现为「退出后一点又直接登上了」。

    无法删除的条目（被浏览器进程占用等）跳过并在日志里留名，不抛异常——
    清不掉登录态是次要缺陷，不该让退出按钮直接失败。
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


def open_login_window(parent=None, on_done=None):  # noqa: ANN001
    """弹出网易云网页登录窗（非阻塞）。

    为什么不用 exec_()：
        模态 exec_() 会在 GUI 线程里开一个嵌套事件循环。QWebChannel 把
        同步 slot 的返回值送回 JS 依赖主事件循环，嵌套循环期间返回值
        可能送不出去，JS 侧就永远等不到——表现为「点了没反应」。
        这里改成 show() + 完成回调，主循环不被占用。
    """
    try:
        from PyQt5.QtCore import QUrl
        from PyQt5.QtWidgets import (
            QApplication,
            QDialog,
            QHBoxLayout,
            QLabel,
            QPushButton,
            QVBoxLayout,
        )
        from PyQt5.QtWebEngineWidgets import (
            QWebEnginePage,
            QWebEngineProfile,
            QWebEngineView,
        )
    except ImportError as e:  # noqa: BLE001
        logger.warning(f"[music-studio] 无法创建登录窗: {e}")
        return ""

    dialog = QDialog(parent)
    dialog.setWindowTitle("登录网易云音乐")
    # 网易云登录页是固定宽度布局，窗口太窄会把登录卡片裁掉右半边
    dialog.resize(900, 760)
    dialog.setModal(True)

    layout = QVBoxLayout(dialog)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(0)

    bar = QHBoxLayout()
    bar.setContentsMargins(12, 8, 12, 8)
    tip = QLabel("请登录网易云音乐，登录成功后窗口会自动关闭")
    tip.setWordWrap(True)
    bar.addWidget(tip, 1)
    cancel_btn = QPushButton("取消")
    cancel_btn.setFixedWidth(64)
    bar.addWidget(cancel_btn, 0)
    layout.addLayout(bar)

    # 独立 profile：cookie 落盘，登录态留得住
    owner = QApplication.instance() or dialog
    profile = QWebEngineProfile("music-studio-login", owner)
    profile.setHttpCacheType(QWebEngineProfile.MemoryHttpCache)
    profile.setPersistentCookiesPolicy(QWebEngineProfile.ForcePersistentCookies)
    try:
        from music_studio_core.store import _data_root

        root = (_data_root() / PROFILE_DIR)
        root.mkdir(parents=True, exist_ok=True)
        profile.setPersistentStoragePath(str(root.resolve()))
        profile.setCachePath(str((root / "cache").resolve()))
    except Exception as e:  # noqa: BLE001
        logger.warning(f"[music-studio] 登录 profile 目录设置失败: {e}")

    view = QWebEngineView(dialog)
    page = QWebEnginePage(profile, view)
    view.setPage(page)
    layout.addWidget(view, 1)

    cookies: Dict[str, str] = {}
    result: Dict[str, str] = {"cookie": ""}

    def close_window() -> None:
        # 先隐形再脱父，避开可见态销毁 WebEngine 的崩溃路径
        try:
            view.hide()
            view.setParent(None)
        except Exception:  # noqa: BLE001
            pass
        dialog.accept()  # 触发 finished → notify

    def on_cookie_added(cookie) -> None:  # noqa: ANN001
        try:
            name = bytes(cookie.name()).decode("utf-8", "ignore")
            value = bytes(cookie.value()).decode("utf-8", "ignore")
        except Exception:  # noqa: BLE001
            return
        if not name or not value:
            return
        cookies[name] = value
        if name == AUTH_COOKIE:
            result["cookie"] = _cookie_text(cookies)
            logger.info(f"[music-studio] 网页登录成功，Cookie 键: {list(cookies.keys())}")
            close_window()

    profile.cookieStore().cookieAdded.connect(on_cookie_added)

    def on_cancel() -> None:
        logger.info("[music-studio] 网页登录已取消")
        close_window()

    cancel_btn.clicked.connect(on_cancel)
    # 点窗口 X：走 rejected，直接结束
    dialog.rejected.connect(lambda: None)

    finished: Dict[str, bool] = {"done": False}

    def notify(cookie: str) -> None:
        if finished["done"]:
            return
        finished["done"] = True
        try:
            view.deleteLater()
        except Exception:  # noqa: BLE001
            pass
        if callable(on_done):
            on_done(cookie)

    # 关闭窗口 / 取消都要回调，避免调用方永远等不到结果
    def on_finished(_code: int) -> None:
        notify(result["cookie"])

    dialog.finished.connect(on_finished)

    view.setUrl(QUrl(LOGIN_URL))
    dialog.show()
    dialog.raise_()
    dialog.activateWindow()
    return None
