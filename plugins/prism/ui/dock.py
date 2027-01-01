"""棱镜调节面板，附着在当前主窗口内。"""

from pathlib import Path

from PyQt5.QtCore import Qt, QSize, QRectF
from PyQt5.QtGui import QIcon, QPainter, QPen, QLinearGradient, QKeySequence, QPixmap
from PyQt5.QtWidgets import (
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QGridLayout,
    QLabel,
    QPushButton,
    QSlider,
    QScrollArea,
    QStackedWidget,
    QShortcut,
    QButtonGroup,
    QFileDialog,
    QFrame,
)
from .media import ASSETS, SCENES, picture, source
from .glass import alpha


def button(text, callback, parent=None):
    b = QPushButton(text, parent)
    b.setCursor(Qt.PointingHandCursor)
    b.clicked.connect(lambda: callback())
    return b


class Grip(QWidget):
    def __init__(self, parent):
        super().__init__(parent)
        self.setCursor(Qt.SizeHorCursor)
        self.setToolTip("拖动调宽 · 双击恢复")

    def mouseMoveEvent(self, e):
        if e.buttons() & Qt.LeftButton:
            dock = self.parentWidget()
            root = dock.parentWidget()
            x = root.mapFromGlobal(e.globalPos()).x()
            dock.plugin.change("width", max(380, min(560, root.width() - x - 6)))
            dock.skin.place()

    def mouseDoubleClickEvent(self, e):
        self.parentWidget().plugin.change("width", 424)
        self.parentWidget().skin.place()


