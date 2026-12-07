# -*- coding: utf-8 -*-
"""独立预览进程：不依赖 DriFox 宿主，直接跑 MusicCard。

用途：连拍截图验证视觉与布局（320/480/768/1200 四档宽度）。
宿主里卡片的行为与这里一致，因为 MusicCard 不 import 任何 app.* 模块
（除可选的 plugin.config.read 能力，缺失时自动用默认值）。

用法：
    python tools/preview.py --width 420 --shot /tmp/shot.png --wait 6
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

PLUGIN_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PLUGIN_DIR))

# 让 ui/card.py 里的 `from ..core...` 能解析：把插件目录当包挂进 sys.modules
import importlib.util

def _load_plugin_modules():
    """把插件目录注册成包，使相对 import 生效。"""
    pkg_name = "ui_plugin_music_studio"
    if pkg_name in sys.modules:
        return sys.modules[pkg_name]
    spec = importlib.util.spec_from_file_location(
        pkg_name,
        PLUGIN_DIR / "__init__.py",
        submodule_search_locations=[str(PLUGIN_DIR)],
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[pkg_name] = module
    spec.loader.exec_module(module)
    return module


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--width", type=int, default=420)
    parser.add_argument("--height", type=int, default=760)
    parser.add_argument("--shot", type=str, default="")
    parser.add_argument("--wait", type=float, default=6.0)
    parser.add_argument("--dark", action="store_true", default=True)
    parser.add_argument("--light", dest="dark", action="store_false")
    args = parser.parse_args()

    os.environ.setdefault("QT_OPENGL", "angle")

    from PyQt5.QtCore import QCoreApplication, QTimer, Qt
    from PyQt5.QtGui import QColor, QFont
    from PyQt5.QtWidgets import QApplication, QVBoxLayout, QWidget

    # 与宿主 main.py 同序：AA_ShareOpenGLContexts + 提前 import 必须在 QApplication 之前
    QApplication.setAttribute(Qt.AA_ShareOpenGLContexts)
    from PyQt5.QtWebEngineWidgets import QWebEngineView  # noqa: F401

    app = QApplication(sys.argv)

    pkg = _load_plugin_modules()
    from ui_plugin_music_studio.ui.card import MusicCard

    host = QWidget()
    host.resize(args.width, args.height)
    host.setStyleSheet(f"background: {'#0e1116' if args.dark else '#f4f6f9'};")
    layout = QVBoxLayout(host)
    layout.setContentsMargins(0, 0, 0, 0)

    card = MusicCard(host)
    # 模拟宿主注入的上下文
    ctx = {
        "is_dark": args.dark,
        "font_family": "PingFang SC",
        "font_size": 14,
        "colors": {
            "accent": "#4f8cff",
            "text_primary": "rgba(255,255,255,0.92)" if args.dark else "rgba(0,0,0,0.88)",
            "text_secondary": "rgba(255,255,255,0.58)" if args.dark else "rgba(0,0,0,0.52)",
            "border": "rgba(255,255,255,0.09)" if args.dark else "rgba(0,0,0,0.08)",
        },
    }
    card.set_context_provider(lambda: ctx)
    layout.addWidget(card)

    host.show()
    card.show_card()

    def take_shot():
        if not args.shot:
            app.quit()
            return
        pix = host.grab()
        ok = pix.save(args.shot)
        print(f"[preview] 截图 {'成功' if ok else '失败'}: {args.shot} ({pix.width()}x{pix.height()})")
        # 顺带把页面 console 与错误 dump 出来
        if card._view is not None:
            card._view.page().runJavaScript(
                "JSON.stringify({errors: window.__errors || [], ready: !!window.__musicResolve, title: document.title, tracks: document.querySelectorAll('.track-row').length, cards: document.querySelectorAll('.card').length})",
                lambda r: (print("[preview] page state:", r), app.quit()),
            )
        else:
            app.quit()

    QTimer.singleShot(int(args.wait * 1000), take_shot)
    QTimer.singleShot(int((args.wait + 12) * 1000), app.quit)
    return app.exec_()


if __name__ == "__main__":
    sys.exit(main())
