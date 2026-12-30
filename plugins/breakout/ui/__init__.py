# -*- coding: utf-8 -*-
"""breakout UI 组件入口"""

def register_ui(registry):
    """注册打砖块插件的 UI 组件

    - 注册 BreakoutCard 为浮动卡片（自动创建 /breakout 命令）
    """
    from .breakout_card import BreakoutCard

    registry["ui.slots"](
        "register",
        slot="card:floating",
        entry_id="breakout",
        widget_class=BreakoutCard,
        container="bottom",
        title="打砖块",
        default_visible=False,
    )
