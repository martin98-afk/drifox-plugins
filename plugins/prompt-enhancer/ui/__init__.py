# -*- coding: utf-8 -*-
"""提示词优化工坊（原「提示词增强」改造版 UI 入口）。

- 输入框按钮「优化提示词」（✦）单击：在输入框上方 ``@ /`` 补全层插槽中弹出「提示词优化工坊」悬浮面板。
  **按钮本身的 icon、高亮、颜色、启用态完全不变（用户明确要求：按钮状态不需要变化）。**
- 关闭工坊的路径：Esc / 面板右上角 ✕ / 再次点击按钮 / 输入 ``/`` 或 ``@`` 时自动互斥让位。
- 右键按钮弹出小菜单：极速按上次配方直接写回、追加、开选角度面板、进角度管理页。
- 系统设置 → 提示词工坊：模型、执行偏好和角度管理共用一个独立设置页。
"""
from __future__ import annotations

from typing import Any, Dict
from weakref import WeakSet

from loguru import logger

PLUGIN_NAME = "prompt-enhancer"
BUTTON_ID = "enhance"
WORKSHOP_CARD_ID = "prompt-enhancer-workshop"
BUTTON_TOOLTIP = "提示词优化工坊（左键预览优化，右键直接写回）"


_cards = WeakSet()
_direct_jobs = {}


def capability(name, context=None):
    """已有上下文时严格按它的授权取值，不从其他窗口补能力。"""
    pool = (context or {}).get("capabilities")
    if pool is not None:
        try:
            return pool[name]
        except (KeyError, PermissionError):
            return None
    if context and context.get("window_id"):
        return None
    from drifox_zero.sdk import caps_for

    return caps_for(name, plugin=PLUGIN_NAME, surface="ui")


class WorkshopConfig:
    """沿用角度库的存储接口，仅通过当前插件的配置能力读写。"""

    def get(self, plugin, key, default=None):
        read = capability("plugin.config.read")
        if plugin != PLUGIN_NAME or not callable(read):
            return default
        return read(key, default)

    def set_values(self, plugin, values):
        write = capability("plugin.config.write")
        if plugin != PLUGIN_NAME or not callable(write) or not callable(capability("plugin.config.read")):
            return False
        try:
            return bool(write(values))
        except (PermissionError, TypeError):
            return False


def data_dir():
    import os

    root = capability("storage.data_dir")
    return os.path.join(str(root), "plugin_data", PLUGIN_NAME) if root else ""


def _start_job(run, context):
    """提交给插件自己的任务队列，拒绝或队列已满时也结束界面等待状态。"""
    submit = capability("task.background", context)
    try:
        if not callable(submit):
            raise RuntimeError("未获得后台任务权限")
        submit(run.run, name="提示词优化")
    except (RuntimeError, PermissionError) as exc:
        run.bridge.finished.emit({}, str(exc), False, 0.0)


def _model_choice(store):
    provider = str(store.get(PLUGIN_NAME, "enhance_provider") or "").strip()
    model = str(store.get(PLUGIN_NAME, "enhance_model") or "").strip()
    if not provider and ":" in model:
        provider, model = model.split(":", 1)
    elif provider and model.startswith(provider + ":"):
        model = model[len(provider) + 1:]
    return provider, model


def _get_llm_config(provider="", model="", caps=None):
    """两个入口共用宿主内存配置。显式选择解析失败时不切换服务商。"""
    query = f"{provider}:{model}" if provider and model else provider or model
    name = "model.config_for" if query else "model.config"
    try:
        if caps is None:
            from drifox_zero.sdk import pool_for

            fn = pool_for(plugin=PLUGIN_NAME, surface="ui")[name]
        else:
            fn = caps(name)
        if callable(fn):
            config = fn(query) if query else fn()
            if isinstance(config, dict) and config:
                return dict(config)
    except Exception:
        logger.debug("[PromptEnhancer] 宿主暂时无法解析增强模型")
    return None


