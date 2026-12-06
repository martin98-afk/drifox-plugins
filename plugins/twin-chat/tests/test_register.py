"""注册冒烟：不连宿主，只验证注册契约与旧宿主降级路径。"""

import ui

class FakeRegistry:
    def __init__(self, support_workbench=True):
        self.workbench = None
        self.floating = None
        self._support_workbench = support_workbench

    def register_workbench_tab(self, **kwargs):
        if not self._support_workbench:
            raise AttributeError("register_workbench_tab")
        self.workbench = kwargs

    def register_floating_card(self, **kwargs):
        self.floating = kwargs

def test_register_workbench_tab():
    registry = FakeRegistry()
    ui.register_ui(registry)
    assert registry.floating is None
    assert registry.workbench["plugin_name"] == "twin-chat"
    assert registry.workbench["page_id"] == "twin-chat"
    assert registry.workbench["label"] == "侧边聊天"
    assert registry.workbench["metadata"] == {"order_hint": 25}
    from PySide6.QtWidgets import QWidget

    assert issubclass(registry.workbench["widget_class"], QWidget)

def test_register_falls_back_to_floating_card():
    registry = FakeRegistry(support_workbench=False)
    ui.register_ui(registry)
    assert registry.workbench is None
    assert registry.floating["container"] == "right"
    assert registry.floating["default_visible"] is True
    assert registry.floating["card_id"] == "twin-chat"
