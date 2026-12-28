from drifox_zero.sdk import pool_for
from PyQt5.QtCore import Qt, QTimer, QPointF, QRectF
from PyQt5.QtGui import QPainter, QBrush, QPen, QColor, QFont, QLinearGradient, QImage, QPainterPath
from PyQt5.QtWidgets import QPushButton, QWidget
from pathlib import Path
from math import *
import time, json, re
from PyQt5.QtCore import QProcess, QProcessEnvironment
from PyQt5.QtGui import QFontMetrics

SERVICE = "service.desktop-studio:layout"
HERE = Path(__file__).parent
import os, sys, shutil, subprocess

_DEPS = HERE.parent / "deps"
_PLATFORM = "win32" if sys.platform == "win32" else ("darwin" if sys.platform == "darwin" else "linux")


def find_python():
    """找能 import moderngl 和 numpy 的解释器，返回 (可执行文件, 需要前置的 PYTHONPATH 目录)。"""
    paths = [str(p) for p in (_DEPS / _PLATFORM, _DEPS) if p.is_dir()]
    root = HERE.parent.parent
    candidates = [
        os.environ.get("DRIFOX_DEMO_PYTHON"),
        os.environ.get("DRIFOX_EVENT_DECK_PYTHON"),
        str(Path.home() / ".drifox" / "runtimes" / "event-deck" / "bin" / ("python.exe" if _PLATFORM == "win32" else "python")),
    ]
    rt = root / "python-runtime" / "deps" / _PLATFORM
    if _PLATFORM == "win32":
        candidates.append(str(rt / "python.exe"))
    else:
        candidates += [str(rt / "python3"), str(rt / "bin" / "python3.14")]
    candidates += [shutil.which(n) for n in (("python3.14", "python3", "python") if _PLATFORM != "win32" else ("python.exe", "python"))]
    env = os.environ.copy()
    if paths:
        env["PYTHONPATH"] = os.pathsep.join(paths + ([env["PYTHONPATH"]] if env.get("PYTHONPATH") else []))
    seen = set()
    for exe in candidates:
        if not exe or exe in seen or not Path(exe).is_file():
            continue
        seen.add(exe)
        try:
            probe = subprocess.run([exe, "-c", "import moderngl, numpy"], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=20)
        except Exception:
            continue
        if probe.returncode == 0:
            return exe, paths
    return None, paths


_PYTHON = None


def _resolve_python():
    global _PYTHON
    if _PYTHON is None:
        _PYTHON = find_python()
    return _PYTHON


def key(parent, s, n, fn, primary=False):
    b = QPushButton(s, parent)
    b.setObjectName(n)
    b.clicked.connect(fn)
    a = "background: #ffdeae;color:#080711;" if primary else "background:rgba(13,15,28,193);color:white;"
    b.setStyleSheet(
        "QPushButton{"
        + a
        + 'border:1px solid rgba(236,245,255,90);border-radius:24px;font:600 17px "PingFang SC"}QPushButton:hover{background:#fff1dc;color:#141212}'
    )
    return b


from PyQt5.QtCore import QEvent, QTimer, pyqtSignal
from PyQt5.QtGui import QPolygonF, QRadialGradient, QConicalGradient, QPalette, QTextCursor
from PyQt5.QtWidgets import QPlainTextEdit, QAbstractButton, QFrame

ICE = "#8dece9"
GOLD = "#ffbf77"


def linear(y, end, *cs):
    g = QLinearGradient(0, y, 0, end)
    for i, c in enumerate(cs):
        g.setColorAt(i / (len(cs) - 1), QColor(c))
    return g


def poly(p, xy, fill, edge=None, width=1):
    p.setBrush(QBrush(QColor(fill) if isinstance(fill, str) else fill))
    p.setPen(QPen(QColor(edge), width) if edge else Qt.NoPen)
    p.drawPolygon(QPolygonF([QPointF(x, y) for x, y in xy]))


def seg(p, x1, y1, x2, y2, c, w=1):
    p.setPen(QPen(QColor(c), w, Qt.SolidLine, Qt.RoundCap))
    p.drawLine(QPointF(x1, y1), QPointF(x2, y2))


def label(p, s, x, y, n, color, center=False, bold=False, limit=None):
    f = QFont("Menlo" if s.isascii() else "PingFang SC")
    f.setPixelSize(n)
    f.setWeight(73 if bold else 55)
    met = QFontMetrics(f)
    if limit is not None:
        s = met.elidedText(s, Qt.ElideRight, int(limit))
    p.setPen(QColor(color))
    p.setFont(f)
    p.drawText(QPointF(x - (met.horizontalAdvance(s) * 0.5 if center else 0), y), s)


