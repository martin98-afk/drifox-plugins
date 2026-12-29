"""每轮独立的可拖动操作预览，展示画面但不转发输入。"""

from html import escape
from time import monotonic

from PyQt5.QtCore import QByteArray, QBuffer, QIODevice, QObject, QPoint, QRect, QSize, Qt, QTimer, pyqtSignal, pyqtSlot
from PyQt5.QtGui import QColor, QImageReader, QPainter, QPixmap
from PyQt5.QtWidgets import QApplication, QFrame, QHBoxLayout, QLabel, QProgressBar, QPushButton, QVBoxLayout, QWidget
from drifox_zero.sdk import isDarkTheme

from .live import Thumbnail

_ACTION = {
    "list_windows": "查找窗口",
    "list_apps": "查看应用",
    "launch_app": "打开应用",
    "kill_app": "结束应用",
    "get_window_state": "读取窗口",
    "get_desktop_state": "查看桌面",
    "verify_state": "验证结果",
    "click": "点击",
    "double_click": "双击",
    "right_click": "右键点击",
    "type_text": "输入文字",
    "set_value": "填写内容",
    "press_key": "按键",
    "hotkey": "组合键",
    "scroll": "滚动",
    "drag": "拖动",
    "bring_to_front": "切到前台",
    "set_window_frame": "调整窗口",
    "invoke_menu": "操作菜单",
    "clipboard_read": "读取剪贴板",
    "clipboard_write": "写入剪贴板",
    "run_script": "运行脚本",
    "run_steps": "批量操作",
    "get_guide": "查看说明",
    "zoom": "放大局部",
    "parse_visual_regions": "识别画面",
    "get_browser_state": "读取网页",
    "browser_prepare": "连接浏览器",
    "browser_navigate": "打开网页",
    "browser_click": "点击网页元素",
    "browser_select": "选择网页选项",
    "browser_type": "填写网页",
    "browser_pointer": "操作网页元素",
    "browser_dialog": "处理网页对话框",
    "browser_set_input_files": "选择上传文件",
    "browser_download": "下载文件",
    "browser_motion_policy": "调整页面动效",
}


def _thumbnail(frame):
    buffer = QBuffer()
    buffer.setData(QByteArray.fromBase64(frame.encode("ascii", "ignore")))
    buffer.open(QIODevice.ReadOnly)
    reader = QImageReader(buffer)
    size = reader.size()
    if not size.isValid() or size.width() * size.height() > 32_000_000:
        return QPixmap()
    if size.width() > 1440 or size.height() > 810:
        reader.setScaledSize(size.scaled(QSize(1440, 810), Qt.KeepAspectRatio))
    pixmap = QPixmap.fromImage(reader.read())
    pixmap.setDevicePixelRatio(1)
    return pixmap


def _bounded(point, size):
    screen = QApplication.screenAt(point) or QApplication.primaryScreen()
    area = screen.availableGeometry()
    return QPoint(
        max(area.left(), min(point.x(), area.right() - size.width() + 1)),
        max(area.top(), min(point.y(), area.bottom() - size.height() + 1)),
    )


class _Grip(QWidget):
    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor("#93A2BB" if isDarkTheme() else "#74839C"))
        for x in (1, 6):
            for y in (1, 6, 11):
                painter.drawEllipse(x, y, 3, 3)


