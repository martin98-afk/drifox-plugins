# -*- coding: utf-8 -*-
"""提示词优化工坊 · 悬浮卡（SDK WebView 壳 + Python 逻辑核）。

由宿主 completion 容器托管。网页通过异步 QWebChannel 请求操作，stateChanged 推送运行状态。
工坊草稿与对话输入框分离，只有明确写入时才修改输入框。Esc 先停止生成，再关闭卡片。
"""
from __future__ import annotations

import json
import os
from typing import Any, Callable, Dict, List, Optional

from loguru import logger
from PyQt5.QtCore import QObject, Qt, QTimer, QUrl, pyqtSignal, pyqtSlot
from PyQt5.QtWidgets import QVBoxLayout, QLabel, QWidget

from . import WorkshopConfig, _cards, _get_llm_config, _model_choice, capability, data_dir
from .core import PLUGIN_NAME, QUICK_STYLES, AngleLibrary
from .runner import WorkshopRun, build_enhance_model_config
from .yimoyiyang import QuestionSource


def _is_dark_active() -> bool:
    try:
        from app.plugins.sdk import isDarkTheme

        return bool(isDarkTheme())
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
    draftChanged = pyqtSignal(str, int)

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
            return json.dumps({"ok": False, "error": str(e)}, ensure_ascii=False)


