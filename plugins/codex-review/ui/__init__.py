"""侧栏「代码审查」与 /codex-review 共用一个全页视图。"""

from pathlib import Path

PAGE = "codex-review"


def register_ui(registry):
    from .page import ReviewPage

    root = Path(__file__).resolve().parents[1]
    light, dark = str(root / "icon.svg"), str(root / "icon_dark.svg")
    registry["ui.slots"](
        "register",
        slot="card:floating",
        entry_id=PAGE,
        widget_class=ReviewPage,
        container="full",
        title="代码审查",
        default_visible=False,
        metadata={
            "icon_light": light,
            "icon_dark": dark,
            "full_card": True,
            "primary_entry": {"kind": "sidebar", "label": "代码审查", "icon_path": dark, "priority": 20},
        },
    )


def unload_ui(registry):
    for page in registry.floating_card_instances(PAGE):
        if page is not None:
            page.shutdown()
