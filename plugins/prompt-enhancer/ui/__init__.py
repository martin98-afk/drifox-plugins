# -*- coding: utf-8 -*-
"""提示词优化工坊（原「提示词增强」改造版 UI 入口）。

- 输入框按钮「优化提示词」（✦）单击：在输入框上方 ``@ /`` 补全层插槽中弹出「提示词优化工坊」悬浮面板。
  **按钮本身的 icon、高亮、颜色、启用态完全不变（用户明确要求：按钮状态不需要变化）。**
- 关闭工坊的路径：Esc / 面板右上角 ✕ / 再次点击按钮 / 输入 ``/`` 或 ``@`` 时自动互斥让位。
- 右键按钮弹出小菜单：极速按上次配方直接写回、追加、开选角度面板、进角度管理页。
- 设置页：
  1. 独立一级 Tab ``提示词工坊``（经 register_settings_tab 挂载）：完整的角度与分类管理页；
  2. 系统设置 → 插件 分区原折叠卡 ``prompt-enhancer-config``（priority=1 覆盖 E1 自动卡）：快捷模型选择与工坊入口。
"""
from __future__ import annotations

from typing import Any, Dict

from loguru import logger

from app.plugins.managers.plugin_config_store import PluginConfigStore
from app.plugins.registries.ui_plugin_registry import UIPluginRegistry

PLUGIN_NAME = "prompt-enhancer"
BUTTON_ID = "enhance"
WORKSHOP_CARD_ID = "prompt-enhancer-workshop"
OLD_CONFIG_CARD_ID = f"{PLUGIN_NAME}-config"
BUTTON_TOOLTIP = "提示词优化工坊（左键选角度，右键极速优化）"

# 上次生成成功的提示文本（按 mw 实例 id 暂存，用于模型回包后主线程取词）
_LAST_REFINED_TEXT: Dict[str, str] = {}


def _plugin_root() -> str:
    import os

    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _get_main_widget(ctx: Dict[str, Any]):
    mw = (ctx or {}).get("main_widget")
    if mw is not None and not hasattr(mw, "input_area"):
        try:
            getter = getattr(mw, "get_current_window", None)
            if callable(getter):
                w = getter()
                if w is not None and hasattr(w, "input_area"):
                    return w
        except Exception:
            pass
    if mw is None:
        try:
            reg = UIPluginRegistry.get_instance()
            mw = getattr(reg, "_active_host_window", lambda: None)() or getattr(reg, "_main_widget", None)
        except Exception:
            mw = None
    return mw


def register_ui(registry: "UIPluginRegistry") -> None:
    """入口注册（全部使用公开 registry 契约面，0.8.0+ 与当前 SDK 可用）。"""
    import os

    icon_path = os.path.join(_plugin_root(), "ui", "icons", "enhance.svg")

    # 1) completion 悬浮卡 — 挂在输入框上方 @/ 补全层，与命令/文件卡同层互斥
    try:
        from .workshop import WorkshopCard

        registry.register_floating_card(
            PLUGIN_NAME,
            WORKSHOP_CARD_ID,
            WorkshopCard,
            container="completion",
            title="提示词优化工坊",
            default_visible=False,
        )
    except Exception as e:  # noqa: BLE001
        logger.error(f"[PromptEnhancer] 注册提示词优化工坊悬浮卡失败: {e}", exc_info=True)

    # 2) 输入区按钮：左键开关工坊（按钮状态完全不变），右键给极速与快捷菜单
    registry.register_input_button(
        PLUGIN_NAME,
        BUTTON_ID,
        icon_path=icon_path if os.path.exists(icon_path) else "",
        icon_light_path="",
        tooltip=BUTTON_TOOLTIP,
        on_click=_on_button_clicked,
        on_right_click=_on_button_right_clicked,
        priority=10,
        position="end",
    )

    # 3) 兼容一键直改命令：不弹选面板，直接按上次配方写回（防憋着想留单键快速优化的人）
    try:
        registry.register_ui_command(
            "prompt-enhance-now",
            "提示词一键增强（不弹工坊直接按配方写回）",
            _on_slash_enhance_now,
            owner=PLUGIN_NAME,
            override_external=False,
        )
    except Exception as e:  # noqa: BLE001
        logger.debug(f"[PromptEnhancer] slash 命令注册跳过: {e}")

    _register_settings_ui(registry)