def _plugin_root() -> str:
    import os

    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def register_ui(registry) -> None:
    """仅使用宿主传入的注册扩展点。"""
    import os

    icon_path = os.path.join(_plugin_root(), "ui", "icons", "enhance.svg")

    # 1) completion 悬浮卡 — 挂在输入框上方 @/ 补全层，与命令/文件卡同层互斥
    try:
        from .workshop import WorkshopCard

        registry["ui.slots"](
            "register",
            slot="card:floating",
            entry_id=WORKSHOP_CARD_ID,
            widget_class=WorkshopCard,
            container="completion",
            title="提示词优化工坊",
            default_visible=False,
        )
    except Exception as e:  # noqa: BLE001
        logger.error(f"[PromptEnhancer] 注册提示词优化工坊悬浮卡失败: {e}", exc_info=True)

    # 2) 输入区按钮：左键开关工坊（按钮状态完全不变），右键给极速与快捷菜单
    registry["ui.slots"](
        "register",
        slot="toolbar:input",
        entry_id=BUTTON_ID,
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
        registry["ui.slots"](
            "register",
            slot="command",
            entry_id="prompt-enhance-now",
            description="提示词一键增强（不弹工坊直接按配方写回）",
            handler=_on_slash_enhance_now,
            override_external=False,
        )
    except Exception as e:  # noqa: BLE001
        logger.debug(f"[PromptEnhancer] slash 命令注册跳过: {e}")

    _register_settings_ui(registry)


def unload_ui(registry) -> None:
    """插件只维护自己创建的任务与面板，卡片挂载由宿主负责。"""
    for run in list(_direct_jobs.values()):
        run.request_cancel()
    _direct_jobs.clear()
    for card in list(_cards):
        card.dispose()
    _cards.clear()


def _notify(title: str, content: str, kind: str = "info") -> None:
    try:
        fn = capability("ui.notify")
        if callable(fn):
            fn(title, content, kind=kind)
            return
    except Exception:
        pass
    logger.info(f"[PromptEnhancer] {title}: {content}")


def _on_button_clicked(context: Dict[str, Any]) -> None:
    show = capability("ui.card.show", context)
    if not callable(show) or not show(WORKSHOP_CARD_ID):
        _notify("提示词工坊", "未能打开工坊，请检查主程序和插件权限", "warning")


def _on_button_right_clicked(context: Dict[str, Any]) -> None:
    """右键菜单：按钮仍保持原状，仅浮出原生菜单给无面板快速通道。"""
    from PyQt5.QtGui import QCursor
    from PyQt5.QtWidgets import QMenu

    menu = QMenu()
    act_now = menu.addAction("直接优化并替换（可撤销）")
    act_append = menu.addAction("优化并追加到末尾")
    menu.addSeparator()
    act_workshop = menu.addAction("打开提示词工坊")
    act_cfg = menu.addAction("工坊设置…")

    chosen = menu.exec_(QCursor.pos())
    if chosen is act_now:
        _run_direct_enhance(context, append_mode=False)
    elif chosen is act_append:
        _run_direct_enhance(context, append_mode=True)
    elif chosen is act_workshop:
        show = capability("ui.card.show", context)
        if callable(show):
            show(WORKSHOP_CARD_ID, reveal=True)
    elif chosen is act_cfg:
        from .settings_ui import open_workshop_settings_tab

        if not open_workshop_settings_tab(context):
            _notify("工坊设置", "未能打开设置页，请检查宿主是否支持独立设置页", "warning")


def active_pool():
    from drifox_zero.sdk import pool_for

    try:
        return pool_for(plugin=PLUGIN_NAME, surface="ui", active=True)
    except TypeError:
        return None


def _on_slash_enhance_now(args: Any = "") -> None:
    pool = active_pool()
    if pool is None:
        _notify("提示词增强", "未找到可用对话窗口", "warning")
        return
    context = {"capabilities": pool}
    append = bool(args and str(args).strip().lower() in ("append", "add", "a"))
    _run_direct_enhance(context, append_mode=append)


def _run_direct_enhance(context: dict, append_mode: bool = False) -> None:
    """极速通道：后台按用户上次勾选的配方跑一轮合成增强，不使用按钮旋转/变色等视觉变化。"""
    from PyQt5.QtCore import Qt as _Qt

    read = capability("input.read", context)
    write = capability("input.write", context)
    snapshot = read(with_scope=True) if callable(read) else {}
    if not snapshot.get("available") or not callable(write):
        _notify("提示词增强", "当前输入框不可用", "warning")
        return
    draft_snap = snapshot["text"]
    if not draft_snap.strip():
        _notify("提示词增强", "输入框为空，无可优化内容", "warning")
        return
    job_key = snapshot["window_id"], snapshot["session_id"]
    if job_key in _direct_jobs:
        _notify("提示词增强", "上一次极速优化还在运行中，请稍候", "info")
        return

    from .core import AngleLibrary
    from .runner import WorkshopRun, build_enhance_model_config

    st = WorkshopConfig()
    lib = AngleLibrary(st)
    prefs = lib.prefs()
    angles = lib.resolve_angles(lib.last_selected_ids(), prefs["quick_style"])
    base_cfg = _get_llm_config(*_model_choice(st), caps=lambda name: capability(name, context))
    if not isinstance(base_cfg, dict) or not base_cfg:
        _notify("提示词增强", "未找到模型配置，请先在设置里配置模型与服务商", "warning")
        return
    model_cfg = build_enhance_model_config(base_cfg, prefs["output_tokens"])

    create = capability("engine.session", context)

    def _factory(cfg):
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
    _direct_jobs[job_key] = run

    names_short = " + ".join(a["name"] for a in angles[:3])
    _notify("极速优化提示词", f"正在按「{names_short}」改写…（完成后直接写入输入框）", "info")

    def on_fin(results: Any, err: str, cancelled: bool, _ms: float) -> None:
        if _direct_jobs.get(job_key) is not run:
            return
        del _direct_jobs[job_key]
        result = next(iter(results.values()), {}) if isinstance(results, dict) else {}
        txt = (result.get("text") or "").strip()
        if cancelled:
            _notify("提示词增强", "极速优化已取消", "info")
            return
        if err:
            _notify("极速增强失败", err[:160], "error")
            return
        if not txt:
            _notify("极速增强", "模型返回为空，未改动输入框", "warning")
            return

        def copy_result(reason: str, kind: str) -> None:
            copy = capability("ui.clipboard.write", context)
            try:
                copied = callable(copy) and copy(txt)
            except (RuntimeError, PermissionError):
                copied = False
            detail = "结果已复制到剪贴板" if copied else "未能复制结果，请检查剪贴板权限"
            _notify("提示词增强", f"{reason}，{detail}", kind if copied else "warning")

        if result.get("notice"):
            copy_result("优化未完成，输入框未改动，仅生成部分内容", "warning")
            return
        try:
            current = read(with_scope=True)
        except (RuntimeError, PermissionError):
            current = {}
        if not current.get("available") or (current["window_id"], current["session_id"]) != job_key:
            copy_result("原对话已切换", "info")
            return
        if not append_mode and current["text"] != draft_snap:
            copy_result("原稿已修改", "info")
            return

        try:
            write(txt, append=append_mode, preserve_mentions=True)
        except (RuntimeError, PermissionError):
            copy_result("写回未完成", "warning")
        else:
            _notify("提示词增强", "已写回输入框" + ("（追加到原文后）" if append_mode else "（替换，可 Ctrl/⌘+Z 撤销）") + "，附件胶囊已保留", "success")

    run.bridge.finished.connect(on_fin, _Qt.QueuedConnection)
    _start_job(run, context)


def _app_icon_edit():
    try:
        from drifox_zero.sdk import AppIcon

        return AppIcon.EDIT
    except Exception:
        return None


def _register_settings_ui(registry) -> None:
    try:
        from .settings_ui import WorkshopSettingsPage

        registry["ui.slots"](
            "register",
            slot="settings-tab",
            entry_id="workshop",
            title="提示词工坊",
            widget_class=WorkshopSettingsPage,
            icon=_app_icon_edit(),
            priority=10,
            metadata={"fill_height": True},
        )
    except Exception as e:
        logger.warning(f"[PromptEnhancer] 注册工坊设置页失败: {e}")