class WorkshopCard(QWidget):
    """completion 悬浮层中的工坊卡片。

    宿主浮动卡生命周期：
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
        _cards.add(self)
        self._input_events = None
        self._store = WorkshopConfig()
        self._storage: Optional[AngleLibrary] = None

        self._data_dir = data_dir()
        self._qstore = QuestionSource(data_dir=self._data_dir, caps=self._caps)
        self._qstore.result_ready.connect(self._on_ymyy_loaded_signal)
        self._ymyy_status_cache = "打开后加载亿模亿样原题"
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
        self._run_baseline = ""
        self._run_id = 0
        self._reset_id = 0
        self._run_extra = ""
        self._run_style = "general"
        self._run_mode = "merge"
        self._model_label = ""
        self._pending_conflict = None

        self._web_view = None
        self._channel = None
        self._bridge: Optional[_WorkshopBridge] = None
        self._placeholder: Optional[QLabel] = None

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

    def _caps(self, name: str) -> Optional[Any]:
        return capability(name, self._ctx)

    def _input_snapshot(self) -> dict:
        read = self._caps("input.read")
        try:
            return read(with_scope=True) if callable(read) else {}
        except (RuntimeError, PermissionError):
            return {}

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

            html_text = self._load_html_source()
            if not _is_dark_active():
                html_text = html_text.replace("<body>", '<body class="light">', 1)
            view.setHtml(html_text, QUrl("https://workshop.local/"))
            logger.info("[PromptEnhancer] 工坊 WebView 初始化完成")
        except Exception as e:  # noqa: BLE001
            logger.exception(f"[PromptEnhancer] 创建 WebView 失败: {e}")
            if self._placeholder is not None:
                self._placeholder.setText(f"工坊界面加载失败：{type(e).__name__}: {e}")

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
        if self._run is None:
            self._selected_ids = self.library().last_selected_ids()
            cfg = self._resolve_model_cfg()
            self._model_label = _model_badge_label(cfg) if cfg else "请检查模型设置"
        self._wire_composer_finish_signals()
        if self._view_mode == "choose":
            self._sync_draft_bar_snapshot()
        self._push_state_now()

    def on_card_revealed(self, payload: dict) -> bool:
        """从自己的设置页回来时保留草稿，按需选中指定角度。"""
        angle_id = payload.get("angle_id")
        if angle_id:
            if not self.library().save_last_selected([angle_id]):
                return False
            self.handle_rpc("switch_tab", {"tab": "angles"})
        self.show_card()
        return True

    def showEvent(self, event) -> None:
        self._pull_ctx()
        self._boot_webview()
        super().showEvent(event)
        self.show_card()

    def hideEvent(self, event) -> None:
        self._disconnect_input()
        super().hideEvent(event)

    def hide_card(self) -> None:
        if self.isVisible():
            self.setVisible(False)
        self.closed.emit()

    def dispose(self) -> None:
        self._disconnect_input()
        if self._run is not None:
            self._run.request_cancel()

    def closeEvent(self, event) -> None:
        self.dispose()
        super().closeEvent(event)

    def _disconnect_input(self):
        if self._input_events is not None:
            self._input_events.close()
            self._input_events = None

    def _wire_composer_finish_signals(self) -> None:
        self._disconnect_input()
        subscribe = self._caps("input.subscribe")
        if callable(subscribe):
            self._input_events = subscribe(changed=self._composer_changed, completion=self._yield_for_composer)

    def _composer_changed(self):
        if self.isVisible() and self._view_mode == "choose" and self._bridge is not None:
            state = self._input_snapshot()
            if state.get("available"):
                self._bridge.draftChanged.emit(state["text"], len(state["attachments"]))

    def _yield_for_composer(self, *_args) -> None:
        if self.isVisible():
            self.hide_card()

    def _restore_input_focus(self) -> None:
        write = self._caps("input.write")
        if not callable(write):
            return

        def focus():
            try:
                write("", focus_only=True)
            except (PermissionError, RuntimeError):
                pass

        QTimer.singleShot(0, focus)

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
        self._draft_snapshot = self._input_snapshot().get("text", "")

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

        snapshot = self._input_snapshot()
        cur_draft = snapshot.get("text", "") if self._view_mode == "choose" else self._draft_snapshot
        attach_n = len(snapshot.get("attachments", []))

        res_for_js: Dict[str, Any] = {}
        for k, v in self._results.items():
            res_for_js[k] = {
                "text": v.get("text") or "",
                "angle_names": v.get("angle_names") or [],
                "notice": v.get("notice") or "",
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
            "quickStyle": prefs["quick_style"],
            "styles": [{"id": k, "name": v[0]} for k, v in QUICK_STYLES.items()],
            "modelLabel": self._model_label,
            "runId": self._run_id,
            "resetId": self._reset_id,
            "running": self._run is not None,
            "cancelling": bool(self._run and self._run.controller.cancelled),
            "runExtra": self._run_extra,
            "runBaseline": self._run_baseline,
            "isDark": bool(_is_dark_active()),
            "results": res_for_js,
            "slotOrder": list(self._slot_order),
            "activeSlot": self._active_slot,
            "lastRunNames": list(self._last_run_names),
            "lastRunIds": list(self._last_run_ids),
            "composedDraft": self._composed_draft,
            "banner": self._banner_text,
            "bannerKind": self._banner_kind,
            "ymyyStatus": self._ymyy_status_cache,
            "ymyyRev": self._ymyy_rev,
            "ymyyBusy": self._qstore.loading,
        }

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
            if self._run:
                raise ValueError("请先停止本轮优化")
            self._view_mode = "choose"
            self._tab = "ymyy" if args.get("tab") == "ymyy" else "angles"
            if self._tab == "ymyy":
                self._ymyy_status_cache = "正在加载题库…"
                self._qstore.ensure_loaded()
            self._sync_draft_bar_snapshot()
            self._push_state_now()
            return {"tab": self._tab}

        if method == "view_result":
            if self._results:
                self._view_mode = "result"
                self._draft_snapshot = self._run_baseline
                self._push_state_now()
            return {}

        if method == "save_selected":
            ids = list(dict.fromkeys(str(x) for x in args.get("ids", [])))
            style = str(args.get("style") or "general")
            lib.resolve_angles(ids, style)
            if not lib.save_last_selected(ids, style):
                raise OSError("保存选择失败")
            self._selected_ids = ids
            return {"selectedIds": ids}

        if method == "set_max_sel":
            mx = max(1, min(12, int(args.get("max") or 3)))
            lib.update_prefs(max_selection=mx)
            if self._selected_ids and len(self._selected_ids) > mx:
                self._selected_ids = self._selected_ids[:mx]
                lib.save_last_selected(self._selected_ids)
            return {"maxSel": mx, "selectedIds": list(self._selected_ids or [])}

        if method == "set_mode":
            mode = str(args.get("mode") or "merge")
            if mode not in ("merge", "parallel", "serial") or not lib.update_prefs(exec_mode=mode):
                raise ValueError("保存执行方式失败")
            return {"execMode": mode}

        if method in ("run_selected", "run_one", "retry"):
            retry = method == "retry"
            ids = args.get("ids", self._selected_ids) or []
            if method == "run_one":
                ids = [str(args.get("id") or "")]
            self._start_execution(
                override_ids=self._last_run_ids if retry else ids,
                force_mode=self._run_mode if retry else lib.prefs()["exec_mode"],
                extra=self._run_extra if retry else str(args.get("extra") or ""),
                draft=self._composed_draft if retry else args.get("draft"),
                baseline=self._draft_snapshot if retry else args.get("baseline"),
                style=self._run_style if retry else args.get("style", lib.prefs()["quick_style"]),
            )
            return {"started": True}

        if method == "cancel_run":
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
            from .settings_ui import open_workshop_settings_tab

            if not open_workshop_settings_tab(self._ctx):
                raise RuntimeError("未能打开设置页，请从系统设置进入提示词工坊")
            self.hide_card()
            return {}

        if method == "open_angle_source":
            aid = str(args.get("id") or "")
            a = lib.get_angle(aid)
            url = str(((a or {}).get("source") or {}).get("url") or "").strip()
            if url.startswith(("https://", "http://")):
                return {"opened": self._qstore.open_url(url), "url": url}
            return {"opened": False}

        if method == "open_external_url":
            url = str(args.get("url") or "").strip()
            if url.startswith(("http://", "https://")):
                self._qstore.open_url(url)
            return {}

        # 亿模亿样题库 RPC（纯本地内存搜索，极速无网络同步；抓更新在后台线程）
        if method == "ymyy_search":
            query = str(args.get("query") or "")
            category = str(args.get("category") or "")
            offset = max(0, int(args.get("offset") or 0))
            items = self._qstore.search(query, category, limit=self._qstore.count() or 1)
            return {
                "items": [{k: it.get(k) for k in ("id", "title", "category", "url", "prompt", "variants")}
                          for it in items[offset:offset + 30]],
                "total": len(items),
                "categories": self._qstore.categories(),
            }

        if method == "ymyy_refresh":
            self._ymyy_status_cache = "正在刷新…"
            self._qstore.ensure_loaded(force_refresh=True)
            self._push_state_now()
            return {}

        if method == "take_ymyy_draft":
            text = str(args.get("text") or "")
            if args.get("runAfter"):
                by_category = {
                    "建模": ["scene-composition", "spatial-physical-chain"],
                    "静态网页": ["art-direction", "ui-state-honesty"],
                    "游戏": ["core-loop-tension", "feel-audio-juice"],
                    "文学": ["taboo-implication", "object-pitch-hook"],
                    "推理": ["proof-chain-closed"],
                    "音乐": ["code-music-composition", "rhythm-mix-mastering"],
                }
                enabled = {a["id"] for a in lib.enabled_angles()}
                suggested = by_category.get(args.get("category"), [])
                ids = [aid for aid in suggested if aid in enabled][:lib.prefs()["max_selection"]]
                self._start_execution(draft=text, baseline=args.get("baseline"), override_ids=ids)
                return {"started": True}
            return self._rpc_apply_result("replace", text, args)

        if method == "apply_result":
            return self._rpc_apply_result(str(args.get("action") or ""), str(args.get("text") or ""), args)

        raise ValueError("未知操作")

    def _on_ymyy_loaded_signal(self, ok: bool, msg: str) -> None:
        self._ymyy_status_cache = msg
        self._ymyy_rev += 1
        self.push_state()

    # ───────────────────────────────── 执行流水线 ──

    def _session_factory(self, model_cfg: Dict[str, Any]) -> Any:
        create_fn = self._caps("engine.session")
        if not callable(create_fn):
            raise RuntimeError("当前插件未获取到 engine.session 能力，请确认已声明并重启宿主")
        return create_fn(PLUGIN_NAME, model_config_override=model_cfg, hook_policy_id="none")

    def _resolve_model_cfg(self) -> Optional[Dict[str, Any]]:
        cfg = _get_llm_config(*_model_choice(self._store), caps=self._caps)
        if cfg:
            return build_enhance_model_config(cfg, self.library().prefs()["output_tokens"])
        return None

    def _start_execution(
        self,
        override_ids: Optional[List[str]] = None,
        force_mode: str = "merge",
        extra: str = "",
        draft: Optional[str] = None,
        baseline: Optional[str] = None,
        style: str = "general",
    ) -> None:
        if self._run is not None:
            raise ValueError("已有一轮优化正在进行")
        live = self._input_snapshot().get("text", "")
        base_text = live if draft is None else str(draft)
        if not base_text.strip():
            raise ValueError("请先输入需要优化的草稿")
        lib = self.library()
        ids = list(self._selected_ids or []) if override_ids is None else list(override_ids)
        angles = lib.resolve_angles(ids, style)
        model_cfg = self._resolve_model_cfg()
        if not model_cfg:
            raise ValueError("找不到优化模型，请点击右上角「设置」检查服务商和模型")

        # 下一轮可用上一次的成品做草稿，冲突判断始终以原始输入框为准。
        self._run_baseline = self._draft_snapshot = live if baseline is None else str(baseline)
        self._pending_conflict = None
        self._composed_draft = base_text
        self._last_run_names = [a["name"] for a in angles]
        self._last_run_ids = ids
        self._run_extra = extra
        self._run_style = style
        self._model_label = _model_badge_label(model_cfg)
        self._run_id += 1
        run_mode = force_mode if len(angles) > 1 else "merge"
        self._run_mode = run_mode
        run = WorkshopRun(
            mode=run_mode,
            angles=angles,
            draft_text=base_text,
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
        self._banner_text = "正在优化…"

        from PyQt5.QtCore import Qt as _Qt
        from . import _start_job

        run.bridge.progress.connect(self._on_prog, _Qt.QueuedConnection)
        run.bridge.partial.connect(self._on_partial, _Qt.QueuedConnection)
        run.bridge.finished.connect(self._on_done, _Qt.QueuedConnection)

        self._view_mode = "result"
        self.push_state(immediate=True)

        _start_job(run, self._ctx)

    def _cancel_running(self) -> None:
        if self._run is not None:
            self._banner_text = "正在停止…"
            self._banner_kind = ""
            self._run.request_cancel()
            self.push_state(immediate=True)

    def _on_prog(self, payload: Any) -> None:
        if isinstance(payload, (tuple, list)) and payload:
            self._banner_text = str(payload[0])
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
        self._run = None
        # 完成信号带有截断提示。并行请求按选择顺序排列，避免回包速度决定版本顺序。
        self._results = {k: v for k, v in (results or {}).items() if v.get("text")}
        order = ["slot_" + i for i in self._last_run_ids]
        self._slot_order = [k for k in order if k in self._results]
        self._slot_order.extend(k for k in self._results if k not in self._slot_order)
        self._active_slot = next((k for k in self._slot_order if self._results[k].get("text")), "")
        if cancelled:
            self._banner_kind = "warn"
            self._banner_text = "已停止，输入框未改动"
        elif err:
            self._banner_kind = "warn" if self._active_slot else "err"
            self._banner_text = ("部分未完成" if self._active_slot else "优化失败") + " · " + err[:200]
        elif not self._active_slot:
            self._banner_kind = "err"
            self._banner_text = "模型没有返回正文，请重试或更换模型"
        elif any(v.get("notice") for v in self._results.values()):
            self._banner_kind = "warn"
            self._banner_text = "有结果未完整生成"
        else:
            self._banner_kind = "ok"
            self._banner_text = f"已完成 · {elapsed_ms / 1000:.1f} 秒"
        self.push_state(immediate=True)

    def _rpc_apply_result(self, action: str, text: str, args: Dict[str, Any]) -> Dict[str, Any]:
        if action not in ("copy", "append", "replace", "write_edit") or not text.strip():
            raise ValueError("请选择有效的操作和非空正文")
        if action == "copy":
            copy = self._caps("ui.clipboard.write")
            if not callable(copy) or not copy(text):
                raise RuntimeError("未能复制结果，请检查剪贴板权限")
            return {"copied": True}

        if self._run is not None:
            raise ValueError("请先等待生成结束或停止本轮优化")
        snapshot = self._input_snapshot()
        if not snapshot.get("available"):
            raise ValueError("当前输入框不可用，可以先复制结果")
        live = snapshot["text"]
        baseline = self._draft_snapshot if self._view_mode == "result" else args.get("baseline", self._draft_snapshot)
        # 二次确认期间若用户又修改了原稿，不能用前一次的确认覆盖新内容。
        confirmed = args.get("confirmedConflict") and self._pending_conflict == (live, text)
        if action != "append" and not confirmed and live != baseline:
            self._pending_conflict = (live, text)
            return {"conflictPrompt": True}

        if not self._write_text_to_input_safely(text, append_txt=action == "append"):
            raise ValueError("未能写入输入框，请复制结果后重试")
        self._view_mode, self._tab = "choose", "angles"
        self._pending_conflict = None
        self._reset_id += 1
        self._results.clear()
        self._slot_order.clear()
        self._active_slot = self._composed_draft = self._banner_text = self._run_extra = self._run_baseline = ""
        self.hide_card()
        self._restore_input_focus()
        self._notify_toast("已写入输入框，可一步撤销", "success")
        return {"applied": True}

    def _write_text_to_input_safely(self, new_text: str, append_txt: bool = False) -> bool:
        write = self._caps("input.write")
        if not callable(write):
            return False
        try:
            write(new_text, append=append_txt, focus=False, preserve_mentions=True)
        except (RuntimeError, PermissionError):
            return False
        self._sync_draft_bar_snapshot()
        return True
