# -*- coding: utf-8 -*-
"""Magpie 工作页。网页服务与模型网关分开探测。会话正文只呈现在本机原生面板。"""

from urllib.parse import quote
import os
import secrets
import shutil
import threading
import time

from loguru import logger

from PyQt5.QtCore import QTimer, QUrl, Qt, pyqtSignal
from PyQt5.QtWidgets import QHBoxLayout, QLabel, QPlainTextEdit, QVBoxLayout, QWidget

_PLUGIN = "magpie"
_DEFAULT_WEB_PORT = 3430

def _caps(cap_id: str):
    """取某能力（full 卡无独立 ctx，统一走 sdk 的 caps_for，host 由宿主解析）。

    抽成模块级函数而非在各处内联 import：无 ctx 场景下 host 解析只有这一条
    路径，内联会让「拿不到能力」的兜底散落多处；也便于测试替换。
    """
    from drifox_zero.sdk import caps_for

    return caps_for(cap_id, plugin=_PLUGIN, surface="ui")


def _magpie_installed() -> bool:
    """magpie 可执行文件是否在 PATH 上（决定引导文案走「启动」还是「安装」）。"""
    from .runtime import available

    return available()


def _link_status() -> bool:
    """magpie 的插件注册表里是否已有 DriFox 的 agent 条目。

    只读注册表、不起子进程（「已登记」≠「已生效」，生效判定走
    ``agent_link.probe_agent_active``，仅在显式同步时跑）。
    """
    try:
        from . import agent_link

        return agent_link.is_registered()
    except Exception as e:  # noqa: BLE001 — 状态探测失败按未登记处理
        logger.debug(f"[magpie] agent 登记状态探测失败: {e}")
        return False


def _new_web_key() -> str:
    """生成一个 magpie 接受的稳定随机 key（16+ 位字母数字，hex 24 位）。"""
    return secrets.token_hex(12)


def _ensure_web_key(cfg: dict) -> str:
    """取当前生效 key；没有则生成并写回插件配置（下次启动复用同一个）。

    cfg 是启动前的配置快照（含 env 覆盖语义后的 key），避免这里再读一次。
    写回失败时停止启动，避免后台进程一直使用无法找回的随机密钥。
    """
    key = str((cfg or {}).get("key") or "").strip()
    if key:
        return key
    key = _new_web_key()
    try:
        from drifox_zero.sdk import caps_for

        save = caps_for("plugin.config.write", plugin=_PLUGIN, surface="ui")
        if not save or not save("web_key", key):
            raise RuntimeError("未能保存 web key")
    except Exception as exc:
        raise RuntimeError("未能保存 Web Key，请检查插件配置写入权限后重试") from exc
    return key


def _web_argv(port: int, executable: str = "") -> list:
    """组装 magpie web 启动命令（argv 数组；可执行名交给 CreateProcess 补 .exe）。"""
    exe = executable or shutil.which("magpie") or "magpie"
    argv = [exe, "web"]
    if port != _DEFAULT_WEB_PORT:
        argv += ["--addr", f"127.0.0.1:{port}"]
    argv.append("--no-open")
    return argv


def _wait_port(port: int, timeout: float = 12.0) -> bool:
    """轮询等端口就绪（magpie 冷启动含初始化，秒级）。"""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if _probe(port, timeout=1.0):
            return True
        time.sleep(0.5)
    return _probe(port, timeout=1.0)


def _read_config() -> dict:
    """读插件设置（端口 / key）。配置系统不可用时回默认值。"""
    try:
        from drifox_zero.sdk import caps_for

        read = caps_for("plugin.config.read", plugin=_PLUGIN, surface="ui")
        port = read("web_port")
        return {
            "port": int(port) if str(port or "").strip().isdigit() else _DEFAULT_WEB_PORT,
            "key": str(read("web_key") or "").strip(),
            "auto_start": read("auto_start") is not False,
            "auto_connect": read("auto_connect") is not False,
        }
    except Exception as e:  # noqa: BLE001 — 配置不可用走默认值
        logger.warning(f"[magpie] 读取 web 配置失败，按默认: {e}")
        return {"port": _DEFAULT_WEB_PORT, "key": ""}


def _probe(port: int, timeout: float = 2.0):
    """区分未启动和端口冲突。不能向只返回普通 HTTP 响应的服务发送 Web Key。"""
    import http.client

    # 只探测本机，不走系统代理，不跟随重定向，也不在探测中发送 Web Key。
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)
    try:
        conn.request("GET", "/")
        with conn.getresponse() as response:
            sample = response.read(8192).lower()
            if response.status in (401, 403) and b"magpie_web_key" in sample:
                return True
            if response.status == 200 and b"<title>magpie</title>" in sample:
                return True
            return None
    except (OSError, ValueError, OverflowError, http.client.HTTPException):
        return False
    finally:
        conn.close()