def disc(p, x, y, r, b, edge=None, w=1):
    p.setPen(QPen(QColor(edge), w) if edge else Qt.NoPen)
    p.setBrush(QBrush(QColor(b) if isinstance(b, str) else b))
    p.drawEllipse(QPointF(x, y), r, r)


def arc(p, x, y, r, a, d, c, w=2):
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(QColor(c), w))
    p.drawArc(QRectF(x - r, y - r, 2 * r, 2 * r), int(a * 16), int(d * 16))


def sweep(p, x, y, r, t, color):
    grad = QConicalGradient(x, y, -t * 75)
    for pos, k in ((0, 130), (0.001, 89), (0.19, 0), (1, 0)):
        a = QColor(color)
        a.setAlpha(k)
        grad.setColorAt(pos, a)
    disc(p, x, y, r, grad)
    seg(p, x, y, x + cos(t * 75 * pi / 180) * r, y + sin(t * 75 * pi / 180) * r, color, 1.3)


class FlightInput(QPlainTextEdit):
    transmit = pyqtSignal()

    def __init__(self, parent):
        super().__init__(parent)
        self.setObjectName("orionCommand")
        self.setAccessibleName("星舰指令输入框")
        self.setFrameShape(QFrame.NoFrame)
        self.setTabChangesFocus(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setStyleSheet("""QPlainTextEdit#orionCommand { background:transparent; color:#f1fbff; border:none; font: 500 21px "PingFang SC"; padding:0; selection-background-color:#176879; }
        QScrollBar:vertical { width:5px; background:transparent; }
        QScrollBar::handle:vertical { background:#366375; border-radius:2px; min-height:10px; }
        QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {height:0;}""")
        self.viewport().setAutoFillBackground(False)
        self.document().setDocumentMargin(0)
        self.setPlaceholderText("输入消息，按回车发送…")
        pal = self.palette()
        pal.setColor(QPalette.PlaceholderText, QColor("#92b7c8"))
        self.setPalette(pal)
        self.composing = False

    def inputMethodEvent(self, event):
        self.composing = bool(event.preeditString())
        super().inputMethodEvent(event)

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Return, Qt.Key_Enter):
            if self.composing:
                super().keyPressEvent(event)
            elif event.modifiers() & Qt.ShiftModifier:
                self.textCursor().insertBlock()
            elif not event.isAutoRepeat():
                self.transmit.emit()
            event.accept()
            return
        super().keyPressEvent(event)


class Ignition(QAbstractButton):
    def __init__(self, panel):
        super().__init__(panel)
        self.console = panel
        self.setCursor(Qt.PointingHandCursor)
        self.setObjectName("ignite")
        self.setAccessibleName("点火发送")
        self.setFocusPolicy(Qt.StrongFocus)
        self.setFixedSize(136, 136)

    def hitButton(self, point):
        return (point.x() - 68) ** 2 + (point.y() - 68) ** 2 <= 63**2

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.translate(68, 68)
        panel = self.console
        live = panel.bridge.running
        hot = panel.count > 0 or self.underMouse() or self.hasFocus() or live
        accent = "#ff8063" if live else "#ffba62"
        t = time.monotonic() - panel.bridge.start
        pulse = 0.5 + 0.5 * sin(t * (7 if live else 2.5))
        disc(p, 0, 0, 65, linear(-64, 67, "#293a4c", "#070c12", "#1c3242"), "#41515f")
        disc(p, 0, 0, 61, "#02080e", "#020409", 2)
        for i in range(48):
            arc(p, 0, 0, 58, i * 7.5, 4.7, accent if (i - 4) % 24 < 17 else "#334756", 3.3 if i % 6 else 5.2)
        arc(p, 0, 0, 61, -t * 120, 68, "#ffefe2", 1.8) if live else None
        glow = QRadialGradient(0, 0, 62)
        glow.setColorAt(0, QColor(255, 117, 43, 188))
        glow.setColorAt(0.74, QColor(255, 89, 24, int((198 if hot else 88) + 44 * pulse)))
        glow.setColorAt(1, QColor(255, 89, 24, 0))
        disc(p, 0, 0, 62, glow)
        if self.isDown():
            p.scale(0.93, 0.93)
        disc(p, 0, 0, 48, linear(-49, 48, "#ffe9b2", "#ffa34f", "#9a350d"), accent, 1)
        cols = (
            ("#ff9a72", "#eb5233", "#c63221")
            if live
            else ("#ffdf95", "#ffae52", "#f87b25")
            if hot
            else ("#ffdb98", "#f9af5d", "#e77930")
        )
        disc(p, 0, 0, 44.5, linear(-44, 45, *cols), "#ffeead", 1.1)
        ink = "#321a0f"
        if live:
            p.setBrush(QColor(ink))
            p.setPen(Qt.NoPen)
            p.drawRoundedRect(QRectF(-10, -25, 20, 20), 3, 3)
        else:
            poly(p, [(0, -33), (17, -4), (0, -11), (-17, -4)], ink)
            poly(p, [(0, -8), (4, -6), (0, 0), (-4, -6)], ink)
        label(p, "停止" if live else "发送", 0, 23, 19, ink, True, True)
        p.end()


