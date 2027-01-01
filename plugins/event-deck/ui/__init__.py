"""星际观测站 UI：驾驶舱、星域巡航、舰队交战、关键词星象与持久化。"""
import json
import math
import os
import random
import shutil
import struct
import subprocess
import sys
import time
from pathlib import Path

from drifox_zero.sdk import pool_for
from PyQt5.QtCore import QEvent, QObject, QPointF, QProcess, QProcessEnvironment, QRectF, Qt, QTimer, pyqtSignal
from PyQt5.QtGui import (
    QBrush,
    QColor,
    QConicalGradient,
    QFont,
    QFontMetrics,
    QIcon,
    QImage,
    QLinearGradient,
    QPainter,
    QPen,
    QRadialGradient,
)
from PyQt5.QtWidgets import QAbstractButton, QFrame, QPlainTextEdit, QPushButton, QWidget

SERVICE = "service.desktop-studio:layout"
HERE = Path(__file__).parent
_DEPS = HERE.parent / "deps"
_PLATFORM = "win32" if sys.platform == "win32" else ("darwin" if sys.platform == "darwin" else "linux")

PIXEL_W, PIXEL_H, HEADER_BYTES = 1440, 718, 256
PIXEL_FRAME = PIXEL_W * PIXEL_H * 4
PACKET_BYTES = HEADER_BYTES + PIXEL_FRAME

ICE = "#8dece9"
GOLD = "#ffbf77"
ROSE = "#ff5d73"

COLOR_THEMES = {
    "blue": ((1.0, 0.0, 0.0), "#8eeeff", "#8ecfff"),
    "green": ((0.0, 1.0, 0.0), "#80ffc0", "#7affb8"),
    "violet": ((0.0, 0.0, 1.0), "#d09bff", "#c48bff"),
    "red": ((0.0, 0.0, 0.0), "#ffc98e", "#ff8d5e"),
}

# 颜色互斥：保留同一句里最后一次出现的颜色目标
COLOR_WORDS = [
    (r"蓝色|蔚蓝|湛蓝|冰蓝|蓝光|冰川", "blue"),
    (r"绿色|翠绿|翡翠|青绿|碧绿|薄荷|森绿|极光绿", "green"),
    (r"紫色|紫罗兰|紫晶|霓虹紫|星云紫|葡萄紫|浅紫", "violet"),
    (r"红色|绯红|赤红|橙红|赤金|熔金|暖橙|落日橙|炽热红|金色|金黄", "red"),
]

# 开关指令：同种参数只认更靠后的指令
SWITCH_RULES = [
    ("ring_off", r"无环|移除光环|没有光环|去掉光环|隐藏行星|关闭星环|拆下光环|摘掉光环|不要光环"),
    ("ring_on", r"光环|星环|圆环|环带|召唤行星|展开星环|披上星环"),
    ("aurora_off", r"关闭极光|关掉极光|收起极光|去掉极光|不要极光|熄灭极光|隐藏极光"),
    ("aurora_on", r"极光"),
    ("flow_off", r"停止彩虹|关闭彩虹|去掉彩虹|停止流光|关闭流光|不要彩虹|停掉流光|恢复正常色|关闭虹彩"),
    ("flow_on", r"彩虹|流光|虹彩|霓虹|万花筒"),
    ("shield_off", r"关闭护盾|解除护盾|撤掉护盾|关闭力场|收起护盾|取消护盾"),
    ("shield_on", r"护盾|能量罩|防护罩|力场"),
    ("moon_off", r"撤掉伴月|隐藏月|不要月亮|伴月撤退|关掉卫星"),
    ("moon_on", r"月亮|月球|卫星|伴侣行星|明月|圆月"),
]

# 瞬时天象与场景动作（仅增量新到达文本触发，防止历史重播反复轰炸）
EVENT_CUES = [
    ("meteor", r"流星雨|流星群|漫天流星|许愿流星"),
    ("comet", r"彗星"),
    ("nova", r"超新星|新星爆发|恒星爆炸"),
    ("ufo", r"飞碟|ufo|外星人飞船|不明飞行物"),
    ("combat", r"交战|战舰|战斗|开战|舰队对轰|敌人来袭|敌舰|歼灭敌军|开火|迎击"),
    ("retreat", r"停火|撤离战场|休战|停战"),
]

# 星域巡航预设：(名字, 文案后缀提示, dict 状态 patch)
SCENES = [
    ("事件视界", "奇点边缘·橙红吸积盘", {"scene": "horizon"}),
    ("冰蓝星云", "蔚蓝星云·冰蓝星环巨行星与伴月", {"color": "blue", "ring": 1.0, "moon": 1.0, "aurora": 0.0}),
    ("翠影极光", "翡翠星云·北极光帷幕包裹着绿宝石行星", {"color": "green", "ring": 1.0, "aurora": 1.0}),
    ("紫晶繁星", "紫晶星云·万华流光与流星雨", {"color": "violet", "ring": 1.0, "flows": 1.0, "meteor": True}),
    ("星环护盾", "金盾力场·环形星域低速环绕", {"color": "blue", "ring": 1.0, "shield": True}),
    ("引力潮汐", "高能流星风暴·双月轨道", {"color": "blue", "aurora": 0.85, "shield": False, "meteor": True}),
    ("星际遭遇战", "警告！敌方巡洋舰编队跃迁进入射程，开火！", {"combat": True, "shield": True, "aurora": 0.0}),
]
SCENE_NAMES = [s[0] for s in SCENES]
DEFAULT_SCENE_IDX = 1

_PRESETS_PATH = os.environ.get("DRIFOX_EVENT_DECK_PRESETS") or ""


def presets_path():
    if _PRESETS_PATH:
        return Path(_PRESETS_PATH)
    for base in (
        Path.home() / "Library" / "Application Support" / "Drifox" / ".drifox" / "plugin_data" / "event-deck",
        Path.home() / ".drifox" / "plugin_data" / "event-deck",
    ):
        parent = base.parent.parent
        if parent.exists():
            return base / "presets.json"
    return Path.home() / ".drifox" / "plugin_data" / "event-deck" / "presets.json"


# 全局跨 UI 挂载的主聊天框状态中继（主输入框输入/发送 -> 星图）
MAIN_CHAT_PRESETS = {}  # sid -> preset dict
MAIN_CHAT_TOAST = {}    # sid -> str
MAIN_CHAT_SET = False   # bridge 主聊天设置回调（由 mount 注入，bridge 内调 setup_main_hook(payload)）
MAIN_CHAT_QUEUE = []    # [(sid, kind, text)]，Bridge 存活时主动消费
GLOBAL_SUBSCRIBERS = []  # mount 生命周期里已注册 visibility


def load_presets():
    try:
        data = json.loads(presets_path().read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return data
    except Exception:  # noqa: BLE001
        pass
    return {}


def save_presets(data):
    try:
        dst = presets_path()
        dst.parent.mkdir(parents=True, exist_ok=True)
        tmp = dst.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        os.replace(tmp, dst)
        return True
    except Exception:  # noqa: BLE001
        return False


def fmt_clock(seconds):
    seconds = max(0.0, float(seconds))
    m = int(seconds // 60)
    s = int(seconds % 60)
    cs = int((seconds - int(seconds)) * 100) % 100
    return f"{m:02d}:{s:02d}.{cs:02d}"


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


def find_color_target(text):
    best_pos = -1
    best_name = None
    for pat, name in COLOR_WORDS:
        for m in __import__("re").finditer(pat, text, __import__("re").I):
            if m.start() >= best_pos:
                best_pos = m.start()
                best_name = name
    return best_name


def linear(y, end, *cs):
    g = QLinearGradient(0, y, 0, end)
    for i, c in enumerate(cs):
        g.setColorAt(i / (len(cs) - 1), QColor(c))
    return g


def poly(p, xy, fill, edge=None, width=1):
    p.setBrush(QBrush(QColor(fill) if isinstance(fill, str) else fill))
    p.setPen(QPen(QColor(edge), width) if edge else Qt.NoPen)
    from PyQt5.QtGui import QPolygonF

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
    seg(p, x, y, x + math.cos(t * 75 * math.pi / 180) * r, y + math.sin(t * 75 * math.pi / 180) * r, color, 1.3)


def find_python():
    """找能 import moderngl 和 numpy 的解释器。"""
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
    # 源码启动时，当前虚拟环境的解释器未必在 PATH 里。打包应用不可当作 Python 再次启动。
    if not getattr(sys, "frozen", False) and Path(sys.executable).name.lower().startswith("python"):
        candidates.append(sys.executable)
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
        except Exception:  # noqa: BLE001
            continue
        if probe.returncode == 0:
            return exe, paths
    return None, paths


_PYTHON = None


class MainInputSpy(QObject):
    """监听宿主聊天主输入框打字，让星图实时给出灯火与主题预置反馈。"""

    def __init__(self, on_type, on_enter):
        super().__init__()
        self.on_type = on_type
        self.on_enter = on_enter
        self.bound = set()
        self.block_edit = False

    def attach(self, root):
        if root is None:
            return 0
        from PyQt5.QtWidgets import QTextEdit

        count = 0
        for ed in root.findChildren(QTextEdit):
            if ed.objectName() in ("orionCommand",) or ed.parent() is not None and ed.property("_orion_console_edit"):
                continue
            if id(ed) in self.bound:
                continue
            self.bound.add(id(ed))
            ed.textChanged.connect(lambda *_, e=ed: self._typed(e))
            self._bind_keys(ed)
            ed.installEventFilter(self)
            count += 1
        return count

    def _bind_keys(self, ed):
        # 用 eventFilter 拦截 Return/Enter 捕获发送/回车，完全不改动原控件行为
        pass

    def eventFilter(self, obj, ev):
        from PyQt5.QtCore import QEvent

        if ev.type() == QEvent.KeyPress and ev.key() in (Qt.Key_Return, Qt.Key_Enter):
            if not (ev.modifiers() & Qt.ShiftModifier) and callable(self.on_enter):
                txt = obj.toPlainText() if hasattr(obj, "toPlainText") else ""
                if txt.strip():
                    self.on_enter(txt)
        return False

    def _typed(self, ed):
        if callable(self.on_type):
            try:
                self.on_type(ed.toPlainText())
            except Exception:  # noqa: BLE001
                pass


def _resolve_python():
    global _PYTHON
    if _PYTHON is None:
        _PYTHON = find_python()
    return _PYTHON


def key(parent, s, n, fn, primary=False):
    b = QPushButton(s, parent)
    b.setObjectName(n)
    if primary:
        b.setStyleSheet(
            "QPushButton{background:#ffdeae;color:#080711;border:1px solid rgba(236,245,255,90);border-radius:22px;font:600 15px \"PingFang SC\"}QPushButton:hover{background:#fff1dc;color:#141212}"
        )
    else:
        b.setStyleSheet(
            "QPushButton{background:rgba(14,24,40,200);color:#dcfdff;border:1px solid rgba(141,236,233,90);border-radius:22px;font:600 15px \"PingFang SC\"}QPushButton:hover{background:rgba(37,70,96,225)}"
        )
    b.clicked.connect(fn)
    return b


class FlightInput(QPlainTextEdit):
    transmit = pyqtSignal()
    hit_igniting = pyqtSignal(int)  # 空格/特殊按键或连击计数

    def __init__(self, parent):
        super().__init__(parent)
        self.setObjectName("orionCommand")
        self.setProperty("_orion_console_edit", True)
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
        from PyQt5.QtGui import QPalette

        pal.setColor(QPalette.PlaceholderText, QColor("#92b7c8"))
        self.setPalette(pal)
        self.composing = False

    def inputMethodEvent(self, event):
        self.composing = bool(event.preeditString())
        super().inputMethodEvent(event)

    def keyPressEvent(self, event):
        key_ = event.key()
        if key_ == Qt.Key_Space and not self.toPlainText().strip() and not self.composing:
            self.hit_igniting.emit(key_)
            event.accept()
            return
        if key_ == Qt.Key_Escape:
            super().keyPressEvent(event)
            event.accept()
            return
        if key_ in (Qt.Key_Return, Qt.Key_Enter):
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
        self.spin_flash = 0.0

    def hitButton(self, point):
        return (point.x() - 68) ** 2 + (point.y() - 68) ** 2 <= 63**2

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.translate(68, 68)
        console = self.console
        bridge = console.bridge
        now = time.monotonic()
        live = bridge.running
        hot = console.count > 0 or self.underMouse() or self.hasFocus() or live
        accent = "#ff8063" if live else "#ffba62"
        t = now - bridge.start
        pulse = 0.5 + 0.5 * math.sin(t * (7 if live else 2.5))
        flash = max(0.0, self.spin_flash)
        self.spin_flash = max(0.0, self.spin_flash - 0.025)
        glow_gain = 1.0 + 4.0 * flash
        disc(p, 0, 0, 65, linear(-64, 67, "#293a4c", "#070c12", "#1c3242"), "#41515f")
        disc(p, 0, 0, 61, "#02080e", "#020409", 2)
        for i in range(48):
            from PyQt5.QtCore import QRectF  # noqa: F811

            # 用旋转复制角度

            a0 = i * 7.5 - min(18.0, flash * 360)
            a1 = a0 + 4.7
            seg_ink = accent if (i - 4) % 24 < 17 else "#334756"
            # 保持原版 arc 组件角度用 paintEvent
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(QColor(seg_ink), 3.3 if i % 6 else 5.2))
            p.drawArc(QRectF(-58, -58, 116, 116), int(-a0 * 16), int(5 * 16))
        arc(p, 0, 0, 61, -t * (240 if live else 120), 68, "#ffefe2", 1.8) if live or flash else None
        glow = QRadialGradient(0, 0, 62)
        glow.setColorAt(0, QColor(255, 177, 93, int(min(255, (188 + 180 * flash)))))
        glow.setColorAt(0.74, QColor(255, 109, 24, int(min(255, ((198 if hot else 88) + 44 * pulse) * glow_gain))))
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
            from PyQt5.QtCore import QRectF

            p.setPen(Qt.NoPen)
            p.drawRoundedRect(QRectF(-10, -25, 20, 20), 3, 3)
        else:
            poly(p, [(0, -33), (17, -4), (0, -11), (-17, -4)], ink)
            poly(p, [(0, -8), (4, -6), (0, 0), (-4, -6)], ink)
        label(p, "停止" if live else "发送", 0, 23, 19, ink, True, True)
        p.end()


class FlightConsole(QWidget):
    """驾驶台控制台：保留原版所有输入行为、快捷键、草稿逻辑，并叠加主题/雷达/微交互反馈。"""

    def __init__(self, parent, bridge, snap, drafts):
        super().__init__(parent)
        self.setObjectName("orionConsole")
        self.bridge = bridge
        self.drafts = drafts
        self.model = (snap or {}).get("model_name") or "未选择模型"
        self.count = 0
        self.warning = ""
        self.last_type = -10.0
        self.sending = False
        self.type_pulse = 0.0
        self.radar_nudge = 0.0
        self.radar_boops = 0
        self._last_radar_click = -10.0
        self.setFixedHeight(176)
        self.setMouseTracking(True)
        self.editor = FlightInput(self)
        self.editor.textChanged.connect(self.changed)
        self.editor.transmit.connect(self.submit)
        self.editor.hit_igniting.connect(self.space_pulse)
        self.editor.installEventFilter(self)
        self.editor.setToolTip("回车发送，Shift + 回车换行。这里输入：紫色 / 流星雨 / 极光 / 交战 / 巡航 / 护盾 也能直接改天象。点左侧雷达盘也有惊喜。")
        self.send = Ignition(self)
        self.send.clicked.connect(self.press)
        self.attach = QPushButton("＋ 附件", self)
        self.attach.setObjectName("flightAttach")
        self.attach.setToolTip("先输入消息，再选文件并发送。不会发送原聊天的附件。")
        self.attach.setCursor(Qt.PointingHandCursor)
        self.attach.setStyleSheet(
            'QPushButton#flightAttach{background:transparent;color:#a6cdd9;border:0;font:600 14px "PingFang SC"}QPushButton#flightAttach:hover{color:#fff3ce;}QPushButton#flightAttach:disabled{color:#58707c}'
        )
        self.attach.clicked.connect(self.attach_press)
        if drafts.get(bridge.sid):
            self.editor.setPlainText(drafts[bridge.sid])
            self.editor.moveCursor(__import__("PyQt5.QtGui", fromlist=["QTextCursor"]).QTextCursor.End)
        self.refresh_state()
        self.timer = QTimer(self)
        self.timer.setInterval(40)
        self.timer.timeout.connect(self.animate)
        self.timer.start()

    def attach_press(self):
        self.bridge.toast("附件已挂载 · 点发送推进深空", "#8eeeff", 1.6, throttle_key="att", throttle=1.0)
        self.submit(True)

    def space_pulse(self, _k):
        b = self.bridge
        b.pulse_ignition(0.45)
        self.send.spin_flash = 0.6
        b.overdrive_tap()

    def refresh_state(self):
        busy = self.bridge.running
        self.send.setAccessibleName("停止生成" if busy else "发送指令")
        self.send.setToolTip("停止这次生成" if busy else "发送到当前会话")
        self.attach.setEnabled(not busy)
        self.send.update()
        self.update()

    def animate(self):
        if self.isVisible():
            self.type_pulse = max(0.0, self.type_pulse - 0.07)
            self.radar_nudge += (0.0 - self.radar_nudge) * 0.15
            self.update()
            self.send.update()

    def eventFilter(self, obj, ev):
        from PyQt5.QtCore import QEvent

        if obj is self.editor and ev.type() in (QEvent.FocusIn, QEvent.FocusOut):
            self.update()
        return super().eventFilter(obj, ev)

    def mousePressEvent(self, ev):
        now = time.monotonic()
        # 左侧扫描雷达圆盘中心约 (s/2, 86)，半径 56
        s = self.sides()
        cx, cy = s / 2.0, 88.0
        d = math.hypot(ev.pos().x() - cx, ev.pos().y() - cy)
        if d < 60 and ev.button() == Qt.LeftButton:
            dx, dy = ev.pos().x() - cx, ev.pos().y() - cy
            angle = math.degrees(math.atan2(dy, dx)) % 360
            self.radar_nudge = angle
            self.radar_boops += 1
            if now - self._last_radar_click < 0.5:
                self.bridge.on_radar_double(dxp=dx, dyp=dy)
            else:
                self.bridge.trigger_action("ping", extra={"angle": angle})
            self._last_radar_click = now
            self.update()
            return
        super().mousePressEvent(ev)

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
        except (RuntimeError, ValueError, OSError):
            self.warning = "当前会话已切换，请返回对话"

    def changed(self):
        value = self.editor.toPlainText()
        self.count = len(value)
        self.last_type = time.monotonic()
        self.type_pulse = min(1.0, self.type_pulse + 0.35)
        if len(value) != self.drafts.get(self.bridge.sid, "").__len__():
            self.bridge.on_composer_typed(value)
        if value:
            self.drafts[self.bridge.sid] = value
        else:
            self.drafts.pop(self.bridge.sid, None)
        if not value:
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
            # 连发空车彩蛋：第一次点防空载，连点点火过载！
            n = b.note_empty_submit()
            self.send.spin_flash = 1.0
            return
        stripped = text.strip()
        # /orion 开头快捷指令：直接触发星图控制不发消息给模型（但回执写在界面上）
        if stripped.lower().startswith("/orion"):
            self.editor.clear()
            b.handle_orion_local_cmd(stripped)
            return
        if stripped == "/orion":
            self.editor.clear()
            QTimer.singleShot(0, b.close_if_live)
            return
        if text.lstrip().startswith("/"):
            # 拦截斜杠命令并给明确反馈
            self.warning = "斜杠命令请返回对话执行；/orion 场景、巡航 可直接用"
            b.toast("斜杠命令请回对话执行 · 或输入：/orion 巡航", GOLD)
            return

        # 立即本地预解析用户输入中的彩蛋指令，先发消息给模型再在本机演天象
        self.sending = True
        try:
            if b.api("attention", session_id=b.sid):
                self.toast_local("有权限确认弹窗，先返回对话处理")
                QTimer.singleShot(0, b.close_if_live)
                return
            self.toast_local("")  # 清预警
            result = b.api("send", session_id=b.sid, text=text, with_attachments=bool(files))
            if b.retired:
                return
            if result.get("accepted"):
                if self.editor.toPlainText() == text:
                    self.editor.clear()
                self.editor.setFocus()
                self.warning = ""
                b.user_sent_local(text)
            else:
                if not files:
                    self.warning = "未发送，请返回对话检查模型或会话状态"
                    b.toast(self.warning, GOLD)
        except PermissionError:
            self.warning = "会话已切换，请返回对话"
        except BlockingIOError:
            self.warning = "会话忙，请稍后再发送"
        except (ValueError, RuntimeError, OSError):
            self.warning = "未发送，请返回对话检查会话"
        finally:
            self.sending = False

    def toast_local(self, msg):
        if msg:
            self.warning = msg

    def sides(self):
        return min(235, max(152, int(self.width() * 0.164)))

    def resizeEvent(self, event):
        W, H = self.width(), self.height()
        s = self.sides()
        self.editor.setGeometry(s + 42, 66, W - 2 * s - 78, 56)
        self.send.move(int(W - s / 2) - 68, 20)
        self.attach.setGeometry(s + 24, H - 44, 78, 26)

    def accent_color(self):
        return self.bridge.ui_palette()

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
        accent, ui_edge = self.accent_color()
        signal = 0 if b.sent is None else max(0, 1 - (now - b.sent) / 1.8)
        gain = max(0, 1 - (now - self.last_type) * 2.1)
        edge = "#ff7b6b" if self.warning else (accent if (gain > 0.05 or live) else ui_edge)
        p.fillRect(self.rect(), QColor("#040812"))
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
                    bar_live = (9 - int(8 * max(signal, gain, 0.25 + 0.21 * math.sin(4 * t + i * 0.29) if live else 0)))
                    seg(p, 16, y, 26, y - 3, ("#6ce3da" if side == 1 else "#f7a350") if i >= bar_live else "#365266", 2.4)
            p.restore()

        # 雷达盘：旋转 sweep + 触点 mark bips (映射当前三类主题权重)
        p.save()
        p.translate(s / 2, 86)
        disc(p, 0, 0, 62, linear(-62, 62, "#64798c", "#0a1220", "#435569"), "#070b13", 2)
        disc(p, 0, 0, 58, "#040c16", "#142637")
        if self.radar_nudge and abs(self.radar_nudge - self.radar_nudge % 360) > -1:
            p.save()
            p.rotate(self.radar_nudge * 0.25 + math.sin(t * 9) * (6 if self.radar_nudge > 0 else 0))
        else:
            p.save()
        disc(p, 0, 0, 47, "#041d27", accent, 1.2)
        for i in range(60):
            a = i * math.pi / 30
            h = 50 if i % 5 == 0 else 54
            seg(p, h * math.cos(a), h * math.sin(a), 56 * math.cos(a), 56 * math.sin(a), accent if i % 5 == 0 else "#486575", 1.65 if i % 5 == 0 else 1)
        for i in (15, 31, 44):
            arc(p, 0, 0, i, 0, 360, "#245260", 0.85)
        for a in range(0, 360, 45):
            seg(p, 0, 0, 47 * math.cos(math.radians(a)), 47 * math.sin(math.radians(a)), "#224656", 0.9)
        with __import__("contextlib").suppress(Exception):
            sweep(p, 0, 0, 46, t + self.radar_nudge / 60, accent)
        # 交战时在雷达上显示红点跟踪；否则显示三颗参数星
        if b.combat_on:
            for lx, ly, col in ((18, -12, "#ff5e52"), (-20, 14, "#ff5e52"), (8, 24, "#ff9466"), (-14, -18, "#8eeeff")):
                disc(p, lx, ly, 5, QColor(255, 90, 80, 40))
                disc(p, lx, ly, 2.5, col)
        else:
            for n, (x, y) in enumerate(((24, -14), (-22, 8), (12, 30))):
                disc(p, x, y, 5, QColor(100, 233, 238, 38))
                disc(p, x, y, 2.2, GOLD if n == 1 else accent)
        p.rotate(17 * b.position[0] - 7 + 5 * math.sin(t * 0.4))
        if self.radar_boops > 0 and now - self._last_radar_click < 1.2:
            rr = (1.0 - (now - self._last_radar_click) / 1.2) * 46
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(QColor(255, 226, 140), 1.8))
            # 雷达扩散波纹
            from PyQt5.QtCore import QPointF
            p.drawEllipse(QPointF(0, 0), max(1, rr), max(1, rr))
        poly(p, [(0, -14), (9, 9), (0, 5), (-9, 9)], "#d6ffff")
        p.restore()
        p.restore()

        # 雷达下方状态字（替代普通闲置提示，给互动指引）
        hint = b.radar_hint if b.radar_hint else "雷达可点击"
        label(p, hint[:10], s / 2, H - 14, 11, "#7fa6bb", True)

        points = [
            (s, 42), (s + 20, 22), (r - 20, 22), (r, 42),
            (r, H - 32), (r - 20, H - 12), (s + 20, H - 12), (s, H - 32),
        ]
        poly(p, points, linear(22, H, "#0e2531", "#081722", "#08131e"), "#426377", 1.25)
        for i in range(s + 24, r - 15, 26):
            seg(p, i, 60, i, H - 53, "#0e222f", 0.7)
        for i in range(64, H - 51, 18):
            seg(p, s + 18, i, r - 18, i, "#0e222f", 0.7)
        for x, m in [(s, 1), (r, -1)]:
            cc = edge if self.editor.hasFocus() or live else "#5f8c9c"
            seg(p, x, 58, x, 42, cc, 2.5)
            seg(p, x, 42, x + m * 20, 22, cc, 2.5)
            seg(p, x + m * 20, 22, x + m * 49, 22, cc, 2.5)
            seg(p, x, H - 44, x, H - 32, cc, 1.8)
            seg(p, x, H - 32, x + m * 20, H - 12, cc, 1.8)
        for y in (53, H - 50):
            seg(p, s + 20, y, r - 20, y, "#284658")
        disc(p, s + 33, 38, 6, QColor(93, 243, 210, 39))
        disc(p, s + 33, 38, 3.3, edge)
        status_top = b.scene_label if (self.count == 0 and b.scene_label) else None
        title = self.warning or ("正在接收" if live else ("副屏联动中" if status_top else "星舰通信"))
        label(p, title, s + 48, 44, 15, edge, bold=True, limit=W - 2 * s - 135)
        if not self.warning and W - 2 * s > 540:
            seg(p, s + 134, 32, s + 134, 44, "#395664")
            label(p, self.model, s + 151, 44, 14, "#adc6d4", limit=W - 2 * s - 319)
        amp = 15 if live else (8 if self.type_pulse > 0.1 else 3.2)
        for i in range(21):
            x = r - 114 + i * 4
            dy = 1.5 + (0.21 + 0.79 * math.sin(t * (4 + self.type_pulse * 12) + i * 0.69) ** 2) * (0.54 + 0.46 * math.cos(t * 2 + i * 0.34)) * min(
                10, amp + gain * 7
            )
            seg(p, x, 39 - dy, x, 39 + dy, accent if live or gain > 0.1 or self.type_pulse > 0.15 else "#638e9e", 1.8)

        # 窄窗口为附件和计数各留一格，优先保留操作快捷键。
        x_tip = s + 122
        x_count = r - 76
        x_keys = max(x_tip, x_count - 220)
        if x_keys - x_tip >= 176:
            label(p, b.bottom_tip, x_tip, H - 20, 12, "#9fc4d0", limit=x_keys - x_tip - 12)
        else:
            x_keys = x_tip
        label(p, b.control_hint, x_keys, H - 20, 11, "#8eb8cb", limit=x_count - x_keys - 12)
        label(p, f"{self.count:03d}/{b.rev:02d}", x_count, H - 20, 12, accent if live else "#9fc4d0", limit=58)

        if signal:
            xx = s + 24 + (W - 2 * s - 48) * (1 - signal)
            seg(p, max(s + 28, xx - 80), H - 12, xx, H - 12, accent, 2.8)

        # 连击防空车充能条
        if b.empty_taps > 0 and now - b.last_empty_tap < 3.0:
            ratio = min(1.0, b.empty_taps / 5.0)
            bx0, bw_ = s + 48, min(200, W - 2 * s - 160)
            by0 = 58
            p.fillRect(int(bx0), by0, bw_, 3, QColor("#1b3e4e"))
            p.fillRect(int(bx0), by0, int(bw_ * ratio), 3, QColor(accent))
        p.end()

