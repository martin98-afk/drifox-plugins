"""在侧边栏注册整页工作区。"""


def register_ui(registry):
    from .page import SpacesPage

    registry["ui.slots"](
        "register",
        slot="card:floating",
        entry_id="gradio-spaces:web",
        widget_class=SpacesPage,
        container="full",
        title="Gradio Spaces",
        default_visible=False,
        metadata={"full_card": True, "primary_entry": {"kind": "sidebar", "label": "Gradio Spaces"}},
    )


def unload_ui(registry):
    from PyQt5 import sip
    from .page import PAGES

    for page in list(PAGES):
        if not sip.isdeleted(page):
            page.shutdown()
