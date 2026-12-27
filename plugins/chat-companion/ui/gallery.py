"""嵌入插件配置详情的角色选择器，其余字段使用宿主的 schema 表单。"""

from PyQt5.QtCore import QSize, Qt, pyqtSignal
from PyQt5.QtGui import QIcon
from PyQt5.QtWidgets import (
    QFileDialog, QGridLayout, QBoxLayout, QLabel, QPushButton, QSizePolicy,
    QToolButton, QVBoxLayout, QWidget,
)

from drifox_zero.sdk import PluginConfigForm

from .activity import PLUGIN, capability
from .appearance import Colors, font_size_css, track_surface, typography
from .characters import BUILTINS, libraries, load_character
from . import pet


class CharacterGallery(QWidget):
    changed = pyqtSignal()

    def __init__(self, parent):
        super().__init__(parent)
        self.value = ""
        self.buttons = {}
        body = QVBoxLayout(self)
        # 允许从宽布局缩到窄布局，再按实际宽度重排列数。
        body.setSizeConstraint(QBoxLayout.SetNoConstraint)
        body.setContentsMargins(0, 6, 0, 12)
        self.header = QBoxLayout(QBoxLayout.LeftToRight)
        self.heading = QLabel("我的智能伙伴")
        self.heading.setObjectName("galleryHeading")
        self.header.addWidget(self.heading, 1)
        bar = QBoxLayout(QBoxLayout.LeftToRight)
        bar.setSpacing(5)
        self.header.addLayout(bar)
        for title, action in (("刷新", self.refresh_library), ("导入", self.browse), ("创建智能伙伴", self.create)):
            button = QPushButton(title)
            button.setObjectName("libraryAction")
            button.setCursor(Qt.PointingHandCursor)
            button.clicked.connect(action)
            bar.addWidget(button)
        body.addLayout(self.header)
        body.setSpacing(8)
        self.grid = QGridLayout()
        self.grid.setSpacing(6)
        self.columns = 3
        body.addLayout(self.grid)
        self.feedback = QLabel()
        self.feedback.setWordWrap(True)
        self.feedback.setTextFormat(Qt.PlainText)
        body.addWidget(self.feedback)
        self.reload()
        track_surface(self)

    def refresh_style(self):
        c = Colors
        self.setStyleSheet(typography() + f"""
            QLabel {{ background: transparent; }}
            QLabel#galleryHeading {{ font-weight: 600; }}
            QPushButton#libraryAction, QToolButton {{
                color: {c.TEXT_PRIMARY}; background-color: {c.CARD_BG_SOLID};
                border: 1px solid {c.BORDER}; border-radius: 9px; padding: 6px 10px;
            }}
            QPushButton#libraryAction {{ {font_size_css(13)} }}
            QPushButton#libraryAction:hover, QToolButton:hover {{
                background-color: {c.HOVER_BG}; border-color: {c.BORDER_ACCENT};
            }}
            QToolButton:checked {{ background-color: {c.SELECTED_BG}; border: 2px solid {c.BORDER_ACCENT}; }}
            QPushButton#libraryAction:focus, QToolButton:focus {{ border-color: {c.BORDER_ACCENT}; }}
        """)
        self.arrange()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.arrange()

    def arrange(self):
        width = self.contentsRect().width()
        actions = self.header.itemAt(1).layout()
        action_width = sum(actions.itemAt(i).sizeHint().width() for i in range(actions.count())) + 10
        actions.setDirection(QBoxLayout.LeftToRight if width >= action_width else QBoxLayout.TopToBottom)
        single_line = self.heading.sizeHint().width() + action_width + 16
        self.header.setDirection(QBoxLayout.LeftToRight if width >= single_line else QBoxLayout.TopToBottom)
        tile = max(90, self.fontMetrics().horizontalAdvance("Null Signal") + 30)
        columns = max(1, min(3, (width + 6) // (tile + 6)))
        if columns != self.columns:
            self.columns = columns
            for i, button in enumerate(self.buttons.values()):
                self.grid.addWidget(button, *divmod(i, columns))

    def reload(self):
        self.feedback.clear()
        self.feedback.hide()
        for button in self.buttons.values():
            self.grid.removeWidget(button)
            button.hide()
            button.deleteLater()
        self.buttons.clear()
        for slug in BUILTINS:
            self.add("" if slug == "null-signal" else "preset:" + slug)
        for root in libraries():
            for manifest in sorted(root.glob("*/pet.json")):
                self.add(str(manifest))
        for path in pet.settings.value("imported_paths", [], type=list):
            self.add(path)
        self.setText(self.value)

    def refresh_library(self):
        self.reload()
        # 刷新也可重新加载同一路径已重画的图集。
        window = pet.current_window()
        if window is not None and window.sprite_path == self.value:
            window.apply_sprite(self.value)

    def add(self, value):
        if value in self.buttons:
            return True
        try:
            title, sheet = load_character(value)
        except (ValueError, OSError, TypeError, KeyError) as exc:
            self.feedback.show()
            self.feedback.setText(f"无法读取伙伴 {value}（{exc}）")
            return False
        button = QToolButton()
        button.setCheckable(True)
        button.setText(title)
        button.setToolTip(value if value and not value.startswith("preset:") else title)
        button.setIcon(QIcon(sheet.copy(0, 0, 192, 208).scaled(
            62, 66, Qt.KeepAspectRatio, Qt.FastTransformation)))
        button.setIconSize(QSize(62, 66))
        button.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
        button.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        button.setCursor(Qt.PointingHandCursor)
        button.clicked.connect(lambda: self.choose(value))
        self.grid.addWidget(button, *divmod(len(self.buttons), self.columns))
        self.buttons[value] = button
        return True

    def text(self):
        return self.value

    def setText(self, value):
        self.value = value
        self.add(value)
        for key, button in self.buttons.items():
            button.setChecked(value == key)

    def choose(self, value):
        self.feedback.clear()
        self.feedback.hide()
        self.setText(value)
        self.changed.emit()

    def browse(self):
        path, _ = QFileDialog.getOpenFileName(self, "选择伙伴清单或透明图集", "",
                                              "桌宠 (pet.json *.png *.webp)")
        if path and self.add(path):
            paths = pet.settings.value("imported_paths", [], type=list)
            if path not in paths:
                pet.settings.setValue("imported_paths", paths + [path])
            self.choose(path)

    def create(self):
        write = capability("input.write")
        if write:
            try:
                write("请使用 create-companion 技能创建一个桌宠。我的设想是：", append=True)
                return
            except RuntimeError:
                pass
        self.feedback.show()
        self.feedback.setText("在聊天中输入「使用 create-companion 技能创建桌宠」，并描述角色外观。")


class CompanionConfigForm(PluginConfigForm):
    def __init__(self, parent=None):
        super().__init__(PLUGIN, parent)

    def _build_field(self, field):
        if field.key != "sprite_path":
            return super()._build_field(field)
        gallery = CharacterGallery(self)
        self._rows[field.key] = gallery
        gallery.changed.connect(lambda: self._on_field_changed(field.key))
        self._layout.addWidget(gallery)
