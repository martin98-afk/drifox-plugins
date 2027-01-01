"""Prism · 原窗口原位皮肤。Qt 事件过滤器只处理选中的装饰表面。"""

import json
import logging
from functools import wraps
from time import monotonic

from PyQt5 import sip
from PyQt5.QtCore import QObject, QEvent, QPoint, Qt, QTimer, QSize, QSaveFile, QIODevice
from PyQt5.QtGui import QCursor, QIcon, QKeySequence
from PyQt5.QtWidgets import QApplication, QLabel, QPushButton, QShortcut, QWidget
from drifox_zero.sdk import get_app_data_dir, is_light_theme, theme_manager

from .companions import Pet
from .glass import Glass
from .media import ASSETS, Wallpaper
from .ripple import GlyphRipple

logger = logging.getLogger(__name__)
DEFAULT = dict(
    enabled=True,
    dark=0,
    light=2,
    accent="auto",
    wallpaper="spectrum",
    shade=9,
    blur=0,
    veil=3,
    panel=39,
    bubble=54,
    glass=94,
    glow=81,
    radius=18,
    motion=2,
    ripple="home",
    glyph_strength=76,
    glyph_speed=100,
    glyph_radius=142,
    video_fps=20,
    pets=2,
    caret=True,
    winter=False,
    flow=True,
    usage=True,
    pause=True,
    idle=True,
    width=424,
    library=[],
)
_plugin = None


def guarded(func):
    """Qt 定时器槽不能让宿主在布局卸载途中因失效句柄退出。"""

    @wraps(func)
    def slot(self, *args, **kwargs):
        try:
            return func(self, *args, **kwargs)
        except Exception:
            logger.exception("Prism %s 执行失败", func.__name__)

    return slot


def alive(w):
    return w is not None and not sip.isdeleted(w)


def refresh_bar(chat):
    bar = getattr(chat, "_session_bar", None)
    if not alive(bar):
        bar = chat.findChild(QWidget, "sessionBar")
    if hasattr(bar, "refresh_theme"):
        bar.refresh_theme()


