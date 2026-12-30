# -*- coding: utf-8 -*-
"""在欢迎卡片注册会话统计页，直接返回可渲染的 HTML 与内联 SVG。"""

import sys

from loguru import logger


def register_ui(registry):
    """注册 context-stats 的 UI 组件（欢迎卡片 tab）

    热重载兼容：
    清理 sys.modules 中残留的子模块缓存，确保 Python 重新从 .py 源文件编译。
    """
    # 清理旧子模块缓存（避免热重载时 Python 用旧 sys.modules 缓存）
    prefix = "ui_plugin_context_stats."
    stale = [k for k in sys.modules if k.startswith(prefix)]
    for k in stale:
        del sys.modules[k]

    from .render import render_welcome_tab

    registry["ui.slots"](
        "register",
        slot="welcome:tab",
        entry_id="context-stats",
        label="📊 会话统计",
        render_func=render_welcome_tab,
        priority=0,
    )
    logger.info("[context-stats] 已注册欢迎卡片会话统计页")