def unload_ui(registry: "UIPluginRegistry") -> None:
    """卸载清残：关闭所有窗口工坊悬浮卡、停掉正在跑的模型请求（防后台资源泄漏）。"""
    try:
        for win_items in list((getattr(registry, "_card_widget_instances", None) or {}).values()):
            for cid, widget in list((win_items or {}).items()):
                if cid == WORKSHOP_CARD_ID and widget is not None:
                    try:
                        run = getattr(widget, "_run", None)
                        if run is not None:
                            run.request_cancel()
                        widget.setVisible(False)
                    except Exception:
                        pass
    except Exception:
        pass


def _notify(title: str, content: str, kind: str = "info") -> None:
    try:
        from app.plugins.sdk import caps_for

        fn = caps_for("ui.notify", plugin=PLUGIN_NAME, surface="ui")
        if callable(fn):
            fn(title, content, kind=kind)
            return
    except Exception:
        pass
    try:
        from app.plugins.sdk import InfoBar, InfoBarPosition

        fname = kind if kind in ("info", "success", "warning", "error") else "info"
        getattr(InfoBar, fname)(title, content, position=InfoBarPosition.BOTTOM)
    except Exception:
        logger.info(f"[PromptEnhancer] {title}: {content}")


def _on_button_clicked(context: Dict[str, Any]) -> None:
    """左键：切换显示工坊悬浮卡；不修改按钮 icon、颜色、尺寸或 enabled 状态。"""
    mw = _get_main_widget(context)
    reg = UIPluginRegistry.get_instance()
    if mw is None:
        return

    cm = getattr(mw, "_card_manager", None)
    wid = getattr(mw, "_window_id", None)
    already_open = False
    if cm is not None and wid:
        try:
            already_open = bool(cm.is_card_visible(WORKSHOP_CARD_ID, wid))
        except Exception:
            already_open = False

    if already_open:
        hidden = False
        hmi = getattr(reg, "hide_floating_card_globally", None)
        if callable(hmi):
            try:
                # main_widget 显式传入防止多 Tab 下 float_card_hosts 只认 list item
                hidden = bool(hmi(WORKSHOP_CARD_ID))
            except Exception:
                hidden = False
        if not hidden and cm is not None and wid is not None:
            try:
                cm.hide_card(WORKSHOP_CARD_ID, wid)
            except Exception:
                pass
        ia = getattr(mw, "input_area", None)
        if ia is not None and hasattr(ia, "setFocus"):
            try:
                ia.setFocus()
            except Exception:
                pass
    else:
        fn_show = getattr(reg, "reveal_floating_card", None)
        if callable(fn_show):
            fn_show(WORKSHOP_CARD_ID, main_widget=mw)
        elif cm is not None and wid is not None:
            cm.show_card(WORKSHOP_CARD_ID, wid)


def _on_button_right_clicked(context: Dict[str, Any]) -> None:
    """右键菜单：按钮仍保持原状，仅浮出原生菜单给无面板快速通道。"""
    from PyQt5.QtGui import QCursor
    from PyQt5.QtWidgets import QMenu

    mw = _get_main_widget(context)
    if mw is None:
        return

    menu = QMenu(mw)
    act_now = menu.addAction("极速优化（按上次配方直接替换，可撤销）")
    act_append = menu.addAction("极速优化（保留原文，追加到末尾）")
    menu.addSeparator()
    act_workshop = menu.addAction("打开提示词优化工坊（选角度）")
    act_cfg = menu.addAction("管理角度与对应提示词…")

    chosen = menu.exec_(QCursor.pos())
    if chosen is act_now:
        _run_direct_enhance(mw, append_mode=False)
    elif chosen is act_append:
        _run_direct_enhance(mw, append_mode=True)
    elif chosen is act_workshop:
        _on_button_clicked(context)
    elif chosen is act_cfg:
        from .settings_ui import open_workshop_settings_tab

        open_workshop_settings_tab()