# 仅用于本机 magpie。部分 Servo 版本支持 animate，却没有动画查询接口，
# 导致导航滑块的首帧初始化抛错，后续所有页面都只剩空壳。
_PAGE_COMPAT = """
(() => {
    if (location.hostname !== '127.0.0.1') return;
    if (typeof Element.prototype.getAnimations !== 'function') {
        Object.defineProperty(Element.prototype, 'getAnimations', {
            configurable: true, writable: true, value: () => []
        });
    }
})();
"""


class MagpieWebPage(QWidget):
    """magpie 网页界面（full 容器工作页）。"""

    _probe_done = pyqtSignal(object)
    _progress = pyqtSignal(int, int)
    _models_done = pyqtSignal(object, str, int)
    _prepared = pyqtSignal(str)
    _start_done = pyqtSignal(bool, str)
    _link_probed = pyqtSignal(bool, str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._provider = None
        self._executable = ""
        self._candidate = ""
        self._colors: dict = {}
        self._cancel = threading.Event()
        self._auto_attempted = False
        self._sync_generation = 0
        self._model_retry = QTimer(self)
        self._model_retry.setSingleShot(True)
        self._model_retry.timeout.connect(self._retry_models)
        self._load_timeout = QTimer(self)
        self._load_timeout.setSingleShot(True)
        self._load_timeout.timeout.connect(self._load_timed_out)
        # 引导面板当前展示的分支：""=未连接 / "load_failed"=被拒绝
        # （主题刷新时要按同一分支重渲染，否则文案被冲回「未连接」版）
        self._guide_state = ""
        # _show_guide 存下的 cfg 快照（主题刷新按它重渲染，不重读配置）
        self._guide_cfg: dict = None

        self._progress.connect(self._progress_update)
        self._models_done.connect(self._on_models)
        self._build_ui()
        self._probe_done.connect(self._on_probe_done)
        self._prepared.connect(self._start_process)
        self._start_done.connect(self._on_start_done)
        self._link_probed.connect(self._on_link_probed)

    # ── 三约定接口 ────────────────────────────────────────

    def set_context_provider(self, provider):
        self._provider = provider

    def show_card(self):
        """页显示/激活入口（宿主唤出浮动卡时调用）：显示 + 取色 + 探测 + 加载。

        必须自管可见性：容器 add_card 时统一 setVisible(False) 藏卡，而
        CardManager 对实现了 show_card() 的卡只调本方法、不再代为 setVisible
        ——漏了这行卡永远 isHidden，容器判定无可见卡而折叠回对话区。
        （独立弹窗时代的 show_card 只做业务激活，可见性由弹窗壳负责。）
        """
        self.setVisible(True)
        self._apply_theme()
        self._auto_attempted = False
        if self._sessions is not None:
            self._back_to_web()
        self._connect_and_load()

    def refresh_theme(self):
        self._apply_theme()

    # ── 骨架 ─────────────────────────────────────────────

    def _build_ui(self):
        from drifox_zero.sdk import PrimaryPushButton, PushButton

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        self._shell = QWidget(self)
        outer.addWidget(self._shell)
        self._sessions = None
        root = self._web_layout = QVBoxLayout(self._shell)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        bar = QWidget(self)
        bar_lay = QHBoxLayout(bar)
        bar_lay.setContentsMargins(14, 8, 14, 8)
        bar_lay.setSpacing(6)
        self._sessions_btn = PushButton("DriFox 会话", bar)
        self._sessions_btn.setToolTip("查看本机历史。若已在 Magpie 展开一条 DriFox 会话，将自动定位该会话。")
        self._sessions_btn.clicked.connect(self._open_sessions)
        bar_lay.addWidget(self._sessions_btn)

        self._status = QLabel("正在连接…", bar)
        self._status.setWordWrap(True)
        self._status.setTextFormat(Qt.PlainText)
        bar_lay.addWidget(self._status, 1)

        self._models_btn = PushButton("同步模型", bar)
        self._models_btn.setToolTip("刷新模型列表，并确认是否使用在 Magpie 的 DriFox 行中选定的模型")
        self._models_btn.clicked.connect(lambda: self._sync_models(manual=True))
        self._models_btn.hide()
        bar_lay.addWidget(self._models_btn)

        self._settings_btn = PushButton("连接设置", bar)
        self._settings_btn.clicked.connect(self._open_settings)
        bar_lay.addWidget(self._settings_btn)
        self._reload_btn = PushButton("重新加载", bar)
        self._reload_btn.clicked.connect(self._connect_and_load)
        bar_lay.addWidget(self._reload_btn)

        self._browser_btn = PushButton("在浏览器打开", bar)
        self._browser_btn.setEnabled(False)
        self._browser_btn.clicked.connect(self._open_in_browser)
        bar_lay.addWidget(self._browser_btn)

        root.addWidget(bar)

        # 放在固定工具栏下方，内页滚动时仍可见，长错误允许选择复制。
        self._notice = QWidget(self)
        feedback = QHBoxLayout(self._notice)
        feedback.setContentsMargins(14, 0, 14, 6)
        self._notice_text = QPlainTextEdit(self._notice)
        self._notice_text.setReadOnly(True)
        self._notice_text.setFixedHeight(52)
        self._notice_text.setStyleSheet(
            "QPlainTextEdit {background: rgba(68,139,220,0.12); padding: 2px 6px; border: 0; border-radius: 6px;}"
        )
        feedback.addWidget(self._notice_text, 1)
        self._apply_btn = PrimaryPushButton("用于当前对话", self._notice)
        self._apply_btn.setToolTip("仅切换当前窗口的模型，不改变全局默认或发送消息")
        self._apply_btn.clicked.connect(self._apply_model)
        self._apply_btn.hide()
        feedback.addWidget(self._apply_btn)
        self._dismiss = PushButton("关闭", self._notice)
        self._dismiss.clicked.connect(self._notice.hide)
        feedback.addWidget(self._dismiss)
        root.addWidget(self._notice)
        self._notice.hide()
        self._notice_timer = QTimer(self)
        self._notice_timer.setSingleShot(True)
        self._notice_timer.timeout.connect(self._notice.hide)

        # 不可达时的指引面板（与 webview 互斥显示）
        self._guide = QWidget(self)
        guide_lay = QVBoxLayout(self._guide)
        guide_lay.setContentsMargins(24, 12, 24, 12)
        guide_lay.setSpacing(12)
        guide_lay.addStretch(1)

        self._guide_text = QLabel(self._guide)
        self._guide_text.setAlignment(Qt.AlignCenter)
        self._guide_text.setTextFormat(Qt.RichText)
        self._guide_text.setWordWrap(True)
        self._guide_text.setTextInteractionFlags(Qt.TextSelectableByMouse | Qt.LinksAccessibleByMouse)
        self._guide_text.setOpenExternalLinks(True)
        self._guide_text.setText("正在检查本机 Magpie 服务…")
        guide_lay.addWidget(self._guide_text)

        self._guide_btns = QWidget(self._guide)
        btn_lay = QHBoxLayout(self._guide_btns)
        btn_lay.setContentsMargins(0, 0, 0, 0)
        btn_lay.setSpacing(10)
        btn_lay.addStretch(1)

        self._launch_btn = PrimaryPushButton("启动 magpie web", self._guide_btns)
        self._launch_btn.clicked.connect(self._launch_or_cancel)
        btn_lay.addWidget(self._launch_btn)

        self._copy_btn = PushButton("复制启动命令", self._guide_btns)
        self._copy_btn.clicked.connect(self._copy_command)
        btn_lay.addWidget(self._copy_btn)

        self._ask_btn = PushButton("让 AI 帮我装", self._guide_btns)
        self._ask_btn.clicked.connect(self._ask_ai_to_install)
        btn_lay.addWidget(self._ask_btn)

        # 让 magpie 认得 DriFox（登记 agent 条目；幂等，装没装 magpie 都能点）
        self._link_btn = PushButton("让 magpie 认得 DriFox", self._guide_btns)
        self._link_btn.clicked.connect(self._sync_agent_link)
        btn_lay.addWidget(self._link_btn)

        btn_lay.addStretch(1)
        guide_lay.addWidget(self._guide_btns)
        guide_lay.addStretch(1)
        root.addWidget(self._guide, 1)

        # ★ 网页视图懒构造：不在构造期创建，避免服务未跑时白付进程开销。
        # 改为探测到服务可用后才在 _ensure_webview 里创建。
        self._view = None

    def _open_sessions(self):
        from .session_panel import SessionPanel

        if self._sessions is None:
            self._sessions = SessionPanel(_caps, self._back_to_web, self)
            self.layout().addWidget(self._sessions, 1)
        self._shell.hide()
        self._sessions.show()
        self._sessions.status.setText("正在定位会话…")
        self._sessions.search.setEnabled(False)
        # 只读网页中已展开的一条会话 ID。必须在本机列表精确匹配，网页不能调用宿主。
        self._session_request = request = object()

        def ready(sid=""):
            if self._session_request is not request or not self._sessions.isVisible():
                return
            self._session_request = None
            self._sessions.load(sid if isinstance(sid, str) and len(sid) <= 256 else "")

        if self._view is not None and not self._view.isHidden() and self._browser_btn.isEnabled():
            QTimer.singleShot(800, ready)
            try:
                self._view.page().runJavaScript("""
                    (() => {
                        const rows = [...document.querySelectorAll('.sm-item.open .sm-sess[data-agent="drifox"]')]
                            .filter(row => row.offsetWidth > 0);
                        return rows.length === 1 ? rows[0].dataset.id : '';
                    })()
                """, ready)
                return
            except RuntimeError:
                pass
        ready()

    def _back_to_web(self):
        self._session_request = None
        self._sessions.hide()
        self._shell.show()

    def _ensure_webview(self) -> None:
        """连接本机服务后再分配视图，脚本必须在网页自身的启动逻辑之前运行。"""
        if self._view is not None or self.layout() is None:
            return
        view = None
        try:
            from drifox_zero.sdk import WebView

            view = WebView(self)
            view.hide()
            view.page().setUserContent(scripts=[_PAGE_COMPAT], remote=True)
            view.loadFinished.connect(self._on_load_finished)
            self._web_layout.addWidget(view, 1)
            self._view = view
        except Exception as exc:
            if view is not None:
                view.deleteLater()
            logger.warning(f"[magpie] 网页视图初始化失败: {type(exc).__name__}")

    # ── 连接与状态 ───────────────────────────────────────

    def _target_url(self, cfg=None) -> str:
        cfg = cfg or _read_config()
        url = f"http://127.0.0.1:{cfg['port']}/"
        if cfg["key"]:
            url += "?k=" + quote(cfg["key"], safe="")
        return url

    def _connect_and_load(self):
        if not self._reload_btn.isEnabled():
            return
        cfg = _read_config()
        self._load_timeout.stop()
        self._model_retry.stop()
        self._sync_generation += 1
        self._models_btn.hide()
        self._browser_btn.setEnabled(False)
        self._models_btn.setEnabled(True)
        self._models_btn.setText("同步模型")
        self._notice.hide()
        self._probe_port = cfg["port"]
        self._status.setText(f"正在连接 127.0.0.1:{cfg['port']} …")
        self._reload_btn.setEnabled(False)

        def work():
            ok = _probe(cfg["port"])
            try:
                self._probe_done.emit(ok)
            except RuntimeError:
                pass  # 页面已销毁（窗口关闭）

        threading.Thread(target=work, daemon=True, name="magpie-web-probe").start()

    def _on_probe_done(self, ok):
        self._reload_btn.setEnabled(True)
        cfg = _read_config()
        if getattr(self, "_probe_port", cfg["port"]) != cfg["port"]:
            self._connect_and_load()
            return
        if not self.isVisible():
            return
        if ok is None:
            self._status.setText("端口被其他服务占用")
            self._show_guide(cfg, load_failed=True)
            self._notify("未识别到 Magpie", "请在连接设置中更换网页端口。未发送 Web Key。")
            return
        if not ok:
            self._status.setText(f"未连接  ·  127.0.0.1:{cfg['port']}")
            self._show_guide(cfg)
            if self.isVisible() and cfg.get("auto_start") and not self._auto_attempted:
                self._auto_attempted = True
                self._launch_magpie()
            return

        self._browser_btn.setEnabled(True)
        self._ensure_webview()
        if self._view is None:
            self._status.setText("内嵌视图不可用")
            self._show_guide(cfg, load_failed=True)
            self._notify("无法初始化网页视图", "请更新 DriFox 后重试，也可以在浏览器打开。")
            return

        self._guide.hide()
        self._view.show()
        self._status.setText(f"正在打开 127.0.0.1:{cfg['port']} …")
        self._load_timeout.start(15000)
        try:
            self._view.setUrl(QUrl(self._target_url(cfg)))
        except RuntimeError:
            self._load_timed_out()

    @staticmethod
    def _connected_status(port: int) -> str:
        """已连接状态条文案：顺带告诉用户 magpie 认不认得 DriFox。"""
        if _link_status():
            return f"已连接 127.0.0.1:{port} · DriFox 已登记"
        return f"已连接 127.0.0.1:{port} · 未登记 DriFox"

    def _on_load_finished(self, ok: bool):
        if not self._load_timeout.isActive():
            return
        if not ok:
            self._finish_load("failed")
            return
        # HTTP 401 也可能作为普通文本页「加载成功」。只取分类，不回传页面内容。
        self._view.page().runJavaScript("""
            (() => {
                const text = document.body?.innerText.trim() || '';
                if (!text) return 'blank';
                if (!document.scripts.length &&
                    /MAGPIE_WEB_KEY|unauthorized|forbidden|not signed in/i.test(text)) return 'auth';
                return 'ready';
            })()
        """, self._finish_load)

    def _finish_load(self, result):
        if not self._load_timeout.isActive():
            return
        if result == "ready":
            self._load_timeout.stop()
            self._empty_notified = False
            self._status.setText(self._connected_status(self._probe_port))
            self._models_btn.show()
            if _read_config().get("auto_connect"):
                self._sync_models()
        elif result == "blank":
            generation = self._sync_generation
            QTimer.singleShot(450, lambda: self._on_load_finished(True) if generation == self._sync_generation else None)
        elif result in ("auth", "failed"):
            self._load_timeout.stop()
            self._status.setText("请核对 Web Key" if result == "auth" else "页面加载失败")
            self._show_guide(_read_config(), load_failed=True)

    def _load_timed_out(self):
        self._load_timeout.stop()
        self._status.setText("页面未能显示，请重新加载")
        self._show_guide(_read_config(), load_failed=True)

    # ── 一键启动（经宿主 process.start 能力） ─────────────

    def _open_settings(self):
        try:
            if _caps("ui.settings.open")(section="config"):
                return
        except (RuntimeError, PermissionError, TypeError):
            pass
        self._notify("连接设置", "请在设置 → 插件 → magpie 中检查网页端口和 Web Key。")

    def _launch_or_cancel(self):
        if not self._reload_btn.isEnabled():
            self._cancel.set()
            self._launch_btn.setEnabled(False)
            self._status.setText("正在取消…")
        else:
            self._launch_magpie()

    def _progress_update(self, done, size):
        if not self._cancel.is_set():
            self._status.setText(f"正在下载 Magpie · {done / size:.0%} · {size / 1048576:.0f} MB")
            self._launch_btn.setText("取消下载")
            self._launch_btn.setEnabled(True)

    def _launch_magpie(self):
        from . import runtime

        cfg = _read_config()
        self._probe_port = cfg["port"]
        self._status.setText("正在准备 Magpie…")
        self._reload_btn.setEnabled(False)
        self._launch_btn.setEnabled(False)
        self._cancel.clear()

        def work():
            ok, err = False, ""
            try:
                executable = runtime.prepare(self._progress.emit, self._cancel)
                if self._cancel.is_set():
                    raise InterruptedError()
                detected = _probe(cfg["port"])
                if detected is None:
                    raise RuntimeError("网页端口已被其他服务占用，请在连接设置中更换端口")
                if not detected:
                    self._ensure_agent_link(log_only=True)
                    self._prepared.emit(executable)
                    return
                ok = True
            except InterruptedError:
                err = "已取消下载，随时可以重试"
            except PermissionError:
                err = "启动未获授权，请检查插件的进程权限"
            except (OSError, ValueError):
                err = "无法准备本机服务，请检查网络、磁盘空间与文件权限后重试"
            except RuntimeError as exc:
                err = str(exc)
            except Exception as exc:
                err = f"本机服务未能启动（{type(exc).__name__}）"
            try:
                self._start_done.emit(ok, err)
            except RuntimeError:
                pass

        threading.Thread(target=work, daemon=True, name="magpie-web-launch").start()

    def _start_process(self, executable):
        """权限对话框和配置写入留在主线程，下载、校验和等待服务在后台。"""
        cfg = _read_config()
        if self._cancel.is_set() or not self.isVisible():
            self._on_start_done(False, "已取消准备")
            return
        if cfg["port"] != self._probe_port:
            self._reload_btn.setEnabled(True)
            self._launch_btn.setEnabled(True)
            self._auto_attempted = False
            self._connect_and_load()
            return
        self._launch_btn.setEnabled(False)
        self._status.setText("正在启动 Magpie…")
        try:
            start = _caps("process.start")
            if not start:
                raise PermissionError
            key = _ensure_web_key(cfg)
            start(_web_argv(cfg["port"], executable), env={"MAGPIE_WEB_KEY": key}, name="magpie-web")
            self._executable = executable
        except PermissionError:
            self._on_start_done(False, "启动未获授权，请检查插件的进程权限")
            return
        except Exception as exc:
            self._on_start_done(False, "未能启动，请检查 Web Key 保存权限和程序路径")
            logger.warning(f"[magpie] 启动失败: {type(exc).__name__}")
            return

        def wait_ready():
            ok = _wait_port(cfg["port"])
            try:
                self._start_done.emit(bool(ok), "" if ok else "请检查网页端口或稍后重新加载")
            except RuntimeError:
                pass

        threading.Thread(target=wait_ready, daemon=True, name="magpie-web-ready").start()

    def _on_start_done(self, ok: bool, err: str):
        self._reload_btn.setEnabled(True)
        self._launch_btn.setEnabled(True)
        if not self.isVisible():
            return
        if ok:
            self._on_probe_done(True)
            return
        self._status.setText("未启动")
        self._notify("Magpie", err)
        self._show_guide(_read_config())

    def _retry_models(self):
        if self.isVisible() and _read_config().get("auto_connect"):
            self._sync_models()

    def _sync_models(self, *, manual=False):
        from .runtime import local_models

        if not self._models_btn.isEnabled() or not self.isVisible():
            return
        self._model_retry.stop()
        self._models_btn.setEnabled(False)
        self._models_btn.setText("同步中…")
        generation = self._sync_generation

        def fetch():
            models, error = [], ""
            try:
                models = local_models()
            except (PermissionError, RuntimeError) as exc:
                error = str(exc)
            except Exception:
                error = "请确认本机网关正在监听 3425 端口"
            try:
                self._models_done.emit((models, manual), error, generation)
            except RuntimeError:
                pass

        threading.Thread(target=fetch, daemon=True, name="magpie-models").start()

    def _on_models(self, payload, error, generation):
        if generation != self._sync_generation or not self.isVisible():
            return
        models, manual = payload
        self._models_btn.setEnabled(True)
        self._models_btn.setText("同步模型")
        if error:
            self._notify("网关未接入", error)
            return
        if not models:
            self._status.setText("已连接 · 暂无模型")
            if _read_config().get("auto_connect"):
                self._model_retry.start(15000)
            if manual or not getattr(self, "_empty_notified", False):
                self._empty_notified = True
                self._notify("添加首个模型", "请在「供应商」中添加或登录账号。可点击「同步模型」立即刷新。")
            return
        try:
            sync = _caps("ui.provider.connect_local")
            if not sync:
                raise RuntimeError("宿主尚不支持模型同步")
            result = sync(_PLUGIN, models)
        except Exception as exc:
            logger.debug(f"[magpie] 同步未完成: {type(exc).__name__}")
            self._notify("已发现模型", "请更新 DriFox 并授权本机模型同步，或在设置 → 供应商中添加 magpie。")
            return
        if result == "manual":
            self._status.setText("已连接 · 保留手动配置")
            self._notify("保留了原有连接", "请在 DriFox 供应商设置中刷新原有连接的模型列表。")
            return
        if result == "created" and self._executable:
            from .agent_link import connect_local_agent

            try:
                if connect_local_agent(self._executable, _caps("process.start"), models[0]):
                    generation = self._sync_generation
                    QTimer.singleShot(900, lambda: self._update_agent_page(generation, models))
            except Exception:
                self._status.setText(f"已连接 · {len(models)} 个模型")
                self._notify("模型已同步", "请在 Agent 页手动接入 DriFox，现有对话和用量不受影响。")
                return
        self._status.setText(f"已连接 · {len(models)} 个模型")
        self._notice.hide()
        if manual:
            from .agent_link import selected_model

            candidate = selected_model(models)
            if candidate:
                self._notify("Magpie 选中的模型", candidate)
                self._candidate = candidate
                self._apply_btn.show()
                return
        if result != "unchanged" or manual:
            self._notify("已同步到 DriFox", f"发现 {len(models)} 个模型。可在对话选择，或在 Agent 页选好后点「同步模型」。")

    def _update_agent_page(self, generation, models):
        """首次接入后刷新仍停留在引导页的视图，避免刷新用户已打开的表单。"""
        from .agent_link import selected_model

        if generation != self._sync_generation or not self._shell.isVisible() or not selected_model(models):
            return

        def refresh(safe):
            if safe and generation == self._sync_generation and self._shell.isVisible():
                self._connect_and_load()

        self._view.page().runJavaScript("""
            !!document.querySelector('[data-view="agents"].on') &&
            !document.querySelector('dialog[open], [aria-modal="true"], input:focus, textarea:focus')
        """, refresh)

    def _apply_model(self):
        if not self._candidate:
            return
        try:
            result = _caps("model.set")(model=self._candidate, provider=_PLUGIN)
            if result and result.get("ok"):
                self._notify("已应用到当前对话", f"{self._candidate} · 下一次发送时生效")
                return
        except Exception as exc:
            logger.debug(f"[magpie] 模型切换失败: {type(exc).__name__}")
        self._notify("无法切换模型", "请再次同步，或在当前对话的模型选择器中选择。")

    def _show_guide(self, cfg: dict, load_failed: bool = False):
        if self._view is not None:
            self._view.setVisible(False)
        self._guide.setVisible(True)
        self._guide_state = "load_failed" if load_failed else ""
        self._guide_cfg = dict(cfg or {})
        installed = _magpie_installed()
        self._guide_text.setText(
            self._guide_html(_start_command(cfg["port"]), cfg["key"], load_failed, installed)
        )
        # 按钮按分支显隐：未装→只留安装引导；key 不匹配→只留重启对齐
        self._ask_btn.setVisible(not installed and not load_failed)
        self._copy_btn.setVisible(installed and not load_failed)
        self._launch_btn.setText("启动 magpie web" if installed else "安装并启动")
        self._launch_btn.setVisible(not load_failed)
        # 识别按钮：已登记就只留「已认得」提示（无需再点），未登记时任意分支都可点
        linked = _link_status()
        self._link_btn.setVisible(installed and not linked)
        self._link_btn.setText("登记 DriFox")
        self._apply_theme()

    def _open_in_browser(self):
        from PyQt5.QtGui import QDesktopServices

        cfg = _read_config()
        if cfg["port"] != self._probe_port:
            self._connect_and_load()
            return
        if not QDesktopServices.openUrl(QUrl(self._target_url(cfg))):
            self._notify("无法打开浏览器", "请检查系统默认浏览器设置。")

    def _copy_command(self):
        cmd = _start_command((self._guide_cfg or _read_config())["port"])
        from PyQt5.QtWidgets import QApplication

        QApplication.clipboard().setText(cmd)
        self._notify("已复制", cmd)

    def _ensure_agent_link(self, log_only: bool = False):
        """把 DriFox 的 agent 条目登记进 magpie（幂等）。

        走注册表文件而非 ``magpie plugin add``：后者在无 Bun 的环境会去下载 Bun
        并长时间卡住（实测 180s 无返回）。agent 插件本身不需要 Bun。

        log_only=True 用于启动流程（不弹窗打扰，失败只记日志 + 回状态条）；
        False 用于用户主动点按钮（结果要明确告知）。
        """
        try:
            from . import agent_link

            state, info = agent_link.ensure_registered()
        except Exception as e:  # noqa: BLE001 — 登记失败不该阻断启动
            logger.warning(f"[magpie] 登记 DriFox agent 条目失败: {e}")
            if not log_only:
                self._notify("登记失败", str(e))
            return False

        if state == "error":
            logger.warning(f"[magpie] 登记 DriFox agent 条目失败: {info}")
            if not log_only:
                self._notify("登记失败", info)
            return False
        if state == "already":
            logger.debug("[magpie] DriFox agent 条目已登记，跳过")
        else:
            logger.info(f"[magpie] 已登记 DriFox agent 条目: {info}")
        return True

    def _sync_agent_link(self):
        """用户主动同步：登记 + 探测 magpie 是否真的认得（两级状态）。

        探测要起 `magpie <id>` 子进程（冷启动可能几秒），放后台线程跑，别冻 UI。
        """
        from PyQt5.QtWidgets import QApplication

        self._link_btn.setEnabled(False)
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            if not self._ensure_agent_link():
                return
        finally:
            QApplication.restoreOverrideCursor()
            self._link_btn.setEnabled(True)

        self._status.setText("正在确认 magpie 是否认得 DriFox …")

        def work():
            try:
                from . import agent_link

                active, detail = agent_link.probe_agent_active()
            except Exception as e:  # noqa: BLE001 — 探测失败按未生效处理
                active, detail = False, str(e)
            try:
                self._link_probed.emit(active, detail)
            except RuntimeError:
                pass  # 页面已销毁（窗口关闭）

        threading.Thread(target=work, daemon=True, name="magpie-agent-probe").start()

    def _on_link_probed(self, active: bool, detail: str):
        self._link_btn.setEnabled(True)
        if active:
            self._status.setText(self._connected_status(_read_config()["port"]) if self._view else "DriFox 已登记")
            self._notify("magpie 已认得 DriFox", f"{detail}（Agents / Usage 页可见）")
            self._link_btn.setVisible(False)
            return
        self._status.setText("已登记，magpie 未确认")
        if not _magpie_installed():
            self._notify("已登记，magpie 未安装", "装好 magpie 后重新打开这一页即可生效")
        else:
            self._notify("已登记但 magpie 未加载", f"magpie 返回：{detail}")

    def _ask_ai_to_install(self):
        """把安装/启动指令写进输入框，交给对话里的模型去执行。

        用 input.write 而非自己 subprocess：装软件涉及下载、PATH、权限与平台
        差异，交给模型按当前环境处理比插件硬编码更稳；插件只负责把意图摆到
        用户眼前。

        写提示词前先把 DriFox 的 agent 条目登记进 magpie 注册表：登记只写
        配置文件，不依赖 magpie 是否已装，所以装好后第一次启动就认得 DriFox
        （开箱即用）。登记失败不影响提示词（模型装完照样能用，用户可再点按钮）。
        """
        write = _caps("input.write")

        if write is None:
            self._notify("无法写入输入框", "当前宿主未提供 input.write 能力，请手动安装 magpie")
            return

        linked = self._ensure_agent_link(log_only=True)
        prompt = (
            "请帮我安装 magpie（https://github.com/yetone/magpie），安装好后启动它的网页服务，"
            "让 127.0.0.1:3430 能访问，然后告诉我一声。当前平台是 "
            f"{'Windows' if os.name == 'nt' else 'macOS/Linux'}。"
        )
        if linked:
            prompt += (
                "\n\n装好后不用管 DriFox 的识别：插件已经把 DriFox 的 agent 条目登记进 magpie，"
                "你只要确认 magpie 能正常启动即可。"
            )
        try:
            write(prompt, append=False, focus=True)
        except Exception as e:  # noqa: BLE001
            logger.warning(f"[magpie] 写入输入框失败: {e}")
            self._notify("写入失败", str(e))
            return
        self._notify("已填入输入框", "发送后模型会按你的环境装 magpie（可能需要下载与权限确认）")

    def _notify(self, title: str, content: str):
        if not self.isVisible():
            return
        self._candidate = ""
        self._apply_btn.hide()
        self._notice_timer.stop()
        self._notice_text.setPlainText(f"{title}  ·  {content}")
        self._notice.show()
        if title.startswith("已") and len(content) < 70:
            self._notice_timer.start(5500)

    def hideEvent(self, event):
        self._session_request = None
        self._model_retry.stop()
        self._sync_generation += 1
        self._cancel.set()
        self._load_timeout.stop()
        self._notice_timer.stop()
        self._notice.hide()
        super().hideEvent(event)

    # ── 主题 ─────────────────────────────────────────────

    def _ctx_colors(self) -> dict:
        from drifox_zero.sdk import isDarkTheme

        ctx = self._provider() if callable(self._provider) else {}
        colors = (ctx or {}).get("colors", {}) or {}
        dark = isDarkTheme()
        return {
            "text_primary": colors.get("text_primary")
            or ("rgba(255,255,255,0.9)" if dark else "rgba(0,0,0,0.85)"),
            "text_secondary": colors.get("text_secondary")
            or ("rgba(255,255,255,0.55)" if dark else "rgba(0,0,0,0.45)"),
            "border": colors.get("border") or ("rgba(255,255,255,0.12)" if dark else "rgba(0,0,0,0.12)"),
        }

    def _apply_theme(self):
        if self._sessions is not None:
            self._sessions.theme()
        self._colors = self._ctx_colors()
        c = self._colors
        self._status.setStyleSheet(
            f"color: {c['text_primary']}; padding: 7px 12px; background: rgba(68,139,220,0.10); border-radius: 7px;"
        )
        self._guide_text.setStyleSheet(
            f"color: {c['text_secondary']}; border: 1px solid {c['border']}; padding: 24px;"
            "border-radius: 12px; background: rgba(68,139,220,0.05);"
        )
        # 用 isHidden() 而非 isVisible()：窗口尚未显示时父级不可见会让
        # isVisible() 恒为 False，导致主题切换时引导文案不重刷
        # 引导文案按 _show_guide 存下的 cfg 重渲染（不重新读配置：读到的端口
        # 可能已变，会把刚展示的分支文案冲成另一个端口的版本）
        if not self._guide.isHidden() and self._guide_cfg is not None:
            self._guide_text.setText(
                self._guide_html(
                    _start_command(self._guide_cfg["port"]),
                    self._guide_cfg["key"],
                    self._guide_state == "load_failed",
                    _magpie_installed(),
                )
            )

    # ── 文案 ─────────────────────────────────────────────

    def _guide_html(self, command: str, key: str, load_failed: bool = False, installed: bool = True) -> str:
        c = self._colors or self._ctx_colors()
        body_lines = []
        if load_failed:
            head = "无法加载 magpie 页面"
            body_lines.append(
                "请确认网页服务仍在运行，并在「设置 → 插件 → magpie」核对网页端口和 Web Key。"
                "保存后点击上方「重新加载」。"
            )
            body_lines.append(
                "如果是手动启动，请使用启动链接中 k 参数的值。未设置固定密钥时，每次启动可能会更换。"
            )
        elif installed:
            head = "magpie 网页服务没有在监听"
            body_lines.append(
                "magpie 已安装。点下面的「启动 magpie web」直接拉起：插件会"
                "自动固定 key 并在就绪后自动加载，无需终端。也可以复制命令"
                "自己启动："
            )
            body_lines.append(
                "<code style=\"padding:2px 6px;border-radius:4px;"
                f"border:1px solid {c['border']}\">{command}</code>"
            )
            if not key:
                body_lines.append(
                    "另外：可以设 <code>MAGPIE_WEB_KEY</code> 固定 key，并填进插件设置。"
                )
        else:
            head = "首次准备 Magpie"
            body_lines.append(
                "从官方发行页下载适合当前系统的程序，校验后保存在 DriFox 插件数据目录。"
                "启动时请核对 DriFox 的进程授权提示，无需手动设置密钥。"
            )
            body_lines.append(
                '也可以自己去 <a href="https://usemagpie.ai">usemagpie.ai</a> 下载。'
            )
        body = "<br><br>".join(body_lines)
        return (
            f"<div style=\"font-size:15px;color:{c['text_primary']};margin-bottom:8px\">{head}</div>"
            f"<div>{body}</div>"
        )


def _start_command(port: int) -> str:
    """按端口给出可复制的启动命令（3430 是默认端口，其他端口需显式 --addr）。"""
    if port == _DEFAULT_WEB_PORT:
        return "magpie web --no-open"
    return f"magpie web --addr 127.0.0.1:{port} --no-open"
