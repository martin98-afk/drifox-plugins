"""Null Signal 透明桌面伙伴与原始精灵帧播放器。"""

import time
from math import atan2, floor, pi
from pathlib import Path

from PyQt5 import sip
from PyQt5.QtCore import (QEasingCurve, QEvent, QPoint, QPropertyAnimation, QRect, QSettings, Qt,
                            QTimer, pyqtSignal)
from PyQt5.QtGui import QCursor, QPainter, QPixmap
from PyQt5.QtWidgets import QApplication, QLabel, QWidget

from .activity import Activity, PLUGIN, capability
from .stack import NotificationStack
from .chat import ActivityDialog
from .characters import load_character
from . import native

ROOT = Path(__file__).resolve().parent.parent
CELL_WIDTH, CELL_HEIGHT = 192, 208
ANIMATIONS = {
    "idle": (0, (1680, 660, 660, 840, 840, 1920)),
    "running-right": (1, (120,) * 7 + (220,)),
    "running-left": (2, (120,) * 7 + (220,)),
    "waving": (3, (140,) * 3 + (280,)),
    "jumping": (4, (140,) * 4 + (280,)),
    "failed": (5, (140,) * 7 + (240,)),
    "waiting": (6, (150,) * 5 + (260,)),
    "running": (7, (120,) * 5 + (220,)),
    "review": (8, (150,) * 5 + (280,)),
}
settings = QSettings("DriFoxPlugins", PLUGIN)
_window = None
# 存活窗口登记在 QApplication 上而不是本模块：热重载会换掉整代模块，模块级
# 全局随旧模块一起作废，但窗口是 Qt 对象，仍在旧模块闭包里继续跑。只按模块
# 全局判空会在新模块里再建一份，屏幕上就出现两个一模一样的伙伴。
_WINDOW_ATTR = "_chat_companion_window"

def _alive(window):
    """窗口的 C++ 对象是否还活着（Python wrapper 可能只是空壳）。"""
    if window is None:
        return False
    try:
        return not sip.isdeleted(window)
    except TypeError:
        return False


def config_snapshot():
    """读取宿主自动设置卡的生效配置，旧宿主退回 Qt 设置。"""
    read = capability("plugin.config.read")
    return read() or {} if read else {}


def save_option(key, value):
    save = capability("plugin.config.write")
    if save and config_snapshot().get(key) != value:
        save(key, value)


def fit_position(pos, size, area):
    return QPoint(max(area.left(), min(pos.x(), area.right() - size.width() + 1)),
                  max(area.top(), min(pos.y(), area.bottom() - size.height() + 1)))


def look_frame(offset):
    if offset.isNull():
        return None
    sector = floor(atan2(offset.x(), -offset.y()) * 8 / pi + 0.5) % 16
    return sector % 8, 9 + sector // 8


