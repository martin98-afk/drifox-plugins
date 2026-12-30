# -*- coding: utf-8 -*-
"""2048 UI 组件入口"""

def register_ui(registry):
    """注册 2048 插件的 UI 组件

    - 注册 Game2048Card 为浮動卡片（自动创建 /game2048 命令）
    """
    from .game2048_card import Game2048Card

    registry["ui.slots"](
        "register",
        slot="card:floating",
        entry_id="game2048",
        widget_class=Game2048Card,
        container="bottom",
        title="2048",
        default_visible=False,
    )
