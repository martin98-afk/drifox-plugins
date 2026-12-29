# -*- coding: utf-8 -*-
"""quick-screenshot UI 插件：输入框按钮 → 全屏选区截图 → 复制到剪贴板。

交互流：点按钮 → grabWindow 抓指针所在屏幕底图 → 全屏遮罩窗拖框 → 松手复制剪贴板
→ InfoBar 提示。Esc/右键取消。单实例防护：重复点击先关旧遮罩窗。
按钮位置锚定新建会话按钮左侧（position="before:new_session"）。
右键按钮：隐藏主窗 → 延迟抓屏 → 选区 → 恢复主窗（截 DriFox 身后的画面）。
旧主程序无 on_right_click 参数时自动降级为纯左键。
"""

from __future__ import annotations

import inspect
import sys
from pathlib import Path
from typing import Any, Dict

from loguru import logger

PLUGIN_NAME = "quick-screenshot"
_BUTTON_ID = "quick-screenshot"
_TOOLTIP = "选区截图（左键：截图｜右键：隐藏窗口截图）"
_TOOLTIP_BASIC = "选区截图（复制到剪贴板）"

# 主窗 hide 后等 DWM 合成刷新再抓屏的延迟（ms）
_HIDE_CAPTURE_DELAY_MS = 280

# 存活遮罩窗引用（模块级，单实例防护）
_active_overlay = None
_pending_window = None
_pending_timer = None


def _icons_dir() -> Path:
    # ui/__init__.py -> ui/icons/
    return Path(__file__).resolve().parent / "icons"


def _clear_ref(overlay) -> None:
    """旧遮罩的延迟销毁不能清掉后来启动的选区。"""
    global _active_overlay
    if _active_overlay is overlay:
        _active_overlay = None


def _close_active_overlay() -> None:
    global _active_overlay, _pending_timer, _pending_window
    if _pending_timer is not None:
        _pending_timer.stop()
        _pending_timer.deleteLater()
        _pending_timer = None
    if _pending_window is not None:
        _restore_window(_pending_window)
        _pending_window = None
    if _active_overlay is not None:
        try:
            _active_overlay.close()
        except RuntimeError:
            pass
        _active_overlay = None


def _notify_result(context, message, *, failed=False):
    """选区已经关闭，只在发起截图的界面显示结果，不追随后来激活的窗口。"""
    owner = (context or {}).get("main_widget")
    if owner is None:
        return
    try:
        from drifox_zero.sdk import InfoBar, InfoBarPosition

        if not owner.isVisible():
            return
        for previous in owner.findChildren(InfoBar):
            if previous.parentWidget() is owner and previous.property("quickScreenshotResult"):
                previous.close()
        show = InfoBar.error if failed else InfoBar.success
        bar = show("选区截图", message, parent=owner, position=InfoBarPosition.BOTTOM, duration=2500)
        if bar is not None:
            bar.setProperty("quickScreenshotResult", True)
    except (ImportError, RuntimeError, TypeError, AttributeError) as exc:
        logger.debug(f"[quick-screenshot] 截图发起页已关闭或无法显示结果 {exc}")


def _notify_copy_done(context: Dict[str, Any], pixmap) -> None:
    _notify_result(context, f"已复制到剪贴板 · {pixmap.width()}×{pixmap.height()} 像素")


def _restore_window(window) -> None:
    """恢复主窗显示并尝试抢回前台（退出中窗口已销毁则静默）。"""
    try:
        window.show()
        window.raise_()
        window.activateWindow()
    except RuntimeError:
        pass  # C++ 对象已被销毁（应用退出中）


def _on_screenshot_clicked(context: Dict[str, Any]) -> None:
    _close_active_overlay()
    _start_capture(context)


def _on_screenshot_hidden_clicked(context: Dict[str, Any]) -> None:
    """等窗口合成完成再截屏。新请求可取消等待，并恢复之前隐藏的主窗。"""
    from PyQt5.QtCore import QTimer

    global _pending_timer, _pending_window
    _close_active_overlay()
    main_widget = context.get("main_widget")
    if main_widget is None:
        _start_capture(context)
        return
    window = main_widget.window()
    window.hide()
    _pending_window = window
    _pending_timer = QTimer()
    _pending_timer.setSingleShot(True)

    def capture():
        global _pending_timer, _pending_window
        _pending_timer.deleteLater()
        _pending_window = _pending_timer = None
        _start_capture(context, window)

    _pending_timer.timeout.connect(capture)
    _pending_timer.start(_HIDE_CAPTURE_DELAY_MS)