def _on_slash_enhance_now(args: Any = "") -> None:
    mw = _get_main_widget({})
    if mw is None:
        _notify("提示词增强", "未找到可用对话窗口", "warning")
        return
    append = bool(args and str(args).strip().lower() in ("append", "add", "a"))
    _run_direct_enhance(mw, append_mode=append)


def _run_direct_enhance(mw: Any, append_mode: bool = False) -> None:
    """极速通道：后台按用户上次勾选的配方跑一轮合成增强，不使用按钮旋转/变色等视觉变化。"""
    from PyQt5.QtCore import Qt as _Qt, QThreadPool

    ia = getattr(mw, "input_area", None)
    if ia is None or not ia.toPlainText().strip():
        _notify("提示词增强", "输入框为空，无可优化内容", "warning")
        return
    if getattr(mw, "_pe_direct_enhance_running", False):
        _notify("提示词增强", "上一次极速优化还在运行中，请稍候（或先按 Esc 试试）", "info")
        return

    from .core import AngleLibrary, compose_system_prompt, default_selected_ids
    from .runner import WorkshopRun, build_enhance_model_config

    st = PluginConfigStore()
    lib = AngleLibrary(st)
    prefs = lib.prefs()
    st_sel = lib._get_state()
    valid = [a["id"] for a in lib.enabled_angles()]
    selected = [i for i in (st_sel.get("last_selected") or []) if i in valid][:int(prefs["max_selection"])]
    if not selected:
        selected = default_selected_ids(lib.enabled_angles())
    id_map = {a["id"]: a for a in lib.all_angles()}
    angles = [id_map[i] for i in selected if i in id_map]
    if not angles:
        _notify("提示词增强", "请先在管理页至少启用一个优化角度", "warning")
        return

    _provider = str(st.get(PLUGIN_NAME, "enhance_provider") or "").strip()
    resolve = None
    cur_fn = None
    try:
        from app.plugins.sdk import caps_for

        resolve = caps_for("model.config_for", plugin=PLUGIN_NAME, surface="ui")
        cur_fn = caps_for("model.config", plugin=PLUGIN_NAME, surface="ui")
    except Exception:
        pass
    base_cfg = None
    try:
        if _provider and callable(resolve):
            base_cfg = resolve(_provider)
        elif callable(cur_fn):
            base_cfg = cur_fn()
    except Exception:
        base_cfg = None
    if not isinstance(base_cfg, dict) or not base_cfg:
        _notify("提示词增强", "未找到模型配置，请先在设置里配置模型与服务商", "warning")
        return
    model_cfg = build_enhance_model_config(base_cfg)

    draft_snap = ia.toPlainText()
    sys_prompt = compose_system_prompt(angles, lib.get_global_rules())

    def _factory(cfg):
        from app.plugins.sdk import caps_for

        create = caps_for("engine.session", plugin=PLUGIN_NAME, surface="ui")
        if not callable(create):
            raise RuntimeError("宿主未开放 engine.session 能力")
        return create(PLUGIN_NAME, model_config_override=cfg, hook_policy_id="none")

    run = WorkshopRun(
        mode="merge",
        angles=angles,
        draft_text=draft_snap.strip(),
        model_cfg=model_cfg,
        session_factory=_factory,
        global_rules=lib.get_global_rules(),
    )
    mw._pe_direct_job_keep = (run, ia, draft_snap)
    setattr(mw, "_pe_direct_enhance_running", True)

    names_short = " + ".join(a["name"] for a in angles[:3])
    _notify("极速优化提示词", f"正在按「{names_short}」改写…（完成后直接写入输入框）", "info")

    first_piece: Dict[str, str] = {"text": ""}

    def on_partial(_key: str, _names: Any, text: str, _ms: float) -> None:
        first_piece["text"] = text

    def on_fin(results: Any, err: str, cancelled: bool, _ms: float) -> None:
        setattr(mw, "_pe_direct_enhance_running", False)
        mw.__dict__.pop("_pe_direct_job_keep", None)
        try:
            from PyQt5 import sip

            if sip.isdeleted(ia) or sip.isdeleted(mw):
                return
        except Exception:
            pass
        txt = first_piece["text"].strip()
        if not txt and isinstance(results, dict):
            for v in results.values():
                if isinstance(v, dict) and v.get("text"):
                    txt = str(v["text"]).strip()
                    break
        if cancelled:
            _notify("提示词增强", "极速优化已取消", "info")
            return
        if err:
            _notify("极速增强失败", err[:160], "error")
            return
        if not txt:
            _notify("极速增强", "模型返回为空，未改动输入框", "warning")
            return

        from PyQt5.QtWidgets import QApplication

        def _to_clip() -> None:
            try:
                QApplication.clipboard().setText(txt)
            except Exception:
                pass

        def _attachments_now() -> list:
            try:
                from app.plugins.sdk import caps_for

                r = caps_for("input.read", plugin=PLUGIN_NAME, surface="ui")
                if callable(r):
                    d = r() or {}
                    return list(d.get("attachments") or [])
            except Exception:
                pass
            return list(getattr(mw, "_attachments", None) or [])

        # 若等待期间用户已再改原稿，拒绝覆盖并改为复制进剪贴板告知用户
        if not append_mode and ia.toPlainText() != draft_snap:
            _to_clip()
            _notify("提示词增强", "等待期间你改动了原稿，未覆盖；优化结果已复制到剪贴板", "info")
            return

        from .workshop import WorkshopCard

        # 由一个轻量 helper 直接借用 WorkshopCard._write_text_to_input_safely 在输入框实例上安全写回
        helper = WorkshopCard.__new__(WorkshopCard)
        helper._draft_snapshot = draft_snap
        helper._attachments_snapshot = _attachments_now()
        helper._ctx = {"main_widget": mw}
        helper._input_area = lambda: ia  # type: ignore[method-assign]
        helper._main_widget = lambda: mw  # type: ignore[method-assign]

        def _caps(name: str):
            try:
                from app.plugins.sdk import caps_for

                return caps_for(name, plugin=PLUGIN_NAME, surface="ui")
            except Exception:
                return None

        helper._caps = _caps  # type: ignore[method-assign]
        ok = helper._write_text_to_input_safely(txt, append_txt=append_mode, focus=False)
        if ok:
            _notify("提示词增强", "已写回输入框" + ("（追加到原文后）" if append_mode else "（替换，可 Ctrl/⌘+Z 撤销）") + "，附件胶囊已保留", "success")
        else:
            _to_clip()
            _notify("提示词增强", "写回未完成，优化结果已复制到剪贴板", "warning")

    run.bridge.partial.connect(on_partial, _Qt.QueuedConnection)
    run.bridge.finished.connect(on_fin, _Qt.QueuedConnection)

    pool = getattr(mw, "_gen_thread_pool", None) or QThreadPool.globalInstance()
    pool.start(run)


def _app_icon_edit():
    try:
        from app.plugins.sdk import AppIcon

        return AppIcon.EDIT
    except Exception:
        return None


def _register_settings_ui(registry: "UIPluginRegistry") -> None:
    try:
        from .settings_ui import WorkshopSettingsPage

        if hasattr(registry, "register_settings_tab"):
            registry.register_settings_tab(
                PLUGIN_NAME,
                "workshop",
                "提示词工坊",
                WorkshopSettingsPage,
                icon=_app_icon_edit(),
                priority=10,
            )
    except Exception as e:  # noqa: BLE001
        logger.warning(f"[PromptEnhancer] 注册工坊设置独立页失败（将回退折叠卡）: {e}")

    try:
        from .settings_ui import CustomizeModelCard

        registry.register_settings_card(
            PLUGIN_NAME,
            OLD_CONFIG_CARD_ID,
            "提示词优化工坊",
            CustomizeModelCard,
            priority=1,
        )
    except Exception as e:  # noqa: BLE001
        logger.warning(f"[PromptEnhancer] 折叠设置卡注册失败，降级 E1 自动卡: {e}")
