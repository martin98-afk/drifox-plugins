"""在侧边栏注册整页工作区。"""


def register_ui(registry):
    from .page import DrawPage

    registry["ui.slots"](
        "register",
        slot="card:floating",
        entry_id="drawio:web",
        widget_class=DrawPage,
        container="full",
        title="draw.io",
        default_visible=False,
        metadata={"full_card": True, "primary_entry": {"kind": "sidebar", "label": "draw.io"}},
    )


def unload_ui(registry):
    from PyQt5 import sip
    from .page import PAGES

    for page in list(PAGES):
        if not sip.isdeleted(page):
            page.shutdown()
