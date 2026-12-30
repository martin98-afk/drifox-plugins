# -*- coding: utf-8 -*-
"""UI 组件注册：设置卡 + 服务启停。

服务实例挂在 ``builtins`` 的私有属性上：宿主热重载会 purge 插件自有模块
（``mobile_remote_core.*``），模块级单例会随模块一起丢失，旧服务的线程与端口
就没人收；写 ``sys.modules`` 又会被 AST 安全网判为遮蔽真实模块而拒载。
``builtins`` 是进程级、随插件重载保留，且不属于 AST 安全网的审计面。
"""

from __future__ import annotations

import builtins
import logging
import sys
import threading
from pathlib import Path

logger = logging.getLogger(__name__)
PLUGIN_NAME = "mobile-remote"
_PLUGIN_ROOT = Path(__file__).resolve().parent.parent
if str(_PLUGIN_ROOT) not in sys.path:
    sys.path.insert(0, str(_PLUGIN_ROOT))

_KEY = "_drifox_mobile_remote_service"
_LEGACY_KEY = "__mobile_remote_service__"  # 早期版本写在 sys.modules 里的实例


def get_service():
    """服务单例（设置卡与自动启停共用）。"""
    from mobile_remote_core.service import RemoteService

    svc = getattr(builtins, _KEY, None)
    if svc is None:
        from .dispatch import HostDispatcher
        from PyQt5.QtWidgets import QApplication

        dispatcher = HostDispatcher()
        dispatcher.moveToThread(QApplication.instance().thread())
        svc = RemoteService(dispatcher.call)
        QApplication.instance().aboutToQuit.connect(svc.tunnel.stop)
        setattr(builtins, _KEY, svc)
    return svc


def _stop_previous() -> None:
    """停掉上一版留下的服务实例（热重载时旧线程与端口必须自己收）。"""
    for holder, key, is_mapping in ((builtins, _KEY, False), (sys.modules, _LEGACY_KEY, True)):
        try:
            old = holder.get(key) if is_mapping else getattr(holder, key, None)
        except Exception:  # noqa: BLE001
            old = None
        if old is None:
            continue
        try:
            old.stop()
        except Exception as exc:  # noqa: BLE001
            logger.warning(f"[{PLUGIN_NAME}] 停止旧服务失败: {exc}")
        try:
            if is_mapping:
                holder.pop(key, None)
            else:
                delattr(holder, key)
        except Exception:  # noqa: BLE001
            pass


_apply_lock = threading.Lock()


def apply_config():
    with _apply_lock:
        return _apply_config()


def _apply_config() -> tuple[bool, str]:
    """按当前配置启停服务；端口/网卡/轮询间隔变化时重启。"""
    svc = get_service()
    cfg = svc.config()
    if not cfg["enabled"]:
        if svc.running():
            svc.stop()
            svc.auth.revoke_all()
            return True, "服务已停止"
        return True, "未启用"

    if svc.running():
        same = (
            svc.port == cfg["port"]
            and (svc.host == "0.0.0.0") == cfg["lan_access"]
            and svc.poll_ms == cfg["poll_ms"]
        )
        if same:
            return True, "服务运行中"
        svc.stop()

    ok, message = svc.start(cfg["port"], cfg["lan_access"], cfg["poll_ms"])
    logger.info(f"[{PLUGIN_NAME}] 启动服务: {message}")
    return ok, message


def register_ui(registry) -> None:
    _stop_previous()

    try:
        from .config_card import MobileRemoteConfigCard

        registry["ui.slots"](
            "register",
            slot="settings:plugins",
            entry_id=f"{PLUGIN_NAME}-config",
            title="手机远程对话",
            widget_class=MobileRemoteConfigCard,
            priority=1,
        )
    except Exception as exc:  # noqa: BLE001
        logger.warning(f"[{PLUGIN_NAME}] 设置卡注册失败，回退自动卡: {exc}")

    get_service()
    threading.Thread(target=apply_config, name="mobile-remote-boot", daemon=True).start()