class FlightConsole(QWidget):
    """Own only the flight composer, keeping the desktop draft and attachments untouched."""

    def __init__(self, parent, bridge, snap, drafts):
        super().__init__(parent)
        self.setObjectName("orionConsole")
        self.bridge = bridge
        self.drafts = drafts
        self.model = snap.get("model_name") or "未选择模型"
        self.count = 0
        self.warning = ""
        self.last_type = -10.0
        self.sending = False
        self.setFixedHeight(170)
        self.editor = FlightInput(self)
        self.editor.textChanged.connect(self.changed)
        self.editor.transmit.connect(self.submit)
        self.editor.installEventFilter(self)
        self.editor.setToolTip("回车发送，Shift + 回车换行。观测站草稿和聊天草稿分开保存。")
        self.send = Ignition(self)
        self.send.clicked.connect(self.press)
        self.attach = QPushButton("＋ 附件", self)
        self.attach.setObjectName("flightAttach")
        self.attach.setToolTip("先输入消息，再选文件并发送。不会发送原聊天的附件。")
        self.attach.setCursor(Qt.PointingHandCursor)
        self.attach.setStyleSheet(
            'QPushButton#flightAttach{background:transparent;color:#a6cdd9;border:0;font: 600 14px "PingFang SC"}QPushButton#flightAttach:hover{color:#fff3ce;}QPushButton#flightAttach:disabled{color:#58707c}'
        )
        self.attach.clicked.connect(lambda _: self.submit(True))
        if drafts.get(bridge.sid):
            self.editor.setPlainText(drafts[bridge.sid])
            self.editor.moveCursor(QTextCursor.End)
        self.refresh_state()
        self.timer = QTimer(self)
        self.timer.setInterval(50)
        self.timer.timeout.connect(self.animate)
        self.timer.start()

    def refresh_state(self):
        busy = self.bridge.running
        self.send.setAccessibleName("停止生成" if busy else "发送指令")
        self.send.setToolTip("停止这次生成" if busy else "发送到当前会话")
        self.attach.setEnabled(not busy)
        self.send.update()
        self.update()

    def animate(self):
        if self.isVisible():
            self.update()
            self.send.update()

    def eventFilter(self, obj, ev):
        if obj is self.editor and ev.type() in (QEvent.FocusIn, QEvent.FocusOut):
            self.update()
        return super().eventFilter(obj, ev)

    def press(self):
        if not self.bridge.running:
            self.submit()
            return
        try:
            sid = self.bridge.sid
            state = self.bridge.api("state", session_id=sid)
            rid = state.get("request_id")
            if rid and state.get("running"):
                self.bridge.api("stop", session_id=sid, request_id=rid)
            else:
                self.bridge.running = False
                self.refresh_state()
        except RuntimeError, ValueError, OSError:
            self.warning = "当前会话已切换，请返回对话"

    def changed(self):
        value = self.editor.toPlainText()
        self.count = len(value)
        self.last_type = time.monotonic()
        if value:
            self.drafts[self.bridge.sid] = value
        else:
            self.drafts.pop(self.bridge.sid, None)
        self.warning = ""
        self.update()

    def submit(self, files=False):
        b = self.bridge
        if self.sending or b.retired:
            return
        if b.running:
            self.warning = "正在接收，请稍后发送"
            return
        text = self.editor.toPlainText()
        self.editor.setFocus()
        if not text.strip():
            self.warning = "请先输入消息"
            return
        if text.strip() == "/orion":
            self.editor.clear()
            QTimer.singleShot(0, b.close_if_live)
            return
        if text.lstrip().startswith("/"):
            self.warning = "请返回对话执行斜杠命令"
            return
        self.sending = True
        try:
            if b.api("attention", session_id=b.sid):
                QTimer.singleShot(0, b.close_if_live)
                return
            result = b.api("send", session_id=b.sid, text=text, with_attachments=bool(files))
            if b.retired:
                return
            if result.get("accepted"):
                if self.editor.toPlainText() == text:
                    self.editor.clear()
                self.editor.setFocus()
            elif not files:
                self.warning = "未发送，请返回对话检查模型或会话状态"
        except PermissionError:
            self.warning = "会话已切换，请返回对话"
        except BlockingIOError:
            self.warning = "会话忙，请稍后再发送"
        except ValueError, RuntimeError, OSError:
            self.warning = "未发送，请返回对话检查会话"
        finally:
            self.sending = False

    def sides(self):
        return min(235, max(152, int(self.width() * 0.164)))

    def resizeEvent(self, event):
        W, H = self.width(), self.height()
        s = self.sides()
        self.editor.setGeometry(s + 36, 59, W - 2 * s - 72, 61)
        self.send.move(int(W - s / 2) - 68, 22)
        self.attach.setGeometry(s + 24, H - 45, 78, 27)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        W, H = self.width(), self.height()
        s = self.sides()
        r = W - s
        now = time.monotonic()
        b = self.bridge
        t = now - b.start
        live = b.running
        signal = 0 if b.sent is None else max(0, 1 - (now - b.sent) / 1.8)
        gain = max(0, 1 - (now - self.last_type) * 2.1)
        edge = GOLD if self.warning else ICE
        p.fillRect(self.rect(), QColor("#040812"))
        # Machined aluminium rails with a recessed central text display.
        poly(
            p,
            [(0, 1), (s - 32, 1), (s - 10, 15), (r + 10, 15), (r + 32, 1), (W, 1), (W, H), (0, H)],
            linear(0, H, "#425166", "#172632", "#0b1521", "#12202e"),
            "#647384",
        )
        for side in [1, -1]:
            p.save()
            if side < 0:
                p.translate(W, 0)
                p.scale(-1, 1)
            poly(
                p,
                [(0, 7), (s - 36, 7), (s - 5, 32), (s - 5, H - 32), (s - 32, H - 6), (0, H - 6)],
                linear(5, H, "#1e2b3b", "#0a131d", "#162331"),
                "#050a10",
                2,
            )
            seg(p, 0, 9, s - 38, 9, "#94aec4", 1.2)
            seg(p, 0, 12, s - 41, 12, "#29394d")
            for i in range(5):
                x = s - 54 - i * 15
                seg(p, x, 6, x + 6, 6, GOLD if side == -1 else ICE, 2.4)
            for x, y in [(15, 25), (15, H - 22), (s - 26, 32), (s - 26, H - 32)]:
                disc(p, x, y, 3, "#060a10", "#516174", 1)
                seg(p, x - 1, y + 1, x + 1, y - 1, "#667180", 0.9)
            if s >= 189:
                for i in range(11):
                    y = 51 + 8 * i
                    seg(p, 16, y, 26, y - 3, "#02060c", 4)
                    seg(
                        p,
                        16,
                        y,
                        26,
                        y - 3,
                        ("#6ce3da" if side == 1 else "#f7a350")
                        if i >= 9 - int(8 * max(signal, gain, 0.25 + 0.21 * sin(4 * t + i * 0.29) if live else 0))
                        else "#365266",
                        2.4,
                    )
            p.restore()
        # Scanning scope. Blips map to the current sky's three visual parameters.
        p.save()
        p.translate(s / 2, 89)
        disc(p, 0, 0, 64, linear(-64, 64, "#64798c", "#0a1220", "#435569"), "#070b13", 2)
        disc(p, 0, 0, 60, "#040c16", "#142637")
        disc(p, 0, 0, 48, "#041d27", "#46898f", 1.2)
        for i in range(60):
            a = i * pi / 30
            h = 51 if i % 5 == 0 else 54
            seg(
                p,
                h * cos(a),
                h * sin(a),
                57 * cos(a),
                57 * sin(a),
                ICE if i % 5 == 0 else "#486575",
                1.65 if i % 5 == 0 else 1,
            )
        for i in (15, 31, 44):
            arc(p, 0, 0, i, 0, 360, "#245260", 0.85)
        for a in range(0, 360, 45):
            seg(p, 0, 0, 48 * cos(radians(a)), 48 * sin(radians(a)), "#224656", 0.9)
        sweep(p, 0, 0, 47, t, ICE)
        for n, (x, y) in enumerate(((26, -15), (-25, 7), (12, 33))):
            if b.sky[n] > 0.1:
                disc(p, x, y, 5, QColor(100, 233, 238, 47))
                disc(p, x, y, 2.2, GOLD if n == 1 else ICE)
        p.rotate(17 * b.position[0] - 7 + 5 * sin(t * 0.4))
        poly(p, [(0, -14), (9, 9), (0, 5), (-9, 9)], "#d6ffff")
        p.restore()
        # The input glass and telemetry are independent of the host theme.
        points = [
            (s, 40),
            (s + 20, 20),
            (r - 20, 20),
            (r, 40),
            (r, H - 32),
            (r - 20, H - 12),
            (s + 20, H - 12),
            (s, H - 32),
        ]
        poly(p, points, linear(20, H, "#0e2531", "#081722", "#08131e"), "#426377", 1.25)
        for i in range(s + 24, r - 15, 26):
            seg(p, i, 56, i, H - 53, "#0e222f", 0.7)
        for i in range(60, H - 51, 18):
            seg(p, s + 18, i, r - 18, i, "#0e222f", 0.7)
        for x, m in [(s, 1), (r, -1)]:
            cc = edge if self.editor.hasFocus() or live else "#5f8c9c"
            seg(p, x, 56, x, 40, cc, 2.5)
            seg(p, x, 40, x + m * 20, 20, cc, 2.5)
            seg(p, x + m * 20, 20, x + m * 49, 20, cc, 2.5)
            seg(p, x, H - 44, x, H - 32, cc, 1.8)
            seg(p, x, H - 32, x + m * 20, H - 12, cc, 1.8)
        for y in (51, H - 50):
            seg(p, s + 20, y, r - 20, y, "#284658")
        disc(p, s + 33, 36, 6, QColor(93, 243, 210, 39))
        disc(p, s + 33, 36, 3.3, edge)
        title = self.warning or ("正在接收" if live else "星舰通信")
        label(p, title, s + 48, 42, 15, edge, bold=True, limit=W - 2 * s - 135)
        if not self.warning and W - 2 * s > 540:
            seg(p, s + 134, 30, s + 134, 42, "#395664")
            label(p, self.model, s + 151, 42, 14, "#adc6d4", limit=W - 2 * s - 319)
        amp = 14 if live else 3.2
        for i in range(21):
            x = r - 110 + i * 4
            dy = 1.5 + (0.21 + 0.79 * sin(t * 4 + i * 0.69) ** 2) * (0.54 + 0.46 * cos(t * 2 + i * 0.34)) * min(
                9, amp + gain * 7
            )
            seg(p, x, 37 - dy, x, 37 + dy, edge if live or gain > 0.1 else "#638e9e", 1.8)
        label(p, "Shift + 回车换行", s + 119, 144, 14, "#89a5b8")
        if W - 2 * s > 555:
            label(p, "回车发送", s + 268, 144, 14, "#89a5b8")
        label(p, f"{self.count:03d}  /  TX {b.rev:02d}", r - 148, 144, 14, ICE if live else "#9fc4d0")
        if signal:
            xx = s + 24 + (W - 2 * s - 48) * (1 - signal)
            seg(p, max(s + 28, xx - 80), H - 12, xx, H - 12, GOLD, 2.7)
        p.end()


