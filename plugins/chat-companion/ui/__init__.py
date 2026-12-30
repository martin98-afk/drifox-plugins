"""注册侧栏伙伴入口，配置由插件自动设置卡提供。"""

from PyQt5.QtCore import QThread
from PyQt5.QtWidgets import QApplication

from .activity import PLUGIN, capability
from .pet import ROOT, close_companion, companion_window, config_snapshot, current_window, settings


_registered = False


def _on_gui_thread(callback):
    app = QApplication.instance()
    if not isinstance(app, QApplication):
        return
    if QThread.currentThread() == app.thread():
        callback()
    else:
        from drifox_zero.sdk import post_to_main

        post_to_main(callback)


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

def _cycle_presence(_context=""):
    """显示 → 鼠标穿透 → 消失 → 显示。"""
    companion_window().cycle_presence()

def _cycle_stack(_context=""):
    """通知栏：展开 → 折叠成一张 → 收成数字圆球。"""
    companion_window().cycle_stack()


def register_ui(registry):
    global _registered
    from loguru import logger

    try:
        from .gallery import CompanionConfigForm

        registry["ui.slots"](
            "register",
            slot="settings:plugins",
            entry_id=f"{PLUGIN}-config",
            title="智能伙伴",
            widget_class=CompanionConfigForm,
            priority=1,
        )
    except (ImportError, AttributeError, RuntimeError, ValueError) as exc:
        logger.warning(f"伙伴选择器加载失败，使用自动配置表单：{exc}")
    registry["ui.slots"](
        "register",
        slot="sidebar",
        entry_id=f"{PLUGIN}:toggle",
        label="智能伙伴",
        icon_path=str(ROOT / "icon.svg"),
        on_click=_toggle_companion,
    )
    registry["ui.slots"](
        "register",
        slot="command",
        entry_id="pet",
        description="唤醒或收起智能伙伴",
        handler=_toggle_companion,
        override_external=False,
    )
    registry["ui.slots"](
        "register",
        slot="command",
        entry_id="pet-presence",
        description="伙伴：显示 / 鼠标穿透 / 消失 循环切换",
        handler=_cycle_presence,
        override_external=False,
    )
    registry["ui.slots"](
        "register",
        slot="command",
        entry_id="pet-stack",
        description="伙伴：通知栏 展开 / 折叠 / 数字圆球 循环切换",
        handler=_cycle_stack,
        override_external=False,
    )
    _registered = True
    _on_gui_thread(_restore_visible)


def unload_ui(_registry):
    global _registered
    _registered = False
    def cleanup():
        close_companion()

    _on_gui_thread(cleanup)
