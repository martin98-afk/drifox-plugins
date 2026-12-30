"""打开原版互动星图，按需连接独立桌面版。"""


def register_ui(registry):
    from .web import WebSky

    registry["ui.slots"](
        "register",
        slot="card:floating",
        entry_id="stellarium:sky",
        widget_class=WebSky,
        container="full",
        title="Stellarium · 星图",
        default_visible=False,
        metadata={"full_card": True, "primary_entry": {"kind": "sidebar", "label": "星图"}},
    )


def unload_ui(registry):
    from PyQt5 import sip
    from .web import WEB_PAGES

    for page in list(WEB_PAGES):
        if not sip.isdeleted(page):
            page.shutdown()
