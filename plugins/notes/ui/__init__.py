# -*- coding: utf-8 -*-
"""notes UI 入口。"""
import sys

from loguru import logger

PLUGIN_NAME = "notes"
CARD_ID = "notes"


def register_ui(registry):
    prefix = f"ui_plugin_{PLUGIN_NAME.replace('-', '_')}."
    for key in [k for k in sys.modules if k.startswith(prefix)]:
        del sys.modules[key]

    from .card import OriginalNoteCard

    registry["ui.slots"](
        "register",
        slot="card:floating",
        entry_id=CARD_ID,
        widget_class=OriginalNoteCard,
        container="right",
        title="笔记",
        default_visible=False,
        metadata={
            "sidebar_group": "custom",
            "icon_svg": """<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">
  <path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20"/>
  <path d="M6.5 2H20v20H6.5A2.5 2.5 0 0 1 4 19.5v-15A2.5 2.5 0 0 1 6.5 2z"/>
</svg>""",
        },
    )
    logger.info(f"[{PLUGIN_NAME}] UI registered")