def snap_sid(snap, fallback="default"):
    return (snap or {}).get("session_id") or fallback


def clamp01(v):
    try:
        return max(0.0, min(1.0, float(v)))
    except Exception:  # noqa: BLE001
        return 0.0


def clamp_abs(v, m):
    return max(-m, min(m, v))


class Bridge(QWidget):
    """舰桥星图控制器：持久状态 + 渲染子进程 + 事件队列 + HUD 绘制。"""

    def __init__(self, parent, exit_fn, session, saved=None, on_save=None, on_close=None, initial_snap=None):
        super().__init__(parent)
        self.setObjectName("bridge")
        self.setMinimumSize(780, 390)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setMouseTracking(True)

        now = time.monotonic()
        self.start_offset_clock = 0.0
        self.api = session
        self.retired = False
        self.close_if_live = on_close if callable(on_close) else (lambda: None if self.retired else exit_fn())
        self._on_save = on_save

        self.snap = initial_snap
        self.sid = (initial_snap or {}).get("session_id") or ((saved or {}).get("_sid")) or "default"
        self.model_name = (initial_snap or {}).get("model_name") or ""

        self.start = now
        self.flight = None
        self.sent = None
        self.running = bool((initial_snap or {}).get("running", False))
        self.rev = 0
        self.msg = ""
        self.name = "深空航线"
        self.shipments = 0
        self.failed = ""
        self.switches = [False, False, False]
        self.position = [0.0, 0.0, 0.0]
        self.sky = [0.0, 0.0, 0.0]
        self.want = [0.0, 0.0, 0.0]
        self.ring_val = 0.0
        self.want_ring = 0.0
        self.aurora = 0.0
        self.want_aurora = 0.0
        self.flow_val = 0.0
        self.want_flows = 0.0
        self.moon_val = 0.0
        self.want_moon = 0.0

        self.meteors = []
        self.meteor_seq = 101
        self.nova_at = None
        self.nova_pos = (0.42, 0.18)
        self.nova_pending_pos = None
        self.pulse_at = None
        self.boost = -1.0
        self.shield_on = False
        self.shield_val = 0.0
        self.shield_hits = []

        self.combat_on = False
        self.kills = 0
        self.shots_fired = 0
        self.combat_next_at = now + 0.3
        self.enemy_fire_at = now + 1.0
        self.bolts = []
        self.enemy_bolts = []
        self.hits_fx = []
        self.pulses_ring = []
        self.particles = []
        self.floating_texts = []
        self.ships = []
        self.lock_target = None

        self.cruise_on = False
        self.cruise_elapsed = 0.0
        self.cruise_interval = 19.0
        self.scene_label = ""
        self.landing_val = 0.0

        self._drag_start = None
        self._drag_moved = 0.0
        self.look_target = [0.0, 0.0]
        self.look_cur = [0.0, 0.0]
        self.wheel_zoom = 0.0
        self.wheel_zoom_target = 0.0
        self.shake_power = 0.0
        self.flash_alpha = 0.0
        self.empty_taps = 0
        self.last_empty_tap = -100.0
        self.overdrive_taps = 0
        self.last_overdrive_tap = -100.0
        self.radar_hint = "雷达可点击"
        self.last_radar_ping = -100.0
        self.last_radar_click = -100.0
        self._radar_stream_idx = 0
        self.free_cool = {}
        self.toasts = []
        self.achievements = {}
        self.achievement_moments = []

        self._seen_last_cue_pos = 0
        self._unconsumed_ev_pos = 0
        self.last_stream_len = 0

        self.ufo_override = None
        self.ufo_age_start = None
        self.ufo_beam_clicks = 0

        self.ended = ""
        self.last_tx_age = -100.0
        self._no_events_hook = False

        self.btn = [
            key(self, s, n, lambda _, i=i: self.fire(i), i == 2)
            for i, (s, n) in enumerate([("翻转视角", "turn"), ("靠近黑洞", "push"), ("启动跃迁   ↗", "jump")])
        ]
        self.btn[0].setToolTip("旋转星图 / 恢复视角（快捷键 1）")
        self.btn[1].setToolTip("推近观察巨行星与机群 / 滚轮也可缩放（快捷键 2）")
        self.btn[2].setToolTip("曲率引擎过载跃迁（快捷键 3）")
        self.escape = key(self, "返回对话    ↗", "leave", self._handle_escape)
        self.escape.setToolTip("返回对话并保留当前全部星图状态（Esc）")

        self.extra_buttons = [
            ("星域巡航", "btn_cruise", self.toggle_cruise),
            ("偏导护盾", "btn_shield", self.toggle_shield),
            ("流星雨", "btn_meteor", lambda: self.manual_invoke_action("meteor")),
            ("舰队交战", "btn_combat", self.toggle_combat),
        ]
        self.btns_extra = []
        shortcuts = {"btn_cruise": "R", "btn_shield": "S", "btn_meteor": "M", "btn_combat": "C"}
        for label_text, obj_name, fn in self.extra_buttons:
            b = key(self, label_text, obj_name, lambda _=False, f=fn: self.animated_btn(f))
            b.setStyleSheet(
                'QPushButton{background:rgba(12,28,46,215);color:#c8f6ff;border:1px solid rgba(116,222,255,110);border-radius:22px;font:600 15px "PingFang SC"}QPushButton:hover{background:rgba(36,74,104,235)}QPushButton:checked{background:rgba(56,116,150,235)}'
            )
            b.setCheckable(obj_name != "btn_meteor")
            b.setToolTip(f"{label_text}（快捷键 {shortcuts[obj_name]}）")
            self.btns_extra.append(b)
        self.refresh_btns_text()

        self.refresh = QTimer(self)
        self.refresh.setSingleShot(True)
        self.refresh.timeout.connect(self.sync)
        self.unsub = lambda: None

        self.img = None
        self.buffer = bytearray()
        self.busy = False
        self.child = QProcess(self)
        self.child.readyReadStandardOutput.connect(self.paint_next)
        self.child.readyReadStandardError.connect(self.drain_error)
        self.child.errorOccurred.connect(self.offline)
        self.child.finished.connect(self.offline)
        python, deps_paths = _resolve_python()
        self.python_path = python
        if python and not os.environ.get("ORION_NO_RENDERER"):
            env = QProcessEnvironment.systemEnvironment()
            if deps_paths:
                old = env.value("PYTHONPATH")
                env.insert("PYTHONPATH", os.pathsep.join(deps_paths + ([old] if old else [])))
            self.child.setProcessEnvironment(env)
            self.child.start(python, ["-u", str(HERE / "compute.py")])
        elif not python and not os.environ.get("ORION_NO_RENDERER"):
            self.failed = "星空背景未启动，请在插件管理中检查 Python 运行环境。"

        self.timer = QTimer(self)
        self.timer.setInterval(32)
        self.timer.setTimerType(Qt.PreciseTimer)
        self.timer.timeout.connect(self.tick)
        self.timer.start()
        self.last = self.start
        self.framecount = 0
        self._combat_flag_anim = 1.0 if self.combat_on else 0.0
        self.busy_since = self.start
        self.lastframe = self.start
        self.fresh = False

        try:
            if initial_snap is None:
                self.snap = session("open")
                self.sid = snap_sid(self.snap, self.sid)
                self.model_name = self.snap.get("model_name") or ""
                self.running = bool(self.snap.get("running"))
        except Exception:  # noqa: BLE001
            pass
        try:
            self.unsub = session("events", session_id=self.sid, callback=self.notice)
        except Exception:  # noqa: BLE001
            self.unsub = lambda: None
        self._destroy_handled = False
        self.destroyed.connect(self._on_destroyed_qt)

        # 统一兜底字段（防止恢复旧持久或中途迁移时小概率缺失关键 Dict/List 引用）
        _default_map = {
            "recent_sent_commands": [],
            "sides_ref": 0,
            "_interpreting_scene": False,
            "_seen_cue_": {},
            "_stream_parsed_up_to": 0,
            "_event_tags_seen": {},
            "r_stale_field_guard": None,
            "clock_offset_boot": 0.0,
            "start_offset_clock": 0.0,
            "busy_since": now,
            "lane_cue_msg_count": 0,
            "landing_val": 0.0,
            "scene_dirty_cues": "",
            "model_name": (initial_snap or {}).get("model_name", "默认模型"),
            "hot_ui_color_override_at": -100.0,
            "last_radar_click": -100.0,
            "_tint_preview_until": 0.0,
            "_last_console_type": -100.0,
            "_main_type_time": -100.0,
            "updated_combat_bolts": 0,
        }
        for _k_ff, _v_ff in _default_map.items():
            if not hasattr(self, _k_ff):
                setattr(self, _k_ff, _v_ff)

        if saved:
            self.restore_from(saved)
            self.toast("星图已恢复 · 离开时的视角、星云与舰队全都还在", ICE, duration=3.4)
        else:
            self.toast("欢迎登舰 · 试试说“紫色”或点「星域巡航」看星际大战", ICE, duration=4.2)

    def _on_destroyed_qt(self, *_):
        if not self.retired:
            self.retire_live(save=True)

    # ---------------- 状态导出/恢复 ----------------

    def export_state(self):
        now = time.monotonic()
        flight_age = (now - self.flight) if self.flight is not None else None
        meteors = []
        for m in self.meteors[-4:]:
            d_age = now - m[0]
            if d_age < 9.0:
                meteors.append({"left": round(d_age, 3), "seed": m[1], "sp": m[2], "lf": m[3]})
        pulse_age = (now - self.pulse_at) if self.pulse_at else -1.0
        nova_st = None
        if self.nova_at is not None:
            na = now - self.nova_at
            if 0.0 <= na < 4.5:
                nova_st = {"age": round(na, 3), "pos": [round(v, 3) for v in self.nova_pos]}
        ufo_age = -1.0
        if self.ufo_age_start is not None:
            ua = now - self.ufo_age_start
            if 0 <= ua < 11.5:
                ufo_age = round(ua, 3)
        uov = self.ufo_override if self.ufo_override is not None else -1.0
        scene_flying = 1 if self.flight is not None else 0
        return {
            "v": 2,
            "saved_at": time.time(),
            "elapsed_clock": round(now - self.start, 3),
            "flight_age": (round(flight_age, 3) if flight_age is not None else -1.0),
            "running": bool(self.running),
            "name": self.name,
            "rev": self.rev,
            "shipments": self.shipments,
            "msg": self.msg[-650:],
            "ended": self.ended,
            "aurora": round(float(self.want_aurora), 3),
            "flows": round(float(self.want_flows), 3),
            "ring": round(float(self.want_ring), 3),
            "moon": round(float(self.want_moon), 3),
            "color": [round(float(x), 4) for x in self.want],
            "skin_sky": [round(float(x), 5) for x in self.sky],
            "skin_ring": round(float(self.ring_val), 5),
            "skin_aurora": round(float(self.aurora), 5),
            "skin_flow": round(float(self.flow_val), 5),
            "skin_moon": round(float(self.moon_val), 5),
            "shield_on": bool(self.shield_on),
            "shield_val": round(float(self.shield_val), 4),
            "switches": [bool(x) for x in self.switches],
            "position": [round(float(x), 4) for x in self.position],
            "cruise_on": bool(self.cruise_on),
            "cruise_elapsed": round(float(self.cruise_elapsed), 2),
            "scene_label": self.scene_label,
            "scene": scene_flying,
            "combat": bool(self.combat_on),
            "kills": self.kills,
            "ufo_age": ufo_age,
            "ufo_override": uov,
            "meteors": meteors,
            "pulse_age": round(pulse_age, 3),
            "nova": nova_st,
            "achievements": dict(self.achievements),
            "radar_hint": self.radar_hint,
            "look": [round(self.look_cur[0], 3), round(self.look_cur[1], 3)],
        }

    def restore_from(self, s):
        if not isinstance(s, dict):
            return
        now = time.monotonic()
        self.name = str(s.get("name") or self.name)[:24]
        self.rev = int(s.get("rev") or 0)
        self.shipments = int(s.get("shipments") or 0)
        self.msg = str(s.get("msg") or "")[-650:]
        self.ended = str(s.get("ended") or "")
        self.achievements = dict(s.get("achievements") or {})
        col = s.get("color") or [0.0, 0.0, 0.0]
        self.want = [clamp01(float(col[i]) if i < len(col) else 0.0) for i in range(3)]
        skin_sky = s.get("skin_sky") or self.want
        self.sky = [clamp01(float(skin_sky[i]) if i < len(skin_sky) else self.want[i]) for i in range(3)]
        def ses(key, fallback):
            try:
                return float(s.get(key, fallback))
            except Exception:  # noqa: BLE001
                return fallback
        self.want_ring = ses("ring", 0.0)
        self.ring_val = ses("skin_ring", self.want_ring)
        self.want_aurora = ses("aurora", 0.0)
        self.aurora = ses("skin_aurora", self.want_aurora)
        self.want_flows = ses("flows", 0.0)
        self.flow_val = ses("skin_flow", self.want_flows)
        self.want_moon = ses("moon", 0.0)
        self.moon_val = ses("skin_moon", self.want_moon)
        self.shield_on = bool(s.get("shield_on", False))
        self.shield_val = ses("shield_val", 1.0 if self.shield_on else 0.0)
        sw = list(s.get("switches") or [False, False, False])[:3]
        self.switches = [(bool(v) if i < len(sw) else False) for i, v in enumerate(sw)] if sw else [False] * 3
        while len(self.switches) < 3:
            self.switches.append(False)
        pos = list(s.get("position") or [0.0, 0.0, 0.0])[:3]
        self.position = [clamp01(v) for v in pos] if pos else [0.0, 0.0, 0.0]
        while len(self.position) < 3:
            self.position.append(0.0)
        self.cruise_on = bool(s.get("cruise_on", False))
        self.cruise_elapsed = ses("cruise_elapsed", 0.0)
        self.scene_label = str(s.get("scene_label") or "")
        self.radar_hint = str(s.get("radar_hint") or self.radar_hint)
        self.combat_on = bool(s.get("combat", False))
        self.kills = int(s.get("kills") or 0)

        self.start_offset_clock = max(0.0, ses("elapsed_clock", 0.0))
        self.last = now
        self.lastframe = now
        raw_fa = s.get("flight_age")
        fa = -1.0
        try:
            if raw_fa is not None:
                fa = float(raw_fa)
        except Exception:  # noqa: BLE001
            fa = -1.0
        gap = time.time() - float(s.get("saved_at") or time.time())
        if fa >= 0 or s.get("scene"):
            if fa < 0:
                fa = 12.0
            self.flight = now - (max(0.05, fa) if gap < 12.0 else 14.0)
        else:
            self.flight = None
        if bool(s.get("running")) and (self.api is not None) and not self.running:
            self.running = False
        self._sync_switch_buttons()
        self.refresh_btns_text()

        for mt in s.get("meteors") or []:
            try:
                age_left = max(0.0, min(8.9, float(mt.get("left", 0.0))))
                self.meteors.append((now - age_left, int(mt.get("seed", 3)), float(mt.get("sp", 1.2)), float(mt.get("lf", 1.15))))
            except Exception:  # noqa: BLE001
                pass
        pa = ses("pulse_age", -1.0)
        if 0 <= pa < 3.5:
            self.pulse_at = now - pa
        nvr = s.get("nova")
        if isinstance(nvr, dict):
            nage = float(nvr.get("age", -1.0))
            if 0 <= nage < 4.5:
                self.nova_at = now - nage
                ps = nvr.get("pos") or [0.42, 0.18]
                self.nova_pos = (float(ps[0]), float(ps[1]))
        uage = ses("ufo_age", -1.0)
        if 0 <= uage < 11.0:
            self.ufo_age_start = now - uage
        uov = ses("ufo_override", -1.0)
        self.ufo_override = uov if uov >= 0 else None
        look = s.get("look") or [0.0, 0.0]
        if len(look) == 2:
            self.look_cur = [clamp_abs(float(look[0]), 1.0), clamp_abs(float(look[1]), 1.0)]
            self.look_target = list(self.look_cur)

    def persist_now(self):
        if self._on_save is not None and self.sid:
            self._on_save(self.sid, self.export_state())

    def retire_live(self, save=True):
        if self.retired:
            return
        self.retired = True
        self.timer.stop()
        if getattr(self, "console", None) is not None:
            try:
                self.console.timer.stop()
            except Exception:  # noqa: BLE001
                pass
        self.refresh.stop()
        try:
            self.unsub()
        except Exception:  # noqa: BLE001
            pass
        if save:
            try:
                self.persist_now()
            except Exception:  # noqa: BLE001
                pass
        self._close_render_child()

    def _close_render_child(self, timeout_ms=1000):
        ch = getattr(self, "child", None)
        if ch is None:
            return
        try:
            if ch.state() in (QProcess.Running, QProcess.Starting):
                # compute.py 一旦 stdin 读到 EOF 立即跳出循环 0 帧残留自退出（连接断开后 closeWriteChannel 推送 EOF 已完成）
                ch.closeWriteChannel()
                ch.waitForFinished(timeout_ms)
        except Exception:  # noqa: BLE001
            pass

    # ---------------- 调色板与文案 ----------------

    def ui_palette(self):
        """供 FlightConsole 计算平色：
        返回 (accent_hex, border_hex)"""
        accent, border = self.ui_palette_pair()
        return accent, border

    def ui_palette_pair(self):
        a = self.accent_hex()
        return a, a

    def accent_hex(self):
        if self.flow_val > 0.55:
            hue = (time.monotonic() * 0.09) % 1.0
            return QColor.fromHsvF(hue, 0.5, 1.0).name()
        cb, cg, cv = self.sky
        scores = [(cb, "#8eeeff"), (cg, "#7dffc7"), (cv, "#cf9bff")]
        scores.sort(reverse=True, key=lambda x: x[0])
        if scores[0][0] > 0.42:
            return scores[0][1]
        return "#ffcf9c"

    @property
    def bottom_tip(self):
        bcd = self.radar_hint if self.radar_hint else ""
        hints = [
            "双击星图引爆超新星 · 滚轮缩放 · 拖拽转星图 · 点左侧雷达测距",
            "星象口令：冰蓝 / 翡翠绿 / 紫色 / 流星 / 彗星 / 极光 / 护盾 / 超新星 / 飞碟",
            "快捷键 R 星域巡航 · S 护盾 · C 舰队交战 · M 流线 · E 超新星 · U 飞碟",
            "把鼠标放在星图上轻移视差跟随 · 连点发送键 5 次触发曲率过载",
        ]
        idx = int((time.monotonic() - self.start) // 12) % len(hints)
        return hints[idx] if not bcd else hints[idx]

    @property
    def short_hud_tip(self):
        return self.control_hint

    @property
    def control_hint(self):
        if self.combat_on:
            return f"交战 hot · Space 全弹发射 · 击坠 {self.kills}"
        if self.cruise_on:
            remain = max(0, int(self.cruise_interval - self.cruise_elapsed + 0.5))
            return f"巡航 {self.scene_label[:6]} · {remain}s 后切星域 · R 关闭"
        return "Space 点火 · R 巡航 · S 护盾 · C 交战"

    # ---------------- 外部会话事件 & 观测同步 ----------------

    def notice(self, ev):
        self.consume_main_chat_queue()
        if self.retired or ev.get("session_id") != self.sid:
            return
        what = ev.get("type")
        if what in ("permission_requested", "question_requested"):
            self.toast("有权限/提问请求 · 正在交回对话窗口处理", GOLD)
            QTimer.singleShot(60, self.close_if_live)
            return
        if what == "stream_chunk" and self.flight is not None:
            self.fresh = True
            self.last_tx_age = 0.0
        if what == "run_started":
            self._stream_parsed_up_to = 0
            self._event_tags_seen = {}
            self.rev += 1
            self.shipments += 1
            self.sent = time.monotonic()
            self.pulse_at = self.sent
            if self.flight is None:
                self.flight = self.sent
            self.boost = 0.0
            self.running = True
            self.ended = ""
            self.fresh = False
            self.scene_label = ""
            self._unlock("liftoff", "首航点火", "星舰脱离引力束缚")
            self.toast("第 %02d 次航行指令净发出 · 曲率引擎启动" % self.rev, GOLD, duration=2.6)
            self.refresh.start(0)
        elif what in ("run_finished", "run_stopped"):
            self.running = False
            self.ended = "生成已停止" if what == "run_stopped" else ""
            self.refresh.start(32)
        elif self.flight is not None and what in ("stream_chunk", "messages_updated", "stream_started"):
            if not self.refresh.isActive():
                self.refresh.start(38)
        if what in ("run_started", "run_finished", "run_stopped") and getattr(self, "console", None) is not None:
            self.console.refresh_state()

    def sync(self):
        if self.retired:
            return
        try:
            state = self.api("state", session_id=self.sid)
        except Exception:  # noqa: BLE001
            self.failed = "当前会话已切换，请返回后重新打开观测站。"
            self.msg = ""
            self.update()
            return
        turns = state.get("messages") or []
        last = -1
        for i in range(len(turns) - 1, -1, -1):
            if turns[i].get("role") == "user":
                last = i
                break
        if last < 0:
            return
        prompt = body(turns[last].get("content"))
        import re as _re

        found = _re.search(r"(?:坐标|目标|目的地|飞往|前往)[，,：:为\s]*([一-龥a-zA-Z0-9·]{1,9})", prompt)
        if found:
            self.name = found.group(1)
        elif "猎户座" in prompt:
            self.name = "猎户座"
            self.unlock_milestone("orion", "猎户座星港", "前往猎户座悬桥星域")

        # 用户刚发送的 prompt 中的本地天象指令，在模型开始 streaming 时立即表演（不必干等回包关键词）
        if not hasattr(self, "recent_sent_commands"):
            self.recent_sent_commands = []
        if (self.rev, prompt) not in self.recent_sent_commands:
            self.recent_sent_commands.append((self.rev, prompt))
            if len(self.recent_sent_commands) > 12:
                self.recent_sent_commands.pop(0)
            if prompt and (self.scene_label == "" or self._expect_prompt_cues):
                self._expect_prompt_cues = False

        data = body((state.get("stream") or {}).get("text")) if self.running else ""
        final = ""
        for item in reversed(turns[last + 1:]):
            if item.get("role") == "assistant" and item.get("content"):
                final = body(item.get("content"))
                break
        msg = data if self.running else final
        if msg and msg != self.msg:
            newly = msg[len(self.msg):] if msg.startswith(self.msg) else msg
            only_final = (not self.running) and bool(final)
            self.apply_cues_to_self(msg, only_final=only_final, incremental=newly)
            self.msg = msg
        self.update()

    _expect_prompt_cues = True

    def ui_palette_pair_full(self):
        return self.ui_palette_pair()

    def accent_top(self, z=False):
        if z or (self.sky[0] > 0.42 or self.sky[1] > 0.42) or self.running or (self.aurora > 0.4 and self.sky[2] > 0.2):
            return (self.sky[2] > 0.5 and "#d5a6ff") or (self.sky[1] > self.sky[0] and "#7dffc7") or "#8eeeff"
        return self.accent_hex()

    # ---------------- 关键词 / 本地命令 -> 天象映射 ----------------


    _attachments_default = False


    def _sync_scenasky(self):
        self._sync_switch_buttons()
        self.refresh_btns_text()



    @staticmethod
    def _any_in(text, words):
        return any(w in text for w in words)

    def _tags_for_stream_reset_on_start(self):
        self._tags_emitted_for_reply = set()
        self._stream_parsed_up_to = 0
        self.incremental_reset_for_stream = True

    def handle_orion_local_cmd(self, cmd):
        body_txt = cmd[len("/orion"):].strip()
        if body_txt in ("off", "关闭", "退出"):
            self.close_if_live()
            return
        if body_txt in ("巡航", "on", "auto", "启动巡航"):
            self.toggle_cruise(force_on=True)
            self.toast("已开启星域自动巡航", ICE)
            return
        if body_txt in ("下一星域", "next", "切场景", "换", "换场景"):
            self.next_cruise_scene(manual=True)
            return
        if body_txt in ("停", "关闭巡航", "off"):
            self.toggle_cruise(force_off=True)
            return
        self.trigger_action("msg_orion_" + body_txt if body_txt else "msg_tip")
        if body_txt:
            self.toast(f"未知 /orion 子命令「{body_txt}」· 支持：巡航 / 下一星域 / 关闭", GOLD)

    # ---------------- Buttons & UI Actions ----------------

    def _handle_escape(self):
        self.close_if_live()

    def animated_btn(self, fn):
        self.pulse_at = time.monotonic()
        try:
            fn()
        except Exception as exc:  # noqa: BLE001
            self.toast("动作执行异常: %s" % str(exc)[:24], GOLD)

    def _sync_switch_buttons(self):
        texts = [
            (("翻转视角", "旋转星图"), ("恢复视角", "恢复视角")),
            (("靠近黑洞", "靠近观察"), ("退回远景", "退回远景")),
            (("启动跃迁   ↗", "启动跃迁   ↗"), ("退出跃迁   ↙", "退出跃迁   ↙")),
        ]
        for i in range(3):
            on = self.switches[i]
            pair = texts[i][1 if on else 0]
            label_s = pair[1] if self.flight is not None else (pair[0] if not on else pair[1])
            if self.switches[i] is False:
                label_s = texts[i][0][1] if self.flight is not None else texts[i][0][0]
            self.btn[i].setText(label_s)

    def refresh_btns_text(self):
        cr, sh, mt, cb = self.btns_extra
        cr.setText("巡航中" if self.cruise_on else "星域巡航")
        cr.setChecked(self.cruise_on)
        sh.setText("护盾 ON" if self.shield_on else "偏导护盾")
        sh.setChecked(self.shield_on)
        cb.setText("交战激烈" if self.combat_on else "舰队交战")
        cb.setChecked(self.combat_on)

    def fire(self, i):
        self.switches[i] = not self.switches[i]
        if i == 2 and self.switches[i]:
            self.ensure_sky_scene()
            self.pulse_at = time.monotonic()
            self.boost = 0.0
            self.flash_alpha = max(self.flash_alpha, 0.3)
            self.toast("曲率引擎全开！蓝紫跃迁隧道折叠中…", "#9dc6ff")
        else:
            self._sync_switch_buttons()
            self.pulse_at = time.monotonic()
        self._sync_switch_buttons()
        self.update()

    def toggle_cruise(self, force_on=False, force_off=False):
        target = False if force_off else (True if force_on else not self.cruise_on)
        self.cruise_on = target
        self.cruise_elapsed = 0.0
        if target:
            self.next_cruise_scene(first_on=True)
        else:
            self.scene_label = "手动驾驶"
            self.toast("已暂停星域自动巡航", "#adc6d4", 2.2)
        self.refresh_btns_text()

    def apply_named_scene(self, name, toast_it=True):
        self._interpreting_scene = True
        try:
            for idx, (sname, desc, patch) in enumerate(SCENES):
                if sname == name:
                    self.apply_scene_patch(patch, scene_name=sname, desc=desc, show_toast=toast_it)
                    self._interpreting_scene = False
                    return idx
        finally:
            self._interpreting_scene = False
        return -1

    def next_cruise_scene(self, manual=False, first_on=False):
        # 首次进入巡航或选顺序：均匀挑不重复的新场景
        if first_on and (not hasattr(self, "_cruise_idx") or self._cruise_idx in (-1, 0, 6, 5)):
            nxt = 1
        else:
            nxt = (getattr(self, "_cruise_idx", 0) + 1) % len(SCENES)
        self._cruise_idx = nxt
        self.cruise_elapsed = 0.0
        sname, desc, patch = SCENES[nxt]
        self.apply_scene_patch(patch, scene_name=sname, desc=desc, show_toast=True, is_cruise=not manual)
        self.refresh_btns_text()
        return sname

    def apply_scene_patch(self, patch, *, scene_name="", desc="", show_toast=True, is_cruise=False):
        now = time.monotonic()
        self._interpreting_scene = True
        try:
            scene_kind = patch.get("scene")
            self.radar_hint = scene_name
            self.scene_label = scene_name
            if scene_kind == "horizon":
                # 切到黑洞事件视界：把高度拉回 0 并退飞行钟
                self.flight = None
                self.switches = [False, False, False]
                self.combat_on = False
                self.want_ring = 0.0
                self.scene_label = "事件视界"
            else:
                self.ensure_sky_scene()
                col = patch.get("color")
                if col:
                    self.want = list(COLOR_THEMES[col][0])
                    self.want_flows = 0.0
                if "ring" in patch:
                    self.want_ring = float(patch["ring"])
                    if self.want_ring > 0.1:
                        self.want_moon = max(self.want_moon, 0.4)
                if "moon" in patch:
                    self.want_moon = clamp01(patch["moon"])
                if "aurora" in patch:
                    self.want_aurora = clamp01(patch["aurora"])
                if "flows" in patch:
                    self.want_flows = float(patch["flows"])
                if patch.get("shield") is True:
                    self.shield_on = True
                elif patch.get("shield") is False:
                    self.shield_on = False
                if patch.get("combat"):
                    self.combat_on = True
                else:
                    self.combat_on = False
                if patch.get("meteor"):
                    self.spawn_meteor_barrage()
            self.combat_on = bool(patch.get("combat", False)) if "combat" in patch or scene_kind == "horizon" else (True if patch.get("combat") else False)
            if scene_kind != "horizon":
                self.combat_on = bool(patch.get("combat", False))
            self.switches = list(self.switches)
            self._sync_switch_buttons()
            self.refresh_btns_text()
            self.pulse_at = now
            self.toast(f"{'巡航 · ' if is_cruise else ''}{scene_name}｜{desc}", self.accent_hex(), duration=3.4)
        finally:
            self._interpreting_scene = False

    _cruise_idx = DEFAULT_SCENE_IDX

    def return_to_horizon(self):
        self.flight = None
        self.scene_label = "事件视界"
        self.want_ring = 0.0
        self.combat_on = False
        self.switches = [False, False, False]
        self._sync_switch_buttons()
        self.refresh_btns_text()
        self.toast("星舰返航 · 正在凝视黑洞事件视界"[:22], GOLD)
    def set_user_shield(self, val):
        self.shield_on = bool(val)
        self.refresh_btns_text()

    def toggle_shield(self, force=None):
        self.shield_on = (not self.shield_on) if force is None else bool(force)
        self.refresh_btns_text()
        self.pulse_at = time.monotonic()
        if self.shield_on:
            self.toast("偏导护盾已张开 · 敌方弹幕将被力场吸收", "#8dece9")
            self._unlock("shield", "偏导力场", "撑起能量护盾")
        else:
            self.toast("偏导护盾已收起", "#9fb6c8")

    def toggle_combat(self, force=None):
        target = (not self.combat_on) if force is None else bool(force)
        self.combat_on = target
        if target:
            self.ensure_sky_scene()
            self.pulse_at = time.monotonic()
            self.boost = 0.0
            self.combat_next_at = time.monotonic() + 0.25
            self.enemy_fire_at = time.monotonic() + 0.7
            self.shield_on = True
            self.toast("警告！敌方袭击舰队跃迁出现，全舰自由开火！", ROSE, duration=3.6)
            self._unlock("battle", "兵锋所指", "首次开启舰队交战")
        else:
            self.toast("舰队撤离战场 · 星域重归宁静", ICE)
            self.clear_combat_projectiles()
        self.refresh_btns_text()

    def clear_combat_projectiles(self):
        self.enemy_bolts.clear()
        self.bolts.clear()

    # ---------------- 主聊天联动（宿主主输入框打字即时驱动星图） ----------------

    _tint_preview_until = 0.0

    def consume_main_chat_queue(self):
        items = list(MAIN_CHAT_QUEUE)
        MAIN_CHAT_QUEUE.clear()
        remaining = []
        for item in items:
            if not isinstance(item, tuple) or len(item) < 3:
                continue
            sid, kind, txt = item[:3]
            mine = (not sid) or sid == self.sid or self.sid in ("default", "")
            if mine:
                self.handle_main_chat_event(kind, txt)
            else:
                remaining.append(item)
        MAIN_CHAT_QUEUE.extend(remaining)

    def handle_main_chat_event(self, kind, text):
        now = time.monotonic()
        if kind == "typing":
            txt = text or ""
            c = find_color_target(txt)
            self._main_type_time = now
            self._main_type_len = len(txt)
            col_hex = {"blue": "#8eeeff", "green": "#7dffc7", "violet": "#cf9bff", "red": "#ffb67a"}.get(c or "", ICE)
            if now - getattr(self, "_last_key_ring", 0.0) > 0.11:
                self._last_key_ring = now
                self.pulses_ring.append((self.width() * 0.44, self.height() * 0.35, now, col_hex, 68))
            if c:
                self.radar_hint = {"blue": "主屏冰蓝", "green": "主屏翠绿", "violet": "主屏紫晶", "red": "主屏赤金"}[c]
                target = COLOR_THEMES[c][0]
                for i in range(3):
                    self.sky[i] = clamp01(self.sky[i] * 0.76 + target[i] * 0.24)
                    self.want[i] = clamp01(target[i])
                # 用户打字已是 explicit 提示颜色：20 秒内模型未提颜色词，保持色板倾向
                self._last_live_color_at = now
            self.toast("主聊天预置 · " + ({"blue": "冰蓝星标", "green": "翠绿星标", "violet": "紫晶星光", "red": "赤金光迹"}.get(c, f"{len(txt)} 字能量汇聚")), col_hex, duration=1.1, throttle_key="maintype", throttle=0.75)
        elif kind == "send":
            fwd_sid = getattr(self, "_turn_user_sent_index", None)
            idx = len(self._turn_last_seen_q) if hasattr(self, "_turn_last_seen_q") else None
            if fwd_sid is not None or idx is not None:
                pass
            txt = text or ""
            if txt.strip().lower().startswith("/orion"):
                self.handle_orion_local_cmd(txt.strip())
                return
            self.pulse_at = now
            self.boost = 0.0
            if self.flight is None:
                self.flight = now - 0.05
            self.flash_alpha = max(self.flash_alpha, 0.42)
            self.toast("主聊天输入的指令已送达驾驶舱并点火", ICE, 2.6)
            self.trigger_prompt_cues(txt)
            self.persist_now()

    def on_composer_typed(self, value):
        now = time.monotonic()
        self._last_console_type = now

    # ---------------- 互动动作分发 ----------------

    def toast(self, text, color="#8eeeff", duration=2.6, throttle_key=None, throttle=0.0):
        now = time.monotonic()
        if throttle_key:
            last = self.free_cool.get("toast:" + throttle_key, -100.0)
            if now - last < throttle:
                return
            self.free_cool["toast:" + throttle_key] = now
        self.toasts.append((str(text)[:80], now, color, float(duration)))
        self.toasts = [t for t in self.toasts if now - t[1] < t[3]][-4:]

    def unlock_milestone(self, key_id, title, desc):
        fresh = key_id not in self.achievements
        self.achievements[key_id] = True
        if fresh:
            self.achievement_moments.append((title, desc, time.monotonic()))
            self.achievement_moments = self.achievement_moments[-2:]
            self.toast("★ 解锁徽章「%s」· %s" % (title, desc), GOLD, duration=3.2, throttle_key="ach:" + key_id, throttle=60.0)

    _unlock = unlock_milestone
    # 修正上方为实例绑定 method 的别名

    def manual_invoke_action(self, kind, extra=None):
        self._bypass_cool = True
        self.trigger_action(kind, extra=extra)

    def trigger_action(self, kind, extra=None):
        now = time.monotonic()
        extra = extra or {}
        # UFO override 锁定时也给冷却，但 cool 已赋值
        cool_sec = {"meteor": 4.5, "comet": 5.5, "nova": 3.2, "ufo": 8.0, "combat": 5.0}.get(kind, 0.0)
        if not getattr(self, "_bypass_cool", False) and cool_sec and now - self.free_cool.get(kind, -100.0) < cool_sec:
            return
        if getattr(self, "_bypass_cool", False):
            self._bypass_cool = False
        self.free_cool[kind] = now

        if kind in ("ping", "radar_ping"):
            angle = float(extra.get("angle", (now * 110) % 360))
            px = self.width() * 0.42 + math.cos(math.radians(angle)) * self.width() * 0.12
            py = self.height() * 0.38 + math.sin(math.radians(angle)) * self.height() * 0.12
            self.pulses_ring.append((px, py, now, ICE, 260))
            self.last_radar_ping = now
            quips = [
                "深空测距回波 14.7 ly · 前方目标姿态稳定",
                "接收到星环文明窄带电码 · · — · —",
                "发现一颗未登记小行星滑入引力轨道",
                "引力梯度平顺 · 曲率谐振稳定在 99.4%",
            ]
            txt = quips[self._radar_stream_idx % len(quips)]
            self._radar_stream_idx += 1
            self.toast(txt, ICE, 2.5, throttle_key="ping", throttle=0.35)
            self.radar_hint = "雷达扫描中"

        elif kind in ("meteor", "comet"):
            self.ensure_sky_scene()
            self.spawn_meteor_barrage()
            self.pulse_at = now
            is_c = kind == "comet" or "彗" in str(extra.get("label", ""))
            txt = "主彗星牵引蓝色彗尾过境，漫天流星紧随而至" if is_c else "流星雨爆发！对着划过天际的闪光点许愿"
            self.toast(txt, "#9ef4ff", 3.0)
            self.unlock_milestone("wish", "流星许愿家", "向银河召唤一场流星雨")

        elif kind == "nova":
            pos = extra.get("pos")
            if pos:
                sx, sy = float(pos[0]), float(pos[1])
            else:
                sx, sy = self.width() * (0.48 + (self.shipments * 0.07) % 0.24), self.height() * (0.38 + (self.rev % 3) * 0.03)
            self.nova_at = now
            self.nova_pos = self._screen_to_nova_uv(sx, sy)
            self.flash_alpha = 0.62
            self.shake_power = 15.0
            self.pulse_at = now
            self._burst_sparks(sx, sy, 32)
            self.pulses_ring.append((sx, sy, now, "#9ef4ff", 760))
            self.toast("超新星坍缩爆发 · 新星辉光正在撕开黑暗", "#ffd59c", 3.0)
            self.unlock_milestone("nova", "宇宙烟火师", "亲手引爆一颗超新星")

        elif kind == "ufo":
            self.ensure_sky_scene()
            self.ufo_age_start = now
            self.ufo_override = None
            self.ufo_beam_clicks = 0
            self.toast("第三类接触：飞碟悬停释放翠色牵引光束", "#7dffc7", 3.2)
            self.unlock_milestone("ufo", "第三类接触", "在观测站里叫一架飞碟")

        elif kind == "combat":
            self.toggle_combat(force=True)
        elif kind == "retreat":
            if self.combat_on:
                self.toggle_combat(force=False)
        elif kind == "stealth_pulse":
            self.pulse_at = now
            self.toast("隐形力场自检通过 · 通信信道洁净", ICE, 2.0)

        self.refresh_btns_text()
        self.update()

    def spawn_meteor_barrage(self):
        now = time.monotonic()
        self.meteor_seq += 13
        self.meteors.append((now - 0.62, float(self.meteor_seq), 1.2, 1.2))
        self.meteors.append((now - 0.24, float(self.meteor_seq + 4), 1.05, 1.15))
        self.meteors.append((now - 0.06, float(self.meteor_seq + 11), 1.3, 1.25))
        self.meteors = self.meteors[-4:]

    def _screen_to_nova_uv(self, sx, sy):
        col = sx / max(1.0, float(self.width())) * PIXEL_W
        row = sy / max(1.0, float(self.height())) * PIXEL_H
        return ((col - PIXEL_W * 0.5) / (PIXEL_H * 0.5), (PIXEL_H * 0.5 - row) / (PIXEL_H * 0.5))

    def _burst_sparks(self, x, y, n, colors=None):
        now = time.monotonic()
        palette = colors or ["#fff4d6", "#8eeeff", "#cf9bff", "#9fffd0"]
        for i in range(n):
            ang = (2 * math.pi * i / max(1, n)) + (i * 0.37) % 0.5
            spd = 80 + (i * 43) % 380
            col = palette[i % len(palette)]
            self.particles.append({
                "x": x, "y": y,
                "vx": math.cos(ang) * spd, "vy": math.sin(ang) * spd,
                "born": now, "life": 0.55 + (i % 7) * 0.08, "color": col, "size": 2.4,
            })

    def note_empty_submit(self):
        now = time.monotonic()
        if now - self.last_empty_tap > 3.2:
            self.empty_taps = 0
        self.last_empty_tap = now
        self.empty_taps += 1
        self.pulse_at = now
        if self.empty_taps == 1:
            self.toast("空载防误发 · 先打点什么……或者连点我 5 下试试", "#adc6d4", 2.2)
        elif self.empty_taps < 5:
            self.pulses_ring.append((self.width() - 128, 108, now, GOLD, 160))
            self.toast(f"点火栓过载蓄能 {self.empty_taps}/5 …", GOLD, 1.4, throttle_key="etap_pre", throttle=0.2)
        else:
            self.empty_taps = 0
            self.activate_overdrive()
        return self.empty_taps

    def overdrive_tap(self):
        now = time.monotonic()
        if now - self.last_overdrive_tap > 2.2:
            self.overdrive_taps = 0
        self.last_overdrive_tap = now
        self.overdrive_taps += 1
        if self.overdrive_taps >= 4:
            self.overdrive_taps = 0
            self.activate_overdrive()

    def activate_overdrive(self):
        now = time.monotonic()
        self.pulse_at = now
        self.boost = 0.0
        self.flash_alpha = max(self.flash_alpha, 0.52)
        self.shake_power = 11.0
        self.switches[1] = False
        self.switches[2] = True
        self._sync_switch_buttons()
        self.refresh_btns_text()
        self.toast("曲率引擎过载启动 · 超空间跃迁走廊已打开！", "#ffb35e", duration=3.4)
        self.unlock_milestone("overdrive", "油门到底", "空档连点 5 次触发引擎超载")

    def on_radar_double(self, dxp, dyp):
        now = time.monotonic()
        if now - self._last_radar_click < 0.95:
            self.trigger_action("ufo")
            self.toast("雷达捕捉到碟形飞行目标回波！", "#7dffc7", 2.8, throttle_key="ufo_ding", throttle=2.0)
        else:
            self.trigger_action("ping")

    # ---------------- 键盘 & 鼠标 & 滚轮交互 ----------------

    def label_action_shortcut(self, key_char):
        k = key_char.lower()
        mapping = {
            "1": lambda: self.fire(0),
            "2": lambda: self.fire(1),
            "3": lambda: self.fire(2),
            "r": self.toggle_cruise,
            "s": self.toggle_shield,
            "c": self.toggle_combat,
            "m": lambda: self.manual_invoke_action("meteor"),
            "e": lambda: self.trigger_action("nova"),
            "u": lambda: self.trigger_action("ufo"),
            "n": self.next_cruise_scene_manual,
            "p": self.return_to_horizon,
            "h": self.help_alien,
            " ": self.launch_missile_volley,
        }
        fn = mapping.get(k)
        if fn:
            fn()
            return True
        return False

    def next_cruise_scene_manual(self):
        self.next_cruise_scene(manual=True)

    def keyPressEvent(self, ev):
        if ev.key() == Qt.Key_Escape:
            self.close_if_live()
            ev.accept()
            return
        txt = ""
        try:
            txt = ev.text() or ""
        except Exception:  # noqa: BLE001
            txt = ""
        clean = " " if ev.key() == Qt.Key_Space else txt.strip().lower()
        if clean and len(clean) == 1 and clean.isascii() and not (ev.modifiers() & (Qt.ControlModifier | Qt.AltModifier | Qt.MetaModifier)):
            if self.label_action_shortcut(clean):
                ev.accept()
                return
        super().keyPressEvent(ev)

    def resizeEvent(self, ev):
        W, H = self.width(), self.height()
        self.escape.setGeometry(W - 186, 30, 144, 40)
        # 变窄时优先保留全部操作，只有宽屏才在右下角显示额外航迹信息。
        controls = self.btn + self.btns_extra
        gap = 8 if W < 1000 else 12
        margin = 20 if W < 1000 else 48
        available = W - margin * 2 - (252 if W >= 1380 else 0)
        width = min(150, (available - gap * (len(controls) - 1)) // len(controls))
        for index, control in enumerate(controls):
            control.setGeometry(margin + index * (width + gap), H - 76, width, 46)
        super().resizeEvent(ev)

    def help_alien(self):
        self.ensure_sky_scene()
        self.want_flows = 1.0 if self.flow_val < 0.5 else 0.0
        if self.want_flows > 0.5:
            self.want = [0.0, 0.0, 0.0]
        self.trigger_action("meteor")
        self.toast("远古星图密文被唤醒 · 虹彩流光模式开启" if self.want_flows > 0.5 else "虹彩流光已闭合", "#cf9bff", 3.2)
        self.unlock_milestone("alien_code", "秘境解码者", "按 H 激活虹彩流光丛生")

    def mousePressEvent(self, ev):
        if ev.button() == Qt.LeftButton:
            self.setFocus()
            self._drag_start = (ev.pos().x(), ev.pos().y())
            self._drag_moved = 0.0
        super().mousePressEvent(ev)

    def mouseMoveEvent(self, ev):
        w_, h_ = max(1, self.width()), max(1, self.height())
        nx = (ev.pos().x() - w_ * 0.5) / (w_ * 0.5)
        ny = (ev.pos().y() - h_ * 0.5) / (h_ * 0.5)
        self.look_target = [max(-1.0, min(1.0, nx)) * 0.65, max(-1.0, min(1.0, -ny)) * 0.45]
        if self._drag_start is not None:
            dx = ev.pos().x() - self._drag_start[0]
            dy = ev.pos().y() - self._drag_start[1]
            self._drag_moved += math.hypot(dx, dy) * 0.08
            self.switches[0] = True
            self.position[0] = clamp01(self.position[0] + dx * 0.0028)
            self._drag_start = (ev.pos().x(), ev.pos().y())
            self._sync_switch_buttons()
        super().mouseMoveEvent(ev)

    def leaveEvent(self, ev):
        self.look_target = [0.0, 0.0]
        super().leaveEvent(ev)

    def mouseDoubleClickEvent(self, ev):
        if ev.button() == Qt.LeftButton:
            self.trigger_action("nova", extra={"pos": (ev.pos().x(), ev.pos().y())})
            ev.accept()
            return
        super().mouseDoubleClickEvent(ev)

    def wheelEvent(self, ev):
        delta = ev.angleDelta().y()
        self.wheel_zoom_target = max(-0.25, min(0.85, self.wheel_zoom_target + (0.09 if delta > 0 else -0.09)))
        near = self.wheel_zoom_target > 0.2
        self.switches[1] = near
        self._sync_switch_buttons()
        self.toast("光学视距调整 %d%% · 点「靠近观察」可还原" % int(self.wheel_zoom_target * 100), ICE, 1.0, throttle_key="wheel", throttle=0.25)
        ev.accept()

    # =====================================================================
    # 最终核心物理 / AI 舰队循环 / 预置挂载 / 星图主循环（放最后以覆盖类内早期临时原型）
    # =====================================================================

    def sides(self):
        return min(235, max(152, int(self.width() * 0.164)))

    def console_tint_live(self):
        """读取宿主主输入框是否在打字，给星图预热色。"""
        t_last = getattr(self, "_main_type_time", 0.0)
        return (time.monotonic() - t_last) < 4.0

    def apply_cues(self, msg):
        """AI 流式正文统一驱动天象。颜色/开关全文磁吸最新匹配，动作类按秒级冷却去重，既灵敏又绝不刷爆。"""
        if not msg:
            return
        # 引擎已在飞行就扫；还没起飞但命中了强烈画风词也可直接带进巡航星云
        self.trigger_prompt_pure_style(msg, events=True)
        self.refresh_btns_text()


    def apply_cues_to_self(self, msg, *, only_final=False, incremental="", prompt_mode=False):
        self.apply_cues(msg)

    def trigger_prompt_cues(self, text):
        if getattr(self, "_in_dispatch", False):
            return
        self._dispatch_user_text((text or "").strip())

    _in_dispatch = False

    def user_sent_local(self, text):
        now = time.monotonic()
        self.pulse_at = now
        self.boost = 0.0
        self.flash_alpha = max(self.flash_alpha, 0.3)
        self.shipping_local_todo = text
        self._dispatch_user_text(text)
        self.persist_now()

    def trigger_prompt_cues(self, text):
        self._dispatch_user_text(text)

    def _dispatch_user_text(self, text):
        t = (text or "").strip()
        if not t:
            return
        if ("回到黑洞" in t or "退回黑洞" in t or "返航黑洞" in t or t == "黑洞") and "光环" not in t:
            self.return_to_horizon()
            return
        if any(w in t for w in ("下一星域", "换个星域", "换场景", "切场景", "下一个场景", "换个场景")):
            self.trigger_prompt_pure_style(t, events=False)
            self.next_cruise_scene(manual=True)
            return
        if "巡航" in t:
            is_stop = any(w in t for w in ("关闭", "停止", "退出", "关掉"))
            self.trigger_prompt_pure_style(t, events=False)
            if is_stop:
                self.toggle_cruise(force_off=True)
            elif "下一" in t or "换" in t or "切" in t:
                self.next_cruise_scene(manual=True)
            elif not self.cruise_on:
                self.toggle_cruise(force_on=True)
            return
        self.trigger_prompt_pure_style(t, events=True)

    def trigger_prompt_pure_style(self, text, events=True):
        import re as _re
        t = text or ""
        neg_color_flow = bool(_re.search(r"不要.{0,3}流星|关闭.{0,3}流星|停.{0,3}流星", t))
        # 主题色与虹彩
        col = find_color_target(t)
        color_flow_off = bool(_re.search(r"停止流光|关闭流光|停止彩虹|关闭彩虹|恢复正常", t))
        if color_flow_off:
            self.want_flows = 0.0
        elif col:
            self.want = list(COLOR_THEMES[col][0])
            self.want_flows = 0.0

        # 开关关键词只取每组最后一次出现的位置（“不要在星环上”这种极少出现按正向表驱动可接受，保护否定词）
        groups = {}
        specific_pats = [
            ("ring", r"无环|移除光环|没有光环|去掉光环|拆下光环|关闭星环|关闭光环|隐去星环|光环|星环|圆环|环带|披上星环", r"^(?:无|移除|没有|去掉|拆下|关闭|隐去)"),
            ("aurora", r"关闭极光|关掉极光|收起极光|去掉极光|不要极光|熄灭极光|隐藏极光|极光", r"^(?:关闭|关掉|收起|去掉|不要|熄灭|隐藏)"),
            ("flows", r"停止彩虹|关闭彩虹|去掉彩虹|停止流光|关闭流光|不要彩虹|关闭虹彩|恢复正常|彩虹|流光|虹彩|霓虹", r"^(?:停止|关闭|去掉|不要)"),
            ("shield", r"关闭护盾|解除护盾|撤掉护盾|关闭力场|收起护盾|取消护盾|护盾关闭|护盾|能量罩|防护罩|力场", r"^(?:关闭|解除|撤掉|收起|取消)"),
            ("moon", r"撤掉伴月|隐藏月亮|不要月亮|关闭月亮|月亮|月球|卫星|圆月|明月", r"^(?:撤掉|隐藏|不要|关闭)"),
        ]
        for g, pat_all, neg_pre in specific_pats:
            ms = list(_re.finditer(pat_all, t))
            if not ms:
                continue
            last = ms[-1]
            m = _re.search(neg_pre, last.group(0))
            is_off = bool(m)
            v = 0.0 if is_off else 1.0
            if g == "ring":
                self.want_ring = v
                if v > 0.5 and self.flight is None:
                    self.ensure_sky_scene()
            elif g == "aurora":
                self.want_aurora = v
                if v > 0.5 and self.flight is None:
                    self.ensure_sky_scene()
            elif g == "flows":
                self.want_flows = v
                if v > 0.5:
                    self.want = [0.0, 0.0, 0.0]
            elif g == "shield":
                self.shield_on = not is_off
            elif g == "moon":
                self.want_moon = v

        if not events:
            self.refresh_btns_text()
            return

        # 处置黑洞返航、巡航和一次性爆发
        if any(w in t for w in ("回到黑洞", "退回黑洞", "返回黑洞", "返航黑洞")):
            self.return_to_horizon()
            self.refresh_btns_text()
            return
        dev_if_any = bool(
            find_color_target(t) or self.want_aurora > 0.5 or self.want_ring > 0.5 or self.shield_on
        )
        ev_items = []
        for kind, pat in EVENT_CUES:
            if kind == "meteor":
                if _re.search(r"不要.{0,4}流星|关闭.{0,4}流星|停止.{0,4}流星", t):
                    continue
            ms = list(_re.finditer(pat, t, _re.I))
            if ms:
                # 只取同一个事件的最后一个正句位置
                ev_items.append((ms[-1].start(), kind, ms[-1].group(0)))
        # 如果在同一句里用户同时也提了颜色/开关，也自动进入星云场景让色彩看得见
        if not ev_items and dev_if_any and self.flight is None:
            self.ensure_sky_scene()
        handled = set()
        for pos, kind, _lbl in sorted(ev_items, key=lambda x: x[0]):
            if kind == "meteor" and ("meteor_burst" in handled):
                continue
            if kind == "comet" and ("meteor_burst" in handled):
                continue
            if kind == "retreat":
                if self.combat_on:
                    self.toggle_combat(force=False)
            elif kind in ("meteor", "comet"):
                self.trigger_action("comet" if kind == "comet" else "meteor")
                handled.add("meteor_burst")
            else:
                self.trigger_action(kind)
        self.refresh_btns_text()

    def ensure_sky_scene(self):
        now = time.monotonic()
        if self.flight is None:
            self.flight = now - 8.5
        elif (now - self.flight) < 6.0:
            # 尚在起飞跃迁中段：不要硬掐断几何 U 变形，但若用户直接点星象按钮只看星云，跳到已着陆英俊相位
            if getattr(self, "_user_explicit_sky_jump", True):
                self.flight = now - 7.2
        self.landing_val = max(getattr(self, "landing_val", 0.0), 0.55) if self.flight is not None else self.landing_val
        self._sync_switch_buttons()

    # ---------------- tick / ORBIT ----------------

    def tick(self):
        now = time.monotonic()
        dt = min(0.12, max(0.001, now - self.last))
        self.last = now
        self.lastframe_ok = now

        # 消费主聊天联动队列（保证打字即时性，不依赖会话事件密度）
        self.consume_main_chat_queue()

        # 巡航自动切场景：按秒连续计时，不受应用后台主进程事件缺失影响（tick 在界面可见期间跑）
        if self.cruise_on:
            self.cruise_elapsed += dt
            if self.cruise_elapsed >= self.cruise_interval:
                self.next_cruise_scene(manual=False)
        else:
            # 用户什么操作都没有时，运行 45 秒后也会轻微飘流一些流星微流星做环境呼吸声
            pass

        # 平滑推进三种视角 sliders（增强响应并联动滚轮缩放）
        if abs(self.wheel_zoom_target - self.wheel_zoom) > 0.003:
            self.wheel_zoom += (self.wheel_zoom_target - self.wheel_zoom) * min(1.0, dt * 7.0)
        for i, v in enumerate(self.switches):
            spd = [0.85, 0.92, 1.42][i]
            want_v = (self.wheel_zoom_target if (i == 1 and self.wheel_zoom_target > 0.15) else (1.0 if v else 0.0))
            step_v = spd * dt
            diff = want_v - self.position[i]
            if abs(diff) <= step_v:
                self.position[i] = want_v
            else:
                self.position[i] += max(-step_v, min(step_v, diff))

        # 平滑主题色、光环、极光、流星流、伴月、护盾、交战
        def approach(cur, tgt, speed):
            d = tgt - cur
            mv = speed * dt
            if abs(d) <= mv:
                return tgt
            return cur + (mv if d > 0 else -mv)

        for i in range(3):
            self.sky[i] = approach(self.sky[i], self.want[i], 1.15)
        self.ring_val = approach(self.ring_val, self.want_ring, 0.95)
        self.aurora = approach(self.aurora, self.want_aurora, 0.85)
        self.flow_val = approach(self.flow_val, self.want_flows, 2.2)
        self.moon_val = approach(self.moon_val, self.want_moon, 1.1)
        self.shield_val = approach(self.shield_val, 1.0 if self.shield_on else 0.0, 2.4)
        # 战斗/ZOOM 时伴月自动隐退免得遮挡激战视线
        eff_moon = self.moon_val * max(0.0, 1.0 - self.shield_val * 0.55) * max(0.0, 1.0 - (self.position[1]) * 0.7)

        # 鼠标视差平滑
        for i in range(2):
            self.look_cur[i] += (self.look_target[i] - self.look_cur[i]) * min(1.0, dt * 4.5)

        # 时效状态清理与战斗模拟
        self.meteors = [(s, sd, sp, lf) for (s, sd, sp, lf) in self.meteors if now - s < 10.0]
        self.update_combat(dt, now)
        self.update_effects(dt, now)

        if self.retired:
            return
        if self.child is None or self.child.state() != QProcess.Running:
            if now - self.lastframe > 8.0 and not self.failed and not os.environ.get("ORION_NO_RENDERER"):

                self.offline()
            # 即使 OpenGL 丢了，也仍能根据 ships 死拖生成保底火力室画面（每秒Notify一次）
            self.update()
            return

        age = (now - self.flight) if self.flight is not None else -1.0
        throttle_val = self.position[2]
        if age >= 0 and age < 1.0:
            # 起飞自动推油门，和原版 progress 一致（shader 内部 progress 也在做 0->1 的 ramp）
            pass
        # boost 注入：强推引擎速度并合并到 position 之一，这里作为单独的第 9 参数传 compute.draw(boost)
        if self.pulse_at is not None:
            p_age = now - self.pulse_at
            self.boost = p_age if p_age < 3.5 else -1.0
            # 发送消息 / 发动机点火时，让 launch throttle 也产生 0.8s 冲刺折叠感
            if p_age < 0.9:
                self.throttle_boost = 0.86 * math.sin(min(1.0, p_age / 0.9) * math.pi)
            else:
                self.throttle_boost = 0.0
        else:
            self.throttle_boost = 0.0

        # 手环/航行 latitude：用户或用鼠标拖 nudges vary roll
        land_want = 0.0
        if age > 3.3:
            land_want = 1.0
        # 起飞首段进度也同步推进 landing_val：age 2.5~5.5 间平滑从视界过渡到行星星云
        if 1.2 < age <= 5.2:
            lu = max(0.0, min(1.0, (age - 2.4) / 2.8))
            land_want = lu * lu * (3 - 2 * lu)
        elif age <= 1.2:
            land_want = 0.0
        self.landing_val = land_want

        zoom_eff = clamp01(self.position[1] + self.wheel_zoom * 0.32)

        # 敌人交战时提高主舰机动活力：boost 微脉冲让主舰起伏闪避
        gliding_bob = 0.0
        if self.combat_on:
            gliding_bob = max(math.sin(now * 2.8) * 0.22, 0.0)

        eff_moon = self.moon_val * (1.0 - 0.5 * self.shield_val) * max(0.0, 1.0 - self.center_respects_landing_cov())
        if self.flight is None:
            eff_moon = 0.0

        # 陨石雨：把开始时间列表 -> 距今年龄列表发给着色器
        meteor_ages = []
        speeds = []
        lifes = []
        met_seeds = []
        for s0, sd, sp_v, lf_v in self.meteors[-4:]:
            a_m = max(0.0, now - s0)
            if a_m <= 11.0:
                meteor_ages.append(a_m)
                speeds.append(sp_v)
                lifes.append(lf_v)
                met_seeds.append(sd)

        nova_age = -1.0
        if self.nova_at is not None:
            nova_age = now - self.nova_at
            if nova_age > 4.6:
                nova_age = -1.0

        pulse_age = -1.0
        # 星舰推出脉冲：position z Boost 强化由 base throttle 实现，pulse_at 仅做尾焰 kick 与引力波屏屏震
        if self.pulse_at is not None:
            p_age = now - self.pulse_at
            if 0 <= p_age < 5.5:
                pulse_age = p_age
        eff_boost = self.boost if (self.boost is not None and self.boost >= 0) else (-1.0 if not gliding_bob else 0.4 + 0.2 * math.sin(now * 3.2))

        ufo_pos = (0.55, 0.62)
        ufo_age_p = -1.0
        ufo_o = 0.0
        if self.ufo_override is not None and self.ufo_override < 0:
            # 刚触发 UFO 种树让它固定在看得见的正前方天际上，15s 自然离开
            pass
        if self.ufo_override is not None and 0 <= self.ufo_override <= 1.0:
            ufo_o = float(self.ufo_override)
            ufo_pos = (0.15, 0.62)
        elif self.ufo_age_start is not None:
            uage = now - self.ufo_age_start
            ufo_age_p = uage if uage < 14.0 else -1.0
            # 映射手动航迹到 ufoPos，保证在屏幕上从左上方滑入再飞走
            ux = -0.65 + (uage / 11.5) * 2.8
            uy = 0.56 + 0.12 * math.sin(uage * 2.1) - 0.04 * uage
            ufo_pos = (ux, 0.56 + 0.12 * math.sin(uage * 2.1))
            # 限制在中间可见天空 1.8s -> 9.5s
            ufo_age_p = uage if (1.2 <= uage <= 10.8) else -1.0

        # 视差偏移同时给 roll 染色
        lx, ly = self.look_cur
        base = [
            float(now - self.start + self.start_offset_clock),
            float(self.position[0] + lx * 0.32),
            float(zoom_eff),
            float(clamp01(self.position[2] * (0.0 if self.switches[2] else 1.0) + self.throttle_boost) if not self.switches[2] else self.position[2]),
            float(age),
            round(clamp01(self.sky[0]), 4),
            round(clamp01(self.ring_val), 4),
            round(clamp01(self.landing_val), 4),
            round(eff_boost, 4),
        ]
        # 第 4 参数 throttle 与 self.position[2] 保持一致（shader 里大量配合 progress 使用）
        base[3] = float(self.position[2])
        fx = {
            "green": round(clamp01(self.sky[1]), 4),
            "violet": round(clamp01(self.sky[2]), 4),
            "aurora": round(clamp01(self.aurora), 4),
            "flows": round(clamp01(self.flow_val), 4),
            "shield": round(clamp01(self.shield_val), 4),
            "pulse": round(pulse_age, 3),
            "nova": round(nova_age, 3),
            "moon": round(clamp01(eff_moon), 4),
            "ufo_age": round(float(ufo_age_p), 3),
            "ufo": round(ufo_o, 4),
            "ufo_pos": [round(ufo_pos[0], 4), round(ufo_pos[1], 4)],
            "meteor": [round(m, 3) for m in meteor_ages[:4]],
            "meteor_seed": [round(s, 3) for s in met_seeds[:4]],
            "speeds": [round(x, 3) for x in speeds[:4]],
            "lifes": [round(x, 3) for x in lifes[:4]],
            "nova_pos": [round(self.nova_pos[0], 4), round(self.nova_pos[1], 4)],
            "look_x": round(lx, 4),
            "look_y": round(ly, 4),
            "combat": round(clamp01(self._combat_flag_anim), 3),
        }
        # 未交战时停在零，避免长时间巡航后要先抵消累计负值才出现敌舰。
        self._combat_flag_anim = clamp01(self._combat_flag_anim + dt * (3.5 if self.combat_on else -2.6))
        fx["combat"] = round(clamp01(self._combat_flag_anim), 3)

        if self.busy and now - getattr(self, "busy_since", now) < 0.45:
            return
        self.busy = True
        self.busy_since = now
        packet = json.dumps({"base": base, "fx": fx}, separators=(",", ":")).encode("utf-8") + b"\n"
        try:
            # QProcess 自行排空写缓冲，渲染进程繁忙时只保留已排队的请求。
            if not self.child.bytesToWrite() and self.child.write(packet) < 0:
                raise OSError("写入星图渲染请求失败")
        except Exception:  # noqa: BLE001
            self.busy = False
            self.offline()
            return

        self.update()

    def center_respects_landing_cov(self):
        age = (time.monotonic() - self.flight) if self.flight is not None else -1.0
        return 0.0 if age < 3.0 else min(1.0, (age - 3.0) / 3.0) * 0.2

    # ---------------- 管道接收 binary header + 像素帧 ----------------

    def drain_error(self):
        try:
            raw = bytes(self.child.readAllStandardError())
            if raw and self.framecount < 2:
                sys.stderr.write(raw.decode("utf-8", errors="ignore")[-300:] + "\n")
        except Exception:  # noqa: BLE001
            pass

    def paint_next(self):
        try:
            chunk = bytes(self.child.readAllStandardOutput())
        except Exception:  # noqa: BLE001
            return
        if not chunk:
            return
        self.buffer.extend(chunk)
        if len(self.buffer) < PACKET_BYTES:
            return
        # 背压Aligned：只渲染最新一整帧，丢弃尚未消费的老中间帧，避免一次多次 4MB 深拷贝卡死主线程
        count_frames = len(self.buffer) // PACKET_BYTES
        offset_end = count_frames * PACKET_BYTES
        latest_packet = bytes(self.buffer[offset_end - PACKET_BYTES: offset_end])
        del self.buffer[:offset_end]
        hdr_bytes = latest_packet[:HEADER_BYTES]
        n_ships = hdr_bytes[0]
        ships_list = []
        pos_map = {0: "hero", 1: "enemy", 2: "ally"}
        for i in range(min(n_ships, 38)):
            off = 1 + i * 6
            if off + 6 > HEADER_BYTES:
                break
            tag, xx, yy, rr = struct.unpack_from("<BHHB", hdr_bytes, off)
            ships_list.append({"side": pos_map.get(tag, "hero"), "xy": (xx, yy), "r": int(rr)})
        self.ships = ships_list
        if self.img is None:
            self.img = QImage(PIXEL_W, PIXEL_H, QImage.Format_RGBA8888)
        # 直接浅复制像素的字节到自己预分配的 image 内存，减少重复分配（QPainter 绘制发生在 event loop 同步后，安全）
        latest_data = latest_packet[HEADER_BYTES:]
        fresh = QImage(latest_data, PIXEL_W, PIXEL_H, QImage.Format_RGBA8888).copy()
        if not fresh.isNull():
            self.img = fresh
            self.lastframe = time.monotonic()
            self.framecount += 1
        self.busy = False
        # 若积压清理后管道里还有存底的字节，下一轮立即消费到最新而不是多排队
        if self.child.bytesAvailable() > 0:
            QTimer.singleShot(0, self.paint_next)
        self.update()

    def offline(self, *args):
        self.busy = False
        if self.retired:
            return
        self.failed = "星空背景已暂停。仍可操作，重新打开观测站可重试。"
        self.busy = False
        self.update()

    # ---------------- 星际交战模拟 (小队 AI 弹幕 / 导弹 / 爆炸) ----------------

    def _ships_to_screen(self):
        sx = max(1, self.width()) / float(PIXEL_W)
        sy = max(1, self.height()) / float(PIXEL_H)
        out = []
        for sh in self.ships:
            xx, yy = sh.get("xy", (0, 0))
            rr = sh.get("r", 24)
            out.append({
                "side": sh.get("side", "hero"),
                "x": xx * sx,
                "y": yy * sy,
                "r": max(10.0, rr * min(sx, sy) * 0.92),
            })
        return out

    def launch_missile_volley(self):
        """手动连发 6 枚制导导弹 + 灵气轰炸敌人（快捷键空格）。"""
        now = time.monotonic()
        if not self.combat_on:
            self.toggle_combat(force=True)
        ships = self._ships_to_screen()
        hero = next((s for s in ships if s["side"] == "hero"), {"x": self.width() * 0.48, "y": self.height() * 0.62, "r": 50.0})
        allies = [s for s in ships if s["side"] == "ally"] or [hero]
        enemies = [s for s in ships if s["side"] == "enemy"]
        if not enemies:
            # 子进程刚启动还没有 ship 帧时，先画几颗激光曳光弹在右上方
            for k in range(9):
                self.bolts.append((hero["x"], hero["y"], 1.2 + (k % 3) * 0.15, -0.55 + k * 0.13, now, "#7ee6ff", 4.0, False, "laser"))
            self.shake_power = max(self.shake_power, 6.0)
            self.pulse_at = now
            self.theme_toast_volley()
            return
        for k in range(10):
            src = allies[k % len(allies)] if k < 6 else hero
            tgt = enemies[k % len(enemies)]
            tx_ = tgt["x"] + ((k * 17) % 25) - 12
            ty_ = tgt["y"] + ((k * 11) % 25) - 12
            dur = 0.34 + (k % 4) * 0.05
            vx = (tx_ - src["x"]) / (dur * 60.0)
            vy = (ty_ - src["y"]) / (dur * 60.0)
            if k >= 6:
                self.bolts.append((src["x"], src["y"], vx, vy, now + 0.06 * k, "#ffcf70", 7.0, False, "torpedo"))
            else:
                self.bolts.append((src["x"], src["y"], vx, vy, now + 0.02 * k, "#74f0ff" if k % 2 == 0 else "#c5b3ff", 3.6, False, "laser"))
        self.shots_fired += 10
        self.pulse_at = now
        self.boost = 0.0
        self.shake_power = max(self.shake_power, 7.0)
        self.theme_toast_volley()

    def theme_toast_volley(self):
        self.toast("全弹发射！质子鱼雷和激光协同齐射", "#ffd59c", 1.6, throttle_key="volley", throttle=1.6)

    def update_combat(self, dt, now):
        # 巡航状态淡出战斗清场
        if not self.combat_on:
            self.clear_combat_lists(dt)
            return
        ships = self._ships_to_screen()
        hero_list = [s for s in ships if s["side"] == "hero"]
        hero = hero_list[0] if hero_list else {"x": self.width() * 0.46, "y": self.height() * 0.62, "r": 52.0}
        allies = [s for s in ships if s["side"] == "ally"] or [hero]
        enemies = [s for s in ships if s["side"] == "enemy"]

        # 我方射击 AI：每 0.16s 由僚机或主舰发射一束追踪激光束
        if now >= self.combat_next_at and enemies and ships:
            self.combat_next_at = now + (0.12 + random.random() * 0.11)
            shooter = allies[self.shots_fired % len(allies)] if (self.shots_fired % 3 != 0 or not hero_list) else hero
            # 选离射手不太远且屏幕右上半的敌机作标，给一点提前量
            tgt = max(enemies, key=lambda e: -math.hypot(e["x"] - shooter["x"], e["y"] - shooter["y"])) if len(enemies) > 1 else enemies[0]
            sx0, sy0 = shooter["x"], shooter["y"]
            # 粗瞄：以当前位置 + 速度预滑方向的一半
            tx0 = tgt["x"] + (random.random() - 0.5) * 28.0
            ty0 = tgt["y"] + (random.random() - 0.5) * 28.0
            dist = math.hypot(tx0 - sx0, ty0 - sy0) or 1.0
            spd = 1450.0
            vx, vy = (tx0 - sx0) / dist * spd * dt, (ty0 - sy0) / dist * spd * dt
            col = "#6fe8ff" if shooter is not hero else ("#b4ffeb" if self.shots_fired % 2 == 0 else "#7ad7ff")
            self.bolts.append((sx0, sy0, vx, vy, now, col, 4.2 if shooter is hero else 3.2, False, "laser"))
            self.shots_fired += 1

        # 敌方射击 AI：周期朝主舰发射红橙色等离子弹（护盾开着会被挡下并产生冲击光波）
        if now >= self.enemy_fire_at and enemies:
            self.enemy_fire_at = now + (0.65 + random.random() * 0.95)
            if random.random() < 0.32:
                a_src = allies[0]
                tx_e, ty_e = a_src["x"], a_src["y"]
            else:
                tx_e, ty_e = hero["x"], hero["y"]
            src_e = random.choice(enemies)
            dist_e = math.hypot(tx_e - src_e["x"], ty_e - src_e["y"]) or 1.0
            life_spd = min(650.0, max(340.0, dist_e * 0.85))
            vx, vy = (tx_e - src_e["x"]) / dist_e * life_spd * dt, (ty_e - src_e["y"]) / dist_e * life_spd * dt
            self.enemy_bolts.append((src_e["x"], src_e["y"], vx, vy, now, "#ff6f43"))

        # 更新我方激光弹道：末段按敌机位置做激光跟踪命中 + 打出爆炸火焰
        remain_b = []
        # 固定 dt 游程匹配：存 vx,vy 为“每 0.016s 毫位移”还是“像素/秒”？发射时已乘 dt -> 每帧位移基准，使用原移速
        for item in self.bolts:
            x0, y0, vx, vy, born, col, wd, is_friendly, kind_ = item
            age_b = max(0.0, now - born)
            if age_b < 0:
                remain_b.append(item)
                continue
            nx = x0 + vx * 2.0
            ny = y0 + vy * 2.0
            hit_enemy = None
            for en in enemies:
                # 飞到了敌机碰撞圈附近 -> 命中！
                # 只与未在屏幕正边缘刚刷出来/快离开太快的（也允许）碰撞
                if math.hypot(nx - en["x"], ny - en["y"]) < max(24.0, en["r"] * 0.8):
                    hit_enemy = en
                    break
            # 为了避免敌机移动和弹幕事后加速造成“追必中假命中”，只在弹道离屏前命中才爆；若运气不好子弹飞偏也自然爆成轨迹头
            out_side = nx < -120 or nx > self.width() + 120 or ny < -120 or ny > self.height() + 120
            if hit_enemy is not None:
                hx, hy = hit_enemy["x"], hit_enemy["y"]
                self.hits_fx.append((hx, hy, now, "#ff9f43", 1.5 if kind_ == "laser" else 2.6))
                for spark_i in range(6):
                    self.particles.append({"x": hx, "y": hy, "vx": (random.random() - 0.5) * 520, "vy": (random.random() - 0.5) * 520, "born": now, "life": 0.42, "color": "#ffd58c", "size": 2.8})
                # 智能友军 cipher 判分：
                self._on_enemy_hit(hit_enemy, kind_, now)
                continue
            if out_side or age_b > 1.1:
                continue
            # 下一个位置发射：保持上一帧 x0,y0 -> 给炮弹发动冲量 (nx, ny)
            # 将端点递归记录调动：由于 vx 已经是预定每帧位移，每次把 x0,y0 降为 nx,ny 来推进
            nb = (nx, ny, vx, vy, born, col, wd, is_friendly, kind_)
            remain_b.append(nb)
        self.bolts = remain_b

        # 敌方弹幕推进：拟合射向主舰坐标（由于端点连续，重新对准 homes 加轻微折向追追）
        remain_e = []
        for item in self.enemy_bolts:
            x0, y0, vx, vy, born, col = item
            nx, ny = x0 + vx * 1.8, y0 + vy * 1.8
            d_hero = math.hypot(nx - hero["x"], ny - hero["y"])
            # 盾挡：本方开启护盾时弹幕在主机前 ~170px 力场护罩外被吸收
            shield_r = max(65.0, hero["r"] * (1.65 if self.shield_val > 0.3 else 1.0))
            if self.shield_val > 0.25 and d_hero < shield_r + 45.0:
                self.shield_hits.append((nx, ny, now))
                self.pulses_ring.append((nx, ny, now, ICE, 110))
                self.shake_power = max(self.shake_power, 2.5)
                continue
            # 护盾没开：近失弹擦过机身产生火光与屏幕一金抖动模拟擦伤挂载反应
            if self.shield_val <= 0.25 and d_hero < hero["r"] * 0.75:
                self.hits_fx.append((nx, ny, now, "#ff6a3d", 2.2))
                self.shake_power = 14.0
                self.flash_alpha = max(self.flash_alpha, 0.14)
                self.toast("警告！舰体护盾过薄，建议按 S 开启护盾！", ROSE, 2.0, throttle_key="ehullhit", throttle=2.5)
                continue
            if now - born > 29.0 or nx < -150 or nx > self.width() + 150 or ny < -150 or ny > self.height() + 150:
                continue
            remain_e.append((nx, ny, vx, vy, born, col))
        self.enemy_bolts = remain_e

    def _on_enemy_hit(self, en, kind_, now):
        # 三发轻枪把敌机打炸，鱼雷有更大爆炸单位。统计为击落并出现升级分数 & 假补位敌舰
        key_lane = (hit_id := id(en))
        hp_map = getattr(self, "_enemy_hp", {})
        self._enemy_hp = hp_map
        # 按屏幕位置 coarse cluster 092 12px 不衰太久
        hkey = (round(en["x"] / 110), round(en["y"] / 110))
        hp_map[hkey] = hp_map.get(hkey, 0.0) + (2.5 if kind_ == "torpedo" else 1.0)
        hp_val = hp_map.get(hkey, 1.0)
        if hp_val >= 5.5 or kind_ == "torpedo" and hp_val >= 3.5:
            # 敌机爆炸！
            self.kills += 1
            hp_map[hkey] = -4.0  # 冷却一段时间防止同一区域轰炸重复秒内打分爆炸
            self.kills_float_add(hp_map)
            self.hits_fx.append((en["x"], en["y"], now, "#ff5742", 3.8))
            self.pulses_ring.append((en["x"], en["y"], now, "#ffb35e", 220))
            self._burst_sparks(en["x"], en["y"], 24, ["#ffe8a8", "#ff8538", "#ff425e"])
            self.shake_power = max(self.shake_power, 9.0)
            self.floating_texts.append(("敌机击毁 +1  |  累计 %d" % self.kills, en["x"], en["y"], now, "#ffd98e"))
            self.toast("干得漂亮！僚机编队协同击落敌舰一架（累计 %d）" % self.kills, "#ffd59c", 1.8, throttle_key="kill", throttle=1.2)
            self.unlock_milestone("ace1", "王牌飞行员", "击落首架敌方战机")
            if self.kills >= 10:
                self.unlock_milestone("ace10", "星际空战传奇", "累计击落 10 架敌机")
            if self.kills >= 30:
                self.unlock_milestone("ace30", "银河死神", "累计击毁 30 架敌机")
        else:
            self._decay_replace(hp_map, now)

    _hp_cleared_at = 0.0

    def kills_float_add(self, hp_map):
        now = time.monotonic()
        # 清理负 hp 扣分计时(其实是负作冷却占位直接过滤)
        for k in list(hp_map.keys()):
            if hp_map[k] < 0:
                hp_map[k] += 1.2
                if hp_map[k] >= 0:
                    del hp_map[k]

    def _decay_replace(self, hp_map, now):
        if now - self._hp_cleared_at > 6.0:
            self._hp_cleared_at = now
            for k in list(hp_map.keys()):
                hp_map[k] = max(0.0, hp_map.get(k, 0.0) - 1.5)

    def clear_combat_lists(self, dt):
        self.bolts = self.bolts[-80:]
        self.enemy_bolts = []

    def update_effects(self, dt, now):
        if self.shake_power > 0.05:
            self.shake_power *= math.exp(-dt * 7.5)
            if self.shake_power < 0.1:
                self.shake_power = 0.0
        self.flash_alpha = max(0.0, self.flash_alpha - dt * 1.35)
        self.pulses_ring = [r for r in self.pulses_ring if now - r[2] < 1.35]
        self.shield_hits = [h for h in self.shield_hits if now - h[2] < 0.55]
        self.hits_fx = [h for h in self.hits_fx if now - h[2] < 0.72]
        self.particles = [p for p in self.particles if now - p["born"] < p["life"]]
        for p in self.particles:
            p["x"] += p["vx"] * dt
            p["y"] += p["vy"] * dt
            p["vx"] *= math.exp(-dt * 2.2)
            p["vy"] *= math.exp(-dt * 2.2)
            p["vy"] += 65 * dt
        self.floating_texts = [f for f in self.floating_texts if now - f[3] < 1.4]
        self.toasts = [t for t in self.toasts if now - t[1] < t[3]]
        self.achievement_moments = [a for a in self.achievement_moments if now - a[2] < 4.5]

    # ---------------- 画布主绘制（OpenGL 远景 + 2D 舰队弹道/HUD/弹幕/积分/toast） ----------------

    def paintEvent(self, event):
        W, H = self.width(), self.height()
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        p.fillRect(self.rect(), QColor("#040814"))
        accent = self.accent_hex()

        # screen shake 应用于 OpenGL 世界背景偏移叠层
        sx_off, sy_off = 0.0, 0.0
        if self.shake_power > 0.05:
            now_sh = time.monotonic()
            sx_off = math.sin(now_sh * 96.0) * self.shake_power * 0.45
            sy_off = math.cos(now_sh * 111.0) * self.shake_power * 0.38
            p.translate(sx_off, sy_off)
        if self.img is not None:
            p.drawImage(self.rect(), self.img)
        p.translate(-sx_off, -sy_off)

        # 轻微主色氛围灯 + 左侧文字可读性遮罩
        g = QLinearGradient(0, 0, W * 0.55, 0)
        g.setColorAt(0.0, QColor(3, 6, 16, 236))
        g.setColorAt(0.48, QColor(3, 6, 16, 156))
        g.setColorAt(1.0, QColor(3, 6, 16, 0))
        p.fillRect(self.rect(), g)
        g2 = QLinearGradient(0, H, 0, H - 158)
        g2.setColorAt(0, QColor(3, 6, 16, 236))
        g2.setColorAt(1, QColor(3, 6, 16, 0))
        p.fillRect(self.rect(), g2)

        def txt(x, y, s, size, col="#fffaf6", family="PingFang SC", weight=55, limit=None):
            f = QFont(family)
            f.setWeight(weight)
            f.setPixelSize(size)
            p.setPen(QColor(col))
            p.setFont(f)
            if limit is not None:
                from PyQt5.QtGui import QFontMetrics as QFM

                s = QFM(f).elidedText(str(s), Qt.ElideRight, int(limit))
            p.drawText(QPointF(x, y), str(s))

        now = time.monotonic()
        dt_clock = now - self.start
        z = self.position[2] > 0.5
        # 主色相点色相渐变
        palette_map = {
            "#ffcf9c": (255, 207, 156), "#ffbf77": (255, 191, 119), "#8eeeff": (142, 238, 255), "#7dffc7": (125, 255, 199), "#cf9bff": (207, 155, 255),
        }

        # 1) 脉冲辉光外框与流星/作战时顶部警报状态灯
        accent_hex_now = self.accent_hex()
        rgb_ac = palette_accent_rgb(accent_hex_now)

        # 爆炸粒子（先画底下碎粒，再画弹，再画爆炸辉光球，层次很分明）
        for pt in self.particles:
            b_age = now - pt["born"]
            if b_age < pt["life"]:
                alpha = max(0, min(255, int(255 * (1 - b_age / pt["life"]))))
                c0 = QColor(pt["color"])
                c0.setAlpha(alpha)
                p.setBrush(QColor(c0))
                p.setPen(Qt.NoPen)
                p.drawEllipse(QPointF(pt["x"], pt["y"]), pt["size"] * (1 - 0.5 * b_age / pt["life"]), pt["size"])

        # 脉冲波纹环 (雷达测距/点击反馈/UFO/护盾吸收)
        for (rx, ry, rb_time, rcol, maxrr) in self.pulses_ring:
            rg_age = now - rb_time
            if 0 <= rg_age < 1.35:
                frac = max(0.0, min(1.0, rg_age / 1.35))
                rr = maxrr * (-1 + math.pow(1 + frac, 2.0)) * 0.5 + 12
                c_q = QColor(rcol)
                c_q.setAlpha(max(0, int(190 * (1 - frac))))
                p.setBrush(Qt.NoBrush)
                # 双重描边：外晕宽环 + 亮芯细环
                p.setPen(QPen(QColor(c_q.red(), c_q.green(), c_q.blue(), int(c_q.alpha() * 0.4)), 6))
                p.drawEllipse(QPointF(rx, ry), rr, rr * 0.72)
                p.setPen(QPen(c_q, 2.2))
                p.drawEllipse(QPointF(rx, ry), rr, rr * 0.72)

        # 我方激光与鱼雷弹幕
        for (bx, by, bvx, bvy, bb, bcol, bw, bi, bk) in self.bolts:
            b_age = now - bb
            if b_age < -0.5:
                continue
            length_px = 64.0 if bk != "torpedo" else 44.0
            bn = math.hypot(bvx, bvy) or 1.0
            tail_x, tail_y = bx - bvx / bn * length_px, by - bvy / bn * length_px
            c_glow = QColor(bcol)
            c_glow.setAlpha(46)
            p.setPen(QPen(c_glow, bw * 3.8, Qt.SolidLine, Qt.RoundCap))
            p.drawLine(QPointF(tail_x, tail_y), QPointF(bx, by))
            p.setPen(QPen(QColor(bcol), bw, Qt.SolidLine, Qt.RoundCap))
            p.drawLine(QPointF(tail_x, tail_y), QPointF(bx, by))
            p.setPen(QPen(QColor(235, 255, 255), max(1.4, bw * 0.5), Qt.SolidLine, Qt.RoundCap))
            p.drawLine(QPointF(bx - (bx - tail_x) * 0.55, by - (by - tail_y) * 0.55), QPointF(bx, by))
            if bk == "torpedo":
                # 尾随青烟粒子尾
                disc(p, tail_x - bvx * 0.5, tail_y - bvy * 0.5, max(2.0, bw * 0.45), QColor(255, 205, 125, 120))

        # 敌方弹幕
        for (ex0, ey0, evx, evy, eborn, ecol) in self.enemy_bolts:
            en_norm = math.hypot(evx, evy) or 1.0
            tx_, ty_ = ex0 - evx / en_norm * 46.0, ey0 - evy / en_norm * 46.0
            p.setPen(QPen(QColor(255, 80, 40, 50), 10, Qt.SolidLine, Qt.RoundCap))
            p.drawLine(QPointF(tx_, ty_), QPointF(ex0, ey0))
            p.setPen(QPen(QColor(255, 116, 62), 3.4, Qt.SolidLine, Qt.RoundCap))
            p.drawLine(QPointF(tx_, ty_), QPointF(ex0, ey0))
            disc(p, ex0, ey0, 4.2, QColor(255, 220, 170))

        # 护盾受击六角反弹火花点（在护盾外圈顶幕画金青色冲击环）
        for (hx, hy, ht) in self.shield_hits:
            h_age = (now - ht) / 0.55
            if h_age < 1.0:
                rad_h = 10 + 42 * h_age
                c_h = QColor(125, 255, 230, int(230 * (1 - h_age)))
                p.setBrush(Qt.NoBrush)
                p.setPen(QPen(c_h, 2.2))
                p.drawEllipse(QPointF(hx, hy), rad_h, rad_h)

        # 爆炸火球 + 十字冲击星芒
        for (fx0, fy0, fb, fcol, stren) in self.hits_fx:
            f_age = (now - fb) / 0.72
            if f_age >= 1.0:
                continue
            r0 = 14 + 55 * stren * (f_age ** 0.55)
            bg_grad = QRadialGradient(fx0, fy0, r0)
            bc = QColor(fcol)
            bc.setAlpha(max(0, int(220 * (1 - f_age))))
            white = QColor(255, 250, 225, int(250 * (1 - f_age * 1.3)))
            bg_grad.setColorAt(0.0, white)
            bg_grad.setColorAt(0.45, bc)
            bc_fade = QColor(bc)
            bc_fade.setAlpha(0)
            bg_grad.setColorAt(1.0, bc_fade)
            p.setBrush(bg_grad)
            p.setPen(Qt.NoPen)
            p.drawEllipse(QPointF(fx0, fy0), r0, r0)
            # 冲击星芒十字光线
            if f_age < 0.45:
                ray_l = r0 * 1.7 * (1 - f_age / 0.45)
                p.setPen(QPen(QColor(255, 236, 190, int(210 * (1 - f_age * 2.2))), 2.5))
                p.drawLine(QPointF(fx0 - ray_l, fy0), QPointF(fx0 + ray_l, fy0))
                p.drawLine(QPointF(fx0, fy0 - ray_l), QPointF(fx0, fy0 + ray_l))

        # 交战锁定框（锁定和瞄准敌人，画战术方括号与击落积分横条、距离米尺）
        screen_ships = self._ships_to_screen() if self.combat_on or self.shield_val > 0.4 else []
        enemies_vis = [s for s in screen_ships if s["side"] == "enemy"]
        if enemies_vis:
            tgt_lock = min(enemies_vis, key=lambda e: math.hypot(e["x"] - W * 0.5, e["y"] - H * 0.5))
            for idx, en in enumerate(enemies_vis):
                ex, ey, er = en["x"], en["y"], min(44.0, max(18.0, en["r"] * 0.85))
                spin_a = now * 2.0 + idx
                p.setBrush(Qt.NoBrush)
                p.setPen(QPen(QColor(255, 96, 72, 220), 1.6))
                k_sp = er * 0.42
                for sx_k, sy_k in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
                    bx_ = ex + sx_k * er
                    by_ = ey + sy_k * er
                    p.drawLine(QPointF(bx_, by_), QPointF(bx_ - sx_k * k_sp, by_))
                    p.drawLine(QPointF(bx_, by_), QPointF(bx_, by_ - sy_k * k_sp))
                # 标记序号与距离类型
                tag_s = f"E-{en.get('lane', idx) if 'lane' in en else idx+1:02d}"
                txt(ex - er, ey - er - 6, f"TGT-{idx+1}", 10, "#ff9d8a", "Menlo", 65)
                # 小型血库砖条（根据受击累计 hp）
                hp_map = getattr(self, "_enemy_hp", {})
                hk = (round(ex / 110), round(ey / 110))
                hp_used = hp_map.get(hk, 0.0)
                frac_hp = max(0.08, min(1.0, 1 - hp_used / 5.5))
                bar_w = int(er * 1.5)
                p.fillRect(int(ex - bar_w / 2), int(ey + er + 5), bar_w, 3, QColor(40, 20, 26, 210))
                p.fillRect(int(ex - bar_w / 2), int(ey + er + 5), int(bar_w * frac_hp), 3, QColor(255, 110, 75))

            # 给最近目标画旋转菱形雷达锁 + 火线连接微线
            lx0, ly0 = tgt_lock["x"], tgt_lock["y"]
            r_lock = min(62.0, max(30.0, tgt_lock["r"] * 1.2 + 10 * math.sin(now * 6)))
            p.save()
            p.translate(lx0, ly0)
            p.rotate((now * 45) % 90)
            p.setPen(QPen(QColor(255, 196, 92, 235), 2.0))
            p.drawRect(QRectF(-r_lock * 0.7, -r_lock * 0.7, r_lock * 1.4, r_lock * 1.4))
            p.restore()
            txt(lx0 + r_lock * 0.7 + 6, ly0 - r_lock * 0.5, "LOCK", 11, "#ffc761", "Menlo", 75)
            txt(lx0 + r_lock * 0.7 + 6, ly0 - r_lock * 0.5 + 15, f"{int(math.hypot(lx0 - W*0.45, ly0 - H*0.62)*1.7)}m", 10, "#d7e3fa", "Menlo", 55)

        # 战场浮动战报（击杀飘字）
        for (ft_txt, fx_, fy_, ft_t, fcol_f) in self.floating_texts:
            age_ft = now - ft_t
            if age_ft < 1.4:
                c_ft = QColor(fcol_f)
                c_ft.setAlpha(int(255 * (1 - age_ft / 1.4)))
                f_ft = QFont("PingFang SC")
                f_ft.setPixelSize(17)
                f_ft.setWeight(75)
                p.setFont(f_ft)
                p.setPen(c_ft)
                p.drawText(QPointF(fx_ - 65, fy_ - age_ft * 34 - 32), ft_txt)

        # 主聊天打字能量光晕（当主聊天框输入时，从画面下方升起光环框）
        last_mt = getattr(self, "_main_type_time", -10.0)
        if now - last_mt < 1.6:
            mz = 1 - (now - last_mt) / 1.6
            c_box = QColor(142, 238, 255, int(90 * mz))
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(c_box, 3.0 * mz + 1))
            p.drawRoundedRect(QRectF(6, 6, W - 12, H - 12), 18, 18)

        # 左上方横幅：保留原版字形动感，配色实时跟星云主题走
        col_top = accent_hex_now
        txt(60, 62, "DRI⁞FOX  /  星 际 观 测 站" if False else "D R I F O X    /    星 际 观 测 站", 17, col_top, "PingFang SC", 75)
        p.setPen(QPen(QColor(241, 245, 255, 62), 1))
        p.drawLine(60, 101, W - 60, 101)
        for i in range(63):
            X = round(W / 2 + (i - 31) * 8)
            p.drawLine(X, 102, X, 103 + (11 if i % 5 == 1 else 4))

        # 右上角航线小胶囊：巡航状态 / TX / 状态计时 / 助手提示
        hud_right_x = W - 364
        pause_cruise = "自动巡航中" if (self.cruise_on and self.scene_label) else (self.scene_label or ("曲率跃迁" if z else "驾驶舱"))

        if self.flight is None:
            txt(57, 214, "星际跃迁" if z else "事件视界", 64, "#fff7ec", "PingFang SC", 78)
            subtitle = "曲率引擎预置待机 · 按回车发送任意指令起飞" if not z else "C R U I S E   →   H Y P E R D R I V E"
            txt(60, 256, self.failed or subtitle, 16, "#ffb495" if self.failed else col_top, limit=W - 350)
            label_line = "在驾驶台发送消息，启动星舰；或直接点「星域巡航」一键穿越七种星域！"
            txt(59, H - 134, label_line[:62], 17 if W < 1000 else 19, "#f6dcc0", "PingFang SC", 62)
            txt(59, H - 200, fmt_clock(dt_clock), 44 if W < 900 else 48, "#f9f8fe", "Menlo", 72)
        else:
            age = now - self.flight
            short = H < 590
            top = 158 if short else 205
            title = "星舰起航" if age < 1.6 else "星际跃迁" if age < 3.36 or z else (self.scene_label or self.name)
            txt(57, top, title, 40 if short else 60, "#fff7ec", "PingFang SC", 78, W * 0.36)
            en_code = ("ORION" if self.name == "猎户座" else "DEEP SPACE") + "   /   " + ("FLIGHT" if age < 6 else "CRUISE") + "   " + str(self.rev).zfill(2)
            txt(60, top + 33, self.failed or en_code, 15, "#ffb495" if self.failed else col_top, limit=W - 350)
            y_stat = top + (57 if short else 96)
            status = self.ended or ("正在接收" if self.running else ("实时航行中" if self.msg else "待命"))
            disc(p, 64, y_stat - 6, 4.6, col_top)
            txt(78, y_stat, "航行日志   /   " + status, 17, col_top, "PingFang SC", 68)

            body_clean = (self.msg or "").replace("**", "").replace("###", "").strip()
            ship_body = body_clean or ("已发送，正在等候深空回讯…" if self.running else "输入「流星雨」或「紫色」改变星空，双击星图引爆超新星。")
            size_b = 18 if short or W < 1080 else 23
            avail = int(max(270, min(W * 0.31, 450)))
            f_body = QFont("PingFang SC")
            f_body.setPixelSize(size_b)
            f_body.setWeight(60)
            met_b = QFontMetrics(f_body)
            dy_b = size_b + (5 if short else 11)
            y0_b = y_stat + dy_b + 4
            max_lines = max(1, min(6, int((H - 132 - y0_b) / max(1, dy_b))))
            lines = _wrap_text(ship_body[-380:], met_b, avail)
            for i, ln in enumerate(lines[-max_lines:]):
                txt(59, y0_b + i * dy_b, ln, size_b, "#eff7ff", "PingFang SC", 58, limit=avail + 40)
            if self.running and math.sin((now - (self.sent or now)) * 9.0) > -0.3:
                last_ln = lines[-1] if lines else ""
                cur_x = 60 + met_b.horizontalAdvance(last_ln)
                p.fillRect(int(cur_x), int(y0_b + min(max_lines, len(lines)) * dy_b - size_b - 3), 3, size_b + 2, QColor(col_top))

        # 右上角任务控制盘（航行日志指标与巡航/击败数）
        panel_w = 254
        px0 = W - 24 - panel_w
        py0 = 118
        p.fillRect(int(px0), int(py0), panel_w, 112 if not self.cruise_on else 136, QColor(7, 14, 28, 178))
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor(rgb_ac[0], rgb_ac[1], rgb_ac[2], 95), 1))
        p.drawRoundedRect(QRectF(px0, py0, panel_w, 112 if not self.cruise_on else 136), 12, 12)
        txt(px0 + 14, py0 + 24, "舰长仪表", 13, col_top, "PingFang SC", 65)
        txt(px0 + panel_w - 78, py0 + 24, f"TX {self.rev:02d}", 12, "#cde5f5", "Menlo", 65)
        disc(p, px0 + 20, py0 + 46, 4.2, ROSE if self.combat_on else ("#7dffc7" if self.running else "#7aa6bb"))
        txt(px0 + 32, py0 + 51, ("舰队交战 · 敌方轰炸中" if self.combat_on else ("曲速巡航 · 自动驾驶" if self.cruise_on else ("数据链接收中" if self.running else "深空平稳巡航"))), 12, "#e8f4ff")
        if self.combat_on:
            txt(px0 + 14, py0 + 84, f"击毁敌舰  {self.kills:03d}", 21, "#ffd18e", "PingFang SC", 80)
            txt(px0 + 132, py0 + 82, f"出击火力\n{self.shots_fired}" if False else f"弹幕 {len(self.bolts)}", 12, "#9adcff", "Menlo", 60)
        else:
            # 分出当前星云色阶小色块条
            for ix, cc in enumerate([("#ff6a40", 1 - self.sky[0] - self.sky[1] - self.sky[2]), ("#8eeeff", self.sky[0]), ("#7dffc7", self.sky[1]), ("#cf9bff", self.sky[2])]):
                pass
            txt(px0 + 14, py0 + 82, f"主色：{color_name_cn(self.sky)}   光环：{'开' if self.ring_val > 0.5 else '关'}", 12, "#d7e8f6")
        if self.cruise_on:
            remain = max(0, int(self.cruise_interval - self.cruise_elapsed + 0.5))
            txt(px0 + 14, py0 + 128, f"下一星域切换倒计时  {remain:02d}s", 12, "#8ff0ff")

        # 顶部右侧状态胶囊（列在仪表上方）
        ac_top = col_top
        txt(W - 292, 62, "TX  " + str(self.rev).zfill(2), 17, ac_top, "Menlo", 65)
        for i in range(14):
            extent = int(2 + (2 if not self.running else 10) * (0.55 + 0.45 * math.sin(i * 0.88 - 8 * dt_clock)))
            p.fillRect(W - 456 + i * 9, 56 - extent, 4, extent * 2, QColor(ac_top))

        if W >= 1380 and self.failed == "" and not self.combat_on:
            txt(W - 289, H - 56, f"DFX  /  巡航航迹       {self.scene_label[:6] or '03'}", 13, "#d7e3fa")

        # 浮动 Toast 队列（叠在底部右侧中部排版，不遮挡文案也不出屏幕）
        toast_w_max = min(560, int(W * 0.52))
        ty_cursor = py0 + (148 if self.cruise_on else 124)
        for idx, (t_str, t_born, t_col, t_dura) in enumerate(list(self.toasts)[-3:]):
            age_t = now - t_born
            if age_t >= t_dura:
                continue
            alpha_f = 1.0 if age_t < t_dura - 0.45 else(max(0.05, (t_dura - age_t) / 0.45))
            qcol = QColor(t_col)
            qcol.setAlpha(int(230 * alpha_f))
            tw_txt = QFontMetrics(QFont("PingFang SC", 13)).horizontalAdvance(t_str)
            box_w = min(toast_w_max + 32, max(190, tw_txt + 38))
            box_x = W - 24 - box_w
            box_y = ty_cursor
            ty_cursor += 46
            bg = QColor(12, 22, 38, int(205 * alpha_f))
            p.setBrush(QBrush(bg))
            p.setPen(QPen(QColor(qcol.red(), qcol.green(), qcol.blue(), int(180 * alpha_f)), 1.4))
            p.drawRoundedRect(QRectF(box_x, box_y, box_w, 36), 18, 18)
            disc(p, box_x + 18, box_y + 18, 4.5, QColor(qcol.red(), qcol.green(), qcol.blue(), int(255 * alpha_f)))
            txt(box_x + 30, box_y + 23, t_str, 13, t_col, "PingFang SC", 58, limit=box_w - 40)

        # 底部左上「航行员徽章解锁」闪光横幅（不占居中正文）
        for idx_ach, (title_a, desc_a, born_a) in enumerate(self.achievement_moments):
            age_a = now - born_a
            if age_a < 4.5:
                fade_a = min(1.0, age_a * 4) * min(1.0, (4.5 - age_a) / 0.7)
                y_a = int(H - 170) - idx_ach * 50
                c_a = QColor(255, 215, 120, int(255 * fade_a))
                bg_a = QColor(48, 34, 8, int(215 * fade_a))
                p.fillRect(58, y_a - 32, 390, 40, bg_a)
                p.setPen(QPen(c_a, 2))
                p.drawLine(58, y_a - 32, 58, y_a + 8)
                txt(70, y_a - 11, f"★ 徽章解锁：{title_a}", 16, c_a.name(), "PingFang SC", 75)
                txt(244 - min(10, int(len(title_a)*4)), y_a - 11, "  " + desc_a, 13, "#ffe7bd", "PingFang SC", 55, limit=50)

        # 白场闪屏衰减（超新星/过载/发送点火）
        if self.flash_alpha > 0.015:
            alpha_i = max(0, min(160, int(self.flash_alpha * 255)))
            p.fillRect(self.rect(), QColor(190, 238, 255, alpha_i))

        p.end()