class Prism(QObject, Glass):
    def __init__(self, owner, root):
        super().__init__(root)
        self.owner = owner
        self.root = root
        self.wall = owner.wall
        self.opt = owner.opt
        self.light = is_light_theme()
        self.colors()
        self.hooks = {}
        self.panels = []
        self.original = {}
        self.container = self.viewport = None
        self.hidden = []
        self.last_theme = None
        self.caret = None
        self.chat = self.input = self.edit = self.tools = self.send = self.dock = None
        self.pets = []
        self.blur_key = None
        self.glyphs = GlyphRipple()
        self.frame = None
        self.welcome = self.active = self.busy = False
        self.flow = self.started = self.typing = self.pause_until = 0
        self.cursor = QCursor.pos()
        self.wake()
        self.button = QPushButton(root)
        self.button.setObjectName("prismToggle")
        self.button.setIcon(QIcon(str(ASSETS.parent / "icon.svg")))
        self.button.setIconSize(QSize(21, 21))
        self.button.setFixedSize(30, 28)
        self.button.setCursor(Qt.PointingHandCursor)
        self.button.setStyleSheet(
            "QPushButton{border:none;background:transparent;border-radius:8px;}"
            "QPushButton:hover{background:rgba(127,164,244,60);}"
        )
        self.button.setToolTip("棱镜  ·  Alt + Shift + P")
        self.button.setAccessibleName("棱镜外观")
        self.button.clicked.connect(self.toggle)
        self.button.show()
        self.shortcut = QShortcut(QKeySequence("Alt+Shift+P"), root)
        self.shortcut.activated.connect(self.toggle)
        self.pill = QLabel(root)
        self.pill.setObjectName("prismUsage")
        self.pill.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.watch(root, "root")
        self.wall.changed.connect(self.repaint_wall)
        self.scan = QTimer(self)
        self.scan.setSingleShot(True)
        self.scan.timeout.connect(self.bubbles)
        self.recheck = QTimer(self)
        self.recheck.setSingleShot(True)
        self.recheck.timeout.connect(self.sync_list)

    @guarded
    def toggle(self, checked=False):
        if not self.dock:
            from .dock import Dock

            self.dock = Dock(self)
        if self.dock.isVisible():
            self.dock.hide()
        else:
            self.place()
            self.dock.show()
            self.dock.raise_()
            self.dock.setFocus()
        self.wake()

    def watch(self, w, kind):
        if alive(w) and w not in self.hooks:
            self.hooks[w] = kind
            if kind in ("chat", "side", "work"):
                self.panels.append(w)
            w.installEventFilter(self)
            w.update()

    @guarded
    def sync_list(self):
        """重载、换页或主题回刷后重新核对实际挂载的两层，不能只看消息容器。"""
        chat = self.chat
        if not alive(chat) or not self.opt["enabled"]:
            return
        area = getattr(chat, "chat_scroll_area", None)
        viewport = area.viewport() if alive(area) else None
        container = area.widget() if alive(area) else None
        if not alive(container):
            container = getattr(chat, "chat_container", None)
        rebound = container is not self.container or viewport is not self.viewport
        if rebound:
            self.release_list()
            self.container, self.viewport = container, viewport
            for w, kind in ((viewport, "scroll"), (container, "container")):
                if alive(w):
                    self.original[w] = (w.autoFillBackground(), w.testAttribute(Qt.WA_NoSystemBackground))
                    self.watch(w, kind)
                    w.setAttribute(Qt.WA_NoSystemBackground, True)
            self.scan.start(0)
        changed = False
        for w in self.original:
            if not alive(w):
                continue
            if w.autoFillBackground():
                self.original[w] = (True, self.original[w][1])
                w.setAutoFillBackground(False)
                changed = True
            if not w.testAttribute(Qt.WA_NoSystemBackground):
                w.setAttribute(Qt.WA_NoSystemBackground, True)
                changed = True
        bar = getattr(chat, "_session_bar", None)
        if rebound or changed or (alive(bar) and getattr(bar, "_base_color", None) is not None):
            refresh_bar(chat)
            if alive(viewport):
                viewport.update()

    def release_list(self):
        self.recheck.stop()
        original, self.original = self.original, {}
        for w, (fill, no_background) in original.items():
            self.hooks.pop(w, None)
            if alive(w):
                w.removeEventFilter(self)
                w.setAttribute(Qt.WA_NoSystemBackground, no_background)
                w.setAutoFillBackground(fill)
                w.update()
        if original and alive(self.chat):
            refresh_bar(self.chat)
        self.container = self.viewport = None

    def sync(self, chat, force=False):
        if not alive(chat):
            return
        theme = theme_manager.get_current_theme_id()
        if (
            self.chat is not chat
            or force
            or self.last_theme != theme
            or (self.opt["enabled"] and not alive(self.input))
        ):
            self.last_theme = theme
            self.detach()
            self.chat = chat
            self.light = is_light_theme()
            self.colors()
            self.place()
            if self.dock:
                self.dock.restyle()
            if not self.opt["enabled"]:
                return
            self.input = chat.findChild(QWidget, "_input_card")
            self.tools = chat.findChild(QWidget, "bottomToolbarStrip")
            self.edit = (
                next((x for x in self.input.findChildren(QWidget) if type(x).__name__ == "SendableTextEdit"), None)
                if self.input
                else None
            )
            self.send = getattr(getattr(chat, "input_area", None), "send_btn", None)
            for name, kind in [
                ("windowBaseLayer", "base"),
                ("tabFrame", "side"),
                ("chatFrame", "chat"),
                ("workbenchFrame", "work"),
            ]:
                self.watch(self.root.findChild(QWidget, name), kind)
            frame = self.frame = self.root.findChild(QWidget, "chatFrame")
            if frame:
                for w in frame.findChildren(QWidget, options=Qt.FindDirectChildrenOnly):
                    if type(w).__name__ == "SceneLayer":
                        self.watch(w, "clear")
            self.watch(chat.findChild(QWidget, "sessionBar"), "clear")
            self.watch(self.input, "input")
            self.watch(self.tools, "tools")
            self.watch(self.send, "send")
            self.watch(self.edit, "edit")
            if self.edit and self.opt["caret"] and self.opt["motion"] >= 2:
                from .caret import Caret

                self.caret = Caret(self.edit, self)
            self.watch(getattr(chat, "_input_glow_underlay", None), "clear")
            self.sync_list()
            self.watch(chat, "host")
            self.watch(self.root.findChild(QWidget, "tabPanel"), "sidebar")
            self.pets = [Pet(chat, self, i) for i in range(self.opt["pets"])]
            self.pill.setStyleSheet(
                "QLabel {border-radius:11px;padding:3px 11px;font-size:12px;"
                f"background:{self.bg.name()};color:{self.accent.name()};"
                "border:1px solid rgba(135,175,223,80);}"
            )
            self.bubbles()
            self.place()
            self.wake()
        if not self.opt["enabled"]:
            return
        for name in ("_sidebar_bg_label", "_chat_area_bg_label"):
            layer = getattr(self.root, name, None)
            if alive(layer) and not layer.isHidden():
                self.hidden.append(layer)
                layer.hide()
        self.sync_list()
        welcome = bool(
            getattr(chat, "_welcome_layout_active", False)
            or getattr(getattr(chat, "_session_bar", None), "_welcome_active", False)
        )
        if self.welcome != welcome:
            self.welcome = welcome
            self.glyphs.reset()
            self.wake()
            self.repaint_wall()
        self.stats()
        self.place()

    @guarded
    def bubbles(self):
        if not alive(self.chat) or not self.opt["enabled"]:
            return
        for w in list(self.hooks):
            if not alive(w):
                self.hooks.pop(w)
        container = self.container
        if not alive(container):
            return
        for card in container.findChildren(QWidget, options=Qt.FindDirectChildrenOnly):
            if type(card).__name__ != "MessageCard":
                continue
            for b in card.findChildren(QWidget, options=Qt.FindDirectChildrenOnly):
                if type(b).__name__ == "MessageBubble":
                    self.watch(b, "user" if getattr(card, "role", "") == "user" else "assistant")

    def anchor(self):
        return self.input.mapTo(self.chat, QPoint(self.input.width() - 22, 0))

    def place(self):
        root = self.root
        pad = 46
        bar = getattr(root, "titleBar", None)
        controls = getattr(bar, "window_controls", None)
        if alive(controls) and controls.isVisible():
            pad += controls.width()
        self.button.move(root.width() - pad - 34, 5)
        if self.button.isVisible():
            self.button.raise_()
        if alive(self.input) and self.input.isVisible() and alive(self.chat) and self.chat.isAncestorOf(self.input):
            a = self.anchor()
            for i, pet in enumerate(self.pets):
                if not alive(pet):
                    continue
                pt = a + (pet.offset or QPoint(-52 * (i + 1), -pet.height() + 2))
                pet.move(
                    max(0, min(self.chat.width() - pet.width(), pt.x())),
                    max(0, min(self.chat.height() - pet.height(), pt.y())),
                )
                pet.setVisible(self.input.width() > 290 and a.y() > 60)
                pet.raise_()
        else:
            for pet in self.pets:
                if alive(pet):
                    pet.hide()
        if self.dock:
            width = min(self.opt["width"], root.width() - 12)
            self.dock.setGeometry(root.width() - width - 6, 40, width, max(80, root.height() - 48))
            if self.dock.isVisible():
                self.dock.reserve()
                self.dock.raise_()

    def stats(self):
        now = monotonic()
        running = bool(alive(self.send) and getattr(self.send, "is_stop_mode", lambda: False)())
        if self.busy != running:
            self.busy = running
            self.started = now if running else 0
            self.wake()
        parts = []
        if running:
            parts.append(f"●  处理中   {int(now - self.started)} s")
        ring = getattr(self.chat, "context_usage_ring", None)
        if self.opt["usage"] and hasattr(ring, "export_live_state") and alive(ring):
            state = ring.export_live_state()
            percent, used, budget = state["usage"][:3]
            if budget and used:
                parts.append(f"上下文  {percent:.0f}%")
            cache = state.get("cache", {})
            if cache.get("requests") and not state["pending"]:
                parts.append(f"缓存  {cache['hit_rate']:.0%}")
        if not parts or self.welcome or not alive(self.input):
            self.pill.hide()
            return
        self.pill.setText("   ·   ".join(parts))
        self.pill.adjustSize()
        right = self.button.x() - 12
        self.pill.move(right - self.pill.width(), 7)
        self.pill.setVisible(self.chat.width() > self.pill.width() + 460)
        if self.pill.isVisible():
            self.pill.raise_()

    def wake(self):
        self.last = monotonic()

    def show_ripple(self):
        scope = self.opt["ripple"]
        return scope == "all" or (scope == "home" and self.welcome)

    def step(self, now):
        if not self.root.isVisible() or self.root.isMinimized() or not self.opt["enabled"]:
            return False
        active = self.root.isActiveWindow()
        if active and not self.active:
            self.wake()
        self.active = active
        pos = QCursor.pos()
        moved = active and pos != self.cursor
        if moved:
            self.cursor = pos
            self.wake()
        if not active and self.opt["pause"]:
            return False
        idle = self.opt["idle"] and now - self.last > 5 and not self.busy
        if self.show_ripple() and alive(self.frame) and self.opt["glyph_strength"]:
            live = self.wall.surface and self.wall.running and now - self.wall.surface.last < 0.12
            self.glyphs.advance(self.frame, self.cursor, now, idle, now < self.typing, live, self)
        if idle or now < self.pause_until:
            return False
        duration = (now - self.started) / 1.5
        old = self.flow
        self.flow = duration if self.opt["flow"] and 0 < duration < 1 else 0
        if moved or self.flow or old:
            for w in (self.input, self.tools):
                if alive(w):
                    w.update()
        if now - getattr(self, "pet_at", 0) > 0.13:
            self.pet_at = now
            for pet in self.pets:
                if alive(pet):
                    pet.update()
        return True

    @guarded
    def repaint_wall(self):
        if (
            self.sender() is self.wall
            and self.wall.running
            and (
                not self.root.isVisible()
                or self.root.isMinimized()
                or (self.opt["pause"] and not self.root.isActiveWindow())
            )
        ):
            return
        self.colors()
        for w in self.panels:
            if alive(w) and w.isVisible():
                w.update()

    def eventFilter(self, w, event):
        try:
            kind = self.hooks.get(w)
            t = event.type()
            # 主题可能在样式事件返回后才写入实底。窗口提交下一帧前只检查两层开关，
            # 不在 Paint 回调中改属性，也不扫描消息列表。
            if t == QEvent.UpdateRequest and kind in ("root", "host", "scroll", "container") and self.original:
                if self.recheck.isActive() or any(alive(item) and item.autoFillBackground() for item in self.original):
                    self.recheck.stop()
                    self.sync_list()
            if t == QEvent.Paint and kind in (
                "base",
                "side",
                "work",
                "chat",
                "input",
                "tools",
                "clear",
                "user",
                "assistant",
                "send",
            ):
                return self.paint(w, kind)
            if t in (QEvent.Show, QEvent.Move, QEvent.Resize, QEvent.Hide) and kind in (
                "input",
                "host",
                "root",
                "tools",
            ):
                self.place()
            if kind in ("container", "scroll", "host") and t in (
                QEvent.Show,
                QEvent.ParentChange,
                QEvent.PaletteChange,
                QEvent.StyleChange,
                QEvent.Polish,
            ):
                if not self.recheck.isActive():
                    self.recheck.start(0)
            if t in (QEvent.ChildAdded, QEvent.ChildRemoved, QEvent.ShowToParent) and kind == "container":
                if not self.scan.isActive():
                    self.scan.start(0)
            if t in (QEvent.KeyPress, QEvent.InputMethod, QEvent.Wheel, QEvent.MouseButtonPress):
                self.wake()
                if kind == "edit":
                    self.typing = self.last + 0.65
                    self.pause_until = self.last + 0.3
                if t == QEvent.Wheel:
                    self.pause_until = self.last + 0.18
                    self.glyphs.scroll_until = self.pause_until
        except Exception:
            logger.exception("Prism 绘制失败，恢复目标控件")
            self.hooks.pop(w, None)
            if alive(w):
                w.removeEventFilter(self)
        return False

    def detach(self):
        self.release_list()
        self.scan.stop()
        self.panels.clear()
        self.frame = None
        self.glyphs.reset()
        if alive(self.caret) and alive(self.edit):
            self.caret.stop()
        self.caret = None
        for w, kind in list(self.hooks.items()):
            if kind != "root":
                if alive(w):
                    w.removeEventFilter(self)
                    w.update()
                del self.hooks[w]
        for layer in self.hidden:
            if alive(layer):
                layer.show()
        self.hidden.clear()
        for pet in self.pets:
            if alive(pet):
                pet.hide()
                pet.deleteLater()
        self.pets.clear()
        self.pill.hide()
        self.chat = self.input = self.edit = self.tools = self.send = None
        self.busy = False
        self.started = self.flow = 0

    def close(self):
        self.wall.changed.disconnect(self.repaint_wall)
        self.root.removeEventFilter(self)
        self.detach()
        self.shortcut.setEnabled(False)
        for w in (self.pill, self.button, self.dock):
            if alive(w):
                w.hide()
                w.deleteLater()
        self.shortcut.deleteLater()
        self.deleteLater()


