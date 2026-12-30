# -*- coding: utf-8 -*-
"""Solitaire（接龙）UI 组件入口"""

def register_ui(registry):
    """注册接龙插件的 UI 组件

    - 注册 SolitaireCard 为浮动卡片（自动创建 /solitaire 命令）
    """
    from .solitaire_card import SolitaireCard

    registry["ui.slots"](
        "register",
        slot="card:floating",
        entry_id="solitaire",
        widget_class=SolitaireCard,
        container="bottom",
        title="接龙 Solitaire",
        default_visible=False,
    )
