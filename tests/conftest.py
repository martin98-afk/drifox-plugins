# -*- coding: utf-8 -*-
"""pytest 配置：从文件路径加载 ip-switcher 插件模块

插件目录名带连字符（plugins/ip-switcher/），无法用标准 import 导入。
与 DriFox 实际插件加载方式一致（importlib 从文件路径加载，如
browser 插件的 ui_plugin_browser.* 前缀），测试同样走 importlib。

提供 sys.modules 中的模块别名：
- ip_switcher_config   → plugins/ip-switcher/ui/config.py
- ip_switcher_state    → plugins/ip-switcher/ui/state.py
- ip_switcher_proxy_pool → plugins/ip-switcher/ui/proxy_pool.py
- ip_switcher_redirect → plugins/ip-switcher/ui/ip_redirect.py

加载失败（CI 轻量环境缺 PyQt5 / 三方包）不打断收集：
对应测试文件按「别名是否在 sys.modules」模块级 skip。
"""

import importlib
import sys
from pathlib import Path
from types import ModuleType

_UI_DIR = Path(__file__).resolve().parent.parent / "plugins" / "ip-switcher" / "ui"
# 只公开本插件的命名空间，避免 plugins/calendar 遮蔽标准库。
_PACKAGE = "ui_plugin_ip_switcher_tests"
_package = ModuleType(_PACKAGE)
_package.__path__ = [str(_UI_DIR)]
sys.modules[_PACKAGE] = _package


def _try_load(alias: str, module: str) -> None:
    try:
        sys.modules[alias] = importlib.import_module(f"{_PACKAGE}.{module}")
    except ModuleNotFoundError as exc:
        if exc.name and exc.name.startswith(_PACKAGE):
            raise
        sys.modules.pop(alias, None)


_try_load("ip_switcher_config", "config")
_try_load("ip_switcher_state", "state")
_try_load("ip_switcher_proxy_pool", "proxy_pool")
_try_load("ip_switcher_redirect", "ip_redirect")
