# -*- coding: utf-8 -*-
"""live2d-mascot UI 入口 —— 桌面看板（独立悬浮窗）

宿主欢迎卡片的 WebView 没有 WebGL（实测 getContext('webgl') 为 null），
Live2D 的网页渲染方案在卡片里跑不起来，因此看板走 Qt 原生 OpenGL
（见 ui/pet.py），只注册一个控制页窗口，不往欢迎卡片注入任何内容。
"""

import sys

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import (
    QCheckBox,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from . import pet


class MascotPanel(QWidget):
    """看板控制页：选模型、召唤、收起"""

    def __init__(self, parent=None):
        # 宿主实例化内容页时会传 parent，签名必须带默认值
        super().__init__(parent)
        self._provider = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(8)

        title = QLabel("Live2D 看板")
        title.setStyleSheet("font-size:15px;font-weight:600")
        layout.addWidget(title)

        hint = QLabel(
            "看板是独立悬浮窗：真 60fps 形变，鼠标移过去视线跟随，"
            "左键拖动窗口，单击换表情，右键菜单可收起。"
        )
        hint.setWordWrap(True)
        hint.setStyleSheet("color:palette(window-text);font-size:12px")
        layout.addWidget(hint)

        row = QHBoxLayout()
        row.addWidget(QLabel("模型"))
        self._combo = QComboBox()
        self._combo.setMinimumContentsLength(8)
        row.addWidget(self._combo, 1)
        refresh = QPushButton("刷新模型")
        refresh.clicked.connect(self._refresh_models)
        row.addWidget(refresh)
        layout.addLayout(row)
        self._status = QLabel()
        self._status.setTextFormat(Qt.PlainText)
        self._status.setWordWrap(True)
        self._status.setTextInteractionFlags(Qt.TextSelectableByMouse)
        layout.addWidget(self._status)

        self._through_box = QCheckBox("鼠标穿透（点它等于点底下窗口）")
        self._through_box.toggled.connect(self._on_through)
        layout.addWidget(self._through_box)
        self._top_box = QCheckBox("窗口置顶")
        self._top_box.setChecked(str(pet._settings().value("pet/on_top", "true")).lower() in ("true", "1"))
        self._top_box.toggled.connect(self._on_top)
        layout.addWidget(self._top_box)

        btns = QHBoxLayout()
        self._summon_btn = QPushButton("召唤看板")
        self._summon_btn.clicked.connect(self._on_summon)
        btns.addWidget(self._summon_btn)
        self._dismiss_btn = QPushButton("收起看板")
        self._dismiss_btn.clicked.connect(self._dismiss)
        btns.addWidget(self._dismiss_btn)
        self._summon_btn.setObjectName("launch")
        for button in (self._summon_btn, self._dismiss_btn, refresh):
            button.setCursor(Qt.PointingHandCursor)
            button.setStyleSheet("""
                QPushButton { background: #E2E9F1; color: #294462; border-radius: 7px;
                    font-size: 13px; font-weight: bold; padding: 7px 12px; }
                QPushButton#launch { background: #195B97; color: white; }
                QPushButton:hover, QPushButton#launch:hover { background: #184C78; color: white; }
                QPushButton:disabled, QPushButton#launch:disabled { background: #E2E5E9; color: #676D74; }
            """)
        btns.addStretch(1)
        layout.addLayout(btns)
        layout.addStretch(1)

        self._refresh_models()

    def _refresh_models(self):
        selected = self._combo.currentText() or str(pet._settings().value("pet/model", ""))
        names = pet.list_models()
        self._combo.clear()
        self._combo.addItems(names)
        if selected in names:
            self._combo.setCurrentText(selected)
        self._summon_btn.setEnabled(bool(names))
        self._update_status()

    def _dismiss(self):
        pet.dismiss()
        self._update_status()

    def _feedback(self, message, error=False):
        ink, bg = ("#8A2434", "#FFE6E9") if error else ("#214C70", "#DEEFFB")
        self._status.setStyleSheet(
            f"color:{ink}; background:{bg}; border-radius:7px; padding:7px; font-size:12px;"
        )
        self._status.setText(message)

    def _update_status(self):
        visible = [win for win in pet._windows if win.isVisible()]
        self._dismiss_btn.setEnabled(bool(visible))
        if not self._combo.count():
            self._feedback("请放入 web/model/<名字>/<名字>.model3.json，再点「刷新模型」。")
        elif visible:
            self._feedback("当前显示 " + "、".join(win._model_name for win in visible))
        else:
            self._feedback(f"共 {self._combo.count()} 个模型，选择后点「召唤看板」。")

    def set_context_provider(self, provider):
        self._provider = provider

    def show_card(self):
        self._refresh_models()
        visible = [win for win in pet._windows if win.isVisible()]
        if visible:
            win = visible[-1]
            for box, value in ((self._through_box, win._click_through()),
                               (self._top_box, bool(win.flags() & Qt.WindowStaysOnTopHint))):
                blocked = box.blockSignals(True)
                box.setChecked(value)
                box.blockSignals(blocked)

    def refresh_theme(self):
        pass

    def _on_summon(self):
        try:
            win = pet.summon(self._combo.currentText() or "")
        except Exception as exc:  # OpenGL/live2d 初始化失败要让用户看见，不能静默
            import traceback
            traceback.print_exc()
            detail = " ".join(str(exc).split())[:72] or "请检查模型文件"
            self._feedback(f"看板启动失败 · {detail}", error=True)
            return
        if win is None:
            self._summon_btn.setEnabled(False)
            self._feedback("没有可用模型，请检查 web/model 后刷新。", error=True)
            return
        win.set_click_through(self._through_box.isChecked())
        win.set_on_top(self._top_box.isChecked())
        self._update_status()

    def _on_through(self, checked):
        for win in pet._windows:
            if win.isVisible():
                win.set_click_through(checked)

    def _on_top(self, checked):
        for win in pet._windows:
            if win.isVisible():
                win.set_on_top(checked)


def register_ui(registry):
    """注册看板：控制页窗口 + 欢迎卡片说明 tab"""
    prefix = "ui_plugin_live2d_mascot."
    for key in [k for k in sys.modules if k.startswith(prefix)]:
        del sys.modules[key]

    registry["ui.slots"](
        "register",
        slot="window",
        entry_id="live2d-mascot:panel",
        widget_class=MascotPanel,
        title="看板",
        width=460,
        height=300,
        min_width=380,
        min_height=240,
    )