class Bridge(QWidget):
    """The host remains the only owner of the input and of the running request."""

    def __init__(self, parent, exit, session):
        super().__init__(parent)
        self.setObjectName("bridge")
        self.setMinimumSize(780, 390)
        self.start = time.monotonic()
        self.api = session
        self.close_if_live = lambda: None if self.retired else exit()
        self.snap = session("open")
        self.sid = self.snap["session_id"]
        self.flight = None
        self.sent = None
        self.running = bool(self.snap.get("running"))
        self.rev = 0
        self.msg = ""
        self.name = "深空航线"
        self.shipments = 0
        self.failed = ""
        self.retired = False
        self.cues = []
        self.switches = [False] * 3
        self.position = [0.0] * 3
        self.sky = [0.0, 0.0, 0.0]
        self.want = [0.0, 0.0, 0.0]
        self.btn = [
            key(self, s, n, lambda _, i=i: self.fire(i), i == 2)
            for i, (s, n) in enumerate([("翻转视角", "turn"), ("靠近黑洞", "push"), ("启动跃迁   ↗", "jump")])
        ]
        self.escape = key(self, "返回对话    ↗", "leave", exit)
        self.refresh = QTimer(self)
        self.refresh.setSingleShot(True)
        self.refresh.timeout.connect(self.sync)
        self.unsub = session("events", session_id=self.sid, callback=self.notice)
        self.destroyed.connect(lambda _, off=self.unsub: off())
        self.img = None
        self.buffer = bytearray()
        self.busy = False
        self.child = QProcess(self)
        self.child.readyReadStandardOutput.connect(self.paint_next)
        self.child.readyReadStandardError.connect(self.drain_error)
        self.child.errorOccurred.connect(self.offline)
        self.child.finished.connect(self.offline)
        python, deps_paths = _resolve_python()
        if python:
            env = QProcessEnvironment.systemEnvironment()
            if deps_paths:
                old = env.value("PYTHONPATH")
                env.insert("PYTHONPATH", os.pathsep.join(deps_paths + ([old] if old else [])))
            self.child.setProcessEnvironment(env)
            self.child.start(python, ["-u", str(HERE / "compute.py")])
        else:
            self.failed = "图形渲染未启动：未找到带 moderngl/numpy 的 Python 3.14。请安装 python-runtime 插件或设置 DRIFOX_DEMO_PYTHON。"
        self.timer = QTimer(self)
        self.timer.setInterval(27)
        self.timer.setTimerType(Qt.PreciseTimer)
        self.timer.timeout.connect(self.tick)
        self.timer.start()
        self.last = self.start
        self.framecount = 0
        self.lastframe = self.start
        self.ended = ""
        self.fresh = False

    def drain_error(self):
        self.child.readAllStandardError()

    def offline(self, *args):
        if self.retired:
            return
        self.failed = "图形渲染未启动，请检查 Python 依赖和 OpenGL 环境。"
        self.timer.stop()
        self.update()

    def paint_next(self):
        self.buffer.extend(bytes(self.child.readAllStandardOutput()))
        if len(self.buffer) < 1440 * 718 * 4:
            return
        self.img = QImage(bytes(self.buffer), 1440, 718, QImage.Format_RGBA8888).copy()
        self.buffer.clear()
        self.busy = False
        self.lastframe = time.monotonic()
        self.framecount += 1
        self.update()

    def retire_live(self):
        if self.retired:
            return
        self.retired = True
        self.timer.stop()
        if hasattr(self, "console"):
            self.console.timer.stop()
        self.refresh.stop()
        self.unsub()
        if self.child.state() != QProcess.NotRunning:
            self.child.kill()

    def notice(self, ev):
        if self.retired or ev.get("session_id") != self.sid:
            return
        what = ev.get("type")
        if what in ("permission_requested", "question_requested"):
            QTimer.singleShot(0, self.close_if_live)
            return
        if what == "stream_chunk" and self.flight is not None:
            self.fresh = True
        if what == "run_started":
            self.rev += 1
            self.shipments += 1
            self.sent = time.monotonic()
            if self.flight is None:
                self.flight = self.sent
            self.switches[:] = [False, False, False]
            self.btn[0].setText("旋转星图")
            self.btn[1].setText("靠近观察")
            self.btn[2].setText("启动跃迁   ↗")
            self.msg = ""
            self.running = True
            self.ended = ""
            self.fresh = False
            self.refresh.start(0)
        elif what in ("run_finished", "run_stopped"):
            self.running = False
            self.ended = "生成已停止" if what == "run_stopped" else ""
            self.refresh.start(28)
        elif self.flight is not None and what in ("stream_chunk", "messages_updated", "stream_started"):
            if not self.refresh.isActive():
                self.refresh.start(38)
        if what in ("run_started", "run_finished", "run_stopped") and hasattr(self, "console"):
            self.console.refresh_state()

    @staticmethod
    def body(value):
        if isinstance(value, str):
            return value
        if isinstance(value, list):
            return "".join(
                str(s.get("text", ""))
                for s in value
                if isinstance(s, dict) and s.get("type") in ("input_text", "output_text", "text")
            )
        return ""

    def sync(self):
        if self.retired:
            return
        try:
            state = self.api("state", session_id=self.sid)
        except RuntimeError, PermissionError, ValueError:
            self.failed = "当前会话已切换，请返回后重新打开观测站。"
            self.msg = ""
            self.update()
            return
        turns = state.get("messages", [])
        last = next((i for i in range(len(turns) - 1, -1, -1) if turns[i].get("role") == "user"), -1)
        if last < 0:
            return
        prompt = self.body(turns[last].get("content"))
        found = re.search(r"(?:坐标|目标|目的地|飞往|前往)[，,：:为\s]*([一-龥a-zA-Z0-9·]{1,9})", prompt)
        if found:
            self.name = found[1]
        elif "猎户座" in prompt:
            self.name = "猎户座"
        if self.running and not self.fresh:
            return
        data = self.body((state.get("stream") or {}).get("text")) if self.running else ""
        final = next(
            (
                self.body(item.get("content"))
                for item in reversed(turns[last + 1 :])
                if item.get("role") == "assistant" and item.get("content")
            ),
            "",
        )
        msg = data if self.running else final
        if msg and msg != self.msg:
            self.msg = msg
            # Only the assistant's visible answer controls the visual cues.
            for k, options in enumerate(
                [
                    r"蓝色|蔚蓝|湛蓝|蓝光|红色|绯红|赤红|橙红",
                    r"光环|星环|圆环|环带|无环|移除光环|没有光环|去掉光环|隐藏行星",
                ]
            ):
                hits = list(re.finditer(options, msg))
                if not hits:
                    continue
                cue = hits[-1][0]
                value = float(cue in (("蓝色", "蔚蓝", "湛蓝", "蓝光") if k == 0 else ("光环", "星环", "圆环", "环带")))
                if self.want[k] != value:
                    self.want[k] = value
                    self.cues.append((self.rev, cue, len(msg), time.monotonic()))
                    self.cues = self.cues[-12:]
            if any(s in msg for s in ("星云", "绯红", "红色", "蓝色", "星环", "光环", "星海")):
                self.want[2] = 1.0
        self.update()

    def fire(self, i):
        self.switches[i] = not self.switches[i]
        self.btn[i].setText(
            [
                (("旋转星图" if self.flight else "翻转视角"), "恢复视角"),
                (("靠近观察" if self.flight else "靠近黑洞"), "退回远景"),
                ("启动跃迁   ↗", "退出跃迁   ↙"),
            ][i][self.switches[i]]
        )

    def tick(self):
        now = time.monotonic()
        dt = min(0.12, now - self.last)
        self.last = now
        for i, v in enumerate(self.switches):
            self.position[i] = min(1, max(0, self.position[i] + (1.0 if v else -1.0) * [0.66, 0.72, 1.27][i] * dt))
        age = now - self.flight if self.flight is not None else -1.0
        if age > 1.55:
            self.want[2] = 1.0
        for i, target in enumerate(self.want):
            d = [0.95, 0.64, 1.36][i] * dt
            self.sky[i] += max(-d, min(d, target - self.sky[i]))
        if self.child.state() != QProcess.Running or self.busy:
            if now - self.lastframe > 8.0 and not self.failed:
                self.offline()
            return

        def ease(x):
            return x * x * (3 - 2 * x)

        args = [
            now - self.start,
            *map(ease, self.position),
            age,
            *map(ease, self.sky),
            now - self.sent if self.sent else -1.0,
        ]
        self.busy = True
        self.child.write((json.dumps(args) + "\n").encode())

    def resizeEvent(self, e):
        for i, b in enumerate(self.btn):
            b.setGeometry(58 + i * 166, self.height() - 94, 154, 49)
        self.escape.setGeometry(self.width() - 211, 33, 153, 49)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        W, H = self.width(), self.height()
        p.fillRect(self.rect(), QColor("#050818"))
        if self.img:
            p.drawImage(self.rect(), self.img)
        g = QLinearGradient(0, 0, W * 0.545, 0)
        g.setColorAt(0, QColor(3, 6, 16, 243))
        g.setColorAt(0.49, QColor(3, 6, 16, 173))
        g.setColorAt(1, QColor(3, 6, 16, 0))
        p.fillRect(self.rect(), g)
        g = QLinearGradient(0, H, 0, H - 158)
        g.setColorAt(0, QColor(3, 6, 16, 229))
        g.setColorAt(1, QColor(3, 6, 16, 0))
        p.fillRect(self.rect(), g)

        def txt(x, y, s, size, col="#fffaf6", family="Menlo", weight=55, limit=None):
            f = QFont(family)
            f.setWeight(weight)
            f.setPixelSize(size)
            p.setPen(QColor(col))
            p.setFont(f)
            if limit is not None:
                s = QFontMetrics(f).elidedText(s, Qt.ElideRight, int(limit))
            p.drawText(QPointF(x, y), s)

        now = time.monotonic()
        dt = now - self.start
        z = self.position[2] > 0.5
        a = "#a1f4ff" if z or self.sky[0] > 0.4 or self.running else "#ffcf9c"
        txt(60, 63, "D R I F O X    /    星 际 观 测 站", 18, a, "PingFang SC", 75)
        p.setPen(QPen(QColor(241, 245, 255, 74), 1))
        p.drawLine(60, 103, W - 60, 103)
        for i in range(63):
            X = round(W / 2 + (i - 31) * 8)
            p.drawLine(X, 104, X, 105 + (11 if i % 5 == 1 else 4))
        if self.flight is None:
            txt(57, 214, "星际跃迁" if z else "事件视界", 66, "#fff7ec", "PingFang SC", 78)
            txt(60, 258, "H Y P E R D R I V E" if z else "E V E N T   H O R I Z O N", 17, a)
            if H > 568:
                txt(60, H - 248, "飞 行 记 录     /    0 3", 16, a, "PingFang SC", 65)
                txt(
                    57,
                    H - 185,
                    "%02d:%02d.%02d" % (int(dt / 60), int(dt) % 60, int(dt * 100) % 100),
                    51,
                    "#f9f8fe",
                    "Menlo",
                    73,
                )
                txt(59, H - 137, "在驾驶台发送消息，启动星舰", 22, "#f6dcc0", "PingFang SC", 62)
            elif H > 466:
                txt(59, H - 128, "在驾驶台发送消息，启动星舰", 19, "#f6dcc0", "PingFang SC", 62)
        else:
            age = now - self.flight
            active = now - self.sent
            short = H < 574
            top = 165 if short else 214
            title = "星舰起航" if age < 1.6 else "星际跃迁" if age < 3.36 or z else self.name
            txt(57, top, title, 43 if short else 66, "#fff7ec", "PingFang SC", 78, W * 0.38)
            label = (
                ("ORION" if self.name == "猎户座" else "DEEP SPACE")
                + "   /   "
                + ("FLIGHT" if age < 3.4 else "NAVIGATION")
                + "   "
                + str(self.rev).zfill(2)
            )
            txt(60, top + 36, label, 16, a)
            y = top + (65 if short else 106)
            status = self.ended or ("正在接收" if self.running else ("本轮完成" if self.msg else "尚无正文"))
            x = 59
            p.setBrush(QColor(a))
            p.setPen(Qt.NoPen)
            p.drawEllipse(QPointF(x + 5, y - 6), 4.6, 4.6)
            txt(80, y, "航行日志   /   " + status, 18, a, "PingFang SC", 68)
            body = self.msg.replace("**", "").replace("###", "").strip() or (
                "已发送，等待回复…" if self.running else "本轮没有返回正文"
            )
            size = 20 if short or W < 1080 else 28
            avail = int(max(281, min(W * 0.333, 487)))
            f = QFont("PingFang SC")
            f.setPixelSize(size)
            f.setWeight(63)
            met = QFontMetrics(f)
            dy = size + (6 if short else 14)
            maxlines = max(1, int((H - 122 - y) / dy))
            lines = [""]
            width = 0
            for ch in body[-650:]:
                dw = met.horizontalAdvance(ch)
                if width + dw > avail or ch == "\n":
                    lines.append("")
                    width = 0
                if ch != "\n":
                    lines[-1] += ch
                    width += dw
            for i, ln in enumerate(lines[-maxlines:]):
                txt(59, y + (i + 1) * dy + 6, ln, size, "#fafbff", "PingFang SC", 63)
            if self.running and sin(active * 7.0) > -0.33:
                p.fillRect(
                    64 + met.horizontalAdvance(lines[-1]),
                    y + min(maxlines, len(lines)) * dy + 11 - size,
                    3,
                    size,
                    QColor(a),
                )
            if W > 1040:
                txt(W - 332, 62, "TX   " + str(self.rev).zfill(2), 17, a)
                for i in range(17):
                    extent = int(1 + (2 if not self.running else 11) * (0.55 + 0.45 * sin(i * 0.88 - 8 * dt)))
                    p.fillRect(W - 519 + i * 9, 55 - extent, 4, extent * 2, QColor(a))
        if W > 980:
            txt(W - 289, H - 56, "DFX  /  ORBIT     03", 18, "#d7e3fa")
        if self.failed:
            p.fillRect(48, 108, W - 96, 70, QColor(18, 21, 31, 242))
            txt(62, 151, self.failed, 22, "#ffb495", "PingFang SC")
        p.end()


