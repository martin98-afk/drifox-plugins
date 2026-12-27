# -*- coding: utf-8 -*-
"""twin-chat UI 组件入口

注册右侧工作台常驻页「侧边聊天」（register_workbench_tab 自动派生 /twin-chat 命令）：
- 工作台常驻 tab：切到本页即显示第二对话窗口实例，切走保留会话状态
- 旧宿主无 register_workbench_tab 时降级为右侧浮动卡（default_visible=True 常驻）

热重载语义（与 UIPluginRegistry.load_plugin 调用约定一致）：
1. 清理 sys.modules 中残留的 ui_plugin_twin_chat.* 子模块缓存
2. 注册工作台页（失败降级浮动卡）
"""

import sys

from loguru import logger

def register_ui(registry):
    """注册 twin-chat 插件的 UI 组件（右侧工作台常驻页）"""
    # 1) 清理旧子模块缓存，避免热重载后 Python 复用旧 .pyc
    prefix = "ui_plugin_twin_chat."
    stale = [k for k in sys.modules if k.startswith(prefix)]
    for k in stale:
        del sys.modules[k]

    from .twin_card import TwinChatCard

    # 2) 右侧工作台常驻页：page_id 即命令名 /twin-chat
    try:
        registry.register_workbench_tab(
            plugin_name="twin-chat",
            page_id="twin-chat",
            label="侧边聊天",
            widget_class=TwinChatCard,
            metadata={"order_hint": 25},
        )
        logger.info("[twin-chat] UI registered: workbench tab twin-chat")
        return
    except Exception as e:  # noqa: BLE001 — 旧宿主无工作台扩展点，降级浮动卡
        logger.warning(f"[twin-chat] 工作台页注册失败，降级右侧浮动卡: {e}")

    registry.register_floating_card(
        plugin_name="twin-chat",
        card_id="twin-chat",
        widget_class=TwinChatCard,
        container="right",
        title="侧边聊天",
        default_visible=True,
    )
    logger.info("[twin-chat] UI registered: floating card fallback")

def unload_ui(registry):
    """插件卸载/热重载回调（释放全部内嵌的第二对话窗口）"""
    try:
        from .twin_card import TwinChatCard

        for card in list(TwinChatCard._instances):
            try:
                card.cleanup()
            except Exception:  # noqa: BLE001 — 单个实例已销毁不影响其余
                pass
    except Exception:
        pass
