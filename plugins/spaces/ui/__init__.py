"""在 DriFox 侧栏注册资料空间。"""

from pathlib import Path


def register_ui(registry):
    from .page import SpacePage

    icon = (Path(__file__).resolve().parents[1] / "icon.svg").read_text(
        encoding="utf-8"
    )
    registry["ui.slots"](
        "register",
        slot="card:floating",
        entry_id="spaces:home",
        widget_class=SpacePage,
        container="full",
        title="资料空间",
        default_visible=False,
        metadata={
            "icon_svg": icon.replace("#747474", "currentColor"),
            "full_card": True,
            "primary_entry": {"kind": "sidebar", "label": "资料空间"},
        },
    )


def unload_ui(registry):
    from PyQt5 import sip
    from .page import PAGES

    for page in list(PAGES):
        if not sip.isdeleted(page):
            page.shutdown()
