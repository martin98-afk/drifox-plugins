"""酒馆全屏页。只在页面可见时准备本机服务，重开时保留聊天草稿。"""

from __future__ import annotations

import json
import threading
import time
import weakref
from pathlib import Path

from loguru import logger
from PyQt5 import sip
from PyQt5.QtCore import QTimer, Qt, QUrl, pyqtSignal
from PyQt5.QtGui import QDesktopServices
from PyQt5.QtWidgets import QFileDialog, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from . import install, models, service
from .bridge import Bridge
from .imports import Imports
from .menu import TavernMenu
from .service import State

PAGES = weakref.WeakSet()
_CONNECTOR = Path(__file__).with_name("connector.js").read_text(encoding="utf-8")
_READY = """(() => {
    if (document.querySelector('#userSelectBlock')) return 'login';
    if (!window.SillyTavern?.getContext || !document.querySelector('#send_textarea') ||
        document.querySelector('#preloader,.splash-screen')) return 'loading';
    return SillyTavern.getContext().customProviders?.active() === 'drifox:chat' ? 'resume' : 'ready';
})()"""
_HISTORY = """(() => {
    const c = window.SillyTavern?.getContext();
    if (!c?.chatId || c.isGenerating()) return null;
    const group = c.groups.find(g => g.id == c.groupId);
    return {name: group?.name || c.name2 || c.chatId, group: !!group,
        messages: c.chat.filter(m => !m.is_system && !m.is_hidden)
            .map(m => ({user: !!m.is_user, text: m.mes, name: m.name}))};
})()"""


def capability(key):
    from drifox_zero.sdk import caps_for

    return caps_for(key, plugin="sillytavern", surface="ui")


def current_settings():
    data = capability("storage.data_dir")
    return service.settings(capability("plugin.config.read"), data() if callable(data) else data)


