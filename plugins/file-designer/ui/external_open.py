# -*- coding: utf-8 -*-
"""文件拦截 — 将受支持格式文件打开默认进入文件设计预览窗口

原理（monkey patch，模式与 browser/ui/external_open.py 同构，插件进程内执行）：
- patch ``os.startfile``：Windows 打开本地文件的「事实标准」入口；
  代理只拦受支持格式，其余透传给安装时刻的入口函数（可能是 browser 的代理，
  因此两个插件无论谁先安装，链式透传都保持完整）。
- patch ``PyQt5.QtGui.QDesktopServices``：模块属性是单槽（非函数链），
  代理类包裹「安装时刻」的现有类（browser 代理类或原始类）实现链式透传。

与 browser 接管逻辑的兼容：
- 本代理函数/类用独立标记 ``_drifox_file_redirect``（不用 browser 的
  ``_drifox_redirect``），browser 热重载接管时不会误判本代理为其遗留，
  而是走 orig 兜底分支把本代理存为其调用链一环 —— 嵌套安全。

拦截行为：
- 受支持格式（大小写不敏感，含 file:// URL 解码）→ 打开 file-designer 预览窗口
- 打开失败（解析失败/窗口不可用）→ 回退原始入口打开文件，保证文件仍可见
- 其余一切（.doc/.pdf/可执行等）→ 原样透传

热重载安全：原入口函数挂代理属性 ``_drifox_file_orig_startfile`` /
``_drifox_file_orig_class``；重复安装通过标记检测幂等。

⚠️ 本模块不 patch webbrowser.open（Windows 下其内部走 os.startfile，
已被覆盖）与 bash start/explorer（进程外 ShellExecute，无法拦截，
记录为已知简化）。
"""

import os
import sys
from pathlib import Path
from typing import Any, Optional
from urllib.parse import urlsplit

from loguru import logger

# Qt 依赖延迟到工厂函数：本模块的拦截判定函数（_file_local_path）
# 需在无 Qt 环境（系统 python 单测）下可 import

# ── 幂等标记 ──────────────────────────────────────────────
_installed = False
_orig_os_startfile: Any = None
_orig_qds_class: Any = None

_DISPATCHER: Any = None
_DISPATCHER_CLASS: Any = None


def _dispatcher_class():
    """惰性构造主线程派发器类（依赖 Qt；无 Qt 环境返回 None）"""
    global _DISPATCHER_CLASS
    if _DISPATCHER_CLASS is None:
        try:
            from PyQt5.QtCore import QObject, pyqtSignal
        except Exception:
            return None

        class _MainThreadDispatcher(QObject):
            """跨线程派发器：信号 AutoConnection 自动投递到主线程事件循环。"""

            _requested = pyqtSignal(object)

            def __init__(self):
                super().__init__()
                self._requested.connect(self._handle)

            def _handle(self, fn):
                try:
                    fn()
                except Exception:
                    logger.exception("[file-redirect] 主线程派发任务异常")

            def call(self, fn):
                self._requested.emit(fn)

        _DISPATCHER_CLASS = _MainThreadDispatcher
    return _DISPATCHER_CLASS


def _get_dispatcher():
    """获取主线程派发器（须在主线程创建；不可用时返回 None 走直接调用）"""
    global _DISPATCHER
    if _DISPATCHER is None:
        try:
            from PyQt5.QtCore import QThread
            from PyQt5.QtWidgets import QApplication

            cls = _dispatcher_class()
            if cls is None:
                return None
            app = QApplication.instance()
            if app is None or QThread.currentThread() != app.thread():
                return None
            _DISPATCHER = cls()
        except Exception:
            return None
    return _DISPATCHER


# ── 目标判定 ──────────────────────────────────────────────

def _load_suffixes():
    """包内走相对导入；单测以无包方式加载本模块时按文件位置加载 formats.py。"""
    try:
        from .formats import SUPPORTED_SUFFIXES

        return tuple(SUPPORTED_SUFFIXES)
    except (ImportError, ValueError):
        import importlib.util

        spec = importlib.util.spec_from_file_location(
            "_fd_formats_for_open", str(Path(__file__).with_name("formats.py"))
        )
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return tuple(mod.SUPPORTED_SUFFIXES)

_FILE_SUFFIXES = _load_suffixes()


def _file_local_path(target: str) -> Optional[Path]:
    """若目标指向本地 .docx 文件返回其 Path，否则 None。

    接受磁盘路径（C:/a.docx）与 file:// URL（含 %20 等转义）。
    """
    t = (target or "").strip()
    if not t:
        return None
    try:
        # 保留 POSIX 绝对路径的根目录，交给标准库按当前平台解码。
        if t.lower().startswith("file://"):
            url = urlsplit(t)
            if url.netloc and url.netloc.lower() != "localhost":
                return None
            p = Path.from_uri("file://" + url.path)
        else:
            p = Path(t)
    except (OSError, ValueError):
        return None
    if p.suffix.lower() not in _FILE_SUFFIXES or "\x00" in str(p):
        return None
    return p if p.is_absolute() else None


def _open_in_designer(path: Path) -> bool:
    """显示预览窗口并加载文件；失败返回 False（由调用方回退系统打开）。"""
    from app.plugins.registries.ui_plugin_registry import UIPluginRegistry

    registry = UIPluginRegistry.get_instance()
    card = registry.get_floating_card_widget("file-designer")
    if card is None or not card.isVisible():
        registry.toggle_floating_card("file-designer")
        card = registry.get_floating_card_widget("file-designer")
    if card is None:
        # 兜底：模块级单例（热重载后 registry 缓存缺失时）
        try:
            from .docx_window import _get_current_card

            card = _get_current_card()
        except Exception:
            card = None
    if card is None:
        return False
    return bool(card.open_path(str(path)))


