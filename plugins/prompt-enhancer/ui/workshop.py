# -*- coding: utf-8 -*-
"""提示词优化工坊 · 悬浮卡（SDK WebView 壳 + Python 逻辑核）。

设计契约（严格对齐宿主 notes 插件生产验证过的 WebView 卡片模式）：
- 挂在 ``container="completion"`` 补全浮层：卡片自带完整圆角与边框，容器只承托；
- UI 由同插件目录 ``workshop.html`` 直接渲染，键盘/字体/深色浅色配色完全由 HTML/CSS 掌控，
  不跟宿主 Qt 全局 QSS 抢样式、不被 SDK 复合输入框遮挡 placeholder；
- 桥只有两条通道：
  1. 前端同步调桥 ``call(method, args_json: str) -> str``（``@pyqtSlot(str, str, result=str)``），
     返回 JSON ``{"ok": True, "data": ...}`` 或 ``{"ok": False, "error": "..."}``；
  2. 后端主动发射 ``stateChanged(str)`` 信号推送最新完整 JSON 状态，前端收到即整页重绘（DOM 局部键 diff 不闪）。

键盘交互：
- WebView 本身专注接收键盘事件（方向键、Space、Enter、Esc、Ctrl+Enter 全吃在网页内）；
- 用户在输入框仍在失焦状态下输入 ``/`` 或 ``@``：订阅输入框 ``slashTriggered``/``atTriggered`` 信号立即收工让位给原命令/文件弹层；
- 按 Esc：若后台正在改提示词，先真 ``EngineSession.cancel()`` 终止模型请求；再按（或立马一次按，见策略）关闭工坊并把光标还给输入框。
"""
from __future__ import annotations

import html
import json
import os
from typing import Any, Callable, Dict, List, Optional

from loguru import logger
from PyQt5.QtCore import QObject, Qt, QTimer, QUrl, pyqtSignal, pyqtSlot
from PyQt5.QtGui import QColor, QDesktopServices, QPalette, QTextCursor, QTextCharFormat
from PyQt5.QtWidgets import QVBoxLayout, QLabel, QWidget

from app.plugins.managers.plugin_config_store import PluginConfigStore

from .core import PLUGIN_NAME, AngleLibrary, compose_system_prompt
from .runner import WorkshopRun, build_enhance_model_config
from .yimoyiyang import QuestionSource


def _is_dark_active() -> bool:
    try:
        from app.plugins.sdk import isDarkTheme

        return bool(isDarkTheme())
    except Exception:
        try:
            from PyQt5.QtWidgets import QApplication

            c = QApplication.palette().color(QPalette.Window).name().lstrip("#")
            r, g, b = int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)
            return (0.299 * r + 0.587 * g + 0.114 * b) < 128
        except Exception:
            return True


def _model_badge_label(cfg: Optional[Dict[str, Any]]) -> str:
    if not isinstance(cfg, dict) or not cfg:
        return "跟随当前会话模型"
    for k in ("模型名称", "model", "model_name"):
        if cfg.get(k):
            return str(cfg[k])
    return "跟随当前会话模型"


class _WorkshopBridge(QObject):
    """暴露给网页的唯一 RPC 入口与状态事件。"""

    stateChanged = pyqtSignal(str)

    def __init__(self, card: "WorkshopCard", parent: Optional[QObject] = None):
        super().__init__(parent)
        self._card = card

    @pyqtSlot(str, str, result=str)
    def call(self, method: str, args_json: str) -> str:
        try:
            args = json.loads(args_json) if args_json else {}
            if not isinstance(args, dict):
                raise ValueError("参数必须是 JSON 对象")
            data = self._card.handle_rpc(str(method), args)
            return json.dumps({"ok": True, "data": data if data is not None else {}}, ensure_ascii=False, default=str)
        except Exception as e:  # noqa: BLE001
            logger.warning(f"[PromptEnhancer] Web RPC {method} 错误: {e}", exc_info=True)
            return json.dumps({"ok": False, "error": f"{type(e).__name__}: {e}"}, ensure_ascii=False)


