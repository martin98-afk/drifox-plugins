# -*- coding: utf-8 -*-
"""tetris UI 组件入口"""

def register_ui(registry):
    """注册俄罗斯方块插件的 UI 组件

    - 注册 TetrisCard 为浮動卡片（自动创建 /tetris 命令）
    """
    from .tetris_card import TetrisCard

    registry["ui.slots"](
        "register",
        slot="card:floating",
        entry_id="tetris",
        widget_class=TetrisCard,
        container="bottom",
        title="俄罗斯方块",
        default_visible=False,
    )
