"""把会议页的导航列挂入宿主侧栏，共用选中会议、搜索和拖放操作。"""

from PyQt5 import sip
from PyQt5.QtWidgets import QVBoxLayout, QWidget


class MeetingNotesSidebarList(QWidget):
    def __init__(self, parent, get_card):
        super().__init__(parent)
        self._get_card = get_card
        self._card = None
        self._compact = False
        QVBoxLayout(self).setContentsMargins(0, 0, 0, 0)

    def refresh_data(self):
        if self.isVisible():
            self._card = self._get_card()
            if self._card is not None:
                self._card.place_list(self, self._compact)

    def refresh_style(self):
        if self._card is not None and not sip.isdeleted(self._card):
            self._card.apply_theme()

    def set_compact(self, compact):
        self._compact = compact
        if self._card is not None and not sip.isdeleted(self._card):
            self._card.place_list(self, compact)

    def showEvent(self, event):
        super().showEvent(event)
        self.refresh_data()

    def hideEvent(self, event):
        if self._card is not None and not sip.isdeleted(self._card):
            self._card.place_list(None)
        self._card = None
        super().hideEvent(event)
