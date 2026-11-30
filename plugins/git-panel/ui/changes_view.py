"""变更文件的轻量模型/视图：列表与文件树共用交互和状态。"""
import os

from PyQt5.QtCore import QEvent, QPoint, QSettings, QRect, QSize, Qt, pyqtSignal
from PyQt5.QtGui import QColor, QFont, QPainter, QPalette, QStandardItem, QStandardItemModel
from PyQt5.QtWidgets import (
    QAbstractItemView, QApplication, QLabel, QStyle, QStyledItemDelegate, QTreeView,
)

FILE_ROLE = Qt.UserRole + 1
KEY_ROLE = Qt.UserRole + 2
DIR_ROLE = Qt.UserRole + 3  # 目录节点：子文件清单 + 派生状态（文件树模式专用）
SECTION_ROLE = Qt.UserRole + 4  # 分组标题：批量暂存/取消暂存动作
CONFLICTS = {"UU", "AA", "DD", "DU", "UD", "AU", "UA"}
GROUPS = (("conflict", "合并更改"), ("staged", "已暂存的更改"), ("changes", "更改"))


def change_paths(info):
    """取消暂存重命名时同时恢复新旧路径的索引。"""
    if info.get("original_path") and info["status"] == "R":
        return [info["original_path"], info["path"]]
    return [info["path"]]


class _FileDelegate(QStyledItemDelegate):
    def __init__(self, parent=None):
        super().__init__(parent)
        # 主题正文色由卡片注入（delegate 不参与 QSS 继承，取不到 QSS 的 color）
        self._text_color: QColor | None = None

    def set_text_color(self, color):
        self._text_color = QColor(color) if color else None

    def sizeHint(self, option, index):
        return QSize(80, max(22, option.fontMetrics.height() + 3))

    @staticmethod
    def action_rect(rect):
        # 最右侧保留状态字母或数量徽标，动作位于其左侧。
        return QRect(rect.right() - 54, rect.top(), 22, rect.height())

    def paint(self, painter: QPainter, option, index):
        info = index.data(FILE_ROLE)
        directory = index.data(DIR_ROLE) if not info else None
        section = index.data(SECTION_ROLE) if not (info or directory) else None
        opt = self.viewOptions(option)
        opt.text = ""
        style = option.widget.style()
        style.drawControl(QStyle.CE_ItemViewItem, opt, painter, option.widget)
        primary = self._text_color or option.palette.color(QPalette.Text)
        secondary = QColor(primary)
        secondary.setAlphaF(0.72)
        dark = primary.lightness() > 128
        hovered = bool(option.state & QStyle.State_MouseOver)
        rect = option.rect.adjusted(2, 0, -4, 0)
        action_rect = self.action_rect(option.rect)
        text_rect = rect.adjusted(0, 0, -31, 0)
        if hovered:
            text_rect.setRight(action_rect.left() - 3)
        painter.save()
        painter.setFont(option.font)
        painter.setPen(primary)
        action = ""
        if section:
            count = str(section["count"])
            badge = QRect(rect.right() - max(18, option.fontMetrics.horizontalAdvance(count) + 8),
                          rect.center().y() - 8, max(18, option.fontMetrics.horizontalAdvance(count) + 8), 16)
            text_rect.setRight(min(text_rect.right(), badge.left() - 4))
            painter.drawText(text_rect, Qt.AlignVCenter | Qt.AlignLeft, index.data())
            painter.setRenderHint(QPainter.Antialiasing)
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor("#616161" if dark else "#cccccc"))
            painter.drawRoundedRect(badge, 8, 8)
            painter.setPen(QColor("#f8f8f8" if dark else "#3b3b3b"))
            painter.drawText(badge, Qt.AlignCenter, count)
            action = section["action"]
        else:
            payload = info or directory
            if payload:
                name = index.data(Qt.DisplayRole)
                icon = option.widget.file_icon if info else option.widget.folder_icon
                icon.paint(painter, QRect(rect.left(), rect.center().y() - 8, 16, 16))
                text_rect.adjust(21, 0, 0, 0)
                fm = option.fontMetrics
                painter.drawText(text_rect, Qt.AlignVCenter | Qt.AlignLeft,
                                 fm.elidedText(name, Qt.ElideMiddle, max(0, text_rect.width())))
                if info and option.widget.mode == "list":
                    description = os.path.dirname(info["path"])
                    desc_rect = text_rect.adjusted(fm.horizontalAdvance(name) + 6, 0, 0, 0)
                    painter.setPen(secondary)
                    painter.drawText(desc_rect, Qt.AlignVCenter | Qt.AlignLeft,
                                     fm.elidedText(description, Qt.ElideLeft, max(0, desc_rect.width())))
                action = option.widget._action_for(payload)
                if info:
                    status = info["status"]
                    colors = {"M": ("#e2c08d", "#895503"), "D": ("#f48771", "#ad0707"),
                              "A": ("#81b88b", "#587c0c"), "U": ("#73c991", "#007100")}
                    letter = "!" if status in CONFLICTS else "U" if status == "??" else status[:1]
                    pair = colors.get(letter, ("#75beff", "#005fb8"))
                    painter.setPen(QColor(pair[0] if dark else pair[1]))
                    painter.drawText(rect.adjusted(rect.width() - 22, 0, 0, 0), Qt.AlignCenter, letter)
        if hovered and action:
            painter.setPen(primary)
            painter.drawText(action_rect, Qt.AlignCenter, {"stage": "+", "unstage": "−", "conflict": "!"}[action])
        painter.restore()

    @staticmethod
    def viewOptions(option):
        from PyQt5.QtWidgets import QStyleOptionViewItem
        return QStyleOptionViewItem(option)


