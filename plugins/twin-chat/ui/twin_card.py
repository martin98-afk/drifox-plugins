# -*- coding: utf-8 -*-
"""twin-chat 工作台页 — 内嵌第二对话窗口实例

复用主程序 OpenAIChatToolWindow（复制模式 source_window）：
- 继承当前活跃窗口的项目上下文 / 模型选择
- 独立 backend + SessionManager → 与主对话并行生成，互不阻塞
- 工作台常驻页（page_id="twin-chat"）：切走只隐藏，会话状态保留

复刻链路参照 app/main_widget.py `_duplicate_window`（branch=False 路径），
但不进 TabManagerWindow 标签列表，改为嵌入工作台页容器。

注册形态：
- 宿主支持 register_workbench_tab → 右侧工作台常驻 tab（主形态）
- 旧宿主 → register_floating_card(container="right", default_visible=True)（降级）
同一 widget_class 两处复用：构造签名 (parent, context) 兼容工作台页注入。
"""

from loguru import logger
from PyQt5.QtCore import pyqtSignal
from PyQt5.QtWidgets import QLabel, QVBoxLayout, QWidget

class TwinChatCard(QWidget):
    """侧边聊天页：内嵌 OpenAIChatToolWindow 复制实例"""

    closed = pyqtSignal()

    # 类级实例登记（供 unload_ui 清理）：工作台页每窗口一个实例
    _instances = []

    def __init__(self, parent=None, context=None):
        # context 仅供工作台页注入协议兼容，本页不消费（第二窗口从
        # TabManagerWindow 取当前活跃窗口）；不落 _context 属性——
        # WorkbenchPanel._page_context_incomplete 会把带残缺 backend 的页
        # 判坏并强制销毁重建，重建会重新构造一套内嵌对话窗口。
        super().__init__(parent)
        TwinChatCard._instances.append(self)
        self._chat_window = None  # 内嵌的第二对话窗口实例
        self._placeholder = None  # 无活跃窗口时的占位提示

        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)

        self._ensure_twin_window()

    # ── registry 注入接口（仅浮动卡降级形态使用）──

    def show_card(self):
        """卡片显示时回调（仅浮动卡降级形态使用）

        CardManager 对带 show_card 方法的卡片不做 setVisible(True)，
        由卡片自己负责显示（与 browser/breakout/git-panel 等卡片同约定）。
        """
        self.setVisible(True)
        self._ensure_twin_window()
        if self._chat_window is not None:
            self._chat_window.show()

    # ── 内嵌窗口创建 ──

    def _ensure_twin_window(self):
        """确保内嵌窗口存在；无活跃窗口时显示占位，下次 show 再试"""
        if self._chat_window is not None:
            return
        self._chat_window = self._create_twin_window()
        if self._chat_window is not None:
            if self._placeholder is not None:
                self._layout.removeWidget(self._placeholder)
                self._placeholder.deleteLater()
                self._placeholder = None
            self._layout.addWidget(self._chat_window)
        elif self._placeholder is None:
            self._placeholder = QLabel("无活跃对话窗口，请先打开一个对话标签页后重试")
            self._placeholder.setWordWrap(True)
            self._placeholder.setStyleSheet("color: #888; padding: 24px;")
            self._layout.addWidget(self._placeholder)

    def showEvent(self, event):
        """工作台页首次显示（或切换回来）时补建窗口

        工作台页可能在工作台初次打开时懒实例化，此时若还没有活跃对话窗口，
        先显示占位；之后切回本页时再尝试创建，避免一次失败永久空页。
        """
        super().showEvent(event)
        self._ensure_twin_window()

    def _create_twin_window(self):
        """创建第二对话窗口（复制当前窗口上下文，独立会话）

        Returns:
            OpenAIChatToolWindow 或 None（无活跃窗口时）
        """
        try:
            from app.main_widget import OpenAIChatToolWindow
            from app.widgets.tab_manager_window import TabManagerWindow

            tm = TabManagerWindow.get_instance()
            source = tm.get_current_window() if tm is not None else None
            if source is None:
                logger.warning("[twin-chat] 无活跃对话窗口，无法创建侧边聊天")
                return None

            # 复制模式构造：__init__ 内 setup_ui 据此跳过 git 子进程等冗余初始化
            win = OpenAIChatToolWindow(source.homepage, source_window=source)

            # ── 上下文复制（对齐 _duplicate_window 核心步骤）──
            win._current_project = source._current_project
            win.backend._current_project = source._current_project
            if win.backend.tool_executor is not None:
                win.backend.tool_executor.set_current_project(source._current_project)

            # 模型选择复制（避免新窗口从全局 cfg 读到错位的最新选择）
            if getattr(source, "_current_provider_name", ""):
                win._current_provider_name = source._current_provider_name
                win._current_model_name = source._current_model_name
                win._user_manually_selected_model = getattr(
                    source, "_user_manually_selected_model", False
                )
                win._valid_configs = dict(source._valid_configs)
                if hasattr(win, "_update_model_selector_btn"):
                    win._update_model_selector_btn()

            # 新空白会话（showEvent 的 duplicate 分支据此走 _create_new_session）
            win._skip_restore_history = True
            win.setWindowTitle("侧边聊天")
            logger.info(f"[twin-chat] 已创建侧边聊天窗口（源: {source._current_project}）")
            return win
        except Exception:
            logger.exception("[twin-chat] 创建侧边聊天窗口失败")
            return None

    # ── 生命周期 ──

    def cleanup(self):
        """显式清理内嵌窗口（插件卸载/热重载时由 unload_ui 调用）

        走 close() 触发 OpenAIChatToolWindow.closeEvent 的完整清理链：
        断开引用环 / 信号闭包 / 标记 _is_destroyed。
        """
        if self._chat_window is not None:
            try:
                self._chat_window.close()
            except RuntimeError:
                pass  # C++ 对象已销毁
            except Exception:
                logger.exception("[twin-chat] 清理内嵌窗口失败")
            self._chat_window = None
        try:
            TwinChatCard._instances.remove(self)
        except ValueError:
            pass
