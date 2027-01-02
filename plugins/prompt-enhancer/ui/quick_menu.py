"""Compact, theme-aware context menu for the composer button."""
from PyQt5.QtCore import QPoint, QRect, QRectF, Qt
from PyQt5.QtGui import QCursor, QFont, QGuiApplication, QPainter, QPalette
from PyQt5.QtWidgets import QMenu


class QuickMenu(QMenu):
    _undo_hint = "可撤销"

    def __init__(self):
        super().__init__()
        self.setWindowFlag(Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        # QMenu still owns sizing, hit testing, focus, keyboard navigation and dismissal.
        self.setStyleSheet("""
            QMenu { padding: 5px; border: 1px solid transparent; }
            QMenu::item { padding: 6px 9px; }
            QMenu::separator { height: 7px; }
        """)
        palette = self.palette()
        self._surface = palette.color(QPalette.Window)
        self._border = palette.color(QPalette.Mid)
        self._text = palette.color(QPalette.WindowText)
        self._muted = palette.color(QPalette.PlaceholderText)
        self._selected = palette.color(QPalette.Highlight)
        self._selected.setAlpha(45)
        try:
            from drifox_zero.sdk import Colors, qcolor_from_token
        except ImportError:
            pass
        else:
            self._surface = qcolor_from_token(Colors.CARD_BG_SOLID)
            self._border = qcolor_from_token(Colors.BORDER)
            self._text = qcolor_from_token(Colors.TEXT_PRIMARY)
            self._muted = qcolor_from_token(Colors.TEXT_SECONDARY)
            self._selected = qcolor_from_token(Colors.SELECTED_BG)
        self._surface.setAlpha(255)

        self.replace = self.addAction(f"优化并替换\t{self._undo_hint}")
        self.append = self.addAction("优化并追加到末尾")
        self.addSeparator()
        self.workshop = self.addAction("打开提示词工坊")
        self.settings = self.addAction("工坊设置…")

        self._hint_font = QFont(self.font())
        if self._hint_font.pixelSize() > 0:
            self._hint_font.setPixelSize(max(1, round(self._hint_font.pixelSize() * .82)))
        else:
            self._hint_font.setPointSizeF(max(1, self._hint_font.pointSizeF() * .82))
        self.setMinimumWidth(max(216, self.sizeHint().width() + 8))

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing)
        painter.setPen(self._border)
        painter.setBrush(self._surface)
        painter.drawRoundedRect(QRectF(self.rect()).adjusted(.5, .5, -.5, -.5), 11, 11)
        for action in self.actions():
            row = self.actionGeometry(action)
            if action.isSeparator():
                painter.setPen(self._border)
                painter.drawLine(row.left() + 5, row.center().y(), row.right() - 5, row.center().y())
                continue
            if action is self.activeAction():
                painter.setPen(Qt.NoPen)
                painter.setBrush(self._selected)
                painter.drawRoundedRect(QRectF(row), 6, 6)
            content = row.adjusted(9, 0, -9, 0)
            label, _, hint = action.text().partition("\t")
            painter.setFont(self.font())
            painter.setPen(self._text)
            painter.drawText(content, Qt.AlignLeft | Qt.AlignVCenter, label)
            if hint:
                painter.setFont(self._hint_font)
                painter.setPen(self._muted)
                painter.drawText(content, Qt.AlignRight | Qt.AlignVCenter, hint)
        painter.end()

    def popup_position(self, anchor, cursor):
        width, height = self.width(), self.height()
        if anchor is not None:
            bottom = anchor.bottom() + 1
            x, y = anchor.right() + 1 - width, anchor.top() - height - 6
            screen_point = anchor.center()
        else:
            x, y = cursor.x(), cursor.y()
            bottom = cursor.y()
            screen_point = cursor
        screen = QGuiApplication.screenAt(screen_point) or QGuiApplication.primaryScreen()
        if screen is None:
            return QPoint(x, y)
        bounds = screen.availableGeometry()
        if anchor is not None and y < bounds.top():
            y = bottom + 6
        return QPoint(
            max(bounds.left(), min(x, bounds.right() + 1 - width)),
            max(bounds.top(), min(y, bounds.bottom() + 1 - height)),
        )


def make_quick_menu(context):
    rect = context.get("anchor_rect")
    anchor = QRect(*rect) if rect else None
    menu = QuickMenu()
    menu.adjustSize()
    return menu, menu.popup_position(anchor, QCursor.pos())
