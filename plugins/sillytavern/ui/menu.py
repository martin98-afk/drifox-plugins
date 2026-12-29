"""把 DriFox 的入口放在酒馆导航中，仅响应内嵌视图的真实输入。"""

import json
from pathlib import Path

from PyQt5.QtCore import QEvent, QObject, QPoint, Qt
from PyQt5.QtWidgets import QMenu

from . import models

_MENU = Path(__file__).with_name("menu.js").read_text(encoding="utf-8")
_CONTEXT = """([x,y]) => {
    const button = document.getElementById('drifox-menu');
    if (!button || (x !== null && !button.contains(document.elementFromPoint(x*innerWidth,y*innerHeight)))) return null;
    const r = button.getBoundingClientRect();
    const c = SillyTavern.getContext();
    const key = c.mainApi === 'openai' && c.customProviders?.active() === 'drifox:chat'
        ? c.chatCompletionSettings.custom_model : '';
    const selected = window.getSelection()?.toString().trim();
    const last = c.chat.slice().reverse().find(m => !m.is_system && !m.is_hidden && m.mes?.trim());
    return {x:r.left/innerWidth,y:r.bottom/innerHeight,key,selected,
        last:last?.mes,name:last?.name,chat:!!c.chatId && !c.isGenerating()};
}"""


class TavernMenu(QObject):
    def __init__(self, page, capability):
        super().__init__(page)
        self.page = page
        self.capability = capability
        self.popup = QMenu(page)
        self.view = None

    def attach(self):
        view = self.page.view.focusProxy()
        if not view:
            return
        self.view = view
        view.installEventFilter(self)
        self.page._js(f"({_MENU})()", self._mounted)

    def _mounted(self, ok):
        self.page.bar.setVisible(not ok)
        if ok:
            self.page.view.setFocus(Qt.OtherFocusReason)

    def eventFilter(self, source, event):
        if source is self.view and self.page.view and not self.page.stage:
            if event.type() == QEvent.KeyPress and event.key() in (Qt.Key_F10, Qt.Key_Return, Qt.Key_Space):
                if event.key() == Qt.Key_F10:
                    self.open()
                    return True
                self.page._js(
                    "document.activeElement?.id === 'drifox-menu'", lambda active: active and self.open()
                )
            if event.type() == QEvent.MouseButtonRelease and event.button() == Qt.LeftButton and event.y() < 150:
                self.open(event.x() / source.width(), event.y() / source.height())
        return False

    def open(self, x=None, y=None):
        self.page._js(f"({_CONTEXT})({json.dumps([x, y])})", self._show)

    def _show(self, data):
        if not isinstance(data, dict) or not self.page.isVisible():
            return
        page, menu = self.page, self.popup
        key = data.get("key")
        route = page.bridge.routes.get(key) if page.bridge and isinstance(key, str) else None
        menu.clear()
        if route:
            title = "切换模型 · " + route[1]
        elif page.bridge and key == models.CURRENT:
            title = "切换模型 · 跟随主窗"
        else:
            title = "连接 DriFox 模型"
        menu.addAction(title.replace("&", "&&"), lambda: page._link(True))
        if route:
            menu.addAction("主窗也使用此模型", lambda: self._apply_model(route))
        menu.addSeparator()
        menu.addMenu(page.imports.menu)
        menu.addAction("在主窗继续对话", page._save).setEnabled(bool(data.get("chat")))
        selected = data.get("selected")
        text = selected or data.get("last")
        action = menu.addAction(
            "引用选中文字到主窗" if selected else "引用最后一条消息到主窗",
            lambda: self._quote(text, "选中文字" if selected else data.get("name")),
        )
        action.setEnabled(bool(text))
        menu.addSeparator()
        menu.addAction("酒馆设置", page._settings)
        menu.addAction("重新加载", lambda: page._connect())
        menu.addAction("在浏览器打开", page._browse)
        if not all(isinstance(data.get(axis), (int, float)) and 0 <= data[axis] <= 1 for axis in ("x", "y")):
            return
        pos = QPoint(round(data["x"] * self.view.width()), round(data["y"] * self.view.height()))
        menu.popup(self.view.mapToGlobal(pos))

    def _quote(self, text, label):
        try:
            write = self.capability("input.write")
            try:
                write("", context_title="酒馆 · " + (label or "消息"), context_text=text)
            except (TypeError, RuntimeError):
                write(text, append=True)
        except Exception:
            self.page.notify("无法引用到主窗，请检查输入框权限")

    def _apply_model(self, route):
        try:
            result = self.capability("model.set")(
                config_id=route[0], model=route[1], window_id=self.page.window_id()
            )
            if result and result.get("ok"):
                return self.page.notify("主窗下次发送将使用 " + route[1])
        except Exception:
            pass
        self.page.notify("无法切换主窗模型，请刷新模型列表后重试")