class _HoverTip(QLabel):
    """文件行悬停气泡。

    不用原生 QToolTip：它的字体与底色被宿主全局接管（QFont(ff, fs) 把像素
    字号当磅值用，字号膨胀一倍），插件侧无法改；这里自绘一个跟随卡片主题的
    顶层提示窗，字号与配色由卡片下发。
    """

    def __init__(self):
        super().__init__(None, Qt.ToolTip | Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)

    def set_theme(self, fg: str, bg: str, border: str, font_family: str = "", font_size: int = 0):
        self.setFont(self._make_font(font_family, font_size))
        # 内边距用 contentsMargins 而不是 QSS padding：padding 要等 polish 后才进 sizeHint，
        # 首次 adjustSize 会算小一号导致文字贴边
        self.setContentsMargins(10, 6, 10, 6)
        self.setStyleSheet(
            f"background-color: {bg}; color: {fg}; border: 1px solid {border}; border-radius: 6px;"
        )

    @staticmethod
    def _make_font(font_family: str, font_size: int) -> QFont:
        # QLabel 装了 QSS 后只管颜色/边框，字体走 setFont；字号按像素给，避免磅值膨胀
        font = QFont(font_family) if font_family else QFont()
        if font_size:
            font.setPixelSize(max(10, int(font_size)))
        return font

    def show_text(self, text: str, global_pos: QPoint):
        self.setText(text)
        # 不用 adjustSize：它对顶层窗口会钳到屏幕的 2/3，长路径会被裁短
        self.setWordWrap(False)
        self.resize(self.sizeHint())
        screen = QApplication.screenAt(global_pos) or QApplication.primaryScreen()
        x, y = global_pos.x() + 14, global_pos.y() + 18
        if screen is not None:
            area = screen.availableGeometry()
            x = min(max(x, area.left() + 4), area.right() - self.width() - 4)
            y = min(max(y, area.top() + 4), area.bottom() - self.height() - 4)
        self.move(x, y)
        self.show()