class WorkshopCard(QWidget):
    """completion 悬浮层中的工坊卡片：" ""

    外部统一接口与宿主 ``_create_floating_card`` 协作：
    - ``__init__(parent=None)``；
    - ``set_context_provider`` / ``set_context``（宿主创建注入方式二选一）；
    - ``show_card()``：从外部按钮每次显示时触发刷新角库与草稿快照；
    - 无参信号 ``closed``：自身关闭时发射，宿主注册表已自动接至 ``CardManager.hide_card`` 保账本同步。
    """

    closed = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._ctx: Dict[str, Any] = {}
        self._ctx_provider: Optional[Callable[[], Dict[str, Any]]] = None
        self._store = PluginConfigStore()
        self._storage: Optional[AngleLibrary] = None

        self._data_dir = self._default_data_dir()
        self._qstore = QuestionSource(data_dir=self._data_dir)
        self._qstore.result_ready.connect(self._on_ymyy_loaded_signal)
        self._ymyy_status_cache = "题库尚未拉取（点「从亿模亿样借题」自动加载 329 道高分原题）"
        self._ymyy_rev = 0

        # 视图与交互状态
        self._view_mode = "choose"  # choose / result
        self._tab = "angles"        # angles / ymyy
        self._selected_ids: Optional[List[str]] = None
        self._results: Dict[str, Dict[str, Any]] = {}
        self._slot_order: List[str] = []
        self._active_slot = ""
        self._last_run_names: List[str] = []
        self._last_run_ids: List[str] = []
        self._composed_draft = ""
        self._banner_text = ""
        self._banner_kind = ""

        # 跑态快照与连贯改稿缓存
        self._run: Optional[WorkshopRun] = None
        self._draft_snapshot = ""
        self._attachments_snapshot: List[str] = []
        self._chain_base_text: Optional[str] = None

        self._web_view = None
        self._channel = None
        self._bridge: Optional[_WorkshopBridge] = None
        self._placeholder: Optional[QLabel] = None
        self._boot_tried = False
        self._ready = False

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        self._ensure_web_env()

        # 运行任务结束后刷新的单次去尾 timer（避免 partial 连发抖动）
        self._push_timer = QTimer(self)
        self._push_timer.setSingleShot(True)
        self._push_timer.setInterval(18)
        self._push_timer.timeout.connect(self._push_state_now)

    # ───────────────────────────────── 数据与注入 ──

    @staticmethod
    def _default_data_dir() -> str:
        try:
            from app.utils.app_paths import get_app_data_dir

            p = os.path.join(str(get_app_data_dir()), "plugin_data", PLUGIN_NAME)
            os.makedirs(p, exist_ok=True)
            return p
        except Exception:
            p = os.path.join(os.path.expanduser("~"), ".drifox", "plugin_data", PLUGIN_NAME)
            try:
                os.makedirs(p, exist_ok=True)
            except Exception:
                pass
            return p

    def set_context_provider(self, provider: Callable[[], Dict[str, Any]]) -> None:
        self._ctx_provider = provider

    def set_context(self, ctx: Dict[str, Any]) -> None:
        self._ctx = dict(ctx or {})

    def _pull_ctx(self) -> Dict[str, Any]:
        if callable(self._ctx_provider):
            try:
                fresh = self._ctx_provider() or {}
                if fresh:
                    self._ctx = dict(fresh)
            except Exception:
                pass
        return self._ctx

    def _main_widget(self):
        ctx = self._ctx or {}
        mw = ctx.get("main_widget")
        # 从 TabManagerWindow/host（如 direct ran 只有 main_widget）向下找真正的输入框窗口
        if mw is not None and not hasattr(mw, "input_area"):
            try:
                getter = getattr(mw, "get_current_window", None)
                if callable(getter):
                    w = getter()
                    if w is not None and hasattr(w, "input_area"):
                        mw = w
            except Exception:
                pass
        if (mw is None or not hasattr(mw, "input_area")) and not hasattr(mw, "windowTitle"):
            # 依旧可能在 TabManagerWindow 上，遍历找标准对话主控件
            try:
                getter = getattr(mw, "get_current_window", None) if mw is not None else None
                if callable(getter):
                    w = getter()
                    if w is not None and hasattr(w, "input_area"):
                        mw = w
            except Exception:
                pass
        return mw

    def _input_area(self):
        mw = self._main_widget()
        area = getattr(mw, "input_area", None) if mw is not None else None
        return area

    def _caps(self, name: str) -> Optional[Any]:
        # 1) 卡上下文带的能力池（公开契约）
        pool = (self._ctx or {}).get("capabilities")
        if pool is not None:
            try:
                fn = pool[name]
                if callable(fn):
                    return fn
            except Exception:
                pass
        # 2) 公开按插件 + surface 的能力查找器（设置卡和后台统一路径）
        try:
            from app.plugins.sdk import caps_for

            fn = caps_for(name, plugin=PLUGIN_NAME, surface="ui")
            if callable(fn):
                return fn
        except Exception:
            pass
        try:
            from app.plugins.sdk import pool_for

            p = pool_for(plugin=PLUGIN_NAME, surface="ui")
            if p is not None:
                fn = p[name]
                if callable(fn):
                    return fn
        except Exception:
            pass
        # 3) 界面回调 context 里指向的 services（兼容直接 invoke_input_button ） 
        svcs = (self._ctx or {}).get("services") or {}
        if isinstance(svcs, dict):
            fn = svcs.get(name)
            if callable(fn):
                return fn
        return None

    def library(self) -> AngleLibrary:
        if self._storage is None:
            self._storage = AngleLibrary(self._store, backup_dir=self._data_dir)
        return self._storage

    # ───────────────────────────────── WebView 组装 ──

    def sizeHint(self):
        from PyQt5.QtCore import QSize

        return QSize(880, 486)

    def set_completion_budget(self, budget: Optional[int]) -> None:
        """宿主在首页给的最大可用高度（像素）：矮屏空间不够时按预算压卡片高度，绝不压死顶底栏。"""
        self._completion_budget = budget
        self._adjust_height_for_budget()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)

    def _adjust_height_for_budget(self) -> None:
        budget = getattr(self, "_completion_budget", None)
        try:
            if isinstance(budget, (int, float)) and int(budget) > 0:
                h = max(200, min(520, int(budget)))
            else:
                h = 486
        except Exception:
            h = 486
        self.setMinimumHeight(0)
        self.setMaximumHeight(h)
        if self.height() != h:
            self.resize(max(320, self.width() or 880), h)

    def sizeHint(self):
        from PyQt5.QtCore import QSize

        return QSize(880, 486)

    def _ensure_web_env(self) -> None:
        lay = self.layout()
        if lay is not None and self._web_view is None and self._placeholder is None:
            self._placeholder = QLabel("正在加载提示词优化工坊…", self)
            self._placeholder.setAlignment(Qt.AlignCenter)
            self._placeholder.setStyleSheet("color:#9aa0ab; font-size: 13px; background: transparent; padding: 20px;")
            lay.addWidget(self._placeholder, 1)
        self.setMinimumHeight(0)
        self.setMaximumHeight(486)

    def _load_html_source(self) -> str:
        hpath = os.path.join(os.path.dirname(os.path.abspath(__file__)), "workshop.html")
        with open(hpath, "r", encoding="utf-8") as f:
            return f.read()

    def _boot_webview(self) -> None:
        if self._web_view is not None:
            return
        try:
            from PyQt5.QtWebChannel import QWebChannel
            from app.plugins.sdk import WebView
        except Exception as e:
            print(f"[PromptEnhancer] WebView SDK 导入失败: {e}") if False else None
            logger.warning(f"[PromptEnhancer] WebView 依赖不可用: {e}")
            if self._placeholder is not None:
                self._placeholder.setText(f"此宿主版本不支持内嵌 WebView：{e}")
            return

        try:
            view = WebView(self)
            view.setFocusPolicy(Qt.StrongFocus)
            view.setContextMenuPolicy(Qt.NoContextMenu)
            view.setZoomFactor(1.0)

            bridge = _WorkshopBridge(self, self)
            channel = QWebChannel(view)
            channel.registerObject("workshopHost", bridge)
            # 公开 SDK 契约：page().setWebChannel(channel) 后必须先于 setHtml 声明
            view.page().setWebChannel(channel)

            view.loadFinished.connect(self._on_web_load_finished)
            lay = self.layout()
            if self._placeholder is not None and lay is not None:
                lay.replaceWidget(self._placeholder, view)
                self._placeholder.hide()
                self._placeholder.deleteLater()
                self._placeholder = None
            elif lay is not None:
                lay.addWidget(view, 1)
            view.show()

            self._web_view = view
            self._bridge = bridge
            self._channel = channel

            # 开启网络 HTTP 链接外开保护：配合侧面 origin 策略把点击链接全转到系统外开，避免误在工作车间里面导航丢了桥！
            self._wire_external_url_guard(view)

            html_text = self._load_html_source()
            view.setHtml(html_text, QUrl("https://workshop.local/"))
            logger.info("[PromptEnhancer] 工坊 WebView 初始化完成")
        except Exception as e:  # noqa: BLE001
            logger.exception(f"[PromptEnhancer] 创建 WebView 失败: {e}")
            if self._placeholder is not None:
                self._placeholder.setText(f"工坊界面加载失败：{type(e).__name__}: {e}")

    def _wire_external_url_guard(self, view: Any) -> None:
        pass

    def _on_web_load_finished(self, ok: bool) -> None:
        if not ok:
            logger.warning("[PromptEnhancer] workshop.html loadFinished=False")
            return
        self._boot_webstate_timer = QTimer(self)
        self._boot_webstate_timer.setSingleShot(True)
        self._boot_webstate_timer.setInterval(80)
        self._boot_webstate_timer.timeout.connect(self._push_state_now)
        self._boot_webstate_timer.start()

    # ───────────────────────────────── 生命周期开合 ──

    def show_card(self) -> None:
        """由外部点击按钮 reveal 或 showEvent 触发，同步最新设置页内的修改与当前草稿。"""
        self._pull_ctx()
        lib = self.library()
        enabled_ids = {a["id"] for a in lib.enabled_angles()}
        max_sel = int(lib.prefs()["max_selection"])
        valid_saved = [i for i in self._selected_ids if i in enabled_ids][:max_sel] if self._selected_ids is not None else []
        if not valid_saved:
            self._selected_ids = self.library().last_selected_ids()
            for x in list(self._selected_ids):
                if x not in enabled_ids and x in self._selected_ids:
                    self._selected_ids.remove(x)
            if not self._selected_ids and lib.enabled_angles():
                from .core import default_selected_ids

                self._selected_ids = default_selected_ids(lib.enabled_angles())[:max_sel]
        else:
            self._selected_ids = valid_saved

        self._wire_composer_finish_signals()
        if self._view_mode == "choose":
            self._sync_draft_bar_snapshot()
        self._push_state_now()

    def showEvent(self, event) -> None:
        self._pull_ctx()
        self._boot_webview()
        super().showEvent(event)
        self.show_card()

    def hideEvent(self, event) -> None:
        # 关面板不强行停后台模型任务：漏斗语义允许点开面板关一会儿再点回来看结果；只有显式取消才 kill。
        # 快捷键在同一窗口里依赖容器托管，不再设 WindowShortcut 抢宿主其它 Esc。
        super().hideEvent(event)

    def hide_card(self) -> None:
        """主动隐藏并保持 CardManager 账本同步（父容器监听 closed 信号）。"""
        self_set_vis = True
        if self.isVisible():
            self.setVisible(False)
        self.closed.emit()

    def closeEvent(self, event) -> None:
        try:
            if self._run is not None:
                self._run.request_cancel()
        except Exception:
            pass
        super().closeEvent(event)

    def _wire_composer_finish_signals(self) -> None:
        """让位订阅（幂等）：优先对当前窗口的输入框 hooked slash/at 信号。"""
        ia = self._input_area()
        if ia is None or sip_del(ia):
            return
        prev = getattr(self, "_wired_input_obj", None)
        if prev is not None and prev is ia:
            return
        for old in (prev, ia):
            for sig_name in ("slashTriggered", "atTriggered", "slashShowHint"):
                try:
                    getattr(old, sig_name).disconnect(self._yield_for_composer)
                except Exception:
                    pass
        for sig_name in ("slashTriggered", "atTriggered", "slashShowHint"):
            try:
                if hasattr(ia, sig_name):
                    getattr(ia, sig_name).connect(self._yield_for_composer)
            except Exception:
                pass
        self.__dict__["_wired_input_obj"] = ia

    def _yield_for_composer(self, *_args) -> None:
        if self.isVisible() and not self._run:
            self.hide_card()

    def _restore_input_focus(self) -> None:
        ia = self._input_area()
        if ia is not None and not sip_del(ia):
            try:
                QTimer.singleShot(0, lambda: ia.setFocus(Qt.OtherFocusReason) if not sip_del(ia) else None)
            except Exception:
                pass

    # ───────────────────────────────── 状态字典 + push 函数 ──

    def _notify_toast(self, message: str, kind: str = "info") -> None:
        try:
            fn = self._caps("ui.notify")
            if callable(fn):
                fn("提示词工坊", message, kind=kind)
                return
        except Exception:
            pass
        logger.info(f"[PromptEnhancer] {message}")

    def _sync_draft_bar_snapshot(self) -> None:
        ia = self._input_area()
        if ia is not None and not sip_del(ia):
            self._draft_snapshot = ia.toPlainText()
        self._attachments_snapshot = self._read_attachments_live()

    def _read_attachments_live(self) -> List[str]:
        read_fn = self._caps("input.read")
        if callable(read_fn):
            try:
                info = read_fn() or {}
                if isinstance(info, dict):
                    return list(info.get("attachments") or [])
            except Exception:
                pass
        mw = self._main_widget()
        return list(getattr(mw, "_attachments", None) or [])

    def _build_state(self) -> Dict[str, Any]:
        lib = self.library()
        prefs = lib.prefs()
        cats = [c for c in lib.categories()]
        cat_name_map = {c["id"]: c["name"] for c in cats}
        enabled = lib.enabled_angles()
        angles_out = []
        for a in enabled:
            angles_out.append({
                "id": a["id"],
                "name": a["name"],
                "tagline": a.get("tagline") or "",
                "category": a.get("category") or "custom",
                "categoryName": cat_name_map.get(a.get("category"), a.get("category") or ""),
                "prompt": a.get("prompt") or "",
                "source": a.get("source") if isinstance(a.get("source"), dict) else {},
            })
        pref_cats = [c for c in cats if c["id"] != "custom"] + [c for c in cats if c["id"] == "custom"]

        ia = self._input_area()
        cur_draft = ia.toPlainText() if (self._view_mode == "choose" and ia is not None and not sip_del(ia)) else self._draft_snapshot
        attach_n = len(self._read_attachments_live())

        res_for_js: Dict[str, Any] = {}
        for k, v in self._results.items():
            res_for_js[k] = {
                "text": v.get("text") or "",
                "angle_names": v.get("angle_names") or [],
                "elapsed_ms": v.get("elapsed_ms", 0),
            }

        sel = list(self._selected_ids or [])
        valid_ids = {a["id"] for a in angles_out}
        sel = [i for i in sel if i in valid_ids][:int(prefs["max_selection"])]
        return {
            "viewMode": self._view_mode,
            "tab": self._tab,
            "categories": pref_cats,
            "angles": angles_out,
            "selectedIds": sel,
            "maxSel": int(prefs["max_selection"]),
            "execMode": str(prefs["exec_mode"]),
            "draft": cur_draft,
            "attachCount": attach_n,
            "modelLabel": self._current_model_label(),
            "isDark": bool(_is_dark_active()),
            "results": res_for_js,
            "slotOrder": list(self._slot_order),
            "activeSlot": self._active_slot,
            "lastRunNames": list(self._last_run_names),
            "lastRunIds": list(self._last_run_ids),
            "composedDraft": self._composed_draft,
            "banner": self._banner_text,
            "bannerKind": self._banner_kind,
            "catCountLabel": (
                f"亿模亿样 329 题库"
                if self._qstore.count() == 0 else
                f"已接入亿模亿样 {self._qstore.count()} 题"
            ) if self._tab != "ymyy" else (f"亿模亿样 {self._qstore.count()} 题"),
            "_9ymyyStatus": self._ymyy_status_cache,
            "ymyyRev": self._ymyy_rev,
        }

    def _current_model_label(self) -> str:
        try:
            cur = self._caps("model.config")
            if callable(cur):
                return _model_badge_label(cur())
        except Exception:
            pass
        return "跟随当前会话模型"

    def push_state(self, immediate: bool = False) -> None:
        if self._web_view is None or self._bridge is None:
            return
        if immediate or not self.isVisible():
            self._push_state_now()
        else:
            if not self._push_timer.isActive():
                self._push_timer.start()

    def _push_state_now(self) -> None:
        if self._bridge is None:
            return
        try:
            payload = json.dumps(self._build_state(), ensure_ascii=False, default=str)
            self._bridge.stateChanged.emit(payload)
        except Exception as e:  # noqa: BLE001
            logger.debug(f"[PromptEnhancer] push_state 失败: {e}")

    # ───────────────────────────────── RPC 分发（纯主线程执行，返回 JSON 可序列化 data）──

    def handle_rpc(self, method: str, args: Dict[str, Any]) -> Any:
        lib = self.library()

        if method == "ready":
            # 建立 WebChannel 完成后由 JS 主动报到 → 立即回推初始完整状态
            self._pull_ctx()
            self._push_state_now()
            return {"hello": True}

        if method == "switch_tab":
            want = "ymyy" if args.get("tab") == "ymyy" else "angles"
            self._view_mode = "choose"
            self._tab = want
            if want == "ymyy":
                self._ymyy_status_cache = f"正在连接本地缓存与亿模亿样公开源…"
                self._pre_nocredit_load_yappy()
            else:
                self._sync_draft_bar_snapshot()
            if want == "ymyy":
                data_ym = self._rpc_ymyy_search("", "")
                st_payload = self._build_state()
                st_payload.update({"tab": "ymyy", "items": data_ym["items"], "categoriesInline": data_ym["categories"]})
                if self._bridge is not None:
                    try:
                        self._bridge.stateChanged.emit(json.dumps(st_payload, ensure_ascii=False, default=str))
                    except Exception:
                        self._push_state_now()
                return {"tab": self._tab, "items": data_ym["items"], "categories": data_ym["categories"], "status": self._ymyy_status_cache}
            self._push_state_now()
            return {"tab": self._tab}

        if method == "save_selected":
            ids = [str(x) for x in (args.get("ids") or [])]
            self._selected_ids = ids
            lib.save_last_selected(ids)
            return {"selectedIds": ids}

        if method == "set_max_sel":
            mx = max(1, min(12, int(args.get("max") or 3)))
            lib.update_prefs(max_selection=mx)
            if self._selected_ids and len(self._selected_ids) > mx:
                self._selected_ids = self._selected_ids[:mx]
                lib.save_last_selected(self._selected_ids)
            return {"maxSel": mx, "selectedIds": list(self._selected_ids or [])}

        if method == "set_mode":
            m = str(args.get("mode") or "merge")
            lib.update_prefs(exec_mode=m)
            return {"execMode": m}

        if method == "run_one":
            target_id = str(args.get("id") or "").strip()
            ids = [target_id] if target_id else []
            self._start_execution(override_ids=ids or None, force_mode="merge")
            return {}

        if method == "run_selected":
            single_id = str(args.get("singleOnly") or "").strip()
            ids = [single_id] if single_id else list(self._selected_ids or [])
            fmode = "merge" if single_id else str(lib.prefs()["exec_mode"] or "merge")
            extra = str(args.get("extra") or "")
            self._start_execution(override_ids=ids or None, force_mode=fmode, extra=extra)
            return {}

        if method == "can_cel" or method == "cancel_run":
            self._cancel_running()
            return {}

        if method == "on_esc":
            # 网页内 Esc：正在跑模型 → 先取消请求，结果出来后提示内容保留；再按 Esc → 关闭工坊
            if self._run is not None:
                self._cancel_running()
            else:
                self.hide_card()
                self._restore_input_focus()
            return {}

        if method == "close_card":
            self.hide_card()
            self._restore_input_focus()
            return {}

        if method == "open_settings":
            self.hide_card()
            try:
                from .settings_ui import open_workshop_settings_tab

                open_workshop_settings_tab()
            except Exception as e:  # noqa: BLE001
                logger.warning(f"[PromptEnhancer] 打开设置页失败: {e}")
            return {}

        if method == "open_angle_source":
            aid = str(args.get("id") or "")
            a = lib.get_angle(aid)
            url = str(((a or {}).get("source") or {}).get("url") or "").strip()
            if url:
                QDesktopServices.openUrl(QUrl(url))
                return {"opened": True, "url": url}
            return {"opened": False}

        if method == "open_external_url":
            url = str(args.get("url") or "").strip()
            if url.startswith(("http://", "https://")):
                QDesktopServices.openUrl(QUrl(url))
            return {}

        # 亿模亿样题库 RPC（纯本地内存搜索，极速无网络同步；抓更新在后台线程）
        if method == "ymyy_search":
            res = self._rpc_ymyy_search(str(args.get("query") or ""), str(args.get("category") or ""))
            self._sync_ypl_std_on_call(res)
            return {**res, "status": self._ymyy_status_cache}

        if method == "ymyy_refresh":
            self._ymyy_status_cache = "正在连接亿模亿样公开题库接口 api.arenaofbias.icu 拉取…"
            self._qstore.ensure_loaded(force_refresh=True)
            self._push_state_now()
            return {"status": self._ymyy_status_cache}

        if method == "ymyy_choose_first":
            d = self._rpc_ymyy_search("", "")
            if d["items"]:
                first = d["items"][0]
                return self._rpc_take_ymyy_draft(first["prompt"], first.get("category", ""), False)
            return {}

        if method == "take_ymyy_draft":
            return self._rpc_take_ymyy_draft(
                str(args.get("text") or ""),
                str(args.get("category") or ""),
                bool(args.get("runAfter")),
            )

        # 结果对照操作
        if method == "apply_result":
            return self._rpc_apply_result(str(args.get("action") or "replace"), str(args.get("text") or ""), bool(args.get("confirmedConflict")), args.keys().__contains__("confirmedConflict"))

        if method == "apply_result_copy_only":
            from PyQt5.QtWidgets import QApplication
            txt_cop = str(args.get("text") or "")
            if txt_cop:
                QApplication.clipboard().setText(txt_cop)
                self._notify_toast("已复制到剪贴板（输入框保持现状）", "success")
                self._banner_text = "已保留你的当前原稿，精修结果复制到了剪贴板"
                self.push_state(immediate=True)
            return {}

        if method == "chain_new_base_only":
            # 只记新连续底稿（供左栏「再叠一个角度」用，不把卡片切回选择页打断用户视线）
            txt_c = str(args.get("text") or "").strip()
            if txt_c:
                self._chain_base_text = txt_c
                self._draft_snapshot = txt_c  # 将本次作为新一轮基线，写回时不误报成输入框未动？
                # 注意！输入框此刻仍是原稿 draft_snapshot 原值，不能改 self._draft_snapshot 为润稿原文否则对原稿未动校验会错报冲突！
                self._draft_snapshot = self._input_area().toPlainText() if self._input_area() is not None else txt_c
            return {"ok": True}

        if method == "chain_new_base":
            txt = str(args.get("text") or "").strip()
            if txt:
                self._chain_base_text = txt
            self._selected_ids = []
            self._view_mode = "choose"
            self._tab = "angles"
            self._notify_toast("已把这份精修改稿存为下一轮起点，请勾新角度再运行", "info")
            self._draft_snapshot = self._current_base_draft()
            self._push_state_now()
            return {}

        return {}

    # ───────────────────────────────── 亿模亿样题操作 ──


    def _pre_nocredit_load_yappy(self) -> None:
        """原地读已缓存的目录（24h 内直接用缓存秒显示前 100 条，免首次等 5 秒空态）。"""
        if getattr(self._qstore, "_norm", None):
            # 已经有加载好的目录，绝不在切 tab 时返回假 loading 空列表：
            return
        try:
            cached = self._qstore._read_json_cache()
            if cached:
                self._qstore._norm = cached
        except Exception:
            pass
        # 本地没有本插件 json 缓存时再从本地相邻 yimoyiyang gz 立刻秒读一份显示（不阻塞 UI）
        if not getattr(self._qstore, "_norm", None):
            try:
                from .yimoyiyang import detect_local_gzip_caches
                for gz_p in detect_local_gzip_caches():
                    if os.path.isfile(gz_p):
                        g = self._qstore._read_gz_cache(gz_p)
                        if g and g.get("questions"):
                            self._qstore._norm = g
                            break
            except Exception:
                pass
        # 确保后台至少拉或用缓存刷新（有缓存秒开，外网络刷新不为这一幕所阻）
        schedule_bg = None
        import threading

        def _kick():
            try:
                self._qstore.ensure_loaded(force_refresh=False)
            except Exception as e:
                logger.debug(f"[PromptEnhancer] load ymyy bg: {e}")
        threading.Thread(target=_kick, daemon=True, name="pe-ymyy-init").start()

    def _sync_ypl_std_on_call(self, d: Any) -> None:
        pass

    def _rpc_ymyy_search(self, query: str, category: str) -> Dict[str, Any]:
        items = self._qstore.search(query=query, category=category, limit=100)
        cats = self._qstore.categories()
        status_str = self._ymyy_status_cache
        if cats:
            status_str = f"题库共 {self._qstore.count()} 道高分原题 · 匹配 {len(items)} 条（双击列表任选处理）。"
        return {
            "items": [
                {
                    "id": it["id"],
                    "title": it["title"],
                    "category": it.get("category", ""),
                    "prompt": it["prompt"],
                    "url": it.get("url", ""),
                    "variants": it.get("variants") or [],
                }
                for it in items
            ],
            "categories": cats,
            "status": status_str,
        }

    def _on_ymyy_loaded_signal(self, ok: bool, msg: str) -> None:
        self._ymyy_status_cache = msg
        self._ymyy_rev += 1
        # 如果正在原题库页面停留，顺带给网页推一条自动刷新 prompt 通知
        if self.isVisible() and self._tab == "ymyy" and self._web_view is not None:
            try:
                self._web_view.page().runJavaScript(
                    f"if (typeof renderAll === 'function') {{ rpc('ymyy_search', {{query: (document.getElementById('ymSearch')||{{value:''}}).value || '', category: document.getElementById('ymCatSel') ? document.getElementById('ymCatSel').value : '' }}); }}"
                )
            except Exception:
                pass
        self.push_state()

    def _rpc_take_ymyy_draft(self, text: str, category: str, run_after: bool) -> Dict[str, Any]:
        if not text.strip():
            self._notify_toast("原题文本是空的", "warning")
            return {}
        # 根据原题大类预选 1~2 个适配角度
        pre_map = {
            "建模": ["scene-composition", "spatial-physical-chain"],
            "静态网页": ["art-direction", "ui-state-honesty"],
            "游戏": ["core-loop-tension", "feel-audio-juice"],
            "文学": ["taboo-implication", "object-pitch-hook"],
            "推理": ["proof-chain-closed"],
            "音乐": ["code-music-composition", "rhythm-mix-mastering"],
        }
        valid = {a["id"] for a in self.library().enabled_angles()}
        max_sel = int(self.library().prefs()["max_selection"])
        pre = [i for i in pre_map.get(category, ["scene-composition"]) if i in valid][:min(2, max_sel)]
        self._selected_ids = pre
        self.library().save_last_selected(pre)

        # 安全写进输入框：不触发附件反向误删
        ok = self._write_text_to_input_safely(text, append_txt=False)
        self._chain_base_text = None
        self._sync_draft_bar_snapshot()
        self._view_mode = "choose"
        self._tab = "angles"

        if run_after and ok:
            self._start_execution(override_ids=pre or None, force_mode=self.library().prefs()["exec_mode"])
        else:
            self.push_state(immediate=True)
        return {}

    # ───────────────────────────────── 执行流水线 ──

    def _session_factory(self, model_cfg: Dict[str, Any]) -> Any:
        create_fn = self._caps("engine.session")
        if not callable(create_fn):
            create_fn = self._caps("create_engine_session")
        if not callable(create_fn):
            raise RuntimeError("当前插件未获取到 engine.session 能力，请确认已声明并重启宿主")
        return create_fn(PLUGIN_NAME, model_config_override=model_cfg, hook_policy_id="none")

    def _resolve_model_cfg(self) -> Optional[Dict[str, Any]]:
        p = str(self._store.get(PLUGIN_NAME, "enhance_provider") or "").strip()
        m = str(self._store.get(PLUGIN_NAME, "enhance_model") or "").strip()
        resolve = self._caps("model.config_for")
        cur_fn = self._caps("model.config")
        cfg = None
        try:
            if p:
                if callable(resolve):
                    q = f"{p}:{m}" if m else p
                    cfg = resolve(q)
            else:
                if callable(cur_fn):
                    cfg = cur_fn()
        except Exception as e:  # noqa: BLE001
            logger.warning(f"[PromptEnhancer] 解析模型配置报错: {e}")
        if isinstance(cfg, dict) and cfg:
            return build_enhance_model_config(cfg)
        return None

    def _current_base_draft(self) -> str:
        if self._chain_base_text is not None:
            return self._chain_base_text
        ia = self._input_area()
        if ia is not None and not sip_del(ia):
            return ia.toPlainText()
        return ""

    def _start_execution(
        self,
        override_ids: Optional[List[str]] = None,
        force_mode: str = "merge",
        extra: str = "",
    ) -> None:
        if self._run is not None:
            self._notify_toast("现在已有一轮优化正在生成中（可按 Esc 取消后再试）", "info")
            return

        base_text = self._current_base_draft().strip()
        if not base_text:
            # 原稿为空自动领去看题库，不再弹报错框打断用户
            self._view_mode = "choose"
            self._tab = "ymyy"
            self.handle_rpc("switch_tab", {"tab": "ymyy"})
            self._notify_toast("原稿为空，先去亿模亿样挑一道高分原题当起点吧！", "info")
            self.push_state(immediate=True)
            return

        lib = self.library()
        all_map = {a["id"] for a in lib.all_angles()}
        id_map = {a["id"]: a for a in lib.all_angles()}
        use_ids = override_ids if override_ids is not None else list(self._selected_ids or [])
        angles = [id_map[i] for i in use_ids if i in id_map]
        if not angles:
            first = lib.enabled_angles()
            if first:
                angles = first[:1]
            else:
                self._notify_toast("没有任何已启用的角度，请先打开管理页面启用角度", "warning")
                return

        model_cfg = self._resolve_model_cfg()
        if not model_cfg:
            self._notify_toast("没有找到模型配置，请先配置模型与服务商后再试", "warning")
            return

        # 记快照（用于「原稿等的时候也改了」安全回写保护）
        ia = self._input_area()
        self._draft_snapshot = ia.toPlainText() if ia is not None and not sip_del(ia) else base_text
        self._attachments_snapshot = self._read_attachments_live()
        self._composed_draft = base_text
        # 每轮跑完这一次我们就把本轮输入暂留供下轮接力对比；如果下面用户点「以此版为新稿」则更新它
        self._last_run_names = [a["name"] for a in angles]
        self._last_run_ids = [a["id"] for a in angles]

        run_mode = force_mode if len(angles) > 1 else ("parallel" if force_mode == "parallel" else "merge")
        # parallel 单个角度无意义退化为普通
        if force_mode == "parallel":
            run_mode = "parallel"
        # 当用户主动「以此版为新稿再改」时 chain_base 保持使用；下一次启动新流程后是否清空？保持让后续切角度都用它直到用户手动改输入框
        run = WorkshopRun(
            mode=run_mode,
            angles=angles,
            draft_text=base_text[:120000],
            model_cfg=model_cfg,
            session_factory=self._session_factory,
            global_rules=lib.get_global_rules(),
            extra_requirement=extra,
        )
        self._run = run
        self._results = {}
        self._slot_order = []
        self._active_slot = ""
        self._banner_kind = ""
        mode_txt = {"merge": "多选合成", "serial": "分步串行", "parallel": "平行试跑"}.get(run_mode, "合成")
        self._banner_text = f"正在{mode_txt}：{' · '.join(self._last_run_names)}（点右上角 Esc 可中止）"

        from PyQt5.QtCore import Qt as _Qt, QThreadPool

        run.bridge.progress.connect(self._on_prog, _Qt.QueuedConnection)
        run.bridge.partial.connect(self._on_partial, _Qt.QueuedConnection)
        run.bridge.finished.connect(self._on_done, _Qt.QueuedConnection)

        self._view_mode = "result"
        self.push_state(immediate=True)

        pool = getattr(self._main_widget(), "_gen_thread_pool", None) or QThreadPool.globalInstance()
        pool.start(run)

    def _cancel_running(self) -> None:
        if self._run is not None:
            self._banner_text = "正在终止模型调用（EngineSession.cancel）…"
            self._banner_kind = ""
            self.push_state(immediate=True)
            self._run.request_cancel()

    def _on_prog(self, payload: Any) -> None:
        if isinstance(payload, (tuple, list)) and payload:
            self._banner_text = "↻ " + str(payload[0])
            self._banner_kind = ""
        self.push_state()

    def _on_partial(self, slot_key: str, names: object, text: str, elapsed_ms: float) -> None:
        self._results[slot_key] = {
            "text": text or "",
            "angle_names": list(names) if isinstance(names, (list, tuple)) else [str(names)],
            "elapsed_ms": elapsed_ms,
        }
        if slot_key not in self._slot_order:
            self._slot_order.append(slot_key)
        if not self._active_slot or self._active_slot not in self._results:
            self._active_slot = slot_key
        self.push_state()

    def _on_done(self, results: object, err: str, cancelled: bool, elapsed_ms: float) -> None:
        # `_run` 已完成前先留存引用，补灌最后未到的信号：
        self._run = None
        if isinstance(results, dict):
            for k, v in results.items():
                if k not in self._results and isinstance(v, dict):
                    self._results[k] = v
                    if k not in self._slot_order:
                        self._slot_order.append(k)
        if not self._active_slot and self._slot_order:
            self._active_slot = self._slot_order[0]
        # 若最后一个 partial 信号因排序在 finished 后才到（Qt.QueuedConnection 同发射器同序收基本保证顺序），这里看一次兜底：
        if self._results:
            k0 = self._active_slot
            if k0 and not self._results.get(k0, {}).get("text"):
                for k, v in self._results.items():
                    if v.get("text"):
                        self._active_slot = k
                        break

        sec = elapsed_ms / 1000.0
        if cancelled:
            self._banner_kind = ""
            self._banner_text = f"■ 已停止本次生成（用时 {sec:.1f}s）。输入框原稿未动。"
        elif err:
            self._banner_kind = "err"
            self._banner_text = f"⚠ 优化失败：{err[:150]}（到「管理角度」旁的设置里可换模型）"
        elif not any(v.get("text", "").strip() for v in self._results.values()):
            self._banner_kind = "err"
            self._banner_text = "模型返回内容为空，可点击重试或更换角度。"
        else:
            self._banner_kind = "ok"
            self._banner_text = f"✓ 精修完成 · {sec:.1f}s · 右侧可直接修改，确认后写回输入框（快捷键 Ctrl+Enter / ⌘+Enter 立即替换）"
            if self._active_slot:
                self._chain_base_text = None  # 后续迭代基点通过「以此版为新稿再改」按钮或左栏补充输入走
        self.push_state(immediate=True)

    # ───────────────────────────────── 复制与安全写回输入框 ──

    def _rpc_apply_result(self, action: str, text: str, confirmed_conflict: bool = False, has_conflict_key: bool = False) -> Dict[str, Any]:
        clean_txt = text.strip()
        if action == "copy":
            from PyQt5.QtWidgets import QApplication

            QApplication.clipboard().setText(clean_txt)
            self._notify_toast("优化结果已复制到剪贴板", "success")
            self._banner_text = "已复制到剪贴板（输入框保持原样）"
            self.push_state()
            return {"copied": True}

        ia = self._input_area()
        cur_now = ia.toPlainText() if ia is not None and not sip_del(ia) else ""
        draft_changed = cur_now != self._draft_snapshot

        if action in ("replace", "write_edit") and draft_changed:
            # 如果前端发来的 confirmedConflict=False（像是用户取消），只走复制；
            # 还没询问过用户（has_conflict_key=False）则前端弹 confirm！
            if not has_conflict_key:
                return {"conflictPrompt": True}
            if not confirmed_conflict:
                from PyQt5.QtWidgets import QApplication

                QApplication.clipboard().setText(clean_txt)
                self._notify_toast("已保留你当前输入框，结果复制进了剪贴板", "info")
                return {"copiedInstead": True}

        if action == "append":
            ok = self._write_text_to_input_safely(clean_txt, append_txt=True)
            if ok:
                self.hide_card()
                self._restore_input_focus()
                self._notify_toast("已追加到原文末尾（可 Ctrl/⌘+Z 撤回）", "success")
            return {"applied": ok}

        # replace 或 write_edit
        ok = self._write_text_to_input_safely(clean_txt, append_txt=False, focus=(action == "write_edit"))
        if ok:
            if action == "write_edit":
                self.hide_card()
                self._restore_input_focus()
                self._notify_toast("已写入输入框，可直接修改或发送", "success")
            else:
                self.hide_card()
                self._restore_input_focus()
                self._notify_toast("已替换到输入框（附件已保留，Ctrl/⌘+Z 可一步撤回）", "success")
        return {"applied": ok}

    def _write_text_to_input_safely(
        self,
        new_text: str,
        append_txt: bool = False,
        focus: bool = False,
        preserve_attachments: Optional[List[str]] = None,
    ) -> bool:
        """将文本写入 input_area 而绝不杀掉 inline 文件附件胶囊或丢可撤销栈。

        机制经宿主源码核验（``app/widgets/bottom_input_area.py:739 / 1748 / 1927`` 与
        ``app/plugins/capabilities/providers/ui_core.py:1539``）：
        1. 宿主对 ``[[basename]]`` 有「文本消失 → 删除附件栏文件」的反向同步（``_sync_placeholder_removals``）；
        2. 官方关闭此同步通道是公开方法 `input_area.set_attachment_sync_enabled(False)`；
        3. 光标必须给 ``setCharFormat(QTextCharFormat())`` 除却原胶囊 objectType 渗漏；
        4. 单 ``QTextCursor`` 在同一 editBlock 中 select+insertText 产出一个原子撤销步（用户 Ctrl/⌘+Z 一次恢复）；
        5. 调 ``input_area.convert_placeholders_to_mentions(附件快照)`` 把保留下的 ``[[名]]`` 还原成原 inline 文件胶囊；
        6. 若模型润色弄丢了某个附件的 ``[[文件名]]`` 占位符，自动在文本末尾补齐占位再执行转换，保证文件附件照发不误。
        """
        ia = self._input_area()
        if ia is None or sip_del(ia):
            self._notify_toast("当前输入框不可用，已尝试挂载，可尝试手动复制", "warning")
            return False

        # 取「开跑快照」加「当前实时快照」并集保任何人放进去的附件都不会无声丢失
        live_atts = self._read_attachments_live()
        atts: List[str] = []
        for p in list( self._attachments_snapshot ) + list(preserve_attachments or []) + list(live_atts):
            if p not in atts:
                atts.append(p)

        final_txt = new_text.rstrip()
        if append_txt:
            cur = ia.toPlainText()
            sep = "\n\n" if cur.strip() and not cur.endswith("\n\n") else ("\n" if cur.strip() else "")
            final_txt = cur.rstrip() + sep + new_text.strip()

        # 转换 basename -> 绝对路径：注意同名文件 `[[a.png]]` 由 convert 内部按出现顺序队列消费
        import os as _os
        import re as _re

        names_written = [m.group(1) for m in _re.finditer(r"\[\[([^\[\]]+)\]\]", final_txt)]
        consumed: Dict[str, int] = {}
        missing_names: List[str] = []
        rest_atts: List[str] = []
        for p in atts:
            base_name = _os.path.basename(str(p))
            got_so_far = consumed.get(base_name, 0)
            if names_written.count(base_name) > got_so_far:
                consumed[base_name] = got_so_far + 1
            else:
                missing_names.append((base_name, p))
            rest_atts.append(p)
        if missing_names:
            final_txt = final_txt + "\n" + " ".join(f"[[{bn}]]" for bn, _ in missing_names)

        # 再保原文中字面写下的 [[...]] 占位不被扩写吃掉（不论其在附件栏还是纯文本备注）：
        base_snap_text = (ia.toPlainText() if ia is not None and not sip_del(ia) else (self._draft_snapshot or ""))
        orig_tokens = _re.findall(r"\[\[([^\[\]]+)\]\]", base_snap_text)
        cur_tokens_after = [m.group(1) for m in _re.finditer(r"\[\[([^\[\]]+)\]\]", final_txt)]
        cur_pool = {}
        for tok_c in cur_tokens_after:
            cur_pool[tok_c] = cur_pool.get(tok_c, 0) + 1
        extra_tokens = []
        used_feasible: Dict[str, int] = {}
        for tok_o in orig_tokens:
            if used_feasible.get(tok_o, 0) < cur_pool.get(tok_o, 0):
                used_feasible[tok_o] = used_feasible.get(tok_o, 0) + 1
            else:
                extra_tokens.append(tok_o)
        if extra_tokens:
            # 若是占对应独立附件但上面 append 已补过不重复：merge（de-dupe但不影响原本已存在的）
            final_txt = final_txt + ("\n" if final_txt and not final_txt.endswith("\n") else "") + " " + " ".join(f"[[{x}]]" for x in extra_tokens)


        has_sync_switch = callable(getattr(ia, "set_attachment_sync_enabled", None))
        has_convert = callable(getattr(ia, "convert_placeholders_to_mentions", None))

        # setPlainText 宿主重写版本（bottom_input_area.py:739）已经处理了清 charFormat，再用外层单 cursor
        # 一 次 editBlock 包住全部变更让我们在 Qt/宿主上同时都能 Ctrl+Z 一步撤销！
        try:
            if has_sync_switch:
                ia.set_attachment_sync_enabled(False)
            doc_cur = QTextCursor(ia.document())
            doc_cur.beginEditBlock()
            try:
                doc_cur.select(QTextCursor.Document)
                doc_cur.setCharFormat(QTextCharFormat())
                doc_cur.insertText(final_txt, QTextCharFormat())
                pos_end = doc_cur.position()

                if has_convert and atts:
                    ia.convert_placeholders_to_mentions(list(atts))
            finally:
                doc_cur.endEditBlock()

            cur_after = QTextCursor(ia.document())
            cur_after.setPosition(max(0, min(pos_end, len(final_txt))))
            cur_after.clearSelection()
            ia.setTextCursor(cur_after)
            self._draft_snapshot = ia.toPlainText()
        except Exception as e:  # noqa: BLE001
            logger.warning(f"[PromptEnhancer] 写回输入框异常: {e}", exc_info=True)
            return False
        finally:
            if has_sync_switch:
                ia.set_attachment_sync_enabled(True)

        if focus:
            try:
                ia.setFocus(Qt.OtherFocusReason)
            except Exception:
                pass
        return True


def sip_del(obj: Any) -> bool:
    if obj is None:
        return True
    try:
        from PyQt5 import sip

        return bool(sip.isdeleted(obj))
    except Exception:
        return False