def open_in_system(path):
    """绕过全部拦截代理，系统级打开（供「用系统程序打开」菜单项）"""
    _shell_open(str(path))


def _try_intercept(target: Any) -> bool:
    """受支持格式拦截决策：命中且窗口打开成功返回 True；否则 False（调用方透传）。"""
    try:
        s = target.toString() if hasattr(target, "toString") else str(target)
    except Exception:
        return False
    path = _file_local_path(s)
    if path is None:
        return False

    def _open():
        try:
            if _open_in_designer(path):
                logger.info(f"[file-redirect] 已拦截 → 文件设计预览: {path.name}")
                return
        except Exception:
            logger.exception("[file-redirect] 预览打开异常")
        _fallback_open(path)

    disp = _get_dispatcher()
    if disp is not None:
        disp.call(_open)
    else:
        _open()
    return True  # 已接管：无论窗口成败都不再走系统入口（失败由 _fallback_open 兜底）


def _fallback_open(path: Path):
    """窗口打开失败时系统级打开（不走任何 startfile 代理，防回环）。"""
    logger.warning(f"[file-redirect] 预览打开失败，系统级打开: {path}")
    _shell_open(str(path))


def _shell_open(path: str) -> bool:
    """系统级打开：不经过 webbrowser / QDesktopServices / os.startfile 任何代理。

    Windows 走 ShellExecuteW；macOS 走 open；Linux 桌面走 xdg-open。
    """
    try:
        if sys.platform == "win32":
            import ctypes

            rc = ctypes.windll.shell32.ShellExecuteW(None, "open", path, None, None, 1)
            if rc > 32:
                return True
            logger.warning(f"[file-redirect] ShellExecuteW 失败 rc={rc}: {path[:80]}")
            return False
        if sys.platform == "darwin":
            import subprocess

            subprocess.Popen(["open", path])
            return True
        import subprocess

        subprocess.Popen(["xdg-open", path])
        return True
    except Exception:
        logger.exception(f"[file-redirect] 系统级打开异常: {path[:80]}")
        return False


# ── 代理 ─────────────────────────────────────────────────

def _redirect_os_startfile(filepath):
    """os.startfile 代理：拦受支持格式 → 预览窗口；其余透传（可能透传给 browser 代理）。"""
    try:
        if _try_intercept(filepath):
            return None
    except Exception:
        logger.exception("[file-redirect] startfile 拦截决策异常，放行")
    return _orig_os_startfile(filepath)


_redirect_os_startfile._drifox_file_redirect = True  # type: ignore[attr-defined]


class _RedirectDesktopServices:
    """QDesktopServices 代理类：openUrl 拦受支持格式，其余转交安装时刻的现有类。

    注意模块属性是单槽：本类包裹 prev_class（browser 代理类或原始类），
    保证替换后 browser 侧拦截链不断。
    """

    _drifox_file_redirect = True
    _drifox_file_orig_class: Any = None

    @staticmethod
    def openUrl(url) -> bool:
        try:
            s = url.toString() if hasattr(url, "toString") else str(url)
        except Exception:
            s = str(url)
        try:
            if _file_local_path(s) is not None:
                _try_intercept(s)
                return True
        except Exception:
            logger.exception("[file-redirect] openUrl 拦截决策异常，放行")
        orig_class = _RedirectDesktopServices._drifox_file_orig_class
        return orig_class.openUrl(url)


# ── 安装 ─────────────────────────────────────────────────


def _get_qtgui():
    try:
        import PyQt5.QtGui as _qtgui

        return _qtgui
    except Exception:
        return None


def install_redirect() -> bool:
    """安装 文件拦截（register_ui 时调用）。幂等。

    嵌套原则：把「安装时刻」的入口函数/类原样存为 orig（无论是原始实现
    还是 browser 已装的代理），本代理只处理受支持格式、其余原样转交。
    """
    global _installed, _orig_os_startfile, _orig_qds_class

    if _installed:
        _get_dispatcher()
        return True

    _get_dispatcher()

    # 1) patch os.startfile（Windows；其余平台无此入口直接跳过）
    if hasattr(os, "startfile"):
        prev_sf = os.startfile
        if not getattr(prev_sf, "_drifox_file_redirect", False):
            if _orig_os_startfile is None:
                _orig_os_startfile = prev_sf
            _redirect_os_startfile._drifox_file_orig_startfile = _orig_os_startfile  # type: ignore[attr-defined]
            os.startfile = _redirect_os_startfile  # type: ignore[assignment]
            logger.info("[file-redirect] os.startfile 代理已安装")

    # 2) patch PyQt5.QtGui.QDesktopServices（代理类包裹现有类）
    qtgui = _get_qtgui()
    if qtgui is not None:
        prev_qds = qtgui.QDesktopServices
        if not getattr(prev_qds, "_drifox_file_redirect", False):
            if _orig_qds_class is None:
                _orig_qds_class = prev_qds
            _RedirectDesktopServices._drifox_file_orig_class = _orig_qds_class
            qtgui.QDesktopServices = _RedirectDesktopServices
            logger.info("[file-redirect] QDesktopServices 代理已安装")

    _installed = True
    return True