class _Notice(QWidget):
    dropped = pyqtSignal(object)
    resized = pyqtSignal()

    def __init__(self, title):
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_QuitOnClose, False)
        self.setAttribute(Qt.WA_MacAlwaysShowToolWindow)
        self.setWindowTitle("DriFox · 电脑控制")
        self.setCursor(Qt.OpenHandCursor)
        self.started = monotonic()
        self.target = self.anchor = self.offset = self.frame = self.frame_time = None
        self._frame_size = None
        self.live = Thumbnail()
        self.preview = self.collapsed = self.large = self.minimized = False
        self.app = self.phase = self.action = ""
        self.history = []
        self.steps = []
        self.executed = None
        self.title = title
        self.panel = QFrame(self)
        self.panel.setObjectName("panel")
        body = QVBoxLayout(self.panel)
        body.setContentsMargins(12, 10, 12, 10)
        body.setSpacing(6)
        header = QHBoxLayout()
        header.setSpacing(6)
        body.addLayout(header)
        grip = _Grip()
        grip.setFixedSize(10, 15)
        grip.setToolTip("按住小窗拖动")
        header.addWidget(grip)
        self.badge = QLabel()
        self.badge.setAlignment(Qt.AlignCenter)
        self.badge.setFixedSize(80, 22)
        header.addWidget(self.badge)
        self.caption = QLabel()
        self.caption.setTextFormat(Qt.PlainText)
        self.caption.setToolTip("按住拖动，可移至其他屏幕")
        header.addWidget(self.caption, 1)
        self.clock = QLabel()
        self.clock.setFixedWidth(43)
        header.addWidget(self.clock)
        self.enlarge = QPushButton("放大")
        self.fold = QPushButton("收起")
        for button in (self.enlarge, self.fold):
            button.setFixedSize(42, 24)
            button.setFocusPolicy(Qt.NoFocus)
            button.setCursor(Qt.PointingHandCursor)
            header.addWidget(button)
        self.enlarge.clicked.connect(self.toggle_size)
        self.fold.clicked.connect(self.toggle_fold)
        self.image = QLabel()
        self.image.setAlignment(Qt.AlignCenter)
        self.image.setTextFormat(Qt.PlainText)
        body.addWidget(self.image)
        summary = QHBoxLayout()
        self.main = QLabel()
        self.main.setTextFormat(Qt.PlainText)
        summary.addWidget(self.main, 1)
        self.stamp = QLabel()
        summary.addWidget(self.stamp)
        body.addLayout(summary)
        self.detail = QLabel()
        self.detail.setTextFormat(Qt.PlainText)
        body.addWidget(self.detail)
        self.step_meter = QProgressBar()
        self.step_meter.setFixedHeight(4)
        self.step_meter.setTextVisible(False)
        self.step_meter.setAccessibleName("批量操作已执行步数")
        self.step_meter.hide()
        body.addWidget(self.step_meter)
        self.dark = None
        self.layout_preview()
        self.tick()

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.offset = event.globalPos() - self.pos()
            self.setCursor(Qt.ClosedHandCursor)
            event.accept()

    def mouseMoveEvent(self, event):
        if self.offset is not None and event.buttons() & Qt.LeftButton:
            self.anchor = _bounded(event.globalPos() - self.offset, self.size())
            self.move(self.anchor)

    def mouseReleaseEvent(self, event):
        if self.offset is not None and event.button() == Qt.LeftButton:
            self.offset = None
            self.setCursor(Qt.OpenHandCursor)
            if self.anchor is not None:
                self.dropped.emit(self.anchor)

    def toggle_size(self):
        self.large = not self.large
        self.layout_preview()

    def toggle_fold(self):
        self.collapsed = not self.collapsed
        self.layout_preview()

    def layout_preview(self):
        open_view = self.preview and not self.collapsed
        self.enlarge.setVisible(open_view)
        self.enlarge.setText("缩小" if self.large else "放大")
        self.fold.setVisible(self.preview)
        self.fold.setText("展开" if self.collapsed else "收起")
        self.image.setVisible(open_view)
        self.stamp.setVisible(open_view)
        width = (720 if self.large else 464) if open_view else 352
        area = (QApplication.screenAt(self.pos()) or QApplication.primaryScreen()).availableGeometry()
        width = min(width, area.width(), max(300, (area.height() - 104) * 16 // 9 + 24))
        height = (width - 24) * 9 // 16 if open_view else 0
        self.image.setFixedSize(width - 24, height)
        self.setFixedSize(width, 100 + height if open_view else 96)
        self.panel.setGeometry(self.rect())
        self.panel.layout().activate()
        self.refresh_view()
        self.render_copy()
        self.resized.emit()

    def refresh_view(self):
        if not self.preview or self.collapsed or not self.isVisible():
            self.live.close()
            return
        if len(self.target) == 2 and self.live.update(self, self.image, self.target):
            self.image.clear()
            self.minimized = False
            self.stamp.setText("● 窗口实况")
        elif self.live.minimized or self.minimized:
            self.frame = self.frame_time = None
            self.image.setText("窗口已最小化 · 可通过控件操作\n还原窗口后恢复实况")
            self.stamp.setText("控件模式")
        elif self.frame is not None:
            if self.image.pixmap() is None or self._frame_size != self.image.size():
                self._frame_size = self.image.size()
                self.image.setPixmap(self.frame.scaled(self._frame_size, Qt.KeepAspectRatio, Qt.SmoothTransformation))
            self.stamp.setText(f"截图 · {int(monotonic() - self.frame_time)} 秒前")
        else:
            self.image.setText("正在等待目标画面" if self.phase == "running" else "暂无画面 · 等待下一次读取")
            self.stamp.clear()

    def hideEvent(self, event):
        self.live.close()
        super().hideEvent(event)

    def tick(self):
        self.refresh_view()
        seconds = int(monotonic() - self.started)
        hours, remainder = divmod(seconds, 3600)
        duration = f"{remainder // 60:02}:{remainder % 60:02}"
        self.clock.setText(f"{hours}:{duration}" if hours else duration)
        self.clock.setFixedWidth(max(43, self.clock.sizeHint().width() + 4))
        self.clock.setToolTip("本轮已用时 " + self.clock.text())
        if self.dark != isDarkTheme():
            self.dark = isDarkTheme()
            bg, border, fg, muted = (
                ("#1c2230", "#414c61", "#f5f7fc", "#b0bdd4")
                if self.dark
                else ("#ffffff", "#cfd9eb", "#182740", "#536582")
            )
            self.panel.setStyleSheet(
                f"#panel {{ background:{bg}; border:1px solid {border}; border-radius:10px; }}"
                f"QPushButton {{background:{border}; color:{fg}; border:none; border-radius:6px; font-size:12px;}}"
                "QPushButton:hover { background:#315fe4; color:white; }"
                f"QLabel {{ border:none; background:transparent; font-size:12px; color:{muted}; }}"
            )
            self.main.setStyleSheet(f"font-size:15px; font-weight:600; color:{fg}")
            self.image.setStyleSheet("background:#141923; color:#b5c3d5; border-radius:4px")

    def update_status(self, phase, data):
        self.phase = phase
        self.minimized = bool(data.get("minimized"))
        if phase in ("queued", "running"):
            if self.target != data["target"]:
                self.app = ""
                self.clear_frame()
            self.target = data["target"]
            self.executed = None
            self.action = _ACTION.get(data["action"], "电脑操作")
            self.steps = [_ACTION.get(s, "操作") for s in data["steps"] if isinstance(s, str)]
        elif phase == "waiting":
            if isinstance(data.get("app"), str):
                self.app = data["app"]
            if not data.get("preview"):
                self.clear_frame()
            else:
                self.preview = True
                if isinstance(data.get("frame"), str):
                    self.set_frame(data["frame"])
                self.layout_preview()
            self.executed = data.get("executed")

        elif phase == "closed":
            self.clear_frame()

        status, color = {
            "queued": ("等待桌面", "#995412"),
            "running": ("正在执行", "#315fe4"),
            "waiting": ("等待下一步", "#485875"),
            "closed": ("本轮结束", "#117965"),
        }[phase]
        if data.get("failed"):
            status, color = "执行出错", "#bd3945"
        elif data.get("uncertain"):
            status, color = "待验证", "#995412"
        elif data.get("cancelled"):
            status, color = "已中止", "#485875"
        if phase == "waiting" and self.action:
            outcome = "" if status == "等待下一步" else f"（{status}）"
            self.history = (self.history + [self.action + outcome])[-3:]
        if self.steps and type(self.executed) is int:
            self.step_meter.setRange(0, len(self.steps))
            self.step_meter.setValue(max(0, min(len(self.steps), self.executed)))
            self.step_meter.setStyleSheet(
                "QProgressBar { background:rgba(127,127,127,0.2); border:none; border-radius:2px; }"
                f"QProgressBar::chunk {{ background:{color}; border-radius:2px; }}"
            )
            self.step_meter.show()
        else:
            self.step_meter.hide()
        self.badge.setText(status)
        self.badge.setStyleSheet(f"background:{color}; color:white; font-weight:600; border-radius:11px")
        self.render_copy()

    def set_frame(self, data):
        pixmap = _thumbnail(data)
        if not pixmap.isNull():
            self.frame = pixmap
            self.frame_time = monotonic()
            self.image.clear()

    def clear_frame(self):
        self.live.close()
        self.frame = self.frame_time = None
        self.stamp.clear()
        self.image.clear()
        if self.preview:
            self.preview = False
            self.layout_preview()

    def render_copy(self):
        executed = self.executed
        space = self.width() - 28
        buttons = sum(48 for b in (self.fold, self.enlarge) if not b.isHidden())
        title = self.action
        if self.steps:
            count = f"{executed}/{len(self.steps)}" if isinstance(executed, int) else str(len(self.steps))
            title += f" · {count} 步"
        if self.app:
            title += "   " + self.app
        trail = "  →  ".join(self.steps or self.history)
        for label, value, width in (
            (self.caption, self.title, space - 164 - buttons),
            (self.main, title, space - (0 if self.stamp.isHidden() else 114)),
            (self.detail, trail if self.steps or len(self.history) > 1 else "DriFox  ·  电脑控制", space),
        ):
            rendered = label.fontMetrics().elidedText(value, Qt.ElideRight, max(0, width))
            label.setText(rendered)
            label.setAccessibleName(value)
            hint = "按住拖动，可移至其他屏幕" if label is self.caption else ""
            if rendered != value:
                hint = f"<p>{escape(value)}</p>" + hint
            label.setToolTip(hint)


class Progress(QObject):
    updated = pyqtSignal(object, str, object)

    def __init__(self, read_session, position=None, save_position=None):
        super().__init__()
        self.read_session = read_session
        self.save_position = save_position
        self.position = None
        if (
            isinstance(position, list)
            and len(position) == 2
            and all(type(v) is int and abs(v) < 100000 for v in position)
        ):
            self.position = QPoint(*position)
        self.notices = {}
        self.stopped = False
        self.config = {}
        self.updated.connect(self.receive, Qt.QueuedConnection)
        self.timer = QTimer(self)
        self.timer.setInterval(1000)
        self.timer.timeout.connect(self.tick)
        QApplication.instance().aboutToQuit.connect(self.stop)

    def configure(self, key, value):
        self.config[key] = value
        if key in ("show_progress", "enabled") and not value:
            self.reset()
        elif key in ("show_preview", "capture_scope"):
            for notice in self.notices.values():
                notice.clear_frame()
                notice.render_copy()

    def _title(self, key):
        window, session, _ = key
        try:
            info = self.read_session(window)
            if info.get("session_id") == session and info.get("name"):
                return " ".join(info["name"].split())
        except Exception:
            pass
        return f"会话 {session[:6]}"

    def post(self, key, phase, data):
        if not self.stopped:
            self.updated.emit(key, phase, data)

    @pyqtSlot(object, str, object)
    def receive(self, key, phase, data):
        if self.stopped or not self.config.get("enabled", True) or not self.config.get("show_progress", True):
            return
        if phase == "hide":
            self.remove(key)
            return
        notice = self.notices.get(key)
        if notice is None:
            if phase not in ("queued", "running"):
                return
            notice = self.notices[key] = _Notice(self._title(key))
            if len(self.notices) == 1:
                notice.anchor = self.position
            notice.dropped.connect(self._dropped)
            notice.resized.connect(self.arrange)
            self.timer.start()
        if notice.phase == "closed":
            return
        if not self.config.get("show_preview", True) or self.config.get("capture_scope", "window") != "window":
            data = dict(data, preview=False, frame=None)
        if phase == "frame":
            if notice.target == data.get("target") and notice.preview and data.get("frame"):
                notice.set_frame(data["frame"])
                notice.refresh_view()
            return
        notice.update_status(phase, data)
        self.arrange()
        if phase == "closed":
            QTimer.singleShot(1600, lambda: self.remove(key))

    def _dropped(self, point):
        self.position = point
        if self.save_position:
            self.save_position([point.x(), point.y()])
        self.arrange()

    def arrange(self):
        screen = QApplication.primaryScreen()
        if screen is None:
            return
        area = screen.availableGeometry().adjusted(12, 12, -12, -12)
        placed = []
        ordered = sorted(
            self.notices.values(),
            key=lambda n: (n.anchor is None, ("running", "queued", "waiting", "closed").index(n.phase)),
        )
        for notice in ordered:
            if notice.anchor is not None:
                point = _bounded(notice.anchor, notice.size())
            else:
                rect = QRect(QPoint(), notice.size())
                rect.moveBottomRight(area.bottomRight())
                for other in sorted(placed, key=lambda r: -r.bottom()):
                    if rect.intersects(other):
                        rect.moveBottom(other.top() - 8)
                if rect.top() < area.top() and placed:
                    notice.hide()
                    continue
                point = _bounded(rect.topLeft(), notice.size())
            notice.move(point)
            placed.append(notice.geometry().adjusted(-4, -4, 4, 4))
            if not notice.isVisible():
                notice.show()
                notice.refresh_view()

    def tick(self):
        for notice in self.notices.values():
            notice.tick()

    def remove(self, key):
        notice = self.notices.pop(key, None)
        if notice:
            notice.clear_frame()
            notice.hide()
            notice.deleteLater()
            if self.notices:
                self.arrange()
            else:
                self.timer.stop()

    def reset(self):
        for key in list(self.notices):
            self.remove(key)

    def stop(self):
        self.stopped = True
        self.reset()