class Dock(QWidget):
    def __init__(self, skin):
        super().__init__(skin.root)
        self.setObjectName("prismDock")
        self.setFocusPolicy(Qt.StrongFocus)
        self.skin = skin
        self.plugin = skin.owner
        self.o = self.plugin.opt
        self.groups = {}
        self.sliders = {}
        self.checks = {}
        self.tabs = QButtonGroup(self)
        self.stack = QStackedWidget()
        self.pin = False
        box = QVBoxLayout(self)
        box.setContentsMargins(18, 16, 16, 16)
        box.setSpacing(12)
        top = QHBoxLayout()
        logo = QLabel()
        logo.setPixmap(QIcon(str(ASSETS.parent / "icon.svg")).pixmap(26, 26))
        top.addWidget(logo)
        head = QLabel("Prism")
        head.setObjectName("brand")
        top.addWidget(head)
        top.addStretch()
        self.pin_button = button("固定", self.pin_dock)
        self.pin_button.setCheckable(True)
        self.pin_button.setToolTip("宽窗口下为面板留出空间")
        top.addWidget(self.pin_button)
        close = button("×", self.hide)
        close.setFixedSize(30, 30)
        close.setAccessibleName("收起棱镜")
        top.addWidget(close)
        box.addLayout(top)
        tabs = QHBoxLayout()
        tabs.setSpacing(4)
        for i, name in enumerate(["外观", "壁纸", "动效", "伙伴", "系统"]):
            b = button(name, lambda i=i: self.select(i))
            b.setCheckable(True)
            b.setToolTip(name + "   " + str(i + 1))
            self.tabs.addButton(b, i)
            tabs.addWidget(b, 1)
            key = QShortcut(QKeySequence(str(i + 1)), self)
            key.setContext(Qt.WidgetWithChildrenShortcut)
            key.activated.connect(lambda i=i: self.select(i))
        box.addLayout(tabs)
        box.addWidget(self.stack, 1)
        esc = QShortcut(QKeySequence("Esc"), self)
        esc.setContext(Qt.WidgetWithChildrenShortcut)
        esc.activated.connect(self.hide)
        self.build()
        self.grip = Grip(self)
        self.select(0)
        self.restyle()

    def select(self, i):
        self.tabs.button(i).setChecked(True)
        self.stack.setCurrentIndex(i)

    def page(self):
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.verticalScrollBar().setStyleSheet(
            "QScrollBar:vertical{background:transparent;width:6px;margin:0;}"
            "QScrollBar::handle:vertical{background:rgba(143,159,180,110);min-height:26px;border-radius:3px;}"
            "QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical{height:0;}"
            "QScrollBar::add-page:vertical,QScrollBar::sub-page:vertical{background:transparent;}"
        )
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        wrap = QWidget()
        scroll.setWidget(wrap)
        wrap.setAutoFillBackground(False)
        scroll.viewport().setAutoFillBackground(False)
        scroll.setAutoFillBackground(False)
        self.stack.addWidget(scroll)
        self.body = QVBoxLayout(wrap)
        self.body.setContentsMargins(0, 0, 6, 0)
        self.body.setSpacing(10)
        self.body.setAlignment(Qt.AlignTop)

    def section(self, text):
        label = QLabel(text)
        label.setObjectName("section")
        self.body.addWidget(label)

    def option(self, key, title):
        b = button("", lambda: self.plugin.change(key, not self.o[key]))
        b.setCheckable(True)
        b.setObjectName("switch")
        b.setAccessibleName(title)
        row = QHBoxLayout()
        row.addWidget(QLabel(title), 1)
        row.addWidget(b)
        self.body.addLayout(row)
        self.checks[key] = b
        b.toggled.connect(lambda on: b.setText("开启" if on else "关闭"))

    def choices(self, key, items):
        group = QButtonGroup(self)
        self.groups[key] = (group, list(items))
        row = QHBoxLayout()
        row.setSpacing(4)
        for i, (val, name) in enumerate(items.items()):
            b = button(name, lambda v=val: self.plugin.change(key, v))
            b.setCheckable(True)
            group.addButton(b, i)
            row.addWidget(b, 1)
        self.body.addLayout(row)

    def slider(self, key, title, low=0, high=100, unit="%"):
        row = QHBoxLayout()
        lab = QLabel(title)
        lab.setFixedWidth(82)
        row.addWidget(lab)
        slider = QSlider(Qt.Horizontal)
        slider.setAccessibleName(title)
        slider.setRange(low, high)
        val = QLabel()
        val.setObjectName("value")
        val.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        val.setFixedWidth(56)
        slider.valueChanged.connect(lambda v: val.setText(str(v) + unit))
        slider.valueChanged.connect(lambda v: self.plugin.change(key, v))
        self.sliders[key] = (slider, val, unit)
        row.addWidget(slider, 1)
        row.addWidget(val)
        self.body.addLayout(row)

    def build(self):
        self.page()
        self.section("光学主题")
        self.tones = QLabel()
        self.body.addWidget(self.tones)
        self.choices("dark", {0: "黑曜", 1: "暖炭"})
        self.choices("light", {2: "冷晶", 3: "暖白"})
        self.section("强调色")
        self.choices(
            "accent", {"auto": "取色", "theme": "主题", "#81baff": "钴蓝", "#b398fa": "鸢尾", "#efb77b": "琥珀"}
        )
        self.section("液态玻璃")
        self.slider("glass", "折射强度")
        self.slider("glow", "光效强度")
        self.slider("radius", "圆角", 4, 24, " px")
        self.section("字符波纹")
        self.choices("ripple", {"off": "关闭", "home": "新对话", "all": "全部"})
        self.slider("glyph_strength", "字符强度")
        self.slider("glyph_speed", "波纹速度", 25, 200)
        self.slider("glyph_radius", "波纹半径", 80, 230, " px")
        self.option("usage", "上下文与缓存用量")
        self.page()
        self.section("精选壁纸")
        grid = QGridLayout()
        grid.setSpacing(6)
        self.wall_buttons = QButtonGroup(self)
        for idx, (key, name) in enumerate(SCENES.items()):
            b = button(name, lambda k=key: self.plugin.change("wallpaper", k))
            b.setCheckable(True)
            b.setFixedHeight(56)
            if key != "none":
                pix = picture(ASSETS / "preview.jpg" if key == "spectrum" else source(key), 160)
                b.setIcon(QIcon(QPixmap.fromImage(pix)))
                b.setIconSize(QSize(70, 40))
            b.setObjectName("plate")
            self.wall_buttons.addButton(b, idx)
            grid.addWidget(b, idx // 2, idx % 2)
        self.body.addLayout(grid)
        self.body.addWidget(button("＋  导入图片或视频", self.local))
        self.files = QVBoxLayout()
        self.body.addLayout(self.files)
        self.message = QLabel()
        self.message.setWordWrap(True)
        self.body.addWidget(self.message)
        self.section("光学调节")
        self.slider("shade", "底色遮罩")
        self.slider("blur", "景深模糊", 0, 24, " px")
        self.slider("panel", "面板浓度")
        self.slider("bubble", "气泡浓度")
        self.slider("veil", "对话蒙版")
        self.page()
        self.section("动效强度")
        self.choices("motion", {0: "关闭", 1: "轻微", 2: "顺滑", 3: "灵动"})
        self.option("flow", "任务开始时沿输入框流光")
        self.option("caret", "平滑光标")
        self.section("节能")
        self.slider("video_fps", "视频帧上限", 8, 60, " fps")
        self.option("pause", "切换窗口时暂停")
        self.option("idle", "静置 5 秒停壁纸，波纹降频")
        self.page()
        self.section("像素伙伴")
        self.choices("pets", {0: "关闭", 1: "紫猫", 2: "双宠", 3: "三只", 4: "全员"})
        self.option("winter", "冬日围巾")
        self.body.addWidget(QLabel("点击互动，拖动换位置，双击回到输入框。"))
        self.body.addWidget(button("一起跳跃", self.jump))
        self.page()
        self.section("系统")
        self.option("enabled", "在原窗口启用棱镜")
        self.body.addWidget(button("恢复演示参数", self.reset))
        self.body.addWidget(
            QLabel(
                "Alt + Shift + P    打开或收起面板\n1 – 5    切换页签       Esc    收起\n\nPrism for DriFox  ·  1.0.2"
            )
        )
        self.section("开源致谢")
        credits = QLabel(
            "Codex Prism · XiGuaOhh 与贡献者\nObsidian Prism · RMvdesi 与贡献者\nGPL-3.0-only  ·  非官方 Qt 适配"
        )
        credits.setWordWrap(True)
        self.body.addWidget(credits)
        self.reload_files()

    def jump(self):
        from time import monotonic

        for pet in self.skin.pets:
            pet.until = monotonic() + 1.3
        self.skin.wake()
        self.hide()

    def local(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "选择本机壁纸", "", "图片或视频 (*.png *.jpeg *.jpg *.webp *.gif *.mp4 *.mov *.m4v *.webm)"
        )
        if not path:
            return
        self.o["library"] = ([path] + [f for f in self.o["library"] if f != path])[:16]
        self.plugin.change("wallpaper", path)
        self.reload_files()

    def forget(self, path):
        self.o["library"] = [f for f in self.o["library"] if f != path]
        self.plugin.change("wallpaper", "spectrum" if path == self.o["wallpaper"] else self.o["wallpaper"])
        self.reload_files()

    def reload_files(self):
        while self.files.count():
            self.files.takeAt(0).widget().deleteLater()
        for path in self.o["library"]:
            row = QWidget()
            layout = QHBoxLayout(row)
            layout.setContentsMargins(0, 0, 0, 0)
            b = button(Path(path).name[:24], lambda f=path: self.plugin.change("wallpaper", f))
            b.setToolTip(path)
            layout.addWidget(b, 1)
            layout.addWidget(button("移除", lambda f=path: self.forget(f)))
            self.files.addWidget(row)

    def reset(self):
        from . import DEFAULT

        files = self.o["library"]
        self.o.update(DEFAULT)
        self.o["library"] = files
        self.plugin.change("enabled", True)
        self.select(0)

    def restyle(self):
        s = self.skin
        self.tones.setText("跟随 DriFox 明暗模式  ·  当前" + ("浅色" if s.light else "深色"))
        for k, (g, values) in self.groups.items():
            g.button(values.index(self.o[k])).setChecked(True)
            for b in g.buttons():
                b.setEnabled(k not in ("light", "dark") or (k == "light") == s.light)
        for k, b in self.checks.items():
            b.setChecked(self.o[k])
            b.setText("开启" if self.o[k] else "关闭")
        for k, (slider, val, unit) in self.sliders.items():
            slider.blockSignals(True)
            slider.setValue(self.o[k])
            slider.blockSignals(False)
            val.setText(str(self.o[k]) + unit)
        self.wall_buttons.setExclusive(False)
        for i, k in enumerate(SCENES):
            self.wall_buttons.button(i).setChecked(k == self.o["wallpaper"])
        self.wall_buttons.setExclusive(True)
        self.message.setText(s.wall.error)
        self.message.setVisible(bool(s.wall.error))
        accent = s.accent.name()
        fg = s.fg.name()
        ink = "0,10,40" if s.light else "232,242,255"
        self.setStyleSheet(f"""
            QWidget {{background:transparent;color:{fg};font-size:13px;}}
            QLabel#brand {{font-size:19px;font-weight:700;}}
            QLabel#section {{color:{accent};font-weight:600;padding:10px 0 3px;}}
            QLabel#value {{color:{accent};}}
            QPushButton {{background:rgba({ink},16);border:1px solid rgba({ink},25);border-radius:9px;padding:7px 8px;}}
            QPushButton:hover {{background:rgba({ink},34);}}
            QPushButton:checked {{color:{accent};border:1px solid {accent};background:rgba({ink},21);}}
            QPushButton:disabled {{color:rgba({ink},90);border-color:transparent;}}
            QPushButton#switch {{min-width:44px;border-radius:13px;padding:5px;}}
            QPushButton#plate {{text-align:left;padding:5px;}}
            QSlider {{min-height:26px;}}
            QSlider::groove:horizontal {{height:4px;border-radius:2px;background:rgba({ink},36);}}
            QSlider::sub-page:horizontal {{background:{accent};border-radius:2px;}}
            QSlider::handle:horizontal {{width:13px;margin:-5px 0;background:{accent};border-radius:6px;}}
            QScrollBar:vertical {{width:5px;}}
            QScrollBar::handle:vertical {{background:rgba({ink},44);border-radius:2px;}}
            QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical {{height:0;}}
        """)
        for area in self.findChildren(QScrollArea):
            area.widget().setAutoFillBackground(False)
            area.viewport().setAutoFillBackground(False)
        self.update()

    def pin_dock(self):
        self.pin = self.pin_button.isChecked()
        self.reserve()

    def reserve(self):
        content = self.skin.root.findChild(QWidget, "tabManagerContent")
        if not content or not content.layout():
            return
        layout = content.layout()
        if not hasattr(self, "margins"):
            self.margins = layout.contentsMargins()
        m = self.margins
        extra = (
            self.width() + 12 if self.isVisible() and self.pin and self.skin.root.width() >= self.width() + 800 else 0
        )
        if extra != getattr(self, "reserved", 0):
            self.reserved = extra
            layout.setContentsMargins(m.left(), m.top(), m.right() + extra, m.bottom())

    def hideEvent(self, e):
        self.reserve()
        super().hideEvent(e)

    def showEvent(self, e):
        self.reserve()
        super().showEvent(e)

    def resizeEvent(self, e):
        self.grip.setGeometry(0, 0, 9, self.height())
        self.reserve()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.6, 0.6, -0.6, -0.6)
        g = QLinearGradient(r.topLeft(), r.bottomRight())
        bg = self.skin.bg
        g.setColorAt(0, alpha(bg.lighter(155), 0.985))
        g.setColorAt(1, alpha(bg, 0.955))
        p.setPen(QPen(alpha(self.skin.accent, 0.51), 1))
        p.setBrush(g)
        p.drawRoundedRect(r, 18, 18)
        p.end()