def palette_accent_rgb(hx):
    c = QColor(hx)
    return (c.red(), c.green(), c.blue())


def QVectorPad():
    return QRectF(0, 0, 1, 1)


def _wrap_text(s, fm, max_w):
    lines = [""]
    width = 0
    for ch in s:
        if ch == "\n":
            lines.append("")
            width = 0
            continue
        w_ = fm.horizontalAdvance(ch)
        if width + w_ > max_w and lines[-1]:
            lines.append("")
            width = 0
        if ch != "\n":
            lines[-1] += ch
            width += w_
    return lines if lines != [""] else ["][:0]"[0] if False else ""]


def color_name_cn(sky_values):
    b = sky_values[0] if len(sky_values) > 0 else 0.0
    g = sky_values[1] if len(sky_values) > 1 else 0.0
    v = sky_values[2] if len(sky_values) > 2 else 0.0
    mx = max(b, g, v)
    if mx < 0.35:
        return "赤金熔焰"
    return max((("冰蓝", b), ("翡翠绿", g), ("紫晶", v)), key=lambda x: x[1])[0]


# ======================================================================
# 宿主主输入框（main 聊天）与观测站联动挂载器
# ======================================================================


class MainChatBridgeLink:
    """在驾驶舱显示期间挂钩宿主聊天区的 QTextEdit：
    - 主输入框每敲字 -> 把时间包装成 MAIN_CHAT_QUEUE('typing') 交给驾驶舱（颜色预置、波纹、提示）
    - 主输入框回车发送 -> 投递 MAIN_CHAT_QUEUE('send')，即使主输入框发送在后台跑，打开驾驶舱也能被同步天象
    - 主 chat 收到 run_started 但驾驶舱未打开 -> 延迟投递把文本 cue 暂存到 MAIN_CHAT_PRESETS，等下次进驾驶舱自动应用。
    """

    def __init__(self):
        self.filter_installed = []
        self.spy = None
        self._seen_texts = {}

    def bind_main_editors(self, session_fn=None):
        """轻扫描当前窗口可见的宿主对话输入框并 installEventFilter。"""
        try:
            from PyQt5.QtWidgets import QApplication, QTextEdit
        except Exception:  # noqa: BLE001
            return
        app = QApplication.instance()
        if app is None:
            return
        # 只找主窗口（QWidget 窗口标题非空且有中央含 send/edit 且并非占用驾驶舱的）下的 QTextEdit
        candidates = []
        try:
            for top in app.topLevelWidgets():
                if top is None or not top.isVisible() or not hasattr(top, "input_area"):
                    continue
                area = getattr(top, "input_area", None)
                if area is None:
                    continue
                for ed in area.findChildren(QTextEdit):
                    if isinstance(ed, FlightInput) or ed.property("_orion_console_edit"):
                        continue
                    if not ed.isVisible():
                        continue
                    candidates.append((top, ed))
        except Exception:  # noqa: BLE001
            pass
        for win, ed in candidates:
            if int(getattr(ed, "_orion_linked_win_id", 0)) == id(win):
                continue
            try:
                ed.setProperty("_orion_link_id", str(id(self)))
                ed._orion_linked_win_id = int(id(win))
            except Exception:  # noqa: BLE001
                pass
            # 用 Python 动态属性存一个微型 filter 对象挂到 ed 自身避免被 GC 回收
            class _EdFilter(QObject):
                def __init__(self_f, editor):
                    super().__init__(editor)
                    self_f.ed = editor
                    self_f.last_len = len(editor.toPlainText() or "")
                    self_f.last_t = 0.0
                    editor.textChanged.connect(self_f._changed)

                def _resolve_sid(self_f):
                    try:
                        return str(win._current_session_id or "")
                    except Exception:  # noqa: BLE001
                        return ""

                def _changed(self_f):
                    now = time.monotonic()
                    txt = self_f.ed.toPlainText() or ""
                    sid = self_f._resolve_sid()
                    # 只投递未在后不在 post 删除清空的文本；回车发送后 input_area clear 变空串不投递空打字
                    if txt.strip():
                        old_entry = MAIN_CHAT_PRESETS.get(sid)

                        # 预存关键词供下次打开驾驶舱立即表演
                        clean_presets = {}
                        col = find_color_target(txt)
                        if col:
                            clean_presets["want"] = list(COLOR_THEMES[col][0])
                        import re as _re
                        if _re.search(r"光环|星环", txt) and not _re.search(r"去掉光环|关闭光环|移除光环|无环", txt):
                            clean_presets["ring"] = 1.0
                        if _re.search(r"去掉光环|关闭光环|移除光环|无环|摘除光环", txt):
                            clean_presets["ring"] = 0.0
                        if "极光" in txt and not _re.search(r"无|不要|关闭|去掉", txt[:5]):

                            clean_presets["aurora"] = 1.0
                        elif _re.search(r"关闭极光|不要极光|去掉极光", txt):
                            clean_presets["aurora"] = 0.0
                        if col or "ring" in clean_presets or "aurora" in clean_presets:
                            merged = dict(old_entry or {})
                            merged.update(clean_presets)
                            merged["saved_at"] = time.time()
                            merged["last_prompt"] = txt[:120]
                            MAIN_CHAT_PRESETS[sid] = merged
                        if now - self_f.last_t > 0.16:
                            self_f.last_t = now
                            MAIN_CHAT_QUEUE.append((sid, "typing", txt[-160:]))
                            self_f.last_len = len(txt)

                def eventFilter(self_f, obj, ev):
                    from PyQt5.QtCore import QEvent
                    if obj is self_f.ed and ev.type() == QEvent.KeyPress:
                        if ev.key() in (Qt.Key_Return, Qt.Key_Enter) and not (ev.modifiers() & Qt.ShiftModifier):
                            txt = (self_f.ed.toPlainText() or "").strip()
                            sid = self_f._resolve_sid()
                            if txt and not ev.isAutoRepeat():
                                MAIN_CHAT_QUEUE.append((sid, "send", txt))
                    return False

            filt = _EdFilter(ed)
            filt._orion_driver_id = id(ed)
            try:
                ed.installEventFilter(filt)
                ed._orion_main_filter = filt  # 挂在 Qt 控件上由 Qt 父链保活与 GC 回收
            except Exception:  # noqa: BLE001
                pass

    def clear_references(self):
        pass