def _start_capture(context, hidden_window=None):
    """默认截取指针当前所在的屏幕，成功、取消和失败统一恢复主窗。"""
    from PyQt5.QtGui import QCursor
    from PyQt5.QtWidgets import QApplication

    global _active_overlay

    def restore():
        if hidden_window is not None:
            _restore_window(hidden_window)

    def captured(pixmap):
        restore()
        QApplication.clipboard().setImage(pixmap.toImage())
        _notify_copy_done(context, pixmap)

    try:
        from .overlay import _ScreenshotOverlay

        screen = QApplication.screenAt(QCursor.pos()) or QApplication.primaryScreen()
        if screen is None:
            raise RuntimeError("未找到可用屏幕")
        base = screen.grabWindow(0)
        if base.isNull():
            raise RuntimeError("抓屏为空，请检查系统录屏权限")
        overlay = _ScreenshotOverlay(base, screen.geometry())
        _active_overlay = overlay
        overlay.captured.connect(captured)
        overlay.cancelled.connect(restore)
        overlay.destroyed.connect(lambda: _clear_ref(overlay))
        overlay.show()
        overlay.activateWindow()
    except Exception as exc:
        _close_active_overlay()
        restore()
        logger.error(f"[quick-screenshot] 截图失败 {exc}")
        _notify_result(context, f"截图失败：{exc}", failed=True)


def _on_screenshot_command(args: str = "") -> None:
    """命令入口（/quick-screenshot 或自定义快捷键触发）。

    命令没有按钮上下文，仅记录当时激活的宿主界面。
    """
    from PyQt5.QtWidgets import QApplication

    main_widget = None
    try:
        from drifox_zero.sdk import alive_window_instances

        active = QApplication.activeWindow()
        if active is not None:
            main_widget = next(
                (w for w in alive_window_instances() if w.isVisible() and w.window() is active), None
            )
    except Exception as e:  # noqa: BLE001 — 取不到发起页也可以截图
        logger.debug(f"[quick-screenshot] 命令触发未取到宿主窗口: {e}")
    _on_screenshot_clicked({"main_widget": main_widget})


def register_ui(registry) -> None:
    """注册输入框按钮。热重载时主程序重新调用本函数。"""
    # 热重载兼容：清理旧子模块缓存（避免 Python 用旧 sys.modules 引用）
    prefix = "ui_plugin_quick_screenshot."
    stale = [k for k in sys.modules if k.startswith(prefix)]
    for k in stale:
        del sys.modules[k]

    icons = _icons_dir()
    # 旧主程序无 on_right_click 参数：signature 检测降级为纯左键模式
    try:
        params = inspect.signature(registry.register_input_button).parameters
        supports_right = "on_right_click" in params
    except (TypeError, ValueError):
        supports_right = False

    kwargs: Dict[str, Any] = dict(
        icon_path=str(icons / "screenshot.svg"),
        icon_light_path=str(icons / "screenshot_light.svg"),
        tooltip=_TOOLTIP if supports_right else _TOOLTIP_BASIC,
        on_click=_on_screenshot_clicked,
        position="before:new_session",
    )
    if supports_right:
        kwargs["on_right_click"] = _on_screenshot_hidden_clicked
    registry.register_input_button(PLUGIN_NAME, _BUTTON_ID, **kwargs)
    logger.info(
        "[quick-screenshot] 输入框按钮已注册（新建会话左侧）"
        + ("，右键=隐藏窗口截图" if supports_right else "，旧主程序无右键能力")
    )

    # 命令 handler：commands/quick-screenshot.md 注册的 FUNCTION 命令（命令名 = 文件名）
    # 挂全局处理器后，快捷键触发走 _execute_command → FunctionCommandHandlers 直达截图。
    # dict 覆盖式注册，热重载重复调用幂等。
    try:
        from drifox_zero.sdk import FunctionCommandHandlers

        FunctionCommandHandlers.register(PLUGIN_NAME, _on_screenshot_command)
    except Exception as e:  # noqa: BLE001 — 宿主无该 API 时退化为仅按钮入口
        logger.warning(f"[quick-screenshot] 命令处理器注册失败（快捷键入口不可用）: {e}")
