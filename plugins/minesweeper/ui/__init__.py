# -*- coding: utf-8 -*-
"""minesweeper UI 组件入口"""

def register_ui(registry):
    """注册扫雷插件的 UI 组件

    - 注册 MinesweeperCard 为浮動卡片（自动创建 /minesweeper 命令）
    """
    from .minesweeper_card import MinesweeperCard

    registry["ui.slots"](
        "register",
        slot="card:floating",
        entry_id="minesweeper",
        widget_class=MinesweeperCard,
        container="bottom",
        title="💣 扫雷",
        default_visible=False,
    )