class ObservatoryButton(QPushButton):
    """跟随当前聊天区，窄栏或底部面板展开时给聊天内容留出空间。"""

    def __init__(self, parent, open_deck):
        super().__init__(parent)
        self.setObjectName("goLive")
        self.setAccessibleName("星际观测站")
        self.setToolTip("打开星际观测站（/orion）")
        self.setIcon(QIcon(str(HERE.parent / "icon.svg")))
        self.setCursor(Qt.PointingHandCursor)
        self.setStyleSheet(
            "QPushButton{background:#ffdeae;color:#141212;border:1px solid #e8bc83;"
            "border-radius:14px;font-size:13px;font-weight:600}"
            "QPushButton:hover{background:#fff1dc}"
            "QPushButton:pressed{background:#ffc98e}"
        )
        self.clicked.connect(open_deck)
        self.fit_chat(parent)
        parent.installEventFilter(self)

    def fit_chat(self, chat):
        compact = chat.width() < 420 or chat.height() < 480
        self.setText("" if compact else "星际观测站  ↗")
        self.setFixedSize(28 if compact else 134, 28 if compact else 34)

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Resize:
            self.fit_chat(obj)
        return False


def mount(ready, toggles):
    layout = ready[SERVICE]
    live = []
    drafts = {}
    main_link = MainChatBridgeLink()
    stack_refs = []

    default_disk = load_presets()
    saved_map = default_disk.get("by_session", default_disk.get("sessions", {}))
    if isinstance(default_disk.get("drafts"), dict):
        drafts.update({k: v for k, v in default_disk["drafts"].items() if isinstance(v, str)})
    if not isinstance(saved_map, dict):
        saved_map = {}

    def persist_store():
        payload = {"version": 2, "by_session": saved_map, "drafts": {k: v for k, v in drafts.items() if v}, "saved_at": time.time()}
        save_presets(payload)

    def unmount_live_layers():
        # 必须在解除布局之前截取草稿，控件可能在卸载时同步销毁。
        for item in stack_refs:
            if isinstance(item, _SimpleBox):
                for timer in item.objs:
                    timer.stop()
            elif item.sid and item.console is not None:
                try:
                    drafts[item.sid] = item.console.editor.toPlainText()
                except RuntimeError:
                    pass
        while live:
            try:
                off = live.pop()
                if callable(off):
                    off()
            except Exception:  # noqa: BLE001
                pass
        stack_refs.clear()

    def exit_bridge():
        if not live and not stack_refs:
            return
        # 在销毁 widget 前先把内存与磁盘存好（Bridge.retire_live 也会存，幂等无害）
        for b in list(stack_refs):
            try:
                b.persist_now()
            except Exception:  # noqa: BLE001
                pass
        unmount_live_layers()
        persist_store()

    def on_save_session(sid, st):
        if not sid:
            return
        item = dict(st)
        item["_sid"] = sid
        saved_map[sid] = item

    def show():
        if live:
            return
        # 每次打开读取最新持久化文件（支持异地拷贝文件或外面改了 presets.json）
        disk_now = load_presets()
        if isinstance(disk_now.get("by_session"), dict):
            saved_map.clear()
            saved_map.update(disk_now["by_session"])
        disk_drafts = disk_now.get("drafts") if isinstance(disk_now.get("drafts"), dict) else {}
        for k, v in disk_drafts.items():
            if k not in drafts and isinstance(v, str) and v:
                drafts[k] = v

        try:
            initial_snap = ready["session.active"]("open")
        except Exception:  # noqa: BLE001
            initial_snap = {}

        sid = initial_snap.get("session_id") or "default"
        saved_for_session = dict(saved_map.get(sid) or {})
        saved_for_session["_sid"] = sid

        # 主聊天输入框发来的未消费预置：如果是新写的（时间比上次已应用时间更新），叠加运行回放
        try:
            pre = MAIN_CHAT_PRESETS.pop(sid, None)
        except Exception:  # noqa: BLE001
            pre = None

        # 主聊天预置叠加与一次性演出在一起，必须在 Bridge.restore_from 之后 apply；用回调闭包
        def apply_after_boot(b):
            restored_flag = len(saved_for_session) > 2 or any(k in saved_for_session for k in ("ring", "skin_sky", "rev"))
            if not restored_flag and b.flight is None and not (float(saved_for_session.get("flight_age") or -1.0) >= 0):
                # 第一次全新进入会话：自动开启星域巡航带去观光，并且快速推进到冰蓝星域观光星舰已飞行场
                b.cruise_on = True
                b.ensure_sky_scene()
                b.flight = time.monotonic() - 8.8
                b.landing_val = 1.0
                b.want = list(COLOR_THEMES["blue"][0])
                b.sky = list(b.want)
                b.want_ring = 1.0
                b.ring_val = 1.0
                b.want_aurora = 0.35
                b.aurora = 0.2
                b.want_moon = 1.0
                b.moon_val = 0.85
                b.scene_label = "冰蓝星云"
                b.radar_hint = "自动巡航中"
                b._cruise_idx = 1
                b.cruise_elapsed = 7.0  # 稍候约 12s 便进入下一星域（翠影极光）
                b.refresh_btns_text()
            else:
                # 恢复上次状态：若上次没开巡航，尊重用户持久化设置；如果从未指定巡航（比如旧存档），给一个柔和自动巡航默认
                pass
            if pre and isinstance(pre, dict):
                pt = pre.get("want")
                if isinstance(pt, list) and len(pt) == 3:
                    b.want = [clamp01(x) for x in pt]
                    b.sky = list(b.want)
                    b.want_flows = 0.0
                    b.aurora = max(b.aurora, b.want_aurora)
                if pre.get("ring") is not None:
                    b.want_ring = clamp01(pre["ring"])
                    b.ring_val = b.want_ring
                if pre.get("aurora") is not None:
                    b.want_aurora = clamp01(pre["aurora"])
                    b.aurora = b.want_aurora
                lp = pre.get("last_prompt") or ""
                b.toast(f"已同步聊天输入预置 · 顺便送你一颗彩色流星！", ICE, 3.4)
                b.spawn_meteor_barrage()
                # 恢复的状态文本再合并预置文本最后 4 个字提示
                if not b.msg:
                    b.msg = f"正在执行模型指令：“{lp[:80]}”" if lp else b.msg
            b.persist_now()

        bridged = []

        def sky(parent, options):
            b = Bridge(
                parent,
                exit_bridge,
                ready["session.active"],
                saved=saved_for_session,
                on_save=on_save_session,
                on_close=exit_bridge,
                initial_snap=initial_snap,
            )
            b.settings_sid_post = sid
            bridged.append(b)
            stack_refs.append(b)
            # 若恢复的是与断句会话同 sid 的旧持久 dialog 文本，补留它
            b.apply_boot_done = True
            apply_after_boot(b)
            return b

        def instruments(parent, options):
            if not bridged:
                b = None
            else:
                b = bridged[0]
            b.snap = None
            console = FlightConsole(parent, b, b.snap if b.snap else initial_snap, drafts)
            b.console = console
            console.bridge = b
            return console

        off_mount = layout(
            "mount",
            [
                dict(op="add", target="desktop", kind="column", id="cockpit", place="cover", style={"background": "#090e16", "spacing": 0}),
                dict(op="add", target="cockpit", kind="sky", id="planet", stretch=1),
                dict(op="add", target="cockpit", kind="instruments", id="console"),
            ],
            widgets={"sky": sky, "instruments": instruments},
        )
        live.append(off_mount)

        # 补充 main 聊天框输入监听
        try:
            main_link.bind_main_editors(ready.get("session.active"))
        except Exception:  # noqa: BLE001
            pass

        # 宿主定时器：让不可见或未创建 spy 主模式也能周期捕捉并且定时落盘（30s 稳偏防崩）
        state_timer = QTimer()
        state_timer.setInterval(4500)
        scan_timer = QTimer()
        # 已绑定的输入框通过事件过滤器实时响应，仅低频补绑新建编辑器。
        scan_timer.setInterval(1000)

        def tick_save():
            for b in list(stack_refs):
                if not b.retired:
                    try:
                        if b.sid:
                            drafts[b.sid] = b.console.editor.toPlainText() if b.console is not None else ""
                        b.persist_now()
                    except Exception:  # noqa: BLE001
                        pass
            persist_store()

        def tick_scan_main():
            try:
                main_link.bind_main_editors(ready.get("session.active"))
            except Exception:  # noqa: BLE001
                pass
            # 当宿主主输入框忙里偷闲/后台会话推进时，把 native 队列中的同类 session 发送 prompt 输入预置读入
            # 实时队列已由 Bridge.consume_main_chat_queue 消费。

        state_timer.timeout.connect(tick_save)
        scan_timer.timeout.connect(tick_scan_main)
        state_timer.start()
        scan_timer.start()
        # 关栈清理定时器对象
        stack_refs.append(box_wrapper := _SimpleBox(state_timer, scan_timer))

        if bridged and getattr(bridged[0], "console", None) is not None:
            QTimer.singleShot(0, lambda: bridged[0].console.editor.setFocus() if not bridged[0].retired else None)

    def navigate(arg=""):
        command = (arg or "").strip()
        if command in ("关闭", "退出", "返回") or (not command and live):
            exit_bridge()
            return
        show()
        if command and command != "打开":
            for bridge in stack_refs:
                if not bridge.retired:
                    bridge.trigger_prompt_cues(command)
                    bridge.persist_now()

    # 聊天区顶部还会显示项目名和会话标题，浮层避开标题行。
    remove_button = layout(
        "mount",
        [dict(op="add", target="chat", kind="star", id="gate", place="float", x=8, y=42)],
        widgets={"star": lambda parent, options: ObservatoryButton(parent, show)},
    )
    toggles[:] = [navigate]

    def clear():
        toggles.clear()
        try:
            exit_bridge()
        finally:
            remove_button()

    return clear


