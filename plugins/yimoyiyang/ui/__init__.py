# -*- coding: utf-8 -*-
"""yimoyiyang UI 组件入口：右侧工作台页。"""

import sys

from loguru import logger

PLUGIN_NAME = "yimoyiyang"
PAGE_ID = "yimoyiyang"


def register_ui(registry) -> None:
    """注册右侧工作台页「亿模亿样」（联动命令 /yimoyiyang）。"""
    prefix = f"ui_plugin_{PLUGIN_NAME.replace('-', '_')}."
    for key in [k for k in sys.modules if k.startswith(prefix)]:
        del sys.modules[key]

    from .page import YimoyiyangPage

    registry["ui.slots"](
        "register",
        slot="workbench:page",
        entry_id=PAGE_ID,
        label="亿模亿样",
        widget_class=YimoyiyangPage,
        priority=10,
        metadata={"order_hint": 40},
    )
    logger.info("[yimoyiyang] 已注册右侧工作台页")
