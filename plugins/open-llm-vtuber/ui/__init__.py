"""侧栏工作页。首次打开时才解析运行支持和当前配置。"""

import weakref

from PyQt5 import sip
from PyQt5.QtWidgets import QVBoxLayout, QWidget

NAME = "open-llm-vtuber"
PAGES = weakref.WeakSet()


def capability(key):
    from drifox_zero.sdk import caps_for

    return caps_for(key, plugin=NAME, surface="ui")


class Page(QWidget):
    def __init__(self, parent=None):
        from drifox_zero.sdk import Colors, PushButton

        super().__init__(parent)
        self.content = None
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        Colors.refresh()
        self.retry = PushButton("请启用「本机应用运行支持」后点此重试", self)
        self.retry.clicked.connect(self.show_card)
        box.addWidget(self.retry)
        PAGES.add(self)

    def show_card(self):
        from . import app

        self.show()
        if self.content is None or sip.isdeleted(self.content) or self.content.closed:
            self.shutdown()
            service = capability("service.local-web-runtime:workspace")
            if not service:
                return
            self.content = service("mount", self, app)
            self.layout().addWidget(self.content)
            self.retry.hide()
        self.content.show_card()

    def refresh_theme(self):
        if self.content is not None and not sip.isdeleted(self.content):
            self.content.refresh_theme()

    def shutdown(self):
        if self.content is not None and not sip.isdeleted(self.content):
            self.content.shutdown()
            self.content.hide()
            self.content.deleteLater()
        self.content = None
        self.retry.show()


def register_ui(registry):
    registry["ui.slots"](
        "register",
        slot="card:floating",
        entry_id=NAME + ":web",
        widget_class=Page,
        container="full",
        title="Open-LLM-VTuber · 虚拟伙伴",
        default_visible=False,
        metadata={"full_card": True, "primary_entry": {"kind": "sidebar", "label": "虚拟伙伴"}},
    )


def unload_ui(registry):
    for page in list(PAGES):
        if not sip.isdeleted(page):
            page.shutdown()

    service = capability("service.local-web-runtime:workspace")
    if service:
        from . import app

        service("release", app)