class _SimpleBox:
    """仅持有 Qt 定时器生命周期，retired 标记兼容栈遍历时 isinstance 过滤。"""

    retired = True

    def __init__(self, *objs):
        self.objs = objs

_ACTIVE_CLEARERS = []


def register_ui(registry):
    toggles = []

    def toggle(_arg=""):
        if toggles:
            toggles[0](_arg)

    # 侧栏和命令与聊天区悬浮入口共用同一个驾驶台。
    registry["ui.slots"](
        "register",
        slot="sidebar",
        entry_id="event-deck:toggle",
        label="星际观测站",
        icon_path=str(Path(__file__).resolve().parents[1] / "icon.svg"),
        on_click=lambda _context: toggle(),
    )
    registry["ui.slots"](
        "register",
        slot="command",
        entry_id="orion",
        description="星际观测站 · 打开、关闭、巡航、下一星域、流星雨",
        handler=toggle,
        override_external=False,
    )
    handle = pool_for(surface="ui").inject([SERVICE, "session.active"], lambda ready: mount(ready, toggles))
    if not isinstance(_ACTIVE_CLEARERS, list):
        _ACTIVE_CLEARERS.clear()
    _ACTIVE_CLEARERS.append(handle)


def unload_ui(*args, **kwargs):
    while _ACTIVE_CLEARERS:
        handle = _ACTIVE_CLEARERS.pop()
        for meth_name in ("dispose", "close", "cancel", "stop", "remove"):
            meth = getattr(handle, meth_name, None)
            if callable(meth):
                try:
                    meth()
                except Exception:  # noqa: BLE001
                    pass
                break