class NullSignalWindow(QWidget):
    changed = pyqtSignal()

    def __init__(self):
        super().__init__()
        self.setWindowTitle("Null Signal")
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setMouseTracking(True)
        self.sprite = QPixmap(str(ROOT / "assets/null-signal-spritesheet.webp"))
        if self.sprite.width() != CELL_WIDTH * 8 or self.sprite.height() != CELL_HEIGHT * 11:
            raise RuntimeError("Null Signal 精灵表缺失或无法解码")
        self.default_sprite = self.sprite
        self.notice = QLabel(self)
        self.notice.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.notice.setAlignment(Qt.AlignCenter)
        self.notice.setTextFormat(Qt.PlainText)
        self.notice.setWordWrap(True)
        self.notice.setStyleSheet(
            "background: rgba(25,36,51,238); color: white; font-size: 11px;"
            "border-radius: 6px; padding: 3px;"
        )
        self.notice.hide()
        self._notice_timer = QTimer(self, singleShot=True)
        self._notice_timer.timeout.connect(self.notice.hide)
        values = config_snapshot()
        self.visibility_mode = values.get("visibility_mode", "always")
        self.apply_sprite(values.get("sprite_path", ""))
        app = QApplication.instance()
        app.installEventFilter(self)
        app.applicationStateChanged.connect(self.application_state_changed)
        app.screenAdded.connect(self.screens_changed)
        app.screenRemoved.connect(self.screens_changed)
        for screen in app.screens():
            screen.availableGeometryChanged.connect(self.screens_changed)
        legacy_scale = round(settings.value("scale", 1., type=float) * 100)
        self.scale = max(.30, min(2., int(values.get("scale", legacy_scale)) / 100))
        self.auto = values.get("auto", settings.value("auto", True, type=bool))
        self.notifications = values.get("notifications", settings.value("notifications", True, type=bool))
        self.manual = values.get("manual", settings.value("manual", "idle"))
        if self.manual not in ANIMATIONS:
            self.manual = "idle"
        self.activity = Activity(self)
        self.activity.limit = int(values.get("notification_stack_size", 50))
        self.activity.muted = {tuple(pair) for pair in settings.value("muted", []) or []}
        self.state = self.manual if not self.auto else "idle"
        self.column = 0
        self.loops_left = 0
        self.gaze = None
        self.press = None
        self.dragging = False
        self.velocity = 0.0
        self.last_move_at = 0.0
        self.glide_anim = None
        self.timer = QTimer(self, singleShot=True)
        self.timer.timeout.connect(self.advance)
        self.gaze_timer = QTimer(self, interval=100)
        self.gaze_timer.timeout.connect(self.track_cursor)
        self.click_timer = QTimer(self, singleShot=True)
        self.click_timer.timeout.connect(self.focus_main)
        self.reconnect_timer = QTimer(self, interval=5000)
        self.reconnect_timer.timeout.connect(self.activity.connect_host)
        self.activity.changed.connect(self.activity_changed)
        flags = Qt.Tool | Qt.FramelessWindowHint | Qt.WindowDoesNotAcceptFocus
        if values.get("on_top", settings.value("on_top", True, type=bool)):
            flags |= Qt.WindowStaysOnTopHint
        if values.get("click_through", settings.value("click_through", False, type=bool)):
            flags |= Qt.WindowTransparentForInput
        self.setWindowFlags(flags)
        # macOS 的 Qt.Tool 是 NSPanel，默认 hidesOnDeactivate=YES，应用一失活就整窗隐藏；
        # 关掉才能在主窗口最小化或切到其他应用时继续常驻桌面。
        self.setAttribute(Qt.WA_MacAlwaysShowToolWindow, True)
        self.resize(round(CELL_WIDTH * self.scale), round(CELL_HEIGHT * self.scale))
        area = QApplication.primaryScreen().availableGeometry()
        pos = settings.value("position")
        if isinstance(pos, QPoint):
            screen = QApplication.screenAt(pos + self.rect().center())
            if screen:
                area = screen.availableGeometry()
        else:
            pos = area.bottomRight() - QPoint(self.width() + 28, self.height() + 20)
        self.move(fit_position(pos, self.size(), area))
        self.chat = None
        self.menu = None
        self.bubble = NotificationStack(self)
        for flag in (Qt.WindowStaysOnTopHint, Qt.WindowTransparentForInput):
            self.bubble.setWindowFlag(flag, bool(flags & flag))

    def release(self):
        """摘掉挂在 QApplication / 屏幕上的连接，作为 deleteLater 的前置。

        hide() 不会断开应用级信号：applicationStateChanged、screenAdded、
        screenRemoved 以及每块屏幕的 availableGeometryChanged 都会继续回调
        这一代模块的槽。宿主热重载时旧窗口被回收得比预期晚，这些连接就让旧
        代码一直参与事件流。
        """
        app = QApplication.instance()
        if app is not None:
            app.removeEventFilter(self)
            for signal, slot in (
                (app.applicationStateChanged, self.application_state_changed),
                (app.screenAdded, self.screens_changed),
                (app.screenRemoved, self.screens_changed),
            ):
                try:
                    signal.disconnect(slot)
                except TypeError:
                    pass
            for screen in app.screens():
                try:
                    screen.availableGeometryChanged.disconnect(self.screens_changed)
                except TypeError:
                    pass
        for timer in (self.timer, self.gaze_timer, self.reconnect_timer, self.click_timer, self._notice_timer):
            timer.stop()
        for panel in (getattr(self, "bubble", None), getattr(self, "chat", None)):
            if panel is not None:
                panel.hide()
                panel.deleteLater()

    def pin(self):
        """把已显示的伙伴窗口抬到原生置顶层级。

        Qt 改 window flag 会重设 NSWindow 的 level，所以每次改完都要重钉一次；
        未显示的窗口跳过，否则 orderFrontRegardless 会把隐藏的浮层直接顶出来。
        """
        on_top = bool(self.windowFlags() & Qt.WindowStaysOnTopHint)
        for window in (self, getattr(self, "bubble", None), getattr(self, "chat", None)):
            if window is not None and window.isVisible():
                native.pin(window, on_top)

    def _show_notice(self, text):
        self.notice.setText(text)
        self._position_notice()
        self.notice.show()
        self._notice_timer.start(3600)

    def _position_notice(self):
        width = max(1, self.width() - 4)
        height = min(max(23, self.notice.heightForWidth(width)), max(1, self.height() - 2))
        self.notice.setGeometry(2, self.height() - height - 2, width, height)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "notice"):
            self._position_notice()

    def apply_sprite(self, path):
        self.sprite_path = path
        try:
            title, pixmap = load_character(path) if path else ("Null Signal", self.default_sprite)
        except (OSError, KeyError, TypeError, ValueError) as exc:
            self._show_notice("加载失败，已切回默认伙伴")
            self.notice.setAccessibleDescription(str(exc))
            title, pixmap = "Null Signal", self.default_sprite
        self.setWindowTitle(title)
        self.gaze = None
        self.sprite = pixmap
        self.update()

    def eventFilter(self, obj, event):
        if (event.type() == QEvent.MouseButtonPress and isinstance(obj, QWidget)
                and self.isVisible() and self.visibility_mode == "demand"
                and obj is not self and not self.isAncestorOf(obj)
                and QApplication.activePopupWidget() is None):
            QTimer.singleShot(0, self.hide_if_unfocused)
        return False

    def hide_if_unfocused(self):
        active = QApplication.activeWindow()
        if active is None or (active is not self and not self.isAncestorOf(active)):
            self.hide()

    def application_state_changed(self, state):
        if self.visibility_mode == "demand" and state != Qt.ApplicationActive:
            self.hide()
        else:
            # 应用切回前台时重新压顶：macOS 会在激活变化时重排窗口层。
            self.pin()

    def area_at(self, point):
        """point 所在的可用区域；落在屏幕间隙时沿用窗口所在屏，不弹回主屏。"""
        screen = (QApplication.screenAt(point) or QApplication.screenAt(self.geometry().center())
                  or QApplication.primaryScreen())
        return screen.availableGeometry()

    def screen_area(self):
        return self.area_at(self.geometry().center())

    def screens_changed(self):
        """显示器增删或分辨率变化后，把伙伴和已打开的浮层拉回可视区。"""
        pos = fit_position(self.pos(), self.size(), self.screen_area())
        if pos != self.pos():
            self.move(pos)
            settings.setValue("position", pos)
        for panel in (getattr(self, "bubble", None), getattr(self, "chat", None)):
            if panel is not None and panel.isVisible():
                self.anchor(panel)

    def anchor(self, widget):
        area = self.screen_area()
        rect = self.geometry()
        size = widget.frameGeometry().size()
        gap = 4
        x = rect.left() + (rect.width() - size.width()) // 2
        y = rect.top() - gap - size.height()
        if y < area.top():
            y = rect.bottom() + 1 + gap
            if y + size.height() > area.bottom() + 1:
                right = rect.right() + 1 + gap
                left = rect.left() - gap - size.width()
                x = right if area.right() - rect.right() >= rect.left() - area.left() else left
                y = rect.bottom() + 1 - size.height()
        widget.move(fit_position(QPoint(x, y), size, area))

    def open_chat(self, target=None):
        self.bubble.hide()
        self.activity.connect_host()
        self.activity.sync_sessions()
        if self.chat is None:
            self.chat = ActivityDialog(self)
        self.chat.select_target(target or self.activity.active_key())
        self.chat.show()
        self.anchor(self.chat)
        self.pin()
        self.chat.raise_()
        self.chat.activateWindow()
        self.chat.input.setFocus()

    def moveEvent(self, event):
        super().moveEvent(event)
        for panel in (getattr(self, "bubble", None), getattr(self, "chat", None)):
            if panel and panel.isVisible():
                self.anchor(panel)

    def base_state(self):
        return self.activity.state if self.auto and self.activity.connected else self.manual

    def activity_changed(self):
        self.update_connection_timer()
        self.bubble.refresh()
        if self.auto and not self.dragging:
            self.play(self.base_state())
        self.changed.emit()

    def update_connection_timer(self):
        if self.isVisible() and not self.activity.connected:
            self.reconnect_timer.start()
        else:
            self.reconnect_timer.stop()

    def sync_config(self):
        """应用自动设置卡的即时改动，不需要独立控制页。"""
        values = config_snapshot()
        if not values:
            return
        self.visibility_mode = values.get("visibility_mode", "always")
        path = values.get("sprite_path", "")
        if self.sprite_path != path:
            self.apply_sprite(path)
        auto = bool(values.get("auto", self.auto))
        if auto != self.auto:
            self.set_auto(auto)
        notifications = bool(values.get("notifications", self.notifications))
        if notifications != self.notifications:
            self.set_notifications(notifications)
        scale = max(30, min(200, int(values.get("scale", round(self.scale * 100)) or 100)))
        if scale != round(self.scale * 100):
            self.set_scale(scale)
        for key, flag in (("on_top", Qt.WindowStaysOnTopHint), ("click_through", Qt.WindowTransparentForInput)):
            enabled = bool(values.get(key, bool(self.windowFlags() & flag)))
            if enabled != bool(self.windowFlags() & flag):
                self.change_flag(flag, key, enabled)
        manual = values.get("manual", self.manual)
        if manual in ANIMATIONS and manual != self.manual:
            self.set_manual(manual)
        self.activity.limit = max(10, min(200, int(values.get("notification_stack_size", 50) or 50)))
        self.activity.trim()
        self.bubble.refresh()

    def set_auto(self, enabled):
        self.auto = enabled
        settings.setValue("auto", enabled)
        if enabled:
            self.activity.connect_host()
        self.play(self.base_state())
        self.changed.emit()

    def set_manual(self, state):
        self.manual = state
        settings.setValue("manual", state)
        self.play(self.base_state())

    def set_notifications(self, enabled):
        self.notifications = enabled
        settings.setValue("notifications", enabled)
        if not enabled:
            self.bubble.hide()
        self.changed.emit()

    def play(self, state, loops=0):
        if self.state == state and self.loops_left == loops and not loops:
            return
        self.state = state
        self.column = 0
        self.loops_left = loops
        self.gaze = None
        self.schedule()
        self.update()
        self.changed.emit()

    def schedule(self):
        if self.isVisible():
            self.timer.start(ANIMATIONS[self.state][1][self.column])
            if self.state == "idle":
                self.gaze_timer.start()
            else:
                self.gaze_timer.stop()

    def advance(self):
        self.column = (self.column + 1) % len(ANIMATIONS[self.state][1])
        if self.column == 0 and self.loops_left:
            self.loops_left -= 1
            if not self.loops_left:
                self.play(self.base_state())
        self.schedule()
        self.update()

    def track_cursor(self):
        delta = QCursor.pos() - self.geometry().center()
        nearby = max(abs(delta.x()), abs(delta.y())) <= max(self.width(), self.height())
        frame = look_frame(delta) if nearby and self.sprite.height() == 2288 else None
        if self.gaze != frame:
            self.gaze = frame
            self.update()

    def paintEvent(self, event):
        col, row = self.gaze or (self.column, ANIMATIONS[self.state][0])
        source = QRect(col * CELL_WIDTH, row * CELL_HEIGHT, CELL_WIDTH, CELL_HEIGHT)
        painter = QPainter(self)
        painter.drawPixmap(self.rect(), self.sprite, source)

    def set_scale(self, percent):
        center = self.geometry().center()
        area = self.screen_area()
        self.scale = percent / 100.
        self.resize(round(CELL_WIDTH * self.scale), round(CELL_HEIGHT * self.scale))
        self.move(fit_position(center - self.rect().center(), self.size(), area))
        settings.setValue("scale", self.scale)
        settings.setValue("position", self.pos())
        self.changed.emit()

    def change_flag(self, flag, key, enabled):
        visible = self.isVisible()
        pos = self.pos()
        self.bubble.setWindowFlag(flag, enabled)
        self.setWindowFlag(flag, enabled)
        self.move(pos)
        if visible:
            self.show()
        self.pin()
        settings.setValue(key, enabled)
        self.changed.emit()

    def summon(self):
        self.activity.connect_host()
        self.show()
        settings.setValue("visible", True)
        save_option("visible", True)

    def dismiss(self):
        self.hide()
        settings.setValue("visible", False)
        save_option("visible", False)

    def set_click_through(self, enabled):
        """切换鼠标穿透；写回配置，否则下一次 sync_config 会把状态改回去。"""
        if bool(self.windowFlags() & Qt.WindowTransparentForInput) == enabled:
            return
        # 先改 flag 再写配置：写配置会广播回来触发 sync_config，
        # 那时 flag 已是新值，不会再走一次 change_flag 让窗口闪一下。
        self.change_flag(Qt.WindowTransparentForInput, "click_through", enabled)
        save_option("click_through", enabled)

    def cycle_presence(self):
        """显示 → 鼠标穿透 → 消失 → 显示。"""
        if not self.isVisible():
            self.set_click_through(False)
            self.summon()
        elif self.windowFlags() & Qt.WindowTransparentForInput:
            self.dismiss()
        else:
            self.set_click_through(True)

    def cycle_stack(self):
        """通知栏三态循环；没有通知时给一句反馈，免得按键像没反应。"""
        if not self.isVisible():
            self.summon()
        if not self.activity.cards or not self.notifications:
            self._show_notice("暂无会话通知" if self.notifications else "通知已关闭")
            return
        self.bubble.toggle_stack()

    def showEvent(self, event):
        super().showEvent(event)
        # 隐藏期间显示器可能已变换，再次显示时先拉回可视区。
        self.move(fit_position(self.pos(), self.size(), self.screen_area()))
        self.pin()
        self.update_connection_timer()
        self.schedule()
        self.bubble.refresh()
        # 应用非激活时也要收到 hover，悬停跳跃才有反应。
        native.track_hover(self)

    def hideEvent(self, event):
        self.timer.stop()
        self._notice_timer.stop()
        self.notice.hide()
        self.gaze_timer.stop()
        self.reconnect_timer.stop()
        self.click_timer.stop()
        self.bubble.hide()
        if self.chat:
            self.chat.hide()
        self.press = None
        self.dragging = False
        self.play(self.base_state())
        super().hideEvent(event)

    def closeEvent(self, event):
        self.dismiss()
        event.accept()

    def focus_main(self):
        self.play("waving", 3)
        self.restore_main()

    def restore_main(self):
        focus = capability("window.focus_main")
        if focus and focus():
            return
        restore = capability("session.focus")
        key = self.activity.active_key()
        if restore and all(key):
            restore(*key)

    def enterEvent(self, event):
        super().enterEvent(event)
        # 鼠标移上来时跳一下；播完自动回当前状态，不打断活动跟随。
        if not self.dragging:
            self.play("jumping", 1)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            if self.glide_anim is not None and self.glide_anim.state() == QPropertyAnimation.Running:
                self.glide_anim.stop()
                self.finish_glide()
            self.press = event.globalPos()
            self.origin = self.pos()
            self.previous_x = self.press.x()
            self.dragging = False
            event.accept()

    def mouseMoveEvent(self, event):
        if self.press is None:
            return
        pos = event.globalPos()
        offset = pos - self.press
        if not self.dragging and offset.manhattanLength() < QApplication.startDragDistance():
            return
        self.click_timer.stop()
        self.dragging = True
        now = time.monotonic()
        if self.last_move_at:
            self.velocity = (pos.x() - self.previous_x) / max(1e-3, now - self.last_move_at)
        self.last_move_at = now
        if pos.x() != self.previous_x or self.state not in {"running-left", "running-right"}:
            self.play("running-left" if pos.x() < self.previous_x else "running-right")
        self.previous_x = pos.x()
        # 拖拽中实时夹到光标所在屏：只按伙伴自己所在的屏算会让窗口卡在屏边界，
        # 跨屏拖不过去；不夹又会拖出可视区，松手后找不回来。
        self.move(fit_position(self.origin + offset, self.size(), self.area_at(pos)))
        event.accept()

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton and self.press is not None:
            if self.dragging:
                self.glide()
            else:
                self.click_timer.start(QApplication.doubleClickInterval())
            self.dragging = False
            self.press = None
            self.last_move_at = 0.0
            event.accept()

    def glide(self):
        """松手后按拖动速度滑一小段，模拟惯性；结束后回活动状态。"""
        target = self.pos()
        distance = max(-96, min(96, self.velocity * 0.12))
        if abs(distance) >= 6:
            target = fit_position(self.pos() + QPoint(round(distance), 0), self.size(), self.screen_area())
        if target == self.pos():
            self.finish_glide()
            return
        if self.glide_anim is None:
            self.glide_anim = QPropertyAnimation(self, b"pos", self)
            self.glide_anim.setDuration(260)
            self.glide_anim.setEasingCurve(QEasingCurve.OutCubic)
            self.glide_anim.finished.connect(self.finish_glide)
        self.glide_anim.stop()
        self.glide_anim.setStartValue(self.pos())
        self.glide_anim.setEndValue(target)
        self.glide_anim.start()

    def finish_glide(self):
        self.move(fit_position(self.pos(), self.size(), self.screen_area()))
        settings.setValue("position", self.pos())
        self.play(self.base_state())

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.click_timer.stop()
            self.press = None
            self.play("jumping", 3)
            self.restore_main()
            event.accept()

    def contextMenuEvent(self, event):
        from drifox_zero.sdk import Action, CheckableMenu

        if self.menu is None:
            menu = CheckableMenu(parent=self)

            def add(text, handler, checkable=False):
                action = Action(text, menu)
                action.setCheckable(checkable)
                action.triggered.connect(handler)
                menu.addAction(action)
                return action

            add("显示主窗口", lambda _checked: self.restore_main())
            add("会话活动与快捷追问", lambda _checked: self.open_chat())

            def toggle_notifications(checked):
                save_option("notifications", checked)
                self.set_notifications(checked)
                self.bubble.refresh()

            self.menu_notifications = add("显示活动通知", toggle_notifications, True)

            def toggle_top(checked):
                save_option("on_top", checked)
                self.change_flag(Qt.WindowStaysOnTopHint, "on_top", checked)

            self.menu_top = add("窗口置顶", toggle_top, True)
            menu.addSeparator()
            add("收起伙伴", lambda _checked: self.dismiss())
            self.menu = menu

        self.menu_notifications.setChecked(self.notifications)
        self.menu_top.setChecked(bool(self.windowFlags() & Qt.WindowStaysOnTopHint))
        self.menu.popup(event.globalPos())


def current_window():
    """当前存活的伙伴窗口，没有则返回 None（不创建）。"""
    global _window
    if _alive(_window):
        return _window
    app = QApplication.instance()
    live = getattr(app, _WINDOW_ATTR, None) if app is not None else None
    _window = live if _alive(live) else None
    return _window


def companion_window():
    global _window
    window = current_window()
    if window is None:
        window = _window = NullSignalWindow()
        app = QApplication.instance()
        if app is not None:
            setattr(app, _WINDOW_ATTR, window)
    return window


def close_companion():
    global _window
    app = QApplication.instance()
    window = current_window()
    _window = None
    if app is not None:
        setattr(app, _WINDOW_ATTR, None)
    if window is not None:
        window.release()
        window.hide()
        window.deleteLater()
