# -*- coding: utf-8 -*-
"""memory-match UI 组件入口"""

def register_ui(registry):
    """注册记忆翻牌插件的 UI 组件

    - 注册 MemoryMatchCard 为浮动卡片（自动创建 /memory-match 命令）
    """
    from .memory_card import MemoryMatchCard

    registry["ui.slots"](
        "register",
        slot="card:floating",
        entry_id="memory-match",
        widget_class=MemoryMatchCard,
        container="bottom",
        title="记忆翻牌",
        default_visible=False,
    )
