"""本地酒馆工作页。注册时不联网、不启动进程。"""


def register_ui(registry):
    from .page import TavernPage

    registry["ui.slots"](
        "register",
        slot="card:floating",
        entry_id="sillytavern:web",
        widget_class=TavernPage,
        container="full",
        title="酒馆 · SillyTavern",
        default_visible=False,
        metadata={"full_card": True, "primary_entry": {"kind": "sidebar", "label": "酒馆"}},
    )


def unload_ui(registry):
    from PyQt5 import sip
    from .page import PAGES

    for page in list(PAGES):
        if not sip.isdeleted(page):
            page.shutdown()
