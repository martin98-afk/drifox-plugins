# -*- coding: utf-8 -*-
"""WebDAV 的数据目录、配置和重启入口。进程与单实例锁由宿主管理。"""
from __future__ import annotations

from pathlib import Path


def get_app_data_dir() -> Path:
    try:
        from drifox_zero.sdk import get_app_data_dir

        return Path(get_app_data_dir())
    except Exception:
        # 打包版标准位置；dev 场景主程序模块必然可用，不会走到这里
        return Path.home() / ".drifox"


def restart_app() -> tuple:
    """重启失败时交给用户手动重启，不能拉起第二个进程或强杀宿主。"""
    try:
        from drifox_zero.sdk import restart_application

        if restart_application():
            return True, ""
        return False, "主程序重启入口返回失败，请手动重启"
    except Exception as exc:
        return False, f"请手动重启 DriFox（{exc}）"