class Plugin(QObject):
    def __init__(self, registry):
        super().__init__()
        self.registry = registry
        self.skins = {}
        self.path = get_app_data_dir() / "plugin_data" / "prism" / "settings.json"
        self.opt = DEFAULT.copy()
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                if isinstance(data.get("ripple"), bool):
                    data["ripple"] = "home" if data["ripple"] else "off"
                for key, val in DEFAULT.items():
                    v = data.get(key)
                    if type(v) is type(val):
                        self.opt[key] = v
        except OSError, ValueError:
            pass
        for name, lo, hi in [
            ("dark", 0, 1),
            ("light", 2, 3),
            ("radius", 4, 24),
            ("motion", 0, 3),
            ("pets", 0, 4),
            ("width", 380, 560),
            ("glyph_speed", 25, 200),
            ("glyph_radius", 80, 230),
            ("video_fps", 8, 60),
            ("blur", 0, 24),
            *((k, 0, 100) for k in ("glow", "shade", "panel", "veil", "bubble", "glass")),
        ]:
            self.opt[name] = max(lo, min(hi, self.opt[name]))
        self.opt["library"] = [f for f in self.opt["library"] if isinstance(f, str) and f][:16]
        if self.opt["ripple"] not in ("home", "off", "all"):
            self.opt["ripple"] = "home"
        self.opt["glyph_strength"] = max(0, min(100, self.opt["glyph_strength"]))
        if self.opt["accent"] not in ("auto", "theme", "#81baff", "#b398fa", "#efb77b"):
            self.opt["accent"] = "auto"
        self.wall = Wallpaper(self)
        self.tick = 0
        self.clock = QTimer(self)
        self.clock.timeout.connect(self.animate)
        self.poll = QTimer(self)
        self.poll.timeout.connect(self.sync)
        self.poll.start(350)
        self.writer = QTimer(self)
        self.writer.setSingleShot(True)
        self.writer.timeout.connect(self.save)
        QApplication.instance().aboutToQuit.connect(self.close)
        self.apply()

    @guarded
    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        f = QSaveFile(str(self.path))
        if f.open(QIODevice.WriteOnly):
            f.write(json.dumps(self.opt, ensure_ascii=False, indent=2).encode())
            f.commit()

    def apply(self, full=True):
        self.wall.load(self.opt["wallpaper"] if self.opt["enabled"] else "none")
        if full:
            self.sync(True)
        for skin in self.skins.values():
            if alive(skin):
                skin.wake()
                skin.repaint_wall()
        self.clock.start([400, 65, 33, 17][self.opt["motion"]])
        self.animate()

    def change(self, key, val):
        self.opt[key] = val
        self.writer.start(300)
        self.apply(key in ("enabled", "dark", "light", "pets", "accent", "wallpaper", "caret", "motion"))

    @guarded
    def sync(self, force=False):
        seen = {}
        for chat in self.registry.chat_window_snapshot().values():
            if alive(chat) and chat.isVisible():
                seen[chat.window()] = chat
        for root, skin in list(self.skins.items()):
            if not alive(root) or not alive(skin):
                self.skins.pop(root)
            elif root not in seen and root.isVisible():
                self.skins.pop(root).close()
        for root, chat in seen.items():
            if root not in self.skins:
                self.skins[root] = Prism(self, root)
            self.skins[root].sync(chat, force)

    @guarded
    def animate(self):
        self.tick += 1
        now = monotonic()
        level = self.opt["motion"]
        states = [s.step(now) for s in self.skins.values() if alive(s)] if level else []
        running = any(states)
        self.wall.play(running, min(self.opt["video_fps"], [1, 12, 24, 60][level]))
        interval = [400, 65, 33, 17][level] if running else (160 if level else 400)
        if self.clock.interval() != interval:
            self.clock.setInterval(interval)

    def close(self):
        if not self.registry:
            return
        self.registry = None
        self.poll.stop()
        self.clock.stop()
        if self.writer.isActive():
            self.writer.stop()
            self.save()
        for s in self.skins.values():
            if alive(s):
                s.close()
        self.skins.clear()
        self.wall.close()
        self.deleteLater()


def register_ui(registry):
    global _plugin
    _plugin = Plugin(registry)


def unload_ui(registry):
    global _plugin
    if alive(_plugin):
        _plugin.close()
    _plugin = None