class ChangesView(QTreeView):
    diff_requested = pyqtSignal(str, bool, str)
    action_requested = pyqtSignal(str, object)
    context_requested = pyqtSignal(object, object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._items = ()
        self._fingerprint = None
        self._mode = "list"
        self._query = ""
        self._press_key = None
        self._settings = QSettings("DriFox", "git-panel")
        self._dir_state = {}
        self._model = QStandardItemModel(self)
        self.setModel(self._model)
        self.file_icon = self.style().standardIcon(QStyle.SP_FileIcon)
        self.folder_icon = self.style().standardIcon(QStyle.SP_DirIcon)
        self.setHeaderHidden(True)
        self.setUniformRowHeights(True)
        self.setAnimated(False)
        self.setIndentation(14)
        self.setMouseTracking(True)
        self.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setTextElideMode(Qt.ElideMiddle)
        self.setItemDelegate(_FileDelegate(self))
        self._delegate = self.itemDelegate()
        self.setContextMenuPolicy(Qt.CustomContextMenu)
        self.customContextMenuRequested.connect(self._context_menu)
        self.expanded.connect(lambda i: self._remember_dir(i, True))
        self.collapsed.connect(lambda i: self._remember_dir(i, False))
        self._sync_selection_palette()
        self._tip = _HoverTip()
        self.destroyed.connect(self._tip.deleteLater)
        self.set_mode(str(self._settings.value("changes_view", "list")))

    def _sync_selection_palette(self):
        """系统高亮色透明化：展开箭头所在的 branch 区会用它刷底色，
        在极淡的选中行上表现为左侧一块系统蓝，与卡片配色冲突。"""
        pal = self.palette()
        pal.setColor(QPalette.Highlight, QColor(0, 0, 0, 0))
        pal.setColor(QPalette.HighlightedText, pal.color(QPalette.Text))
        self.setPalette(pal)

    def set_theme_colors(self, text_color: str, link_color: str = ""):
        """注入主题文字/链接色：delegate 自绘不继承 QSS，需显式下发"""
        self._delegate.set_text_color(text_color)
        pal = self.palette()
        pal.setColor(QPalette.Highlight, QColor(0, 0, 0, 0))
        pal.setColor(QPalette.HighlightedText, QColor(text_color))
        pal.setColor(QPalette.Text, QColor(text_color))
        if link_color:
            pal.setColor(QPalette.Link, QColor(link_color))
        self.setPalette(pal)
        self.viewport().update()

    def set_tooltip_theme(self, fg: str, bg: str, border: str,
                          font_family: str = "", font_size: int = 0):
        """悬停气泡配色与字号：跟随卡片主题，替代被宿主接管的原生 QToolTip"""
        self._tip.set_theme(fg, bg, border, font_family, font_size)

    def hide_tooltip(self):
        self._tip.hide()

    @property
    def mode(self):
        return self._mode

    def set_mode(self, mode):
        mode = "tree" if mode == "tree" else "list"
        if mode == self._mode:
            return
        self._mode = mode
        self.setProperty("changesMode", mode)
        self._settings.setValue("changes_view", mode)
        self._rebuild()

    def set_items(self, items):
        fingerprint = tuple(sorted((i["path"], i["status"], bool(i["staged"]), i.get("original_path", "")) for i in items))
        if fingerprint == self._fingerprint:
            return False
        self._fingerprint = fingerprint
        self._items = tuple(dict(i) for i in items)
        self._rebuild()
        return True

    def set_filter(self, text):
        query = text.strip().casefold()
        if query != self._query:
            self._query = query
            self._rebuild()

    def _all_indexes(self, parent=None):
        from PyQt5.QtCore import QModelIndex
        parent = parent if parent is not None else QModelIndex()
        for row in range(self._model.rowCount(parent)):
            index = self._model.index(row, 0, parent)
            yield index
            yield from self._all_indexes(index)

    def file_indexes(self):
        return [index for index in self._all_indexes() if index.data(FILE_ROLE)]

    def _remember_dir(self, index, expanded):
        key = index.data(KEY_ROLE)
        if key and not index.data(FILE_ROLE):
            self._dir_state[key] = expanded

    def _rebuild(self):
        current_key = self.currentIndex().data(KEY_ROLE)
        selected = {tuple(key) for index in self.selectedIndexes()
                    if index.data(FILE_ROLE) and (key := index.data(KEY_ROLE))}
        scroll = self.verticalScrollBar().value()
        self._model.clear()
        groups = {key: [] for key, _ in GROUPS}
        for info in self._items:
            if self._query not in info["path"].casefold():
                continue
            group = "conflict" if info["status"] in CONFLICTS else "staged" if info["staged"] else "changes"
            groups[group].append(info)
        for group, title in GROUPS:
            files = groups[group]
            if not files:
                continue
            root = QStandardItem(title)
            root.setData(group, KEY_ROLE)
            root.setData({
                "group": group,
                "count": len(files),
                "staged": group == "staged",
                "status": "M",
                "action": "unstage" if group == "staged" else "stage" if group == "changes" else "",
            }, SECTION_ROLE)
            root.setToolTip(f"{title} · {len(files)} 个文件")
            font = root.font()
            font.setBold(True)
            root.setFont(font)
            self._model.appendRow(root)
            directories = {"": root}
            dir_payloads = {}
            for info in sorted(files, key=lambda f: f["path"].casefold()):
                parent = root
                parts = info["path"].split("/")
                if self._mode == "tree":
                    path = ""
                    for part in parts[:-1]:
                        path = f"{path}/{part}" if path else part
                        if path not in directories:
                            item = QStandardItem(part)
                            item.setData(f"{group}/{path}/", KEY_ROLE)
                            parent.appendRow(item)
                            directories[path] = item
                        # 目录节点聚合子文件：支持整目录暂存/取消暂存
                        dir_info = dir_payloads.setdefault(path, {
                            "path": path, "files": [], "staged": True,
                            "status": "M", "isDir": True,
                        })
                        dir_info["files"].extend(change_paths(info))
                        dir_info["staged"] = dir_info["staged"] and info["staged"]
                        if info["status"] in CONFLICTS:
                            dir_info["status"] = "UU"  # 含冲突子文件：动作降级为冲突菜单
                        parent = directories[path]
                item = QStandardItem(parts[-1])
                item.setToolTip(f"{info['path']}\n{'已暂存' if info['staged'] else '工作区'} · {info['status']}")
                item.setData(info, FILE_ROLE)
                item.setData((group, info["path"]), KEY_ROLE)
                parent.appendRow(item)
            for path, payload in dir_payloads.items():
                directories[path].setData(payload, DIR_ROLE)
        self.setProperty("changesMode", self._mode)
        for index in self._all_indexes():
            key = index.data(KEY_ROLE)
            if not index.data(FILE_ROLE):
                self.setExpanded(index, self._dir_state.get(key, True))
            if key == current_key:
                self.selectionModel().setCurrentIndex(index, self.selectionModel().NoUpdate)
            if index.data(FILE_ROLE) and tuple(key) in selected:
                self.selectionModel().select(index, self.selectionModel().Select)
        self.verticalScrollBar().setValue(scroll)

    def _open(self, info):
        self.diff_requested.emit(info["path"], info["staged"], info["status"])

    def viewportEvent(self, event):
        """接管文件行 tooltip：原生 QToolTip 字号/底色不受插件控制，改用自绘气泡"""
        kind = event.type()
        if kind == QEvent.ToolTip:
            index = self.indexAt(event.pos())
            tip = index.data(Qt.ToolTipRole) if index.isValid() else ""
            if tip:
                self._tip.show_text(str(tip), event.globalPos())
            else:
                self._tip.hide()
            return True
        if kind in (QEvent.Leave, QEvent.MouseButtonPress, QEvent.Wheel, QEvent.Hide):
            self._tip.hide()
        return super().viewportEvent(event)

    def mouseMoveEvent(self, event):
        # 悬停到另一行时旧气泡内容已过期：先收起，等 Qt 重新派发 ToolTip
        if self._tip.isVisible():
            index = self.indexAt(event.pos())
            tip = index.data(Qt.ToolTipRole) if index.isValid() else ""
            if str(tip or "") != self._tip.text():
                self._tip.hide()
        super().mouseMoveEvent(event)

    def _batch(self, index):
        """单行、分组、目录与同类多选共用同一组索引操作。"""
        if section := index.data(SECTION_ROLE):
            paths = [path for child in self._all_indexes(index)
                     if (item := child.data(FILE_ROLE)) for path in change_paths(item)]
            return section["action"], {"files": paths}
        payload = index.data(FILE_ROLE) or index.data(DIR_ROLE)
        if not payload:
            return "", {}
        action = self._action_for(payload)
        if index.data(FILE_ROLE) and action in ("stage", "unstage"):
            selected = [item for row in self.selectedIndexes()
                        if (item := row.data(FILE_ROLE)) and self._action_for(item) == action]
            if len(selected) > 1 and self.selectionModel().isSelected(index):
                return action, {"files": [path for item in selected for path in change_paths(item)]}
        return action, payload

    def mousePressEvent(self, event):
        index = self.indexAt(event.pos())
        self._press_key = index.data(KEY_ROLE)
        if (event.button() == Qt.LeftButton and self.selectionModel().isSelected(index)
                and self._delegate.action_rect(self.visualRect(index)).contains(event.pos())):
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        index = self.indexAt(event.pos())
        super().mouseReleaseEvent(event)
        if event.button() != Qt.LeftButton or not index.isValid() or index.data(KEY_ROLE) != self._press_key:
            return
        rect = self.visualRect(index)
        if self._delegate.action_rect(rect).contains(event.pos()):
            action, payload = self._batch(index)
            if action:
                self.action_requested.emit(action, payload)
        elif index.data(FILE_ROLE) and event.modifiers() == Qt.NoModifier:
            self._open(index.data(FILE_ROLE))
        elif index.data(SECTION_ROLE) and rect.contains(event.pos()):
            self.setExpanded(index, not self.isExpanded(index))

    def keyPressEvent(self, event):
        info = self.currentIndex().data(FILE_ROLE)
        if event.key() in (Qt.Key_Return, Qt.Key_Enter) and info:
            self._open(info)
            event.accept()
            return
        if info and event.key() == Qt.Key_Space:
            # 焦点留在列表，方向键可继续移动到下一项。
            action, payload = self._batch(self.currentIndex())
            self.action_requested.emit(action, payload)
            event.accept()
            return
        if info and not info["staged"] and info["status"] not in CONFLICTS and event.key() in (Qt.Key_Delete, Qt.Key_Backspace):
            # 删除键表示放弃工作区修改。确认弹窗和 checkout/clean 选择由卡片处理。
            self.action_requested.emit("discard", info)
            event.accept()
            return
        super().keyPressEvent(event)

    @staticmethod
    def _action_for(payload) -> str:
        if payload["status"] in CONFLICTS:
            return "" if payload.get("isDir") else "conflict"
        return "unstage" if payload["staged"] else "stage"

    def _context_menu(self, pos):
        index = self.indexAt(pos)
        action, payload = self._batch(index)
        if "files" in payload and action:
            self.context_requested.emit({"batch_action": action, "files": payload["files"]},
                                        self.viewport().mapToGlobal(pos))
        elif info := index.data(FILE_ROLE):
            self.context_requested.emit(info, self.viewport().mapToGlobal(pos))
