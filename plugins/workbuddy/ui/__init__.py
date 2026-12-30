# -*- coding: utf-8 -*-
"""workbuddy UI 组件入口

注册浮动卡片「产物」与 /artifacts 命令：
- /artifacts  打开/聚焦产物面板（自动刷新）

热重载语义（与 UIPluginRegistry.load_plugin 调用约定一致）：
1. 清理 sys.modules 中残留的 ui_plugin_workbuddy.* 子模块缓存
2. 注册浮动卡片（自动注册 /artifacts 命令）
3. 注册 _state 监听者：新 artifact 写入时仅刷新所属项目当前可见的产物卡
4. 通过 FunctionCommandHandlers 覆盖默认 handler，绑定卡片实例

错误隔离：单步异常不影响其余步骤（面板注册失败不阻塞其他 UI 组件加载）
"""
import sys
from pathlib import Path

# 注入插件根到 sys.path 以便 ui 子模块跨模块导入 _state
_PLUGIN_ROOT = str(Path(__file__).resolve().parent.parent)
if _PLUGIN_ROOT not in sys.path:
    sys.path.insert(0, _PLUGIN_ROOT)

from loguru import logger
from PyQt5.QtCore import QObject, pyqtSignal, pyqtSlot, Qt  # noqa: E402

# 模块级 state 监听者句柄（热重载时调用 unregister_listener 清理）
_UNREGISTER_LISTENER = None
# 模块级主线程桥接器（后台线程的 state listener 经它触发卡片刷新）
_POPUP_BRIDGE = None


class _PopupBridge(QObject):
    """主线程桥接器：后台线程的 state listener 经它安全地触发卡片刷新。"""

    _requested = pyqtSignal(str, str)

    def __init__(self, registry):
        super().__init__()
        self._registry = registry
        self._requested.connect(self._do_popup, Qt.QueuedConnection)
        # 线程归属加固：插件热重载链路可能在后台线程执行 register_ui，
        # 若 bridge 在非主线程构造，其 QueuedConnection 槽会投递到无事件
        # 循环的后台线程 → 永不执行（自动刷新静默失败的根因之一）。
        # 构造后迁移到主线程，保证槽在主线程事件循环中执行。
        try:
            from PyQt5.QtWidgets import QApplication

            app = QApplication.instance()
            if app is not None and self.thread() is not app.thread():
                self.moveToThread(app.thread())
        except Exception:
            pass

    @pyqtSlot(str, str)
    def _do_popup(self, workdir, target):
        from .artifact_panel import ArtifactPanelCard
        import _state

        if _POPUP_BRIDGE is not self:
            return
        for card in tuple(ArtifactPanelCard._instances):
            try:
                if not card.isVisible() or _state._norm(card._resolve_workdir()) != _state._norm(workdir):
                    continue
                card.request_focus(target)
                card.refresh()
            except RuntimeError:
                continue  # 销毁与队列回调交错，丢弃过期结果


def register_ui(registry):
    """注册 workbuddy 插件的 UI 组件（浮动卡片 + function 命令）"""
    global _UNREGISTER_LISTENER, _POPUP_BRIDGE

    # 1) 清理旧子模块缓存，避免热重载后 Python 复用旧 .pyc
    prefix = "ui_plugin_workbuddy."
    stale = [k for k in sys.modules if k.startswith(prefix)]
    for k in stale:
        del sys.modules[k]

    # 2) 卸载旧 listener（热重载路径）
    if _UNREGISTER_LISTENER is not None:
        try:
            _UNREGISTER_LISTENER()
        except Exception:
            pass
        _UNREGISTER_LISTENER = None

    try:
        from .artifact_panel import ArtifactPanelCard
        from drifox_zero.sdk import FunctionCommandHandlers
        import _state
    except Exception:
        logger.exception("[workbuddy] UI 模块导入失败")
        return

    # 3) 注册浮动卡片（自动注册 /artifacts 命令）
    try:
        registry["ui.slots"](
            "register",
            slot="card:floating",
            entry_id="artifacts",
            widget_class=ArtifactPanelCard,
            container="right",
            title="产物",
            default_visible=False,
        )
    except Exception:
        logger.exception("[workbuddy] 浮动卡片注册失败")
        return

    # 创建主线程桥接器，供 state listener 跨线程安全地刷新卡片
    _POPUP_BRIDGE = _PopupBridge(registry)

    # 4) 后台仅投递路径，不访问 Qt 控件，不唤起已隐藏的卡片。
    def _on_state_change(workdir: str, entry: dict) -> None:
        items = (entry or {}).get("items") or []
        bridge = _POPUP_BRIDGE
        if items and bridge is not None:
            target = items[-1].get("absolute") or items[-1].get("path", "")
            bridge._requested.emit(str(workdir), str(target))

    _UNREGISTER_LISTENER = _state.register_listener(_on_state_change)

    # 5) 覆盖默认 handler，绑定类级单例引用
    FunctionCommandHandlers.register("artifacts", _handle_artifacts_command)
    logger.info("[workbuddy] UI components registered")


def _handle_artifacts_command(args: str = "", owner=None):
    """/artifacts 命令 handler：刷新并显示产物面板"""
    try:
        bridge = _POPUP_BRIDGE
        if bridge is None:
            return False
        registry = bridge._registry
        registry.reveal_floating_card("artifacts", main_widget=owner)
        card = registry.get_floating_card_widget("artifacts", main_widget=owner)
        if card is None:
            return False
        card.refresh()
        return True
    except Exception:
        logger.exception("[workbuddy] /artifacts 命令失败")
        return False


def unload_ui(registry):
    """插件卸载/热重载回调（释放模块级状态）"""
    global _UNREGISTER_LISTENER, _POPUP_BRIDGE
    _POPUP_BRIDGE = None
    if _UNREGISTER_LISTENER is not None:
        try:
            _UNREGISTER_LISTENER()
        except Exception:
            pass
        _UNREGISTER_LISTENER = None
    try:
        from .artifact_panel import cleanup
        cleanup()
    except Exception:
        pass
