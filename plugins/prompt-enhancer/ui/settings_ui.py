# -*- coding: utf-8 -*-
"""系统设置里的「提示词工坊」，统一管理模型、执行偏好与专业角度。"""
from __future__ import annotations

import json
import os
from typing import Any, Dict, Optional

from loguru import logger
from PyQt5.QtCore import QObject, Qt, QUrl, pyqtSignal, pyqtSlot
from PyQt5.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QVBoxLayout,
    QWidget,
)

from .core import PLUGIN_NAME, AngleLibrary
from . import WORKSHOP_CARD_ID, WorkshopConfig, _model_choice, active_pool, capability, data_dir
from .yimoyiyang import QuestionSource


def _ui_scale_font_px(default_px: int = 13) -> int:
    """读取宿主当前 UI 缩放后的字号（px），让 WebView 与宿主全局字号体感一致且不调失控。"""
    try:
        from drifox_zero.sdk import scale_font_size

        v = int(scale_font_size(13))
        return max(11, min(19, v))
    except Exception:
        return default_px


def open_workshop_settings_tab(context=None) -> bool:
    """宿主根据能力池中的插件身份解析实际的设置页。"""
    open_page = capability("ui.settings.open", context)
    return callable(open_page) and bool(open_page(tab="workshop"))


def _show_workshop(angle_id: str = "") -> None:
    pool = active_pool()
    if pool is None:
        raise RuntimeError("未找到可用对话窗口")
    context = {"capabilities": pool}
    show = capability("ui.card.show", context)
    close_page = capability("ui.settings.close", context)
    if not callable(show) or not callable(close_page):
        raise RuntimeError("未获得返回工坊的权限，请检查主程序版本和插件权限")
    if not show(WORKSHOP_CARD_ID, reveal=True, payload={"angle_id": angle_id}):
        raise RuntimeError("未能打开工坊，请检查对话窗口及角度配置")
    if not close_page():
        raise RuntimeError("未能关闭当前工坊设置页")


def is_dark_active() -> bool:
    try:
        from drifox_zero.sdk import isDarkTheme

        return bool(isDarkTheme())
    except Exception:
        return True


def _settings_theme_css() -> str:
    """沿用宿主的文字、边框和强调色，只有覆盖正文的浮层需要实底。"""
    try:
        from drifox_zero.sdk import Colors, qcolor_from_token, readable_text_on
    except ImportError:
        return ""

    def css_color(token: str) -> str:
        color = qcolor_from_token(token)
        if color.alpha() == 255:
            return color.name()
        return f"rgba({color.red()}, {color.green()}, {color.blue()}, {color.alphaF():.3f})"

    colors = {
        "tx": Colors.TEXT_PRIMARY,
        "sub": Colors.TEXT_SECONDARY,
        "mut": Colors.TEXT_MUTED,
        "bd": Colors.BORDER,
        "hover": Colors.HOVER_BG,
        "sel": Colors.SELECTED_BG,
        "ac": Colors.TEXT_ACCENT,
        "onac": readable_text_on(Colors.TEXT_ACCENT, Colors.BUTTON_TEXT_ON_ACCENT, min_ratio=4.5),
        "select-bg": qcolor_from_token(Colors.CONTENT_BG).name(),
        "panel": qcolor_from_token(Colors.CARD_BG_SOLID).name(),
    }
    return ";".join(f"--{name}:{css_color(value)}" for name, value in colors.items())


# ═══════════════════════════════════════════════════════════════════
# 1. 极简 WebView 一级设置页
# ═══════════════════════════════════════════════════════════════════


