"""星图整页。网络、启动和快照均在工作线程，界面只接收完成事件。"""

from __future__ import annotations

import threading
import weakref
from datetime import datetime, timedelta, timezone

from PyQt5 import sip
from PyQt5.QtCore import QDateTime, Qt, QUrl, pyqtSignal
from PyQt5.QtGui import QDesktopServices
from PyQt5.QtWidgets import (
    QAbstractSpinBox, QBoxLayout, QComboBox, QDateTimeEdit, QDoubleSpinBox, QFileDialog, QFrame,
    QGridLayout, QHBoxLayout, QLabel, QLineEdit, QMenu, QPushButton, QScrollArea,
    QSizePolicy, QVBoxLayout, QWidget,
)

from . import desktop
from .canvas import SkyCanvas
from .sky import CITIES, HEADINGS, LAYERS, Offline, Sky, observation
from .style import STYLE

PAGES = weakref.WeakSet()


def cap(key):
    from drifox_zero.sdk import caps_for

    return caps_for(key, plugin="stellarium", surface="ui")


def label(value, role="", wrap=False):
    item = QLabel(value)
    item.setProperty("role", role)
    item.setTextFormat(Qt.PlainText)
    item.setWordWrap(wrap)
    item.setMinimumWidth(0)
    return item


def button(name, callback, primary=False):
    item = QPushButton(name)
    if primary:
        item.setProperty("role", "primary")
    item.setCursor(Qt.PointingHandCursor)
    item.clicked.connect(lambda: callback())
    return item


def row(*items):
    layout = QHBoxLayout()
    layout.setSpacing(6)
    for item in items:
        if item is None:
            layout.addStretch()
        else:
            layout.addWidget(item)
    return layout


def entry(hint):
    field = QLineEdit()
    field.setPlaceholderText(hint)
    field.setMinimumWidth(50)
    field.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
    field.setAttribute(Qt.WA_MacShowFocusRect, False)
    return field


