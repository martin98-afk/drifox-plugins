"""只将用户明确选中的文件或对话传给当前酒馆。"""

import base64
import json
from pathlib import Path

from PyQt5.QtCore import QPoint, Qt
from PyQt5.QtWidgets import QFileDialog, QMenu, QMessageBox

from .history import HistoryPicker
from .models import conversation

_TYPES = {
    "character": ("角色卡", "*.png *.json *.yaml *.yml *.charx *.byaf"),
    "world": ("世界书", "*.json *.lorebook *.png"),
    "openai_preset": ("聊天补全预设", "*.json *.settings"),
    "chat": ("聊天文件", "*.json *.jsonl"),
}
_TARGET = """(() => {
    const c = window.SillyTavern?.getContext();
    const card = c?.characters[c.characterId];
    if (!card || c.groupId || c.isGenerating()) return null;
    return {avatar: card.avatar, name: card.name, chat: c.chatId};
})()"""
_IMPORT = Path(__file__).with_name("import.js").read_text(encoding="utf-8")


class Imports:
    def __init__(self, page, capability):
        self.page = page
        self.read = lambda: capability("session.read")(window_id=page.window_id())
        self.history = lambda: capability("session.history")
        self.menu = QMenu("导入到酒馆", page)
        self.menu.addAction("DriFox 当前对话…", self.from_chat)
        self.menu.addAction("DriFox 历史对话…", lambda: self.from_chat(True))
        self.menu.addSeparator()
        for kind, (title, _) in _TYPES.items():
            self.menu.addAction(title + "…", lambda checked=False, key=kind: self.from_file(key))

    def show(self):
        button = self.page.load
        self.menu.popup(button.mapToGlobal(QPoint(0, button.height())))

    def from_chat(self, history=False):
        self.page._js(_TARGET, lambda target: self.confirm(target, history))

    def confirm(self, target, history):
        page = self.page
        if not target:
            page.notify("请打开一个角色的单聊并等待生成结束")
            return
        view = page.view
        try:
            if history:
                picker = HistoryPicker(page, self.history())
                try:
                    if not picker.exec_() or view is not page.view:
                        return
                    session = picker.result_session
                finally:
                    picker.deleteLater()
            else:
                session = self.read()
            rows = conversation(session)
        except Exception:
            page.notify("读取主窗对话失败，请检查会话权限")
            return
        if not rows:
            page.notify("当前 DriFox 对话没有可导入的文字")
            return
        dialog = QMessageBox(page)
        dialog.setTextFormat(Qt.PlainText)
        dialog.setWindowTitle("导入 DriFox 对话")
        dialog.setText(
            f"将「{session.get('name') or session.get('title') or '当前对话'}」中的 {len(rows)} 条消息复制给「{target['name']}」？"
        )
        dialog.setInformativeText(
            f"仅复制用户与助手的文字，在 {page.cfg.origin} 新建聊天。该酒馆及其扩展可读取这些内容。"
        )
        dialog.setStandardButtons(QMessageBox.Yes | QMessageBox.Cancel)
        dialog.setDefaultButton(QMessageBox.Cancel)
        if dialog.exec_() != QMessageBox.Yes or view is not page.view or page.stage:
            return
        page._watch("import", 30)
        page.notify("正在导入对话…")
        args = json.dumps([target, rows], ensure_ascii=False)
        page._js(f"({_IMPORT}(...{args}), true)", lambda _: None)

    def from_file(self, kind):
        title, pattern = _TYPES[kind]
        page = self.page
        view = page.view
        filename, _ = QFileDialog.getOpenFileName(page, f"导入{title}到酒馆", "", f"{title} ({pattern})")
        if not filename or view is not page.view or page.stage:
            return
        path = Path(filename)
        try:
            stream = path.open("rb")
        except OSError:
            page.notify(f"无法读取{title}文件")
            return
        page._watch("import", 60)
        page.notify(f"正在传送{title}…")

        # 分块发送，避免大角色卡占用一整帧。只传文件名和内容，不暴露本机路径。
        def send(ok):
            if not ok:
                stream.close()
                return page._import_result("failed")
            try:
                chunk = stream.read(192 * 1024)
            except OSError:
                stream.close()
                return page._import_result("failed")
            if chunk:
                data = base64.b64encode(chunk).decode("ascii")
                page._js(f"window.drifoxImport?.append('{data}')", send)
            else:
                stream.close()
                page._js("window.drifoxImport?.submit()", page._import_result)

        args = json.dumps([kind, path.name])
        page._js(f"({_IMPORT}(...{args}), true)", send)
