# -*- coding: utf-8 -*-
"""snake UI 组件入口"""

def register_ui(registry):
    """注册贪吃蛇插件的 UI 组件

    - 注册 SnakeCard 为浮動卡片（自动创建 /snake 命令）
    """
    from .snake_card import SnakeCard

    registry["ui.slots"](
        "register",
        slot="card:floating",
        entry_id="snake",
        widget_class=SnakeCard,
        container="bottom",
        title="贪吃蛇",
        default_visible=False,
    )