class TavernPage(QWidget):
    progress = pyqtSignal(object, str)
    completed = pyqtSignal(object, object, str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.cfg = self.view = self.bridge = self.job = None
        self._authorized = None
        self.stage = ""
        self._poll = QTimer(self)
        self._poll.setInterval(350)
        self._poll.timeout.connect(self._check)
        self.progress.connect(self._progress)
        self.completed.connect(self._connected)
        self.setObjectName("tavernPage")
        self.setAttribute(Qt.WA_StyledBackground)
        self.refresh_theme()
        self._build()
        self.menu = TavernMenu(self, capability)
        PAGES.add(self)

    def refresh_theme(self):
        from drifox_zero.sdk import Colors

        Colors.refresh()
        self.setStyleSheet(
            f"QWidget#tavernPage {{ background: {Colors.CARD_BG_SOLID}; }}"
            f"QWidget#tavernPage QLabel {{ color: {Colors.TEXT_PRIMARY}; }}"
        )

    def _build(self):
        from drifox_zero.sdk import PushButton, PrimaryPushButton

        def button(layout, text, slot, primary=False):
            widget = (PrimaryPushButton if primary else PushButton)(text, self)
            widget.clicked.connect(lambda: slot())
            layout.addWidget(widget)
            return widget

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        self.bar = QWidget(self)
        line = QHBoxLayout(self.bar)
        line.setContentsMargins(12, 6, 12, 6)
        line.setSpacing(6)
        root.addWidget(self.bar)
        self.status = QLabel("酒馆", self)
        self.status.setTextFormat(Qt.PlainText)
        self.status.setWordWrap(True)
        self.status.setMinimumWidth(56)
        line.addWidget(self.status, 1)
        self.models = button(line, "DriFox 模型", lambda: self._link(True))
        self.models.setToolTip("将酒馆聊天补全来源切换到 DriFox，刷新并选择模型")
        self.imports = Imports(self, capability)
        self.load = button(line, "导入", self.imports.show)
        self.load.setToolTip("导入主窗对话、角色卡、世界书、预设或聊天文件")
        self.save = button(line, "在主窗继续", self._save)
        self.save.setToolTip("复制当前聊天分支的文字到新的 DriFox 历史会话并打开")
        button(line, "设置", self._settings)
        self.reload = button(line, "重新加载", self._connect)
        self.browser = button(line, "浏览器打开", self._browse)

        self.guide = QWidget(self)
        root.addWidget(self.guide, 1)
        box = QVBoxLayout(self.guide)
        box.setContentsMargins(24, 16, 24, 16)
        box.addStretch()
        title = QLabel("SillyTavern", self.guide)
        title.setAlignment(Qt.AlignCenter)
        title.setStyleSheet("font-size: 26px; font-weight: 600;")
        box.addWidget(title)
        self.detail = QLabel(self.guide)
        self.detail.setTextFormat(Qt.PlainText)
        self.detail.setAlignment(Qt.AlignCenter)
        self.detail.setWordWrap(True)
        self.detail.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.detail.setContentsMargins(0, 10, 0, 14)
        box.addWidget(self.detail)
        actions = QHBoxLayout()
        box.addLayout(actions)
        actions.addStretch()
        self.start = button(actions, "启动酒馆", self._start, True)
        self.choose = button(actions, "选择已有目录", self._choose)
        self.docs = button(
            actions,
            "安装说明",
            lambda: QDesktopServices.openUrl(QUrl("https://docs.sillytavern.app/installation/")),
        )
        actions.addStretch()
        box.addStretch()
        self._available(False)
        self._actions(False)

    def _available(self, ready):
        self.models.setVisible(ready)
        self.load.setVisible(ready)
        self.save.setVisible(ready)
        self.browser.setEnabled(ready)

    def _actions(self, offline):
        self.start.setVisible(offline)
        self.choose.setVisible(offline)
        self.docs.setVisible(offline)

    def window_id(self):
        current = capability("window.current")
        return (current() or {}).get("window_id", "") if current else ""

    def notify(self, message):
        self.status.setText(message)
        if self.view and self.bar.isHidden():
            self._js(f"(window.toastr?.info({json.dumps(message)}, '', {{escapeHtml:true}}),true)", lambda _: None)

    def _settings(self):
        jump = capability("ui.settings.open")
        if not jump or not jump(section="config"):
            self.notify("请在插件设置中选择酒馆")

    def _browse(self):
        if self.cfg:
            QDesktopServices.openUrl(QUrl(self.cfg.origin + "/"))

    def _choose(self):
        directory = QFileDialog.getExistingDirectory(self, "选择含 server.js 的酒馆目录")
        if not directory:
            return
        try:
            install.check_server(Path(directory))
            write = capability("plugin.config.write")
            if not write or not write("install_dir", directory):
                raise RuntimeError("未能保存目录，请在插件设置中填写。")
            self._connect("start")
        except RuntimeError as exc:
            self.detail.setText(str(exc))

    def _start(self):
        self._connect("install" if self.install_needed else "start")

    def show_card(self):
        self.setVisible(True)
        if self.job is not None:
            return
        try:
            if self.view and self.cfg == current_settings():
                return
        except (ValueError, RuntimeError):
            pass
        self._connect()

    def _connect(self, action="auto"):
        if self.job is not None:
            return
        self._release_view()
        self.bar.show()
        self._available(False)
        self._actions(False)
        self.guide.show()
        try:
            cfg = current_settings()
            self.install_needed = not cfg.directory and not cfg.root.exists()
        except (ValueError, RuntimeError) as exc:
            self.status.setText("请检查设置")
            self.detail.setText(str(exc))
            return
        self.cfg = cfg
        self.job = job = threading.Event()
        self.destroyed.connect(job.set)
        self._fresh = not cfg.directory and not (cfg.root / "data/default-user/settings.json").exists()
        self.status.setText(cfg.origin)
        self.detail.setText("正在检查本机酒馆…")
        self.reload.setEnabled(False)
        start = capability("process.start")
        plugins = capability("plugin.read")
        if callable(plugins):
            plugins = plugins()

        def work():
            state, error = State.OFFLINE, ""
            step = "检查本机酒馆"

            def progress(text):
                nonlocal step
                step = text.rstrip("…")
                self.progress.emit(job, text)

            try:
                state = service.connect(cfg, action, start, progress, job, plugins)
            except InterruptedError:
                return
            except PermissionError:
                error = "未获进程启动或目录访问权限。可自行启动酒馆后重新加载。"
            except FileNotFoundError as exc:
                error = f"找不到文件或目录：{exc.filename or cfg.root}\n请检查 node-runtime 和酒馆目录。"
            except RuntimeError as exc:
                error = str(exc)
            except OSError as exc:
                error = f"{step}\n{exc.strerror or type(exc).__name__}（{exc.errno}）"
            except Exception as exc:
                error = f"{step}\n操作失败（{type(exc).__name__}），请重新加载。"
            if error:
                logger.warning("[sillytavern] {}失败，{}", step, error)
            if not job.is_set():
                try:
                    self.completed.emit(job, state, error)
                except RuntimeError:
                    pass

        threading.Thread(target=work, daemon=True, name="sillytavern-connect").start()

    def _progress(self, job, text):
        if job is self.job:
            self.detail.setText(text)

    def _connected(self, job, state, error):
        if self.job is not job:
            return
        self.destroyed.disconnect(job.set)
        self.job = None
        self.reload.setEnabled(True)
        try:
            changed = current_settings() != self.cfg
        except (ValueError, RuntimeError):
            changed = True
        if changed:
            return self._connect()
        if state in (State.STARTED, State.ONLINE):
            self._fresh = self._fresh and state == State.STARTED
            if state == State.STARTED and not self.cfg.directory:
                self._authorized = self.cfg
            return self._open()
        self.install_needed = not self.cfg.directory and not self.cfg.root.exists()
        if state == State.PROTECTED:
            self.browser.setEnabled(True)
            self.detail.setText("服务要求身份验证或拒绝访问。请在浏览器核对本机地址和登录设置。")
        elif state == State.OCCUPIED:
            self.detail.setText("端口已占用，未识别到 SillyTavern。请在设置中核对端口。")
        else:
            self._actions(True)
            if self.install_needed:
                self.start.setText("安装并启动")
                hint = (
                    f"将从 GitHub 下载 SillyTavern {install.VERSION}（约 37 MB），用 npm 安装依赖。\n"
                    "已有酒馆可选择安装目录，或启动后重新加载。"
                )
            else:
                self.start.setText("启动酒馆")
                hint = f"本机服务尚未启动。\n{self.cfg.root}"
            self.detail.setText(error or hint)

    def _open(self):
        try:
            from drifox_zero.sdk import WebView

            self.browser.setEnabled(True)
            view = WebView(self, storage_dir=self.cfg.data / "web" / str(self.cfg.port))
            self.view = view
            if hasattr(view, "setInputMethodPersistent"):
                view.setInputMethodPersistent(True)
            origin = json.dumps(self.cfg.origin)
            view.page().setUserContent(
                scripts=[
                    f"if (location.origin === {origin} && localStorage.getItem('language') === null) "
                    "localStorage.setItem('language', 'zh-cn');"
                ],
                remote=True,
            )
            view.loadStarted.connect(self._loading)
            view.loadFinished.connect(self._loaded)
            view.renderProcessTerminated.connect(self._failed)
            self.layout().addWidget(view, 1)
            self.bar.hide()
            self.guide.hide()
            view.show()
            self._loading(initial=True)
            view.setUrl(QUrl(self.cfg.origin + "/"))
        except Exception:
            self._failed()

    def _loading(self, *, initial=False):
        if not initial and self.sender() is not self.view:
            return
        self._close_bridge()
        self._available(False)
        self.browser.setEnabled(True)
        self.status.setText("正在打开酒馆…")
        self._watch("ready", 45)

    def _loaded(self, ok):
        if self.sender() is not self.view:
            return
        if not ok:
            return self._failed()
        if self.stage == "ready":
            self._check()

    def _watch(self, stage, seconds):
        self.stage = stage
        self._enable_buttons(stage not in ("import", "link"))
        self.deadline = time.monotonic() + seconds
        self._poll.start()

    def _check(self):
        if time.monotonic() > self.deadline:
            if self.stage == "import":
                return self._import_result("timeout")
            if self.stage == "link":
                return self._link_result("failed")
            return self._failed()
        if self.stage == "ready":
            self._js(_READY, self._ready)
        elif self.stage == "link":
            self._js("window.drifoxTavern?.status", self._link_result)
        elif self.stage == "import":
            self._js("window.drifoxImport?.status", self._import_result)

    def _js(self, source, callback):
        view = self.view
        if view is None:
            return
        stage = self.stage

        def done(value):
            if not sip.isdeleted(self) and self.view is view and self.stage == stage:
                callback(value)

        origin = json.dumps(self.cfg.origin)
        # 多用户登录页仅检查就绪状态。模型连接与所有会话数据仅发送至酒馆首页。
        path = (
            "['/', '/login', '/login.html'].includes(location.pathname)"
            if source == _READY
            else "location.pathname === '/'"
        )
        view.page().runJavaScript(f"location.origin === {origin} && {path} ? ({source}) : null", done)

    def _ready(self, state):
        if state not in ("ready", "resume", "login"):
            return
        self.stage = ""
        self._poll.stop()
        if state == "login":
            self.bar.show()
            self.status.setText("请登录酒馆")
            return
        self._available(True)
        self.status.setText(f"酒馆 · 127.0.0.1:{self.cfg.port}")
        if self._fresh or (state == "resume" and self.cfg == self._authorized):
            self._link(self._fresh, reveal=False)
        elif state == "resume":
            self.notify("打开顶部 DriFox 菜单，选择「连接 DriFox 模型」恢复连接")
        self._fresh = False
        self.menu.attach()

    def _link(self, select, reveal=True):
        try:
            choices, routes = models.catalog(capability("provider.list"), capability("model.enumerate"))
            if not self.bridge:
                config, engine = capability("model.config"), capability("engine.session")
                if not engine or not config:
                    raise RuntimeError
                self.bridge = Bridge(routes, config, engine)
                self.view.destroyed.connect(self.bridge.close)
            self.bridge.routes = routes
            args = json.dumps(
                dict(
                    origin=self.cfg.origin,
                    endpoint=self.bridge.endpoint,
                    ticket=self.bridge.ticket,
                    models=choices,
                    select=select,
                    reveal=reveal,
                )
            )
            self.status.setText("正在连接 DriFox…")
            self._watch("link", 10)
            self._js(f"({_CONNECTOR}({args}), true)", lambda _: None)
        except Exception:
            self._link_result("failed")

    def _link_result(self, status):
        if status in (None, "linking"):
            return
        self._poll.stop()
        self.stage = ""
        self._enable_buttons(True)
        if status == "connected":
            self._authorized = self.cfg
            self.status.setText("DriFox 模型已就绪")
        elif status == "unsupported":
            self.notify("模型连接需要支持自定义服务商的酒馆，请升级至 1.20.2")
            self._close_bridge()
        elif status == "available":
            self.status.setText("可在聊天补全中选择 DriFox")
        else:
            self._close_bridge()
            self.notify("接入失败，请检查模型和插件权限后重试")

    def _enable_buttons(self, enabled):
        for button in (self.models, self.load, self.save):
            button.setEnabled(enabled)

    def _import_result(self, status):
        if status in (None, "pending"):
            return
        self._poll.stop()
        self.stage = ""
        self._enable_buttons(True)
        self.notify(
            {
                "submitted": "已交给酒馆处理，请查看页内提示",
                "imported": "已导入为新聊天",
                "timeout": "导入超时，请先检查酒馆记录",
                "nochat": "请先打开一个角色或群聊",
            }.get(status, "导入失败，请确认聊天状态和酒馆版本")
        )

    def _save(self):
        self._js(_HISTORY, self._persist)

    def _persist(self, data):
        if not isinstance(data, dict):
            self.notify("请打开一段聊天，等待生成结束")
            return
        try:
            record = models.snapshot(data)
            if not capability("session.persist")(record):
                raise RuntimeError
        except ValueError as exc:
            self.notify(str(exc))
            return
        except Exception:
            self.notify("写入失败，请检查历史会话权限")
            return
        self.notify("已存入 DriFox 历史")
        try:
            manage = capability("session.manage")
            select = manage.get("request_select") or manage["select"]
            if not select(record["session_id"]):
                raise RuntimeError
            capability("ui.card.hide")("sillytavern:web", global_scope=True)
        except Exception:
            self.notify("已保存，请从 DriFox 历史打开")

    def _failed(self, *_):
        if self.sender() and self.sender() not in (self, self.view, self._poll):
            return
        self._release_view()
        self.bar.show()
        self._available(False)
        self.browser.setEnabled(True)
        self.status.setText("酒馆页面加载失败")
        self.detail.setText("请重新加载或在浏览器中打开。内嵌模型连接仅在 DriFox 内可用。")
        self.guide.show()

    def _close_bridge(self):
        if self.bridge:
            self.bridge.close()
            if self.view and not sip.isdeleted(self.view):
                self.view.destroyed.disconnect(self.bridge.close)
            self.bridge = None

    def _release_view(self):
        self._poll.stop()
        self.stage = ""
        self._close_bridge()
        self.menu.popup.close()
        self.imports.menu.close()
        if self.view:
            view, self.view = self.view, None
            view.hide()
            view.deleteLater()

    def shutdown(self):
        if self.job:
            self.job.set()
        self._release_view()