class SkyPage(QWidget):
    done = pyqtSignal(object, str, object, str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.sky = self.state = self.original = None
        self.job = None
        self.date_edited = False
        self.closing = False
        self.lifetime = threading.Event()
        self.destroyed.connect(self.lifetime.set)
        self.setObjectName("observatory")
        self.setAttribute(Qt.WA_StyledBackground)
        self.setStyleSheet(STYLE)
        self.done.connect(self._finish)
        self._build()
        PAGES.add(self)

    def _build(self):
        main = QVBoxLayout(self)
        main.setContentsMargins(17, 15, 17, 15)
        main.setSpacing(12)
        self.reload = button("重新连接", self.refresh)
        self.quote = button("引用到对话", self._quote, True)
        self.settings = button("连接设置", self._settings)
        self.title = label("Stellarium", "heading")
        main.addLayout(row(self.title, None, self.settings, self.reload, self.quote))
        self.status = label("正在检查本机天文馆…", "status", True)
        main.addWidget(self.status)
        self.split = QGridLayout()
        self.split.setSpacing(14)
        main.addLayout(self.split, 1)
        self.left = QWidget()
        left = QVBoxLayout(self.left)
        left.setContentsMargins(0, 0, 0, 0)
        left.setSpacing(6)
        self.canvas = SkyCanvas()
        left.addWidget(self.canvas, 1)
        self.frame_type = label("方位示意", "muted", True)
        self.save = button("保存星图", self._save)
        self.tour = button("地平线上", lambda: self.run("tour"))
        self.target = label("星空观测", "heading", True)
        left.addLayout(row(self.target, self.frame_type, None, self.tour, self.save))
        self.details = label("", "", True)
        self.details.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.meta = label("", "muted", True)
        left.addWidget(self.details)
        left.addWidget(self.meta)
        self.panel = QFrame()
        self.panel.setObjectName("panel")
        side = QVBoxLayout(self.panel)
        side.setContentsMargins(14, 14, 14, 14)
        side.setSpacing(9)
        self.start = button("启动独立天文馆", lambda: self.run("start"), True)
        self.help = label("独立配置默认南京。原版远程控制可能监听局域网，启动时会设置随机密码。已有实例请启用 Remote Control 再连接。", "muted", True)
        self.download = button("下载 Stellarium 桌面版", lambda: QDesktopServices.openUrl(QUrl(desktop.DOWNLOAD)))
        for widget in (self.start, self.help, self.download):
            side.addWidget(widget)
        self.controls = QWidget()
        side.addWidget(self.controls)
        side.addStretch()
        self._controls()
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.setWidget(self.panel)
        self.scroll.setMinimumWidth(296)
        self._narrow = None
        self._layout()
        self._availability()

    def _controls(self):
        self.columns = QBoxLayout(QBoxLayout.TopToBottom, self.controls)
        self.columns.setContentsMargins(0, 0, 0, 0)
        self.columns.setSpacing(12)
        c, other = QVBoxLayout(), QVBoxLayout()
        for column in (c, other):
            column.setSpacing(7)
            column.setAlignment(Qt.AlignTop)
            self.columns.addLayout(column, 1)
        self.body = entry("天体名或编号，如 M31")
        self.body.returnPressed.connect(self._focus)
        c.addWidget(label("寻找天体", "muted"))
        c.addLayout(row(self.body, button("搜索", lambda: self.run("objects", query=self.body.text())),
                        button("定位", self._focus, True)))
        c.addLayout(row(*(button(t, lambda key=t: self._focus(key)) for t in ("月球", "木星", "土星", "M42"))))
        c.addSpacing(3)
        c.addWidget(label("模拟时间 · 按所选 UTC 偏移换算", "muted"))
        self.date = QDateTimeEdit()
        self.date.setDisplayFormat("yyyy-MM-dd HH:mm:ss")
        self.date.setTimeSpec(Qt.UTC)
        self.date.setButtonSymbols(QAbstractSpinBox.NoButtons)
        self.date.setDateTime(QDateTime.currentDateTimeUtc().addSecs(8*3600))
        self.date.dateTimeChanged.connect(self._edited)
        self.offset = QComboBox()
        for m in range(-720, 841, 15):
            self.offset.addItem(f"{'+' if m >= 0 else '-'}{abs(m)//60:02d}:{abs(m)%60:02d}", m)
        self.offset.setCurrentIndex(self.offset.findData(480))
        self.offset.activated.connect(self._edited)
        c.addLayout(row(self.date, self.offset))
        self.play = button("暂停", lambda: self.run("change", running=not self.state["time"]["timerate"]))
        c.addLayout(row(button("回到现在", lambda: self.run("change", moment="now")), self.play,
                        button("跳转并暂停", self._time, True)))
        extra = QHBoxLayout()
        c.addLayout(extra)
        c = other
        c.addWidget(label("观测地点", "muted"))
        self.city = entry("中文常用城市或英文地名")
        self.city.returnPressed.connect(self._location)
        c.addLayout(row(self.city, button("查找", lambda: self.run("cities", query=self.city.text())),
                        button("前往", self._location)))
        self.city.setToolTip("可输入城市名称或纬度,经度，如 32.06,118.78")
        c.addWidget(label("也可输入纬度,经度，如 32.06,118.78", "muted"))
        c.addSpacing(3)
        c.addWidget(label("视场与图层", "muted"))
        self.fov = QDoubleSpinBox()
        self.fov.setRange(0.01, 180)
        self.fov.setSuffix("°")
        self.fov.setValue(60)
        self.fov.setSingleStep(5)
        c.addLayout(row(self.fov, button("调整视场", lambda: self.run("change", fov=self.fov.value())),
                        button("复原", lambda: self.run("restore"))))
        self.layers = {}
        grid = QHBoxLayout()
        for i, key in enumerate(LAYERS):
            b = button(key, lambda name=key: self.run("layer", name=name))
            b.setCheckable(True)
            self.layers[key] = b
            (grid if i < 4 else extra).addWidget(b)
        c.addLayout(grid)
        c.addSpacing(2)
        c.addLayout(row(*(button(t, lambda key=t: self.run("change", heading=key)) for t in HEADINGS)))

    def _edited(self, *_):
        self.date_edited = True

    def _layout(self):
        narrow = self.width() < 935
        paired = narrow and self.width() >= 650
        compact = self.width() < 570
        if self._narrow == (narrow, paired, compact):
            return
        self._narrow = (narrow, paired, compact)
        self.columns.setDirection(QBoxLayout.LeftToRight if paired else QBoxLayout.TopToBottom)
        self.frame_type.setVisible(self.width() >= 650)
        self.split.addWidget(self.left, 0, 0)
        self.split.addWidget(self.scroll, int(narrow), int(not narrow))
        self.split.setColumnStretch(0, 1)
        self.split.setRowStretch(0, 4)
        self.split.setRowStretch(1, 3 if narrow else 0)
        self.scroll.setMaximumWidth(16777215 if narrow else 334)
        self.title.setText("星图" if compact else "Stellarium  ·  星图")

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._layout()

    def _availability(self):
        online = bool(self.state)
        idle = self.job is None
        self.controls.setVisible(online)
        self.controls.setEnabled(online and idle)
        self.tour.setVisible(online)
        self.quote.setEnabled(online and idle)
        self.tour.setEnabled(online and idle)
        self.save.setVisible(not self.canvas.image.isNull())
        self.save.setEnabled(idle)
        self.reload.setEnabled(idle)
        self.reload.setText("刷新星图" if online else "重新连接")
        self.settings.setEnabled(idle)
        self.start.setEnabled(idle)
        if online:
            for name, control in self.layers.items():
                control.setEnabled(name in self.state["layers"])
        for widget in (self.start, self.help, self.download):
            widget.setVisible(not online)

    def _settings(self):
        jump = cap("ui.settings.open")
        if not jump or not jump(section="config"):
            self.status.setText("请在插件设置中选择 Stellarium。")

    def _quote(self):
        try:
            write = cap("input.write")
            write("", append=True, context_title="Stellarium · 观测记录", context_text=observation(self.state))
        except Exception:
            self.status.setText("无法引用，请检查输入框权限。")
            return
        hide = cap("ui.card.hide")
        if hide:
            hide("stellarium:sky", global_scope=True)

    def _save(self):
        path, _ = QFileDialog.getSaveFileName(self, "保存星图", "stellarium.png", "PNG 图片 (*.png)")
        if path:
            self.status.setText("已保存星图" if self.canvas.image.save(path, "PNG") else "无法保存星图，请检查路径。")

    def _focus(self, name=""):
        if name:
            self.body.setText(name)
        if not self.body.text().strip():
            self.status.setText("请输入天体名称或星表编号。")
            return
        self.run("change", target=self.body.text().strip())

    def _location(self):
        place = self.city.text().strip().replace("，", ",")
        if not place:
            self.status.setText("请输入地点或经纬度。")
            return
        if "," in place:
            try:
                coords = [float(v) for v in place.split(",")]
            except ValueError:
                pass
            else:
                self.run("change", coordinates=coords)
                return
        self.run("change", city=place)

    def _time(self):
        moment = datetime.fromisoformat(self.date.dateTime().toString("yyyy-MM-ddTHH:mm:ss"))
        local = moment.replace(tzinfo=timezone(timedelta(minutes=self.offset.currentData())))
        self.run("change", moment=local.isoformat())

    def show_card(self):
        self.setVisible(True)
        self.refresh()

    def on_card_revealed(self, payload=None):
        if self.job is None:
            self.refresh()

    def refresh(self):
        self.run("refresh")

    def shutdown(self):
        self.closing = True
        self.lifetime.set()
        if self.job:
            self.job.set()

    def run(self, action, **args):
        if self.job or self.closing:
            return
        try:
            root = cap("storage.data_dir")
            sky = Sky(cap("plugin.config.read"), root() if callable(root) else root)
            start = cap("process.start") if action == "start" else None
        except Exception as exc:
            self.status.setText(str(exc))
            return
        self.job = job = threading.Event()
        self._setting_time = "moment" in args
        self.status.setText("正在启动原版天文馆，请核对进程授权…" if start else "正在同步 Stellarium…")
        self._availability()
        previous = self.original
        lifetime = self.lifetime

        def work():
            payload, error = None, ""
            try:
                if action == "start":
                    desktop.launch(sky, start, job)
                else:
                    sky.connect()
                if job.is_set() or lifetime.is_set():
                    return
                if action == "tour":
                    payload = sky.tour(job)
                elif action in ("cities", "objects"):
                    payload = sky.search(args["query"], action == "cities")
                else:
                    if action == "change":
                        sky.set_view(**args)
                    elif action == "restore" and previous:
                        sky.restore(previous)
                    elif action == "layer":
                        sky.toggle(args["name"])
                    if action != "refresh" and job.wait(1.05 if sky.managed else 1.6):
                        return
                    state = sky.snapshot()
                    image = None
                    if sky.managed and not lifetime.is_set():
                        try:
                            image = desktop.capture(sky, job)
                        except (RuntimeError, OSError):
                            pass
                    payload = (sky, state, image)
            except Offline as exc:
                error = str(exc)
                payload = False
            except (RuntimeError, ValueError, PermissionError, FileNotFoundError) as exc:
                error = str(exc)
                if not sky.verified:
                    payload = False
            except Exception as exc:
                error = f"同步失败（{type(exc).__name__}），请检查连接。"
            if not (job.is_set() or lifetime.is_set() or sip.isdeleted(self)):
                try:
                    self.done.emit(job, action, payload, error)
                except RuntimeError:
                    pass

        threading.Thread(target=work, daemon=True, name="stellarium-ui").start()

    def _finish(self, job, action, payload, error):
        if job is not self.job or self.closing:
            return
        self.job = None
        if error:
            if payload is False:
                self.sky = self.state = self.original = None
                self.canvas.display(None, None)
                self.target.setText("连接 Stellarium")
                self.frame_type.setText("方位示意")
                self.details.setText("启动独立天文馆，或连接本机已有服务。")
                self.meta.setText("启动后可定位天体、回到过去，选择观测记录带入对话。")
            self.status.setText(error)
        elif action == "tour":
            self.status.setText(f"当前有 {len(payload)} 个精选目标在地平线上方。未考虑日光、天气和光污染。")
            if payload:
                menu = QMenu(self)
                menu.setAttribute(Qt.WA_DeleteOnClose)
                for obj in payload:
                    act = menu.addAction(f"{obj['target']}　高度 {obj['altitude']:.1f}°　方位 {obj['azimuth']:.1f}°")
                    act.triggered.connect(lambda _, name=obj["target"]: self._focus(name))
                menu.popup(self.tour.mapToGlobal(self.tour.rect().bottomLeft()))
        elif action in ("cities", "objects"):
            self.status.setText(f"找到 {len(payload)} 个结果" if payload else "未找到匹配项，请改用英文名称或编号。")
            if payload:
                self._results(payload, action == "cities")
        else:
            sky, state, image = payload
            if not self.sky or self.sky.port != sky.port or self.sky.auth != sky.auth:
                self.original = state
            self.sky, self.state = sky, state
            if action in ("restore", "start") or self._setting_time:
                self.date_edited = False
            self._display(image)
        self._availability()
        for k, b in self.layers.items():
            b.setChecked(bool(self.state and self.state["layers"].get(k)))

    def _results(self, items, city):
        field = self.city if city else self.body
        menu = QMenu(self)
        menu.setAttribute(Qt.WA_DeleteOnClose)
        for item in items:
            act = menu.addAction(item)
            act.triggered.connect(lambda _, value=item: self._pick(field, value, city))
        menu.popup(field.mapToGlobal(field.rect().bottomLeft()))

    def _pick(self, field, value, city):
        field.setText(value)
        if city:
            self._location()
        else:
            self._focus()

    def _display(self, image):
        state = self.state
        self.canvas.display(state, image)
        ok = not self.canvas.image.isNull()
        self.frame_type.setText("原版快照 · 点击放大" if ok else "方位示意 · 外圈为地平线，圆心为天顶")
        loc, clock, body = state["location"], state["time"], state["object"]
        place = next((k for k, v in CITIES.items() if v in
                     (loc["name"], f"{loc['name']}, {loc.get('region', '')}")), loc["name"])
        kind = "独立天文馆" if self.sky.managed else "外部天文馆"
        self.status.setText(f"{kind}  ·  {place}  ·  {clock['utc'].split('.')[0].replace('T', ' ').rstrip('Z')} UTC"
                            + ("  ·  已暂停" if not clock["timerate"] else ""))
        self.target.setText(body.get("localized-name") or body.get("name") or body.get("designations") or "自由视角")
        self.details.setText("   ·   ".join(observation(state).splitlines()[3:]) or "搜索天体或在桌面天文馆中选中目标，再刷新星图。")
        self.meta.setText(f"{loc['latitude']:.4f}° 纬度　{loc['longitude']:.4f}° 经度　视场 {state['fov']:.2f}°")
        self.fov.setValue(state["fov"])
        self.play.setText("暂停" if clock["timerate"] else "继续")
        utc = QDateTime.fromString(clock["utc"], Qt.ISODate)
        if utc.isValid() and not self.date_edited:
            self.date.setDateTime(utc.toUTC().addSecs(self.offset.currentData()*60))
            self.date_edited = False
