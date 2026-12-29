"""补充原版界面的中文观测设置，时间以显式 UTC 偏移换算。"""

from datetime import datetime, timedelta, timezone

from PyQt5.QtCore import QDateTime, Qt
from PyQt5.QtWidgets import (
    QCheckBox, QComboBox, QDateTimeEdit, QDialog, QDialogButtonBox, QDoubleSpinBox,
    QFormLayout, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QVBoxLayout,
)

from .sky import HEADINGS, WEB_LAYERS, web_command


class Observe(QDialog):
    def __init__(self, parent, state):
        super().__init__(parent)
        self.setWindowTitle("星图 · 观测设置")
        self.setMinimumWidth(410)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.initial = state
        layout = QVBoxLayout(self)
        layout.setContentsMargins(23, 21, 23, 19)
        layout.setSpacing(15)
        form = QFormLayout()
        form.setSpacing(12)
        layout.addLayout(form)
        self.city = QLineEdit()
        self.city.setPlaceholderText(state["location"]["name"] + " · 可输入地名或纬度,经度")
        form.addRow("观测地点", self.city)
        self.clock = QComboBox()
        self.clock.addItems(["保持当前时间", "跳转并暂停", "回到现在", "暂停", "继续"])
        form.addRow("时间控制", self.clock)
        time_row = QHBoxLayout()
        self.date = QDateTimeEdit()
        self.date.setTimeSpec(Qt.UTC)
        self.date.setDisplayFormat("yyyy-MM-dd HH:mm:ss")
        self.date.setDateTime(QDateTime.fromString(state["time"]["utc"], Qt.ISODate).toUTC().addSecs(28800))
        self.offset = QComboBox()
        for value in range(-720, 841, 15):
            self.offset.addItem(f"UTC{'+' if value >= 0 else '-'}{abs(value)//60:02d}:{abs(value)%60:02d}", value)
        self.offset.setCurrentIndex(self.offset.findData(480))
        self.date.dateTimeChanged.connect(lambda: self.clock.setCurrentIndex(1))
        self.offset.activated.connect(lambda: self.clock.setCurrentIndex(1))
        time_row.addWidget(self.date, 1)
        time_row.addWidget(self.offset)
        form.addRow("模拟时刻", time_row)
        self.target = QLineEdit()
        self.target.setPlaceholderText("留空保持视角，如木星、北极星、M42")
        form.addRow("定位天体", self.target)
        self.heading = QComboBox()
        self.heading.addItems(["保持当前朝向", *HEADINGS])
        self.target.textChanged.connect(lambda s: self.heading.setEnabled(not s.strip()))
        form.addRow("自由转向", self.heading)
        self.fov = QDoubleSpinBox()
        self.fov.setRange(0.01, 180)
        self.fov.setSuffix("°")
        self.fov.setValue(state["fov"])
        form.addRow("视场角", self.fov)
        self.checks = {}
        grid = QGridLayout()
        for i, key in enumerate(WEB_LAYERS):
            check = QCheckBox(key)
            check.setChecked(state["layers"].get(key, False))
            grid.addWidget(check, i//4, i%4)
            self.checks[key] = check
        layout.addLayout(grid)
        self.info = QLabel("只应用改动的项目。时间按所选 UTC 偏移输入。")
        self.info.setWordWrap(True)
        layout.addWidget(self.info)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Ok).setText("应用到星图")
        buttons.button(QDialogButtonBox.Cancel).setText("取消")
        buttons.accepted.connect(self.apply)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def apply(self):
        params = {}
        place = self.city.text().strip().replace("，", ",")
        if place:
            try:
                params["coordinates"] = [float(v) for v in place.split(",")]
            except ValueError:
                params["city"] = place
        if self.target.text().strip():
            params["target"] = self.target.text().strip()
        elif self.heading.currentIndex():
            params["heading"] = self.heading.currentText()
        if self.fov.value() != round(self.initial["fov"], 2):
            params["fov"] = self.fov.value()
        mode = self.clock.currentIndex()
        if mode == 1:
            stamp = datetime.fromisoformat(self.date.dateTime().toString("yyyy-MM-ddTHH:mm:ss"))
            params["moment"] = stamp.replace(tzinfo=timezone(timedelta(minutes=self.offset.currentData()))).isoformat()
        elif mode == 2:
            params["moment"] = "now"
        elif mode in (3, 4):
            params["running"] = mode == 4
        changes = {key: box.isChecked() for key, box in self.checks.items()
                   if self.initial["layers"].get(key) != box.isChecked()}
        if changes:
            params["layers"] = changes
        if params:
            try:
                args = web_command("view", params)
            except ValueError as exc:
                self.info.setText(str(exc))
                return
            self.parent().request("view", args)
        self.accept()