def mount(ready, toggles):
    layout = ready[SERVICE]
    live = []
    drafts = {}

    def exit():
        if live:
            live.pop()()

    def show():
        if live:
            return
        bridged = []

        def sky(parent, options):
            b = Bridge(parent, exit, ready["session.active"])
            bridged.append(b)
            return b

        def instruments(parent, options):
            b = bridged[0]
            b.console = FlightConsole(parent, b, b.snap, drafts)
            b.snap = None
            return b.console

        live.append(
            layout(
                "mount",
                [
                    dict(
                        op="add",
                        target="desktop",
                        kind="column",
                        id="cockpit",
                        place="cover",
                        style={"background": "#090e16", "spacing": 0},
                    ),
                    dict(op="add", target="cockpit", kind="sky", id="planet", stretch=1),
                    dict(op="add", target="cockpit", kind="instruments", id="console"),
                ],
                widgets={"sky": sky, "instruments": instruments},
            )
        )
        if bridged:
            bridged[0].console.editor.setFocus()

    toggles[:] = [lambda: exit() if live else show()]

    def make(p, o):
        b = key(p, "星际观测站   ↗", "goLive", show, True)
        b.setFixedSize(183, 49)
        return b

    off = layout(
        "mount",
        [dict(op="add", target="chat", kind="star", id="gate", place="float", x=24, y=54)],
        widgets={"star": make},
    )

    def clear():
        toggles.clear()
        exit()
        off()

    return clear


def register_ui(registry):
    toggles = []

    def toggle(_arg=""):
        if toggles:
            toggles[0]()

    registry.register_ui_command("orion", "打开或关闭星际观测站", toggle, owner="event-deck", override_external=False)
    pool_for(surface="ui").inject([SERVICE, "session.active"], lambda ready: mount(ready, toggles))