class _SettingsBridge(QObject):
    """网页里唯一桥方法 ``call(method, argsJson) -> json_text`` + 状态信号 ``stateChanged``。"""

    stateChanged = pyqtSignal(str)
    notice = pyqtSignal(str, str)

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
        self._store = WorkshopConfig()
        self._data_dir = data_dir()
        self._lib = AngleLibrary(self._store, backup_dir=self._data_dir)
        self._view: Any = None
        self._channel: Any = None
        self._bridge: Optional[_SettingsBridge] = None
        self._ready = False
        self._placeholder = QLabel("正在加载角度管理…", self)
        self._placeholder.setAlignment(Qt.AlignCenter)
        self._placeholder.setWordWrap(True)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.model_selector = ModelSelector(self)
        self.model_selector.saveFailed.connect(self._notify)
        lay.addWidget(self.model_selector)
        lay.addWidget(self._placeholder, 1)
        self._material_status = ""
        self._material_rev = 0
        self._build_web_view()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self.setMinimumHeight(360 + self.model_selector.sizeHint().height())
        self.refresh_style()

    def refresh_style(self) -> None:
        # 同为深色或浅色的主题互切时，Qt 不会通知顶部选择器刷新配色。
        try:
            from drifox_zero.sdk import refresh_field_styles
        except ImportError:
            pass
        else:
            refresh_field_styles(self.model_selector)
        if self._ready:
            self._push_state()

    def _build_web_view(self) -> None:
        try:
            from PyQt5.QtWebChannel import QWebChannel
            from drifox_zero.sdk import WebView

            view = WebView(self)
            bridge = _SettingsBridge(self, self)
            channel = QWebChannel(view)
            channel.registerObject("settingsHost", bridge)
            view.page().setWebChannel(channel)
            self._view = view
            self._bridge = bridge
            self._channel = channel

            view.loadFinished.connect(self._on_load_finished)

            self.layout().addWidget(view, 1)
            self._placeholder.hide()

            hpath = os.path.join(os.path.dirname(os.path.abspath(__file__)), "settings_page.html")
            with open(hpath, "r", encoding="utf-8") as f:
                html_text = f.read()
            # 首帧和切换主题时使用同一份配色，避免等待 WebChannel 时闪出默认色。
            mode = "dark" if is_dark_active() else ""
            html_text = html_text.replace("<body>", f'<body class="{mode}" style="{_settings_theme_css()}">', 1)
            view.setHtml(html_text, QUrl("https://workshop.local-settings/"))
            if hasattr(view, "setSelectPopupStyle"):
                view.setSelectPopupStyle(self.model_selector._pcombo)
        except Exception as e:  # noqa: BLE001
            logger.warning(f"[PromptEnhancer] 设置页 WebView 建立失败: {e}")
            self._on_load_finished(False)

    def _on_load_finished(self, ok: bool) -> None:
        if ok:
            return
        if self._view is not None:
            self._view.hide()
        self._placeholder.setText("角度管理页加载失败，请检查宿主的 WebView 运行环境并重新加载插件。")
        self._placeholder.show()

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
        mapped_angles = [self._map_one(a) for a in all_angles]
        cats_out = [
            {"id": c["id"], "name": c["name"], "color": c.get("color") or "#f59e0b", "builtin": bool(c.get("builtin", False))}
            for c in cats
        ]
        return {
            "isDark": is_dark_active(),
            "themeStyle": _settings_theme_css(),
            "fontScalePx": _ui_scale_font_px(13),
            "angles": mapped_angles,
            "categories": cats_out,
            "maxSel": int(prefs["max_selection"]),
            "execMode": prefs["exec_mode"],
            "outputTokens": prefs["output_tokens"],
            "rulesEnabled": prefs["global_rules_enabled"],
            "rulesText": lib.get_global_rules(),
            "materialRev": self._material_rev,
            "materialStatus": self._material_status,
        }

    def _snapshot_bundle(self) -> Dict[str, Any]:
        return self._full_payload_dict()

    # ── 统一 RPC 分发 ──
    def handle_rpc(self, method: str, args: Dict[str, Any]) -> Any:
        lib = self._lib
        if method in ("settings_ready", "page_ready"):
            self._ready = True
            self._push_state()
            return self._snapshot_bundle()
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
            for key, label in (("name", "名称"), ("prompt", "优化指令")):
                if key in patch and not str(patch[key]).strip():
                    raise ValueError(f"{label}不能为空")
            if not lib.update_angle(aid, patch):
                raise ValueError("保存失败，请检查角度是否存在及配置目录是否可写")
            self._push_state()
            return {"saved": True}

        if method == "save_setting_prefs" or method == "save_prefs":
            pkw: Dict[str, Any] = {}
            if "maxSel" in args:
                pkw["max_selection"] = int(args["maxSel"])
            if "mode" in args or "execMode" in args:
                pkw["exec_mode"] = str(args.get("mode") or args.get("execMode") or "merge")
            if "outputTokens" in args:
                pkw["output_tokens"] = int(args.get("outputTokens") or 16384)
            if "rulesEnabled" in args:
                pkw["global_rules_enabled"] = bool(args["rulesEnabled"])
            if not lib.update_prefs(**pkw):
                raise OSError("保存工坊设置失败")
            self._push_state()
            return {}

        if method in ("create_setting_angle", "create_angle_simple", "create_angle"):
            name = str(args.get("name") or "我的新角度").strip() or "我的新角度"
            cat = str(args.get("cat") or args.get("category") or "custom")
            ptext = str(args.get("prompt") or self._default_new_prompt()).strip()
            obj = lib.create_angle(name=name, prompt=ptext, category=cat, tagline="")
            self._push_state()
            return {"id": obj["id"], "angle": self._map_one(obj)}

        if method == "create_setting_category" or method == "create_category_simple":
            co = lib.create_category(str(args.get("name") or "新分类").strip() or "新分类")
            self._push_state()
            return {"id": co["id"], "categories": self._full_payload_dict()["categories"]}

        if method in ("rename_category", "delete_category"):
            cid = str(args.get("id") or "")
            if method == "delete_category":
                ok = lib.delete_category(cid)
            else:
                ok = lib.update_category(cid, str(args.get("name") or "").strip())
            if not ok:
                raise ValueError("分类修改失败")
            self._push_state()
            return {}

        if method in ("delete_setting_angle", "delete_custom"):
            if not lib.delete_angle(str(args.get("id") or "")):
                raise ValueError("删除失败")
            self._push_state()
            return {}

        if method == "duplicate_setting_angle" or method == "copy_angle":
            a = lib.copy_angle(str(args.get("id") or ""))
            self._push_state()
            return {"id": a["id"] if a else ""}

        if method in ("reset_setting_angle", "reset_angle"):
            if not lib.reset_angle(str(args.get("id") or "")):
                raise OSError("恢复失败，请检查配置目录是否可写")
            self._push_state()
            return {}

        # 借原题快速搜索与生成自定义角度（只要求取原始题本身作为原材料存入 user 面板）
        if method in ("quick_material_search",):
            qs = self._get_questions_source()
            items = qs.search(str(args.get("query") or ""), "", limit=qs.count() or 1)
            return {
                "items": [{"id": it["id"], "title": it["title"], "category": it.get("category", "")} for it in items],
                "loading": qs.loading, "status": self._material_status,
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

        if method == "open_workshop":
            _show_workshop()
            return {}

        # 打开悬浮工坊测试选中的角度
        if method == "open_workshop_with_angle":
            aid = str(args.get("id") or "")
            angle = lib.get_angle(aid)
            if not angle or not angle.get("enabled", True):
                raise ValueError("请先在工坊中显示这个角度")
            _show_workshop(aid)
            return {}

        # 导入与导出 JSON
        if method == "material_import_json" or method == "export_json" or method == "save_setting_export":
            self._run_json_dialog(importing=(method == "material_import_json"))
            self._push_state()
            return {}

        if method == "open_url":
            url = str(args.get("url") or "").strip()
            open_url = capability("ui.url.open")
            if not callable(open_url) or not open_url(url):
                raise RuntimeError("未能打开网页，请检查链接及插件权限")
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
            qs = QuestionSource(data_dir=self._data_dir, caps=capability)
            qs.result_ready.connect(self._material_ready)
            self._qs = qs
            qs.ensure_loaded(force_refresh=False)
        return qs

    def _material_ready(self, ok: bool, msg: str) -> None:
        self._material_rev += 1
        self._material_status = msg
        self._push_state()

    def _notify(self, title: str, message: str, kind: str = "info"):
        """设置页内展示，避免原生弹条落到承载它的对话窗口。"""
        if self.isVisible() and self._bridge is not None and self._ready:
            self._bridge.notice.emit(f"{title} · {message}", kind)
        else:
            logger.info(f"[PromptEnhancer] {title} · {message}")

    def _run_json_dialog(self, importing: bool = False) -> None:
        dialogs = capability("ui.dialog")
        if not callable(dialogs):
            raise RuntimeError("未获得选择备份文件的权限")
        if importing:
            path = dialogs()["pick_file"]("导入工坊角度备份", "", "JSON (*.json)")
            if not path:
                return
            try:
                with open(path, "r", encoding="utf-8") as f:
                    data = json.load(f)
            except Exception as e:  # noqa: BLE001
                self._notify("导入失败", f"JSON 文件解析出错：{e}", "error")
                return
            ok, msg = self._lib.import_bundle(data)
            self._notify("导入成功" if ok else "导入未完成", msg, "success" if ok else "warning")
        else:
            path = dialogs()["save_file"](
                "导出自定义与角度配置备份", "prompt-workshop-backup.json", "JSON (*.json)"
            )
            if not path:
                return
            # 导出全集自定义与 override 便于用户完整还原（也支持只拷自定义给同伴）
            try:
                with open(path, "w", encoding="utf-8") as f:
                    json.dump(self._lib.export_bundle(), f, ensure_ascii=False, indent=2)
                self._notify("导出成功", f"已保存到 {os.path.basename(path)}", "success")
            except Exception as e:  # noqa: BLE001
                self._notify("导出失败", str(e), "error")


# ═══════════════════════════════════════════════════════════════════
# 2. 设置页顶部的模型选择器
# ═══════════════════════════════════════════════════════════════════


class ModelSelector(QWidget):
    """显示服务商名称，保存真实 ID。用户切换服务商时只清除旧模型。"""

    saveFailed = pyqtSignal(str, str, str)

    def __init__(self, parent=None):
        from drifox_zero.sdk import BodyLabel, ComboBox

        super().__init__(parent)
        self._echo = False
        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 6, 12, 10)
        layout.setSpacing(8)
        label = BodyLabel("优化模型", self)
        label.setMinimumWidth(120)
        layout.addWidget(label)
        self._pcombo = ComboBox(self)
        self._pcombo.setAccessibleName("服务商")
        self._pcombo.setToolTip("服务商")
        layout.addWidget(self._pcombo, 1)
        self._mcombo = ComboBox(self)
        self._mcombo.setAccessibleName("模型")
        self._mcombo.setToolTip("模型")
        layout.addWidget(self._mcombo, 1)
        self._pcombo.currentIndexChanged.connect(self._on_p)
        self._mcombo.currentIndexChanged.connect(self._on_m)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._echo_now()

    def _store(self) -> WorkshopConfig:
        return WorkshopConfig()

    def _echo_now(self) -> None:
        self._echo = True
        try:
            self._pcombo.clear()
            self._pcombo.addItem("跟随当前会话", userData="")
            try:
                lst_fn = capability("provider.list")
                if callable(lst_fn):
                    for p in lst_fn() or []:
                        if isinstance(p, dict) and p.get("id") and p.get("capability_type", "chat") == "chat":
                            pid = str(p["id"])
                            label = str(p.get("display_name") or pid)
                            self._pcombo.addItem(label, userData=pid)
            except Exception:
                pass
            cur_p, saved_m = _model_choice(self._store())
            idx = self._pcombo.findData(cur_p)
            if idx < 0:
                self._pcombo.addItem(cur_p, userData=cur_p)
                idx = self._pcombo.count() - 1
            self._pcombo.setCurrentIndex(idx)
            self._fill_m(cur_p, saved_m)
        finally:
            self._echo = False

    def _fill_m(self, pid: str, saved_m: str = "") -> None:
        self._mcombo.blockSignals(True)
        try:
            self._mcombo.clear()
            self._mcombo.setEnabled(bool(pid or saved_m))
            self._mcombo.addItem("服务商默认模型" if pid else "使用会话模型", userData="")
            if pid or saved_m:
                try:
                    fn = capability("model.enumerate")
                    models = fn(pid) if callable(fn) else []
                except Exception:
                    models = []
                for item in models or []:
                    if isinstance(item, dict) and item.get("name"):
                        name = str(item["name"])
                        self._mcombo.addItem(name, userData=name)
                if self._mcombo.findData(saved_m) < 0:
                    self._mcombo.addItem(saved_m, userData=saved_m)
                self._mcombo.setCurrentIndex(self._mcombo.findData(saved_m))
        finally:
            self._mcombo.blockSignals(False)

    def _on_p(self, _idx: int) -> None:
        if not self._echo:
            pid = str(self._pcombo.currentData() or "")
            if self._store().set_values(PLUGIN_NAME, {"enhance_provider": pid, "enhance_model": ""}):
                self._fill_m(pid)
            else:
                self._echo_now()
                self.saveFailed.emit("保存失败", "未能保存增强服务商", "warning")

    def _on_m(self, _idx: int) -> None:
        if not self._echo:
            model = str(self._mcombo.currentData() or "")
            if not self._store().set_values(PLUGIN_NAME, {"enhance_model": model}):
                self._echo_now()
                self.saveFailed.emit("保存失败", "未能保存增强模型", "warning")
            elif not model and not self._pcombo.currentData():
                self._mcombo.setEnabled(False)
