# -*- coding: utf-8 -*-
"""提示词优化工坊 · 设置页面（极简单栏左列表 + 右编辑 Script/WebView 形态）。

- ``WorkshopSettingsPage``：挂在宿主独立一级设置标签 ``提示词工坊``（``register_settings_tab`` tab_id="workshop"）。
  UI 直接用 ``WebView`` 渲染同目录 ``settings_page.html``（不再使用宿主原生 Qt 控件拼左列表，从根本上避开
  宿主 ``apply_font_size_to_widget`` 强加字号和默认 ComboBox 推出的「黑块」样式冲突）。
- ``CustomizeModelCard``：保留在「系统设置 → 插件」分区里的提示词工坊折叠卡（覆盖 E1 自动卡），
  只放服务商/模型两级下拉选择与一键打开以上的入口，简洁明了。
"""
from __future__ import annotations

import json
import os
import threading
from typing import Any, Dict, List, Optional

from loguru import logger
from PyQt5.QtCore import QObject, Qt, QTimer, QUrl, pyqtSignal, pyqtSlot
from PyQt5.QtGui import QDesktopServices
from PyQt5.QtWidgets import (
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app.plugins.managers.plugin_config_store import PluginConfigStore

from .core import PLUGIN_NAME, AngleLibrary
from .runner import build_enhance_model_config, clean_model_output
from .yimoyiyang import QuestionSource


def _get_app_data_dir() -> str:
    try:
        from app.utils.app_paths import get_app_data_dir

        return str(get_app_data_dir())
    except Exception:
        return os.path.expanduser("~/.drifox")


def _expand_info_area():
    """宿主 ExpandSettingCard 基类安全拿取（无则按 QWidget 兜底）。"""
    try:
        from app.plugins.sdk import ExpandSettingCard as Base

        return Base
    except Exception:
        return None


def _ui_scale_font_px(default_px: int = 13) -> int:
    """读取宿主当前 UI 缩放后的字号（px），让 WebView 与宿主全局字号体感一致且不调失控。"""
    try:
        from app.utils.design_tokens import scale_font_size

        v = int(scale_font_size(13))
        return max(11, min(19, v))
    except Exception:
        return default_px


def open_workshop_settings_tab() -> bool:
    """打开系统设置并切到「提示词工坊」大页（公开定位键 ``tab:prompt-enhancer:workshop``）。"""
    tab_key = f"tab:{PLUGIN_NAME}:workshop"
    try:
        from app.widgets.cards.global_card_controller import get_global_card_controller

        cc = get_global_card_controller()
        if cc is not None:
            cc.open_settings(tab_key)
            return True
    except Exception as e:  # noqa: BLE001
        logger.debug(f"[PromptEnhancer] 打开指定设置页失败，尝试插件分区: {e}")
    try:
        from app.widgets.cards.global_card_controller import get_global_card_controller

        cc = get_global_card_controller()
        if cc is not None:
            cc.open_settings("plugins")
            return True
    except Exception:
        pass
    return False


def _notify(title: str, msg: str, kind: str = "info") -> None:
    try:
        from app.plugins.sdk import caps_for

        fn = caps_for("ui.notify", plugin=PLUGIN_NAME, surface="ui")
        if callable(fn):
            fn(title, msg, kind=kind)
            return
    except Exception:
        pass


def is_dark_active() -> bool:
    try:
        from app.plugins.sdk import isDarkTheme

        return bool(isDarkTheme())
    except Exception:
        return True


# ═══════════════════════════════════════════════════════════════════
# 1. 极简 WebView 一级设置页
# ═══════════════════════════════════════════════════════════════════


class _SettingsBridge(QObject):
    """网页里唯一桥方法 ``call(method, argsJson) -> json_text`` + 状态信号 ``stateChanged``。"""

    stateChanged = pyqtSignal(str)

    def __init__(self, page: "WorkshopSettingsPage", parent: Optional[QObject] = None):
        super().__init__(parent)
        self._page = page

    @pyqtSlot(str, str, result=str)
    def call(self, method: str, args_json: str) -> str:
        try:
            payload = json.loads(args_json) if args_json else {}
            data = self._page.handle_rpc(str(method), payload)
            return json.dumps({"ok": True, "data": data if data is not None else {}}, ensure_ascii=False, default=str)
        except Exception as e:  # noqa: BLE001
            logger.warning(f"[PromptEnhancer] 设置页 RPC {method} 异常: {e}", exc_info=True)
            return json.dumps({"ok": False, "error": str(e)}, ensure_ascii=False)


class WorkshopSettingsPage(QWidget):
    """构造签名 ``(parent=None)`` 符合宿主 settings_tab 懒实例化规范。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._store = PluginConfigStore()
        self._data_dir = _get_app_data_dir()
        self._lib = AngleLibrary(self._store, backup_dir=os.path.join(self._data_dir, "plugin_data", PLUGIN_NAME))
        self._view: Any = None
        self._channel: Any = None
        self._bridge: Optional[_SettingsBridge] = None
        self._placeholder = QLabel("正在加载角度管理…", self)
        self._placeholder.setAlignment(Qt.AlignCenter)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self._placeholder, 1)
        self._ai_busy_flag = False
        self._last_ai_text = ""
        self._last_ai_err = ""
        self._build_web_view()

    def _caps(self, name: str):
        try:
            from app.plugins.sdk import caps_for

            return caps_for(name, plugin=PLUGIN_NAME, surface="ui")
        except Exception:
            return None

    def _build_web_view(self) -> None:
        try:
            from PyQt5.QtWebChannel import QWebChannel
            from app.plugins.sdk import WebView

            view = WebView(self)
            bridge = _SettingsBridge(self, self)
            channel = QWebChannel(view)
            channel.registerObject("settingsHost", bridge)
            view.page().setWebChannel(channel)
            self._view = view
            self._bridge = bridge
            self._channel = channel

            # 同步主题切换时刷新网页色板（若桥接 SDK 有 on_theme_changed 公开事件，安全订阅）
            view.loadFinished.connect(self._on_load_finished)

            lay = self.layout()
            if lay is not None and self._placeholder is not None:
                lay.replaceWidget(self._placeholder, view)
                self._placeholder.hide()
                self._placeholder.deleteLater()

            hpath = os.path.join(os.path.dirname(os.path.abspath(__file__)), "settings_page.html")
            with open(hpath, "r", encoding="utf-8") as f:
                html_text = f.read()
            view.setHtml(html_text, QUrl("https://workshop.local-settings/"))
        except Exception as e:  # noqa: BLE001
            logger.warning(f"[PromptEnhancer] 设置页 WebView 建立失败，降级为外跳说明页: {e}")
            self._placeholder.setText(
                f"角度管理需要在支持 WebView 的宿主运行：{e}\n可在输入框打开提示词优化工坊，点击右上角「管理角度」重试。"
            )

    def _on_load_finished(self, ok: bool) -> None:
        if not ok:
            return
        # 若网页首屏 JS 就调了 ready 还没送达 DOM，双保险 0.3s 后再推一次全新状态
        QTimer.singleShot(300, self._push_state)

    def push_state(self) -> None:
        self._push_state()

    def _push_state(self) -> None:
        if self._bridge is None:
            return
        try:
            self._bridge.stateChanged.emit(json.dumps(self._snapshot_bundle(), ensure_ascii=False, default=str))
        except Exception:
            pass

    def _full_payload_dict(self) -> Dict[str, Any]:
        lib = self._lib
        prefs = lib.prefs()
        cats = lib.categories()
        all_angles = lib.all_angles(include_disabled=True)
        # 角字段返回给前端统一驼峰友好键（也兼容原 snake 默认 selected）
        mapped_angles = []
        for a in all_angles:
            mapped_angles.append({
                "id": a["id"],
                "name": a.get("name") or "",
                "tagline": a.get("tagline") or "",
                "category": a.get("category") or "custom",
                "prompt": a.get("prompt") or "",
                "enabled": bool(a.get("enabled", True)),
                "builtin": bool(a.get("builtin", False)),
                "defaultSelected": bool(a.get("default_selected", False)),
                "default_selected": bool(a.get("default_selected", False)),
                "source": a.get("source") if isinstance(a.get("source"), dict) else {},
            })
        cats_out = [
            {"id": c["id"], "name": c["name"], "color": c.get("color") or "#f59e0b", "builtin": bool(c.get("builtin", False))}
            for c in cats
        ]
        return {
            "isDark": is_dark_active(),
            "fontScalePx": _ui_scale_font_px(13),
            "angles": mapped_angles,
            "categories": cats_out,
            "maxSel": int(prefs["max_selection"]),
            "execMode": prefs["exec_mode"],
            "rulesText": lib.get_global_rules(),
        }

    def _snapshot_bundle(self) -> Dict[str, Any]:
        return self._full_payload_dict()

    # ── 统一 RPC 分发 ──
    def handle_rpc(self, method: str, args: Dict[str, Any]) -> Any:
        lib = self._lib
        if method in ("settings_ready", "page_ready"):
            self._push_state()
            d = self._snapshot_bundle()
            # front rpc('settings_ready') 收到即时解析才渲染
            return {k: d[k] for k in ("angles", "categories", "isDark", "fontScalePx", "maxSel", "execMode", "rulesText")}
        if method == "request_setting_full":
            self._push_state()
            return self._full_payload_dict()
        if method == "get_cats":
            self._push_state()
            return {"categories": self._full_payload_dict()["categories"]}

        if method == "get_angle_detail" or method == "get_one":
            aid = str(args.get("id") or "")
            a = lib.get_angle(aid)
            if not a:
                return {}
            return {"angle": self._map_one(a)}

        if method in ("save_setting_angle", "save_angle"):
            aid = str(args.get("id") or "")
            patch = args.get("patch") if isinstance(args.get("patch"), dict) else {
                "name": args.get("name"),
                "tagline": args.get("tagline"),
                "prompt": args.get("prompt"),
                "category": args.get("cat") or args.get("category") or "custom",
                "enabled": args.get("enabled"),
                "default_selected": args.get("default_selected"),
            }
            patch = {k: v for k, v in patch.items() if v is not None}
            ok = lib.update_angle(aid, patch)
            self._push_state()
            return {"saved": ok}

        if method == "save_setting_prefs" or method == "save_prefs":
            mx = max(1, min(12, int(args.get("maxSel") or 3)))
            mode = str(args.get("mode") or args.get("execMode") or "merge")
            pkw: Dict[str, Any] = {"max_selection": mx, "exec_mode": mode}
            if "outputTokens" in args:
                pkw["output_tokens"] = int(args.get("outputTokens") or 16384)
            lib.update_prefs(**pkw)
            self._push_state()
            return {}

        if method in ("create_setting_angle", "create_angle_simple", "create_angle"):
            name = str(args.get("name") or "我的新角度").strip() or "我的新角度"
            cat = str(args.get("cat") or args.get("category") or "custom")
            ptext = str(args.get("prompt") or self._default_new_prompt()).strip()
            obj = lib.create_angle(name=name, prompt=ptext, category=cat, tagline="自定义改写方向，右侧框里直接改说明")
            self._push_state()
            return {"id": obj["id"], "angle": self._map_one(obj)}

        if method == "create_setting_category" or method == "create_category_simple":
            co = lib.create_category(str(args.get("name") or "新分类").strip() or "新分类")
            self._push_state()
            return {"id": co["id"], "categories": self._full_payload_dict()["categories"]}

        if method in ("delete_setting_angle", "delete_custom"):
            aid = str(args.get("id") or "")
            a = lib.get_angle(aid)
            if a and a.get("builtin"):
                lib.update_angle(aid, {"enabled": False})
            else:
                lib.delete_angle(aid)
            self._push_state()
            return {}

        if method == "duplicate_setting_angle" or method == "copy_angle":
            a = lib.copy_angle(str(args.get("id") or ""))
            self._push_state()
            return {"id": a["id"] if a else ""}

        if method in ("reset_setting_angle", "reset_angle"):
            lib.reset_angle(str(args.get("id") or ""))
            self._push_state()
            return {}

        # 借原题快速搜索与生成自定义角度（只要求取原始题本身作为原材料存入 user 面板）
        if method in ("quick_material_search",):
            qs = self._get_questions_source()
            items = qs.search(str(args.get("query") or ""), "", limit=50)
            return {
                "items": [{"id": it["id"], "title": it["title"], "category": it.get("category", ""), "prompt": it["prompt"]} for it in items],
            }

        if method in ("material_save_angle",):
            qs = self._get_questions_source()
            target = None
            for it in (getattr(qs, "_norm", {}) or {}).get("questions") or []:
                if str(it.get("id")) == str(args.get("id")):
                    target = it
                    break
            if target is None:
                return {}
            obj = lib.create_angle(
                name=f"借鉴：{target['title'][:14]}",
                prompt=self._hint_transform_prompt_for_original(target),
                category="custom",
                tagline=f"借鉴亿模亿样原题《{target['title'][:10]}》的颗粒度改写",
                source={"title": f"亿模亿样《{target['title']}》", "url": target.get("url", "")},
            )
            self._push_state()
            return {"id": obj["id"]}

        # 打开悬浮工坊测试选中的角度
        if method == "open_workshop_with_angle":
            aid = str(args.get("id") or "")
            lib.save_last_selected([aid])
            try:
                from app.widgets.cards.global_card_controller import get_global_card_controller

                # 关闭系统设置覆盖层回到对话视图（用公开 controller.close_settings 若支持，否则安全 hide_card）
                cc = get_global_card_controller()
                close_fn = getattr(cc, "close_settings", None)
                if callable(close_fn):
                    close_fn()
                else:
                    popup = getattr(cc, "_settings_popup", None)
                    if popup is not None and hasattr(popup, "hide"):
                        popup.hide()
            except Exception:
                pass
            try:
                from app.plugins.registries.ui_plugin_registry import UIPluginRegistry

                reg = UIPluginRegistry.get_instance()
                reg.reveal_floating_card("prompt-enhancer-workshop", main_widget=None)
            except Exception as e:  # noqa: BLE001
                logger.warning(f"[PromptEnhancer] 从设置页打开悬浮工坊失败: {e}")
            return {}

        # 导入与导出 JSON
        if method == "material_import_json" or method == "export_json" or method == "save_setting_export":
            self._run_json_dialog(importing=(method == "material_import_json"))
            self._push_state()
            return {}

        if method == "open_url":
            url = str(args.get("url") or "").strip()
            if url.startswith("http"):
                QDesktopServices.openUrl(QUrl(url))
            return {}

        return {}

    # ── 小工具 ──
    @staticmethod
    def _default_new_prompt() -> str:
        return (
            "请把用户给出的想法或草稿改写成清晰、具体、容易执行实现的提示词，保持原意且不编造事实：\n"
            "1. 先明确要拿这份成品去给模型解决什么事情，用一句清朗的总起指令点名目标；\n"
            "2. 把模糊处补成具体细节或约束：需要给结构清单把结构清单写细，需要给字数/格式给明确定义，需要给禁忌写明禁区；\n"
            "3. 直接输出你改写完成后的提示词正文，不附带解释。"
        )

    @staticmethod
    def _hint_transform_prompt_for_original(orig: Dict[str, Any]) -> str:
        title = orig.get("title") or "精选原题"
        body = orig.get("prompt") or ""
        return (
            f"你是提示词架构师，参照高分作品原题《{title}》的写作颗粒度。\n"
            "请把用户给你的大概想法扩写成一份具体、结构完整、细节可见、语言干净的专业提示词。\n"
            "1. 先提炼用户的主题重心并补充它最需要说清的结构层次，绝不要直接替用户去执行提示词本身；\n"
            "2. 给色调、结构、数量、版式或情绪定清晰取数标准，禁止「很高级」「很有古风」这类无法判断的模糊词；\n"
            "3. 保留用户给的全部专有名词、附件占位 [[文件名]] 与硬数字。\n\n"
            f"👉 你现在可以把写作者的思路往这个角度来带（下面片段仅作颗粒度示范，别照搬目标场景）：\n{body[:1100]}"
        )

    @staticmethod
    def _map_one(a: Dict[str, Any]) -> Dict[str, Any]:
        return {
            "id": a.get("id"),
            "name": a.get("name") or "",
            "tagline": a.get("tagline") or "",
            "category": a.get("category") or "custom",
            "prompt": a.get("prompt") or "",
            "enabled": bool(a.get("enabled", True)),
            "builtin": bool(a.get("builtin", False)),
            "defaultSelected": bool(a.get("default_selected", False)),
            "source": a.get("source") if isinstance(a.get("source"), dict) else {},
        }

    def _get_questions_source(self) -> QuestionSource:
        qs = getattr(self, "_qs", None)
        if qs is None:
            qs_dir = os.path.join(self._data_dir, "plugin_data", PLUGIN_NAME)
            os.makedirs(qs_dir, exist_ok=True)
            qs = QuestionSource(data_dir=qs_dir)
            self._qs = qs
            qs.ensure_loaded(force_refresh=False)
        return qs

    def _run_json_dialog(self, importing: bool = False) -> None:
        if importing:
            path, _ = QFileDialog.getOpenFileName(self._widget_parent_target(), "导入工坊角度备份", "", "JSON (*.json)")
            if not path:
                return
            try:
                with open(path, "r", encoding="utf-8") as f:
                    data = json.load(f)
            except Exception as e:  # noqa: BLE001
                _notify("导入失败", f"JSON 文件解析出错：{e}", "error")
                return
            ok, msg = self._lib.import_bundle(data)
            _notify("导入成功" if ok else "导入未完成", msg, "success" if ok else "warning")
        else:
            path, _ = QFileDialog.getSaveFileName(
                self._widget_parent_target(), "导出自定义与角度配置备份", "prompt-workshop-backup.json", "JSON (*.json)"
            )
            if not path:
                return
            # 导出全集自定义与 override 便于用户完整还原（也支持只拷自定义给同伴）
            try:
                with open(path, "w", encoding="utf-8") as f:
                    json.dump(self._lib.export_bundle(), f, ensure_ascii=False, indent=2)
                _notify("导出成功", f"已保存到 {os.path.basename(path)}", "success")
            except Exception as e:  # noqa: BLE001
                _notify("导出失败", str(e), "error")

    @staticmethod
    def _widget_parent_target() -> Optional[QWidget]:
        try:
            from app.plugins.sdk import TabManagerWindow

            tm = TabManagerWindow.get_instance()
            if tm is not None:
                return tm
        except Exception:
            pass
        return None


# ═══════════════════════════════════════════════════════════════════
# 2. 插件分区「提示词工坊」折叠卡（仅保模型两级选择与跳转入口）
# ═══════════════════════════════════════════════════════════════════

_BaseExp = _expand_info_area()


class CustomizeModelCard(_BaseExp if _BaseExp is not None else QWidget):
    """简洁紧凑的模型选择入口，不添加复杂长指令文本饿了信箱。"""

    def __init__(self, parent=None):
        if _BaseExp is not None:
            icon_obj = None
            try:
                from app.plugins.sdk import AppIcon

                icon_obj = AppIcon.EDIT
            except Exception:
                icon_obj = None
            try:
                super().__init__(icon_obj, "提示词优化工坊", "轻点输入区「✦ 优化提示词」打开选角度悬浮卡", parent)
            except TypeError:
                super().__init__(parent)
        else:
            super().__init__(parent)
        if not hasattr(self, "view") or self.view is None:
            self.view = self
        if not hasattr(self, "viewLayout") or self.viewLayout is None:
            self.viewLayout = QVBoxLayout(self)
        self.viewLayout.setContentsMargins(16, 10, 16, 10)
        self.viewLayout.setSpacing(8)

        self._echo = False
        row = QHBoxLayout()
        lbl = QLabel("增强模型：")
        row.addWidget(lbl)
        self._pcombo = QComboBox()
        self._mcombo = QComboBox()
        self._pcombo.currentIndexChanged.connect(self._on_p)
        self._mcombo.currentIndexChanged.connect(self._on_m)
        row.addWidget(self._pcombo, 1)
        row.addWidget(self._mcombo, 1)
        self.viewLayout.addLayout(row)

        btn_wr = QHBoxLayout()
        b1 = self._mk_btn("管理角度与提示词 ›", "pr", open_workshop_settings_tab)
        b2 = self._mk_btn("打开工坊悬浮面板", "btn", self._open_door_floating)
        btn_wr.addWidget(b1)
        btn_wr.addWidget(b2)
        self.viewLayout.addLayout(btn_wr)

        self._echo_now()

    @staticmethod
    def _mk_btn(text: str, cls: str, fn) -> QPushButton:
        b = QPushButton(text)
        b.setFixedHeight(28)
        b.setCursor(Qt.PointingHandCursor)
        b.clicked.connect(lambda _=False: fn() if callable(fn) else None)
        return b

    def _store(self) -> PluginConfigStore:
        return PluginConfigStore()

    def _echo_now(self) -> None:
        self._echo = True
        try:
            self._pcombo.clear()
            self._pcombo.addItem("跟随当前会话模型", userData="")
            try:
                from app.plugins.sdk import caps_for

                lst_fn = caps_for("provider.list", plugin=PLUGIN_NAME, surface="ui")
                if callable(lst_fn):
                    for p in lst_fn() or []:
                        if isinstance(p, dict) and p.get("id"):
                            pid = str(p["id"])
                            label = str(p.get("display_name") or pid)
                            self._pcombo.addItem(label, userData=pid)
            except Exception:
                pass
            cur_p = str(self._store().get(PLUGIN_NAME, "enhance_provider") or "")
            idx = self._pcombo.findData(cur_p)
            self._pcombo.setCurrentIndex(max(0, idx))
            self._fill_m(self._pcombo.currentData() if self._pcombo.count() > 2 else "")
        finally:
            self._echo = False

    def _fill_m(self, pid: str) -> None:
        saved_m = str(self._store().get(PLUGIN_NAME, "enhance_model") or "")
        if ":" in saved_m:
            saved_m = saved_m.split(":", 1)[1]
        self._mcombo.blockSignals(True)
        self._mcombo.clear()
        if not pid:
            self._mcombo.addItem("跟随当前会话", userData="")
            self._mcombo.setEnabled(False)
            self._mcombo.blockSignals(False)
            return
        self._mcombo.setEnabled(True)
        chosen = 0
        try:
            from app.plugins.sdk import caps_for

            fn = caps_for("model.enumerate", plugin=PLUGIN_NAME, surface="ui")
            models = fn(pid) if callable(fn) else []
        except Exception:
            models = []
        for i, m in enumerate(models or []):
            if isinstance(m, dict) and m.get("name"):
                mn = str(m["name"])
                self._mcombo.addItem(mn, userData=mn)
                if mn == saved_m:
                    chosen = i
        if saved_m and (self._mcombo.count() == 0 or (self._mcombo.currentData() is not None and chosen == 0)):
            if not any(self._mcombo.itemData(i) == saved_m for i in range(self._mcombo.count())):
                self._mcombo.addItem(saved_m, userData=saved_m)
                chosen = self._mcombo.count() - 1
        self._mcombo.setCurrentIndex(max(0, chosen))
        self._mcombo.blockSignals(False)

    def _on_p(self, _idx: int) -> None:
        if self._echo:
            return
        pid = str(self._pcombo.currentData() or "")
        vals = {"enhance_provider": pid, "enhance_model": ""}
        if not pid:
            vals.pop("enhance_model")
        self._store().set_values(PLUGIN_NAME, vals)
        self._fill_m(pid)

    def _on_m(self, _idx: int) -> None:
        if self._echo or not self._pcombo.currentData():
            return
        m = str(self._mcombo.currentData() or self._mcombo.currentText() or "")
        self._store().set_values(PLUGIN_NAME, {"enhance_model": m})

    def _open_door_floating(self) -> None:
        try:
            from app.plugins.registries.ui_plugin_registry import UIPluginRegistry

            UIPluginRegistry.get_instance().reveal_floating_card("prompt-enhancer-workshop", main_widget=None)
        except Exception as e:  # noqa: BLE001
            _notify("进入工坊失败", str(e), "warning")
