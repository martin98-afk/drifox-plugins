"""注册侧栏伙伴入口，配置由插件自动设置卡提供。"""

from PyQt5.QtCore import QThread
from PyQt5.QtWidgets import QApplication

from .activity import PLUGIN, capability
from .pet import ROOT, close_companion, companion_window, config_snapshot, current_window, settings


_registered = False
_shortcut = None


def _on_gui_thread(callback):
    app = QApplication.instance()
    if not isinstance(app, QApplication):
        return
    if QThread.currentThread() == app.thread():
        callback()
    else:
        from app.utils.info_bar_guard import post_to_main

        post_to_main(callback)


def _wake():
    if _registered:
        pet = companion_window()
        pet.summon()
        pet.open_chat()


def _bind_shortcut(sequence):
    global _shortcut
    from .shortcut import WakeShortcut

    if _shortcut is None:
        _shortcut = WakeShortcut(_wake)
    if not _shortcut.bind(sequence):
        notify = capability("ui.notify")
        if notify:
            notify("伙伴快捷键不可用", "请检查组合键是否有效或已被占用。", kind="warning")


def _restore_visible():
    if not _registered:
        return
    values = config_snapshot()
    if values and not settings.value("migrated", False, type=bool):
        # 老版本配置首次升级时写入新的插件配置文件。
        save = capability("plugin.config.write")
        if save:
            migrated = True
            for key in ("visible", "auto", "notifications", "on_top", "click_through", "scale", "manual"):
                if settings.contains(key):
                    typ = float if key == "scale" else str if key == "manual" else bool
                    val = settings.value(key, type=typ)
                    migrated &= bool(save(key, round(val * 100) if key == "scale" else val))
            settings.setValue("migrated", migrated)
            values = config_snapshot()
    _bind_shortcut(values.get("wake_shortcut", ""))
    if values.get("visibility_mode") != "demand" and values.get("visible", settings.value("visible", False, type=bool)):
        companion_window().summon()
    events = capability("ui.events")
    if events:
        from .appearance import refresh_surfaces

        subscribe = events()["subscribe"]
        subscribe("plugin.config.changed", _config_changed)
        subscribe("theme_changed", lambda _: _on_gui_thread(refresh_surfaces))


def _config_changed(payload):
    if payload.get("plugin_name") == PLUGIN and _registered:
        _on_gui_thread(lambda: _apply_config(payload))


def _apply_config(payload):
    if _registered:
        if payload.get("key") == "wake_shortcut":
            _bind_shortcut(config_snapshot().get("wake_shortcut", ""))
            return
        if payload.get("key") == "visible" and config_snapshot().get("visible"):
            # 打开「显示伙伴」时窗口可能还没建过，必须走会创建的入口。
            pet = companion_window()
            pet.sync_config()
            pet.show()
            pet.activity.connect_host()
            return
        # 其余键只同步到已存在的窗口：改个倍率不该凭空把伙伴弹出来。
        pet = current_window()
        if pet is None:
            return
        pet.sync_config()
        if payload.get("key") == "visible":
            pet.hide()


def _toggle_companion(_context):
    pet = companion_window()
    if pet.isVisible():
        pet.dismiss()
    else:
        pet.summon()


def register_ui(registry):
    global _registered
    from loguru import logger

    try:
        from .gallery import CompanionConfigForm

        registry.register_settings_card(PLUGIN, f"{PLUGIN}-config", "智能伙伴", CompanionConfigForm,
                                        section="plugins", priority=1)
    except (ImportError, AttributeError, RuntimeError, ValueError) as exc:
        logger.warning(f"伙伴选择器加载失败，使用自动配置表单：{exc}")
    registry.register_sidebar_item(
        plugin_name=PLUGIN, item_id=f"{PLUGIN}:toggle", label="智能伙伴",
        icon_path=str(ROOT / "icon.svg"), on_click=_toggle_companion,
    )
    registry.register_ui_command("pet", "唤醒或收起智能伙伴", _toggle_companion, owner=PLUGIN, override_external=False)
    _registered = True
    _on_gui_thread(_restore_visible)


def unload_ui(_registry):
    global _registered
    _registered = False
    def cleanup():
        global _shortcut
        if _shortcut:
            _shortcut.close()
            _shortcut = None
        close_companion()

    _on_gui_thread(cleanup)
