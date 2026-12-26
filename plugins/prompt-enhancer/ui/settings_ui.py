# -*- coding: utf-8 -*-
"""提示词优化工坊 · 设置界面（PyQt5 + app.plugins.sdk 原生控件）。

包含两块：
1. ``WorkshopSettingsPage``：独立一级设置大 Tab（tab_id="workshop" → 定位键 tab:prompt-enhancer:workshop），
   管理全部 26 个内置角度 + 用户自定义分类 / 角度：新建、删除、复制、启用停用、改名称/标签/Category/Prompt、
   默认预选排序、恢复单条/全部内置默认、导入导出 JSON、从亿模亿样原题一键提炼新角度（离线公式或 AI 精提炼双路径）。
2. ``CompactQuickConfigCard``：继承 ``ExpandSettingCard`` 的紧凑折叠设置卡（card_id="prompt-enhancer-config", priority=1），
   保留老用户熟悉的折叠卡入口以选择服务商、模型、跳转一级管理工作页与直接弹出悬浮工坊卡。
"""
from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

from loguru import logger
from PyQt5.QtCore import QObject, Qt, QTimer, QUrl, pyqtSignal
from PyQt5.QtGui import QDesktopServices
from PyQt5.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app.plugins.managers.plugin_config_store import PluginConfigStore

from .core import PLUGIN_NAME, AngleLibrary
from .runner import build_enhance_model_config, clean_model_output
from .yimoyiyang import QuestionSource


def _sdk_attr(name: str, fallback: Any) -> Any:
    try:
        import app.plugins.sdk as m

        v = getattr(m, name, None)
        return v if v is not None else fallback
    except Exception:
        return fallback


BodyLabel: Any = _sdk_attr("BodyLabel", QLabel)
StrongBodyLabel: Any = _sdk_attr("StrongBodyLabel", QLabel)
PushButton: Any = _sdk_attr("PushButton", QPushButton)
PrimaryPushButton: Any = _sdk_attr("PrimaryPushButton", QPushButton)
LineEdit: Any = _sdk_attr("LineEdit", QLineEdit)
TextEdit: Any = _sdk_attr("TextEdit", QPlainTextEdit)
ExpandSettingCard: Any = _sdk_attr("ExpandSettingCard", QPushButton if False else QWidget)


def _add_item(cb: QComboBox, label: str, value: Any) -> None:
    try:
        cb.addItem(label, userData=value)
    except TypeError:
        cb.addItem(label)
        cb.setItemData(cb.count() - 1, value)


def _cb_value(cb: QComboBox, choices: List[Any]) -> Any:
    idx = cb.currentIndex()
    d = cb.itemData(idx)
    if d is not None:
        return d
    return choices[idx] if 0 <= idx < len(choices) else (choices[0] if choices else None)


def _make_btn(text: str, slot, primary: bool = False, tip: str = "") -> QWidget:
    cls = PrimaryPushButton if primary else PushButton
    try:
        b = cls(text)
    except Exception:
        b = QPushButton(text)
    b.setCursor(Qt.PointingHandCursor)
    if tip:
        b.setToolTip(tip)
    b.clicked.connect(lambda _=False: slot())
    return b


def _read_text(widget: Any) -> str:
    if hasattr(widget, "toPlainText"):
        return str(widget.toPlainText() or "")
    if hasattr(widget, "text"):
        return str(widget.text() or "")
    return ""


def _set_text(widget: Any, value: str) -> None:
    if hasattr(widget, "setPlainText"):
        widget.setPlainText(str(value or ""))
    elif hasattr(widget, "setText"):
        widget.setText(str(value or ""))
    elif hasattr(widget, "clear"):
        widget.clear()


def _clear_links_fn(text: str) -> str:
    return (text or "").replace("&", "")


def _label(text: str, bold: bool = False, size: int = 12) -> QLabel:
    c = _sdk_attr("StrongBodyLabel", QLabel) if bold else _sdk_attr("BodyLabel", QLabel)
    try:
        w = c(text)
    except Exception:
        w = QLabel(text)
    w.setStyleSheet(f"font-size: {size}px;" + ("font-weight:bold;" if bold else ""))
    return w


def notify_user(title: str, content: str, kind: str = "info") -> None:
    try:
        from app.plugins.sdk import caps_for

        fn = caps_for("ui.notify", plugin=PLUGIN_NAME, surface="ui")
        if callable(fn):
            fn(title, content, kind=kind)
            return
    except Exception:
        pass
    try:
        from app.plugins.sdk import InfoBar

        getattr(InfoBar, kind if kind in ("warning", "error", "success", "info") else "info")(title, content)
    except Exception:
        logger.info(f"[PromptEnhancer] {title}: {content}")


def open_workshop_settings_tab() -> bool:
    """打开系统设置并直接切到“提示词工坊”大页（宿主公开定位键 tab:{plugin}:{tab_id}）。

    宿主 ``LLMSettingsCard.__init__`` 初始化时就已执行 ``_sync_plugin_tabs`` 登记导航键，
    ``global_card_controller.open_settings(initial_tab)`` 内部先切页再 show 不闪烁，注释与源码核对一致。
    """
    tab_key = f"tab:{PLUGIN_NAME}:workshop"
    try:
        from app.widgets.cards.global_card_controller import get_global_card_controller

        cc = get_global_card_controller()
        if cc is not None:
            cc.open_settings(tab_key)
            # 兜底：若弹出层碰到极老版本未登记导航键时降到插件分区卡也能管理
            popup = getattr(cc, "_settings_popup", None)
            cur = getattr(popup, "_current_tab", None)
            if cur and cur != tab_key and not (cur and str(cur).startswith("tab:")):
                pass  # LLMSettings 会在未知页正常忽略，不再乱切用户原有页面
            return True
    except Exception as e:  # noqa: BLE001
        logger.debug(f"[PromptEnhancer] 定位设置页异常，降级 plugins 分区: {e}")
    try:
        from app.widgets.cards.global_card_controller import get_global_card_controller

        cc = get_global_card_controller()
        if cc is not None:
            cc.open_settings("plugins")
            return True
    except Exception:
        pass
    notify_user("提示词工坊", "请手动打开 系统设置 → 左侧「提示词工坊」标签管理角度", "info")
    return False


# ═══════════════════════════════════════════════════════════════════
# 1. 一级设置独立页
# ═══════════════════════════════════════════════════════════════════


class WorkshopSettingsPage(QWidget):
    """管理角度分类与对应 System Prompt 的完整独立设置页（自动保存）。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._store = PluginConfigStore()
        self._data_dir = _get_app_data_dir()
        self._lib = AngleLibrary(self._store, backup_dir=self._data_dir)
        self._current_angle_id: Optional[str] = ""
        self._form_loaded_for: Optional[str] = None
        self._suppress = False
        self._dirty = False

        self._save_timer = QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.setInterval(380)
        self._save_timer.timeout.connect(self._flush_now)

        self._build_ui()
        self._refresh_categories()
        self._reload_left_list(select_id=None)

    # ── 构造布局 ──
    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 14, 20, 14)
        root.setSpacing(10)

        # 顶栏标题 + 全局动作
        top = QHBoxLayout()
        title_col = QVBoxLayout()
        title_col.setSpacing(3)
        title_col.addWidget(_label("提示词优化工坊 · 角度工坊管理", bold=True, size=18))
        self._sum_lbl = _label("管理内置与自定义优化角度", size=11)
        title_col.addWidget(self._sum_lbl)
        top.addLayout(title_col, 1)

        for label, fn, prim in (
            ("＋ 新建角度", lambda: self.create_new_angle(), True),
            ("导入 JSON", self._import_angles_dialog, False),
            ("导出 JSON", self._export_angles_dialog, False),
            ("从亿模亿样造角度", self._open_ymyy_create_dialog, False),
            ("恢复内置默认", self._confirm_restore_builtins, False),
        ):
            b = _make_btn(label, fn, primary=prim)
            b.setFixedHeight(32)
            top.addWidget(b)
        root.addLayout(top)

        # 全局参数条
        pref_row = QHBoxLayout()
        pref_row.setSpacing(8)
        pref_row.addWidget(_label("角度最多叠加数："))
        self._max_sel_cb = QComboBox()
        for n in (1, 2, 3, 4, 6, 8):
            _add_item(self._max_sel_cb, f"{n} 个", n)
        self._max_sel_cb.currentIndexChanged.connect(self._on_global_pref_changed)
        pref_row.addWidget(self._max_sel_cb)

        pref_row.addWidget(_label("   多选执行方式："))
        self._exec_mode_cb = QComboBox()
        _add_item(self._exec_mode_cb, "多选叠加（一次跑完最省）", "merge")
        _add_item(self._exec_mode_cb, "分步串行（A 改完 B 再润）", "serial")
        _add_item(self._exec_mode_cb, "平行试跑（多结果版对比）", "parallel")
        self._exec_mode_cb.currentIndexChanged.connect(self._on_global_pref_changed)
        pref_row.addWidget(self._exec_mode_cb)

        self._append_rules_chk = QCheckBox("追加「只输出提示词 / 禁代码围栏 / 保留文件胶囊」通用底线")
        self._append_rules_chk.stateChanged.connect(self._on_global_pref_changed)
        pref_row.addWidget(self._append_rules_chk)
        pref_row.addStretch(1)
        root.addLayout(pref_row)

        # 主体左右
        body = QHBoxLayout()
        body.setSpacing(14)

        # 左侧：分类 + 搜索 + 列表
        left = QWidget(self)
        left.setFixedWidth(295)
        ll = QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 0, 0)
        ll.setSpacing(6)

        cat_r = QHBoxLayout()
        self._cat_cb = QComboBox()
        self._cat_cb.currentIndexChanged.connect(self._reload_left_list)
        cat_r.addWidget(self._cat_cb, 1)
        self._btn_cat_mgr = _make_btn("分类管理", self._open_category_manager)
        self._btn_cat_mgr.setFixedHeight(28)
        cat_r.addWidget(self._btn_cat_mgr)
        ll.addLayout(cat_r)

        self._filter_edit = LineEdit()
        self._filter_edit.setPlaceholderText("筛选角度（名称 / 简介 / 提示词）…")
        self._filter_edit.textChanged.connect(lambda _t: self._reload_left_list())
        ll.addWidget(self._filter_edit)

        self._list = QListWidget()
        self._list.currentItemChanged.connect(self._on_item_changed)
        ll.addWidget(self._list, 1)

        tip = _label("提示：内置角度可改也可隐藏，切换「停用」立即从悬浮工坊隐藏；自定义角度可自行删除。", size=10)
        tip.setWordWrap(True)
        tip.setStyleSheet("opacity:0.65;")
        ll.addWidget(tip)
        body.addWidget(left, 0)

        # 右侧：单角度编辑表单
        right = QWidget(self)
        rl = QVBoxLayout(right)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.setSpacing(8)

        head_row = QHBoxLayout()
        self._h_title = _label("选择左侧一个角度开始编辑", bold=True, size=16)
        head_row.addWidget(self._h_title, 1)
        self._enabled_chk = SwitchCheckBox(self)
        self._enabled_chk.setText("工坊内可见（启用）")
        self._enabled_chk.stateChanged.connect(lambda _s: self._mark_dirty())
        head_row.addWidget(self._enabled_chk)

        self._default_chk = SwitchCheckBox(self)
        self._default_chk.setText("首次默认预选")
        self._default_chk.stateChanged.connect(lambda _s: self._mark_dirty())
        head_row.addWidget(self._default_chk)
        rl.addLayout(head_row)

        form_r1 = QHBoxLayout()
        form_r1.addWidget(_label("角度名称"))
        self._in_name = LineEdit()
        self._in_name.textChanged.connect(self._on_name_changed)
        form_r1.addWidget(self._in_name, 1)
        form_r1.addWidget(_label("所属分类"))
        self._in_cat = QComboBox()
        self._in_cat.currentIndexChanged.connect(lambda _i: self._mark_dirty())
        form_r1.addWidget(self._in_cat, 1)
        rl.addLayout(form_r1)

        rl.addWidget(_label("一句话方向简介（工坊列表里显示在第一行下方）"))
        self._in_tagline = LineEdit()
        self._in_tagline.textChanged.connect(lambda _t: self._mark_dirty())
        rl.addWidget(self._in_tagline)

        # System Prompt 大编辑区
        r_hdr = QHBoxLayout()
        self._prompt_title = _label("优化提示词（作为 System Prompt 发给模型）", bold=True)
        r_hdr.addWidget(self._prompt_title)
        r_hdr.addStretch(1)
        self._char_lbl = _label("0 字", size=11)
        r_hdr.addWidget(self._char_lbl)
        self._btn_copy_prompt = _make_btn("从剪贴板粘贴", self._paste_prompt_from_clipboard)
        self._btn_copy_prompt.setFixedHeight(26)
        r_hdr.addWidget(self._btn_copy_prompt)
        rl.addLayout(r_hdr)

        self._in_prompt = TextEdit()
        if hasattr(self._in_prompt, "setPlaceholderText"):
            self._in_prompt.setPlaceholderText("编写这条角度的改写指令。只写「怎么改提示词」的规范，不需要再写「只输出提示词正文」这类底线——它由上方通用底线自动控制。")
        self._in_prompt.textChanged.connect(self._on_prompt_changed)
        rl.addWidget(self._in_prompt, 1)

        src_row = QHBoxLayout()
        self._source_lbl = _label("灵感来源：", size=11)
        self._source_lbl.setWordWrap(True)
        src_row.addWidget(self._source_lbl, 1)
        self._source_btn = _make_btn("在亿模亿样查看原题 ↗", self._open_current_source)
        self._source_btn.setFixedHeight(27)
        src_row.addWidget(self._source_btn)
        rl.addLayout(src_row)

        # 行尾动作
        btn_row = QHBoxLayout()
        self._btn_delete = _make_btn("删除此角度", self._delete_current_angle)
        self._btn_duplicate = _btn_dup = _make_btn("复制为自定义角度", self._duplicate_current_angle)
        self._btn_reset_one = _make_btn("恢复此角度内置默认", self._restore_current_one)
        self._save_status = _label("✓ 自动保存已就绪", size=11)
        self._save_status.setStyleSheet("color:#16a34a; opacity:0.9;")
        for w in (self._btn_delete, self._btn_duplicate, self._btn_reset_one, self._save_status):
            btn_row.addWidget(w)
        btn_row.addStretch(1)
        rl.addLayout(btn_row)

        body.addWidget(right, 1)
        root.addLayout(body, 1)

        self._fill_global_prefs()

    # ── 回显与同步 ──
    def _fill_global_prefs(self) -> None:
        p = self._lib.prefs()
        for cb, target in ((self._max_sel_cb, int(p["max_selection"])), (self._exec_mode_cb, p["exec_mode"])):
            cb.blockSignals(True)
            for i in range(cb.count()):
                if cb.itemData(i) == target or (cb.itemData(i) is None and cb.itemText(i).startswith(str(target))):
                    cb.setCurrentIndex(i)
                    break
            cb.blockSignals(False)
        self._append_rules_chk.blockSignals(True)
        self._append_rules_chk.setChecked(bool(p["global_rules_enabled"]))
        self._append_rules_chk.blockSignals(False)

    def _on_global_pref_changed(self, *_a) -> None:
        ms = _cb_value(self._max_sel_cb, [1, 2, 3, 4, 6, 8]) or 3
        em = _cb_value(self._exec_mode_cb, ["merge", "serial", "parallel"]) or "merge"
        self._lib.update_prefs(max_selection=int(ms), exec_mode=str(em), global_rules_enabled=self._append_rules_chk.isChecked())
        self._save_status.setText("✓ 全局设置已保存")

    def _refresh_categories(self) -> None:
        cats = self._lib.categories()
        prev_filter = self._current_filter_cat()
        self._cat_cb.blockSignals(True)
        self._cat_cb.clear()
        _add_item(self._cat_cb, "全部分类", "all")
        for c in cats:
            _add_item(self._cat_cb, c["name"], c["id"])
        self._cat_cb.blockSignals(False)
        for i in range(self._cat_cb.count()):
            cid = str(self._cat_cb.itemData(i) or ("all" if i == 0 else ""))
            if cid == prev_filter:
                self._cat_cb.blockSignals(True)
                self._cat_cb.setCurrentIndex(i)
                self._cat_cb.blockSignals(False)
                break

        # 表单里的「所属分类」下拉
        self._in_cat.blockSignals(True)
        self._in_cat.clear()
        for c in cats:
            _add_item(self._in_cat, c["name"], c["id"])
        self._in_cat.blockSignals(False)

    def _current_filter_cat(self) -> str:
        d = self._cat_cb.itemData(self._cat_cb.currentIndex())
        if d is not None:
            return str(d)
        idx = self._cat_cb.currentIndex()
        if idx <= 0:
            return "all"
        cats = self._lib.categories()
        return cats[idx - 1]["id"] if 1 <= idx <= len(cats) else "all"

    def _filtered_items(self) -> List[Dict[str, Any]]:
        fcat = self._current_filter_cat()
        q = (self._filter_edit.text() if self._filter_edit else "").strip().lower()
        out = []
        for a in self._lib.all_angles(include_disabled=True):
            if fcat != "all" and a.get("category") != fcat:
                continue
            if q and q not in f"{a['name']} {a.get('tagline', '')} {a.get('prompt', '')}".lower():
                continue
            out.append(a)
        return out

    def _reload_left_list(self, *_args, select_id: Optional[str] = None) -> None:
        keep = self._current_angle_id if (select_id == "__keep__") else (select_id if select_id else self._current_angle_id)
        items = self._filtered_items()
        self._list.blockSignals(True)
        self._list.clear()
        target_row = -1
        for idx, a in enumerate(items):
            tag = "内置" if a.get("builtin") else "自定义"
            vis_mark = "●" if a.get("enabled", True) else "○"
            label = f"{vis_mark} {a['name']}   [{tag}]"
            it = QListWidgetItem(label)
            it.setData(Qt.UserRole, a["id"])
            self._list.addItem(it)
            if a["id"] == keep:
                target_row = idx
        self._list.blockSignals(False)
        if items:
            if target_row < 0:
                target_row = 0
            self._list.setCurrentRow(target_row)
            # currentItemChanged 被 blockSignals 拦掉了，所以手动加载
            first_id = str(self._list.item(target_row).data(Qt.UserRole))
            self._load_into_form(first_id)
        else:
            self._current_angle_id = None
            self._form_loaded_for = None
            self._h_title.setText("（没有匹配的角度）")
        enabled_n = sum(1 for a in self._lib.all_angles(True) if a.get("enabled"))
        custom_n = sum(1 for a in self._lib.all_angles(True) if not a.get("builtin"))
        self._sum_lbl.setText(f"角度总数 {len(self._lib.all_angles(True))} · 工坊启用 {enabled_n} · 自定义 {custom_n}（所有改动自动保存）")

    def _on_item_changed(self, current: Optional[QListWidgetItem], _prev=None) -> None:
        if current is None:
            return
        new_id = str(current.data(Qt.UserRole) or "")
        if new_id and new_id != self._form_loaded_for:
            self._flush_now()
            self._load_into_form(new_id)

    def _load_into_form(self, angle_id: str) -> None:
        a = self._lib.get_angle(angle_id)
        self._current_angle_id = angle_id
        self._form_loaded_for = angle_id
        self._dirty = False
        if not a:
            return
        self._suppress = True
        try:
            self._h_title.setText(a["name"])
            self._in_name.setText(a.get("name") or "")
            cid = str(a.get("category") or "custom")
            cat_idx = 0
            for i in range(self._in_cat.count()):
                if str(self._in_cat.itemData(i)) == cid:
                    cat_idx = i
                    break
            self._in_cat.setCurrentIndex(cat_idx)
            self._in_tagline.setText(str(a.get("tagline") or ""))
            self._enabled_chk.setChecked(bool(a.get("enabled", True)))
            self._default_chk.setChecked(bool(a.get("default_selected")))
            _set_text(self._in_prompt, a.get("prompt") or "")
            self._char_lbl.setText(f"{len(a.get('prompt') or '')} 字")

            src = a.get("source") or {}
            title = src.get("title") or ("自定义角度" if not a.get("builtin") else "内置角度")
            self._source_lbl.setText(f"灵感出处：{title}  ·  ID: {a['id']}")
            url = str(src.get("url") or "")

            is_b = bool(a.get("builtin"))
            self._btn_reset_one.setEnabled(is_b)
            self._btn_delete.setText("停用此内置角度" if is_b else "删除此自定义角度")
            self._btn_reset_one.setVisible(is_b)
            self._save_status.setText("✓ 当前内容（所有切行触发自动保存）")
            self._form_url = url
        finally:
            self._suppress = False

    def _mark_dirty(self) -> None:
        if self._suppress or not self._current_angle_id:
            return
        self._dirty = True
        self._save_status.setText("… 待保存（自动计时中）")
        self._save_timer.start()

    def _on_name_changed(self, text: str) -> None:
        if not self._suppress and text.strip():
            self._h_title.setText(text.strip())
        self._mark_dirty()

    def _on_prompt_changed(self) -> None:
        self._char_lbl.setText(f"{len(_read_text(self._in_prompt))} 字")
        self._mark_dirty()

    def _sync_in_cat_id(self) -> str:
        cats = self._lib.categories()
        idx = self._in_cat.currentIndex()
        d = self._in_cat.itemData(idx)
        if d is not None:
            return str(d)
        return cats[idx]["id"] if 0 <= idx < len(cats) else "custom"

    def _flush_now(self) -> None:
        if not self._current_angle_id:
            return
        name = self._in_name.text().strip()
        if not name:
            self._save_status.setStyleSheet("color:#dc2626; font-size:11px;")
            self._save_status.setText("⚠ 角度名称不能为空（未保存）")
            self._dirty = True
            return
        cat_id = self._sync_in_cat_id()
        # ComboBox itemData 曾若失配（如 SDK addItem icon 形参不同）做二次对齐：如果 cat_id 不在 lib categories 就按索引映射
        if cat_id not in {c["id"] for c in self._lib.categories()}:
            cats = self._lib.categories()
            idx = self._in_cat.currentIndex()
            if 0 <= idx < len(cats):
                cat_id = cats[idx]["id"]
        patch = {
            "name": name,
            "prompt": _read_text(self._in_prompt).strip(),
            "tagline": self._in_tagline.text().strip(),
            "category": cat_id,
            "enabled": bool(self._enabled_chk.isChecked()),
            "default_selected": bool(self._default_chk.isChecked()),
        }
        self._dirty = False
        ok = self._lib.update_angle(self._current_angle_id, patch)
        saved_id = self._current_angle_id
        self._save_status.setStyleSheet("color:#16a34a; font-size:11px;")
        self._save_status.setText("✓ 已自动保存" if ok else "✗ 保存失败（未写入配置）")
        # 更新左侧列表标签文字但保持当前选中行不跳
        row_idx = -1
        for i in range(self._list.count()):
            it = self._list.item(i)
            if str(it.data(Qt.UserRole)) == saved_id:
                it.setText(f"{'●' if patch['enabled'] else '○'} {name}   [{'内置' if self._lib.get_angle(saved_id).get('builtin') else '自定义'}]")
                row_idx = i
                break

    def _paste_prompt_from_clipboard(self) -> None:
        from PyQt5.QtWidgets import QApplication

        txt = QApplication.clipboard().text()
        if txt:
            _set_text(self._in_prompt, txt)

    # ── 写操作处理 ──
    def create_new_angle(self, preset: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
        self._flush_now()
        p = preset or {}
        # 让重名往后 ++ 序号好辨认
        existing_names = {a["name"] for a in self._lib.all_angles(True)}
        base_name = p.get("name") or "我的自定义角度"
        name = base_name
        seq = 1
        while name in existing_names:
            seq += 1
            name = f"{base_name} {seq}"
        cat = self._current_filter_cat()
        if cat == "all":
            cat = "custom"
        a = self._lib.create_angle(
            name=name,
            prompt=p.get("prompt") or "你是一个提示词精修专家。请把用户输入的粗略想法改写得更具体、更有约束边界：……（在这里写你的专属角度方法）",
            category=cat,
            tagline=p.get("tagline") or "我的专属优化方向",
            source={"title": p.get("source_title") or "我亲手写的专属角度", "url": p.get("source_url") or ""},
        )
        self._filter_edit.setText("")
        self._cat_cb.setCurrentIndex(0)
        self._reload_left_list(select_id=a["id"])
        return a

    def _delete_current_angle(self) -> None:
        a = self._lib.get_angle(self._current_angle_id or "")
        if not a:
            return
        self._dirty = False
        if a.get("builtin"):
            self._lib.update_angle(a["id"], {"enabled": False})
            self._reload_left_list(select_id=a["id"])
            return
        ret = QMessageBox.question(self, "删除自定义角度", f"确定永久删除自定义角度「{a['name']}」？此操作不会再出现在工坊里（可先用「导出 JSON」备份）。")
        if ret == QMessageBox.Yes:
            self._lib.delete_angle(a["id"])
            self._current_angle_id = None
            self._form_loaded_for = None
            self._reload_left_list(select_id=None)

    def _duplicate_current_angle(self) -> None:
        self._flush_now()
        a = self._lib.copy_angle(self._current_angle_id or "")
        if a:
            self._reload_left_list(select_id=a["id"])

    def _restore_current_one(self) -> None:
        self._dirty = False
        self._lib.reset_angle(self._current_angle_id or "")
        self._load_into_form(self._current_angle_id or "")

    def _confirm_restore_builtins(self) -> None:
        ans = QMessageBox.question(
            self,
            "恢复内置默认",
            "确定恢复内置 26 个角度与通用底线的初始内容？\n（你自己新建的角度不会被删；对内置改过的文字/停用会全部还原）",
        )
        if ans == QMessageBox.Yes:
            self._dirty = False
            self._lib.reset_all_builtin_defaults()
            self._reload_cat_combos_and_reload()

    def _reload_cat_combos_and_reload(self) -> None:
        self._fill_global_prefs()
        self._refresh_categories()
        self._reload_left_list(select_id=self._form_loaded_for)

    # ── 导入 / 导出 JSON ──
    def _export_angles_dialog(self) -> None:
        self._flush_now()
        path, _ = QFileDialog.getSaveFileName(self, "导出我的提示词工坊角度配置", "prompt-workshop-backup.json", "JSON (*.json)")
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8") as f:
                json.dump(self._lib.export_bundle(), f, ensure_ascii=False, indent=2)
            self._save_status.setText(f"✓ 已导出到 {path}")
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(self, "导出失败", str(e))

    def _import_angles_dialog(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "导入提示词工坊角度配置", "", "JSON (*.json)")
        if not path:
            return
        self._flush_now()
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(self, "读取失败", f"JSON 解析失败：{e}")
            return
        ok, msg = self._lib.import_bundle(data)
        if ok:
            self._reload_cat_combos_and_reload()
        QMessageBox.information(self, "导入结果", msg)

    # ── 亿模亿样造新角度对话框 ──
    def _open_ymyy_create_dialog(self) -> None:
        dlg = QDialog(self)
        dlg.setWindowTitle("从亿模亿样高分原题提炼一个专属优化角度")
        dlg.resize(860, 600)
        v = QVBoxLayout(dlg)
        v.addWidget(_label("挑一道你欣赏它写法颗粒度的高分原题，右下角可以一键「AI 提炼」抽象方法论，也可直接用离线提炼骨架保存后回来在编辑器里改。", size=11))

        src = QuestionSource(data_dir=self._data_dir, caps=self._caps_net_http())

        bar = QHBoxLayout()
        s_edit = LineEdit()
        s_edit.setPlaceholderText("搜索亿模亿样题库，如：雨夜 / 橘子 / 禁词 / 单文件 / 数学 / 钢琴…")
        bar.addWidget(s_edit, 1)
        s_cat = QComboBox()
        s_cat.addItem("全部类目")
        bar.addWidget(s_cat)
        refresh_b = _make_btn("联网刷新题库", lambda: src.ensure_loaded(force_refresh=True))
        bar.addWidget(refresh_b)
        v.addLayout(bar)

        mid = QHBoxLayout()
        ql = QListWidget(dlg)
        ql.setFixedWidth(285)
        mid.addWidget(ql)
        qr = QVBoxLayout()
        detail = TextEdit()
        detail.setReadOnly(True)
        name_l = LineEdit()
        tag_l = LineEdit()
        name_l.setPlaceholderText("给你的新角度起个名字，如：微缩剖面大师")
        tag_l.setPlaceholderText("一句话说明它改哪方面（如：专治场景太空、把空间层次与材质色比写厚）")
        qr.addWidget(_label("新角度名称 *"))
        qr.addWidget(name_l)
        qr.addWidget(_label("一句话方向简介"))
        qr.addWidget(tag_l)
        qr.addWidget(_label("选中的亿模亿样原题（只读参考，可对比灵感）"))
        qr.addWidget(detail, 1)
        mid.addLayout(qr, 1)
        v.addLayout(mid, 1)

        extract_hint = QPlainTextEdit(dlg)
        extract_hint.setMinimumHeight(120)
        extract_hint.setPlaceholderText("这里是要生成的「优化提示词（System 指令）」。点下方「用 AI 自动提炼」可全自动抽象总结；或直接用「本地骨架生成」然后微调保存。")
        v.addWidget(extract_hint)

        btns = QHBoxLayout()
        status_l = _label("", size=11)
        status_l.setWordWrap(True)
        v_listener: Dict[str, Any] = {"picked": None, "ai_busy": False}

        def refill_list():
            cur_cat = s_cat.currentText()
            out = src.search(s_edit.text(), "", limit=120)
            ql.clear()
            for q in out:
                it = QListWidgetItem(f"{q['title']}\n[{q['category']}] {len(q['prompt'])}字")
                it.setData(Qt.UserRole, q)
                ql.addItem(it)
            if ql.count() > 0 and ql.currentRow() < 0:
                ql.setCurrentRow(0)
            if src.count() > 0:
                status_l.setText(f"题库共 {src.count()} 题 · 显示前 {ql.count()} 条")

        def on_pick() -> None:
            it = ql.currentItem()
            q = it.data(Qt.UserRole) if it else None
            if isinstance(q, dict):
                v_listener["picked"] = q
                detail.setPlainText(q["prompt"])
                name_l.setText(_make_safe_name(f"{q['title']}式精深")[:28])
                tag_l.setText(_short_tag_for_cat(q.get("category") or ""))
                extract_hint.setPlainText(_local_grammar_extraction_prompt(q))

        def on_cats_ready():
            cur = s_cat.currentText()
            s_cat.blockSignals(True)
            s_cat.clear()
            s_cat.addItem("全部类目")
            for c in src.categories():
                s_cat.addItem(c)
            idx = s_cat.findText(cur)
            s_cat.setCurrentIndex(max(0, idx))
            s_cat.blockSignals(False)
            refill_list()

        ql.currentItemChanged.connect(lambda *_: on_pick())
        s_edit.textChanged.connect(lambda _: refill_list())
        s_cat.currentIndexChanged.connect(lambda _: _apply_cat_filter(s_cat, ql))
        src.result_ready.connect(lambda _ok, _msg: on_cats_ready())
        src.ensure_loaded(force_refresh=False)

        def _apply_cat_filter(cb, list_w):
            refresh_b.setEnabled(True)
            cat = cb.currentText()
            out = source_search_with_cat(src, s_edit.text(), cat)
            list_w.clear()
            for q in out:
                it = QListWidgetItem(f"{q['title']}\n[{q['category']}] {len(q['prompt'])}字")
                it.setData(Qt.UserRole, q)
                list_w.addItem(it)
            if list_w.count() > 0 and list_w.currentRow() < 0:
                list_w.setCurrentRow(0)

        btns.addWidget(status_l, 1)
        span_note = _make_btn("本地骨架生成（免 LLM 秒出）", lambda: extract_hint.setPlainText(_local_grammar_extraction_prompt(v_listener["picked"])) if v_listener["picked"] else None)
        ai_gen_btn = _make_btn("用 AI 自动提炼为可迁移角度", lambda: run_ai_extract(s_edit, v_listener, extract_hint, ai_gen_btn, status_l, self))
        cancel_btn = _make_btn("取消", dlg.reject)

        created_new: Dict[str, Any] = {"angle_id": None}

        def do_save():
            pr = extract_hint.toPlainText().strip()
            nm = name_l.text().strip()
            if not nm or not pr:
                QMessageBox.warning(dlg, "信息未完成", "角度名称与优化提示词都不能为空。")
                return
            q = v_listener.get("picked") or {}
            self._flush_now()
            a = self._lib.create_angle(
                name=nm,
                prompt=pr,
                category="custom",
                tagline=tag_l.text().strip() or "从亿模亿样高分题提炼",
                source={"title": f"亿模亿样《{q.get('title', '精选原题')}》", "url": q.get("url", "")},
            )
            created_new["angle_id"] = a["id"]
            dlg.accept()

        save_btn = _make_btn("保存为新角度", do_save, primary=True)
        for b in (span_note, ai_gen_btn, save_btn, cancel_btn):
            b.setFixedHeight(32)
            btns.addWidget(b)
        v.addLayout(btns)

        if dlg.exec_() == QDialog.Accepted and created_new["angle_id"]:
            self._refresh_left_after_external(created_new["angle_id"])
        else:
            # 即使没按确定，若新角度意外写入也自动刷新（幂等）
            self._refresh_left_after_external(None)

    def _refresh_left_after_external(self, keep_id: Optional[str]) -> None:
        self._dirty = False
        self._form_loaded_for = None
        self._reload_cat_combos_and_reload()
        if keep_id:
            for i in range(self._list.count()):
                if str(self._list.item(i).data(Qt.UserRole)) == keep_id:
                    self._list.blockSignals(True)
                    self._list.setCurrentRow(i)
                    self._list.blockSignals(False)
                    self._load_into_form(keep_id)
                    break

    def _caps_net_http(self):
        try:
            from app.plugins.sdk import caps_for

            fn = caps_for("net.http", plugin=PLUGIN_NAME, surface="ui")
            return fn
        except Exception:
            return None

    def _open_current_source(self) -> None:
        url = getattr(self, "_form_url", "")
        if url:
            QDesktopServices.openUrl(QUrl(url))

    def _open_category_manager(self) -> None:
        dlg = QDialog(self)
        dlg.setWindowTitle("角度分类管理（新增分类、修改名称）")
        dlg.resize(420, 420)
        v = QVBoxLayout(dlg)
        lst = QListWidget()
        for c in self._lib.categories():
            it = QListWidgetItem(f"{c['name']}   [{ '内置' if c.get('builtin') else '自定义'} ]")
            it.setData(Qt.UserRole, c["id"])
            lst.addItem(it)
        v.addWidget(lst)
        row = QHBoxLayout()
        le = QLineEdit()
        le.setPlaceholderText("输入新分类名，或选中上方分类后在此重命名")
        row.addWidget(le, 1)
        b_add = QPushButton("新建")
        b_ren = QPushButton("重命名选中")
        row.addWidget(b_add)
        row.addWidget(b_ren)
        v.addLayout(row)
        ok_b = _make_btn("完成并关闭", dlg.accept, primary=True)
        v.addWidget(ok_b)

        def on_sel():
            cur = lst.currentItem()
            if cur is not None:
                cid = str(cur.data(Qt.UserRole))
                c_obj = next((x for x in self._lib.categories() if x["id"] == cid), None)
                le.setText(c_obj["name"] if c_obj else cur.text())

        lst.currentRowChanged.connect(on_sel)

        def add_c():
            t = le.text().strip()
            if t:
                self._lib.create_category(t)
                # 重填 left list 里的 data 使其 currentItem 不糊
                lst.clear()
                for c in self._lib.categories():
                    it = QListWidgetItem(f"{c['name']}   [{ '内置' if c.get('builtin') else '自定义'} ]")
                    it.setData(Qt.UserRole, c["id"])
                    lst.addItem(it)
                le.clear()
                self._refresh_categoriesAndKeepForms()

        def ren_c():
            cur = lst.currentItem()
            t = le.text().strip()
            if cur and t:
                cid = str(cur.data(Qt.UserRole))
                self._lib.update_category(cid, t)
                for i in range(lst.count()):
                    if str(lst.item(i).data(Qt.UserRole)) == cid:
                        lst.item(i).setText(f"{t}   [" + ("内置" if next((x for x in self._lib.categories() if x['id'] == cid), {}).get("builtin") else "自定义") + "]")
                self._refresh_categoriesAndKeepForms()

        b_add.clicked.connect(add_c)
        b_ren.clicked.connect(ren_c)
        dlg.exec_()

    def _refresh_categoriesAndKeepForms(self) -> None:
        cur_cat = self._current_filter_cat()
        keep_form_cat = self._in_cat.currentText()
        self._filter_keep_id = keep_form_cat
        self._refresh_categories()
        # 保留右侧分类下拉当前已选
        for i in range(self._in_cat.count()):
            if self._in_cat.itemText(i) == keep_form_cat:
                self._in_cat.setCurrentIndex(i)
                break
        for i in range(self._cat_cb.count()):
            if self._current_filter_cat() and str(self._cat_cb.itemData(i) or "") == cur_cat:
                self._cat_cb.setCurrentIndex(i)
                break
        self._reload_left_list()

    def close(self) -> bool:
        self._flush_now()
        return super().close()

    def hideEvent(self, event):
        self._save_timer.stop()
        self._flush_now()
        super().hideEvent(event)


class SwitchCheckBox(QCheckBox):
    """无外部依赖的标准 QCheckBox 包装，名字提醒是开关含义。"""

    pass


def _get_app_data_dir() -> str:
    import os

    try:
        from app.utils.app_paths import get_app_data_dir

        return str(get_app_data_dir())
    except Exception:
        return os.path.expanduser("~/.drifox")


def _make_safe_name(name: str) -> str:
    for ch in "\r\n\t/\\\"'":
        name = name.replace(ch, "")
    return name.strip()


def _short_tag_for_cat(cat: str) -> str:
    mapping = {
        "建模": "借鉴高分建模题的立体空间秩序与可感材质细节",
        "静态网页": "借鉴高分网页题的视觉语言、版面节奏与可读闭环",
        "游戏": "借鉴高分游戏题的机制取舍与氛围节奏",
        "文学": "借鉴高分文学题的留白克制与文字张力",
        "推理": "借鉴高分推理题的严密推导与证据自证",
        "音乐": "借鉴高分音乐题的编曲颗粒度与听觉张力",
    }
    return mapping.get(cat, "借鉴高分原题的写法颗粒度与方法配方")


def _local_grammar_extraction_prompt(q: Dict) -> str:
    title = q.get("title", "高分原题")
    cat = q.get("category", "创作")
    interior = (q.get("prompt") or "")[:1500]
    return (
        f"你是{cat}领域的提示词架构师，改动思路借鉴了在实测中拿下高评价的原题《{title}》的写法骨干：\n"
        "请把用户输入的粗略想法扩写成一份高颗粒度、强约束、能直接交付给模型执行的专业提示词。要求：\n"
        "1. 先提炼用户真正的核心目标与审美/功能倾向，画出清晰的主次层次，不堆砌无关的枯燥目录标题；\n"
        "2. 针对用户主题补全具体的‘细节颗粒度’：具体构件清单与数量关系、空间或段落的布局秩序、材质/色彩/情绪/节奏的具体指标，把空泛形容词变成可检查的标准；\n"
        "3. 写出一组针对本领域的「不要什么」硬负面约束（禁止平庸套路、偷懒手法、廉价装饰），同时给用户提供明确亮点的正例启发；\n"
        "4. 严格保留用户给出的专有名词、品牌、数字和所有硬性条款；\n\n"
        f"参考下方示范的写法密度与拆解手法（只学方法和颗粒度，严禁照套里面的具体名称与场景）：\n"
        f"—— 示范母本《{title}》 ——\n"
        + interior
    )


def _make_offline_angle_prompt(q: Dict[str, Any]) -> str:
    return _local_grammar_extraction_prompt(q)


def source_search_with_cat(src: QuestionSource, query: str, category: str) -> List[Dict[str, Any]]:
    return src.search(query or "", "" if category in ("全部类目", "全部分类") else category, limit=120)



class _AiExtractBridge(QObject):
    done = pyqtSignal(str, str)


def run_ai_extract(s_edit: Any, listener: Dict[str, Any], out_box: Any, btn: Any, status_l: Any, owner_widget: QWidget) -> None:
    q = listener.get("picked")
    if not listener["picked"]:
        window = owner_widget or out_box
        QMessageBox.information(window, "请先选一道题", "请先在左侧列表里点选一道亿模亿样原题。")
        return
    if listener["ai_busy"]:
        return

    lib_parent = owner_widget
    caps_fn = getattr(lib_parent, "_caps", None)
    provider = PluginConfigStore().get(PLUGIN_NAME, "enhance_provider")
    cfg = None
    try:
        from app.plugins.sdk import caps_for

        resolve = caps_for("model.config_for", plugin=PLUGIN_NAME, surface="ui")
        cur = caps_for("model.config", plugin=PLUGIN_NAME, surface="ui")
        if provider and callable(resolve):
            cfg = resolve(str(provider))
        if not cfg and callable(cur):
            cfg = cur()
    except Exception:
        pass
    if not isinstance(cfg, dict) or not cfg:
        QMessageBox.warning(owner_widget, "取不到模型", "请先在系统设置里配置你的当前模型或下方增强模型，再使用 AI 自动提炼。")
        return

    listener["ai_busy"] = True
    btn.setEnabled(False)
    status_l.setText("AI 正在读题并抽象提炼方法论，稍等…")

    system_prompt = (
        "你的任务是把一道「给具体场景出题的提示词」提炼为「把用户任意同类粗略想法改写为同水平高颗粒度提示词的元指令（System Prompt）」。\n"
        "要求：\n"
        "1. 深读原题，提炼它的超棒方法论（构图/容量/结构与颗粒度规则、正例与负面清单、硬限制表达密度、放权与边界比例、镜头或叙事节奏等）；\n"
        "2. 你不能只写一句‘照搬原题’，而是抽取出 5～8 条清晰的可执行改写规则，让模型面对千差万别的类似主题都能写出像原题那样丰满详实的提示词；\n"
        "3. 不要写‘参考下面给的原题’——最终产出的系统提示词必须完全独立自足，以后单独使用，不需要把原题附在后面；\n"
        "4. 只输出提炼后的改写指令全文，不带开场白或代码围栏。"
    )

    bridge = _AiExtractBridge(out_box)
    owner_widget.__dict__["_ai_bridge"] = bridge

    def on_done(text_v: str, err_v: str) -> None:
        listener["ai_busy"] = False
        btn.setEnabled(True)
        if err_v:
            status_l.setText(f"AI 提炼报错：{err_v} · 已保留本地骨架版供你直接保存使用")
        else:
            out_box.setPlainText(text_v)
            status_l.setText("✓ AI 已提炼为独立可迁移的改写指令，可直接保存（回主列表后可继续编辑）")

    bridge.done.connect(on_done)

    model_cfg = build_enhance_model_config(cfg)

    def run_it():
        import threading

        create_fn = None
        try:
            from app.plugins.sdk import caps_for

            create_fn = caps_for("engine.session", plugin=PLUGIN_NAME, surface="ui")
        except Exception:
            pass
        if not callable(create_fn):
            bridge.done.emit("", "宿主未提供 engine.session 能力")
            return
        try:
            sess = create_fn(PLUGIN_NAME, model_config_override=model_cfg, hook_policy_id="none")
        except Exception as e:
            bridge.done.emit("", f"创建引擎会话失败：{e}")
            return
        try:
            res = sess.turn(system=system_prompt, user=str(q["prompt"])[:12000], tools=[], timeout=90.0)
            if getattr(res, "error", None):
                bridge.done.emit("", str(res.error))
            elif getattr(res, "cancelled", False):
                bridge.done.emit("", "已取消")
            else:
                txt = clean_model_output(getattr(res, "text", "") or "")
                bridge.done.emit(txt, "" if txt.strip() else "")
        except Exception as e:  # noqa: BLE001
            bridge.done.emit("", f"{type(e).__name__}: {e}")
        finally:
            try:
                sess.cleanup()
            except Exception:
                pass

    import threading

    threading.Thread(target=run_it, daemon=True).start()

    s_edit.textChanged.connect(lambda _t: None)  # keep s_edit referenced for callback lifetime


# ═══════════════════════════════════════════════════════════════════
# 2. 紧凑折叠配置卡（覆盖 E1 自动卡 prompt-enhancer-config）
# ═══════════════════════════════════════════════════════════════════

_ExpandBase = ExpandSettingCard if ExpandSettingCard is not None else QWidget


def _provider_choices() -> List[tuple]:
    out = []
    try:
        from app.plugins.sdk import caps_for

        fn = caps_for("provider.list", plugin=PLUGIN_NAME, surface="ui")
        if callable(fn):
            for p in fn() or []:
                if isinstance(p, dict) and p.get("id"):
                    pid = str(p["id"])
                    label = str(p.get("display_name") or pid)
                    if p.get("is_current"):
                        label = f"{pid}（当前）" if not label.startswith(pid) else f"{label}"
                    out.append((label, pid))
    except Exception:
        pass
    return out


def _model_choices(pid: str) -> List[tuple]:
    out = []
    if not pid:
        return out
    try:
        from app.plugins.sdk import caps_for

        fn = caps_for("model.enumerate", plugin=PLUGIN_NAME, surface="ui")
        if callable(fn):
            for m in fn(pid) or []:
                if isinstance(m, dict) and m.get("name"):
                    out.append((str(m["name"]), str(m["name"])))
    except Exception:
        pass
    return out


class CustomizeModelCard(_ExpandBase):
    """插件分区里的精简配置卡：模型/服务商选择 + 工坊入口，角度编辑引导到一级大页。"""

    def __init__(self, parent=None):
        # 生产/测试环境签名统一优先按 ExpandSettingCard(icon, title, content, parent) 走，
        # 若宿主临时接口顺序不符或仅回退基类则安全按 QWidget(parent) 构造，绝不硬比较 isinstance（viewLayout 是实例属性）。
        icon_obj = None
        _exp_arg2, _exp_arg3 = None, None
        try:
            import inspect as _inspect
            sig = _inspect.signature(_ExpandBase.__init__)
            params = list(sig.parameters.keys())
            _needs_len = len([p for p in params if p not in ("self", "args", "kwargs") and sig.parameters[p].default is _inspect.Parameter.empty])
        except Exception:
            _needs_len = 3
        if _needs_len >= 4 or ("title" in (locals().get("params") or [])):
            try:
                from app.plugins.sdk import AppIcon as _AI

                icon_obj = _AI.EDIT
            except Exception:
                icon_obj = None
            try:
                super().__init__(icon_obj, "提示词优化工坊", "角度优选与模型设置，点下方进入完整管理页", parent)
            except TypeError:
                super().__init__(parent)
        else:
            super().__init__(parent)
        if not hasattr(self, "viewLayout"):
            self.view = self
            self.viewLayout = QVBoxLayout(self)

        self.viewLayout.setContentsMargins(16, 10, 16, 10)
        self.viewLayout.setSpacing(8)
        self._echo_block = False

        # 模型双层下拉
        mp_row = QHBoxLayout()
        mp_row.addWidget(_label("增强模型：", bold=True))
        self._prov_cb = QComboBox()
        self._model_cb = QComboBox()
        self._prov_cb.currentIndexChanged.connect(self._on_prov_change)
        self._model_cb.currentIndexChanged.connect(self._on_model_change)
        mp_row.addWidget(self._prov_cb, 1)
        mp_row.addWidget(self._model_cb, 1)
        self.viewLayout.addLayout(mp_row)

        summary = _label(
            "点击输入框下方「✦ 优化提示词」即可弹出提示词工坊悬浮卡（单击不再直接刷屏追加，而是给你选角度）。\n"
            "内置 26 个从亿模亿样高分题库提炼的角度（模型定调、反俗套锚定、禁词留白、交底验证等），支持多选组合与一键对照。",
            size=11,
        )
        summary.setWordWrap(True)
        summary.setStyleSheet("opacity:0.8;")
        self.viewLayout.addWidget(summary)

        btn_r = QHBoxLayout()
        b1 = _make_btn("管理全部角度与提示词 ›", self._open_tab_page, primary=True)
        b2 = _make_btn("立即打开悬浮工坊", self._open_suspended_workshop)
        for b in (b1, b2):
            btn_r.addWidget(b)
        btn_r.addStretch(1)
        self.viewLayout.addLayout(btn_r)

        self._echo_values()

    def _store(self) -> PluginConfigStore:
        return PluginConfigStore()

    def _echo_values(self) -> None:
        self._echo_block = True
        try:
            self._prov_cb.clear()
            _add_item(self._prov_cb, "跟随当前会话（推荐）", "")
            for label, pid in _provider_choices():
                _add_item(self._prov_cb, label, pid)
            stored_p = str(self._store().get(PLUGIN_NAME, "enhance_provider") or "")
            chosen_idx = 0
            for i in range(self._prov_cb.count()):
                if str(self._prov_cb.itemData(i) or "") == stored_p:
                    chosen_idx = i
                    break
            self._prov_cb.setCurrentIndex(chosen_idx)
            pid = stored_p if chosen_idx > 0 else ""
            self._fill_models(pid)
        finally:
            self._echo_block = False

    def _fill_models(self, pid: str) -> None:
        self._model_cb.blockSignals(True)
        self._model_cb.clear()
        stored_m = str(self._store().get(PLUGIN_NAME, "enhance_model") or "")
        if ":" in stored_m:
            stored_m = stored_m.split(":", 1)[1]
        if not pid:
            self._model_cb.addItem("沿用当前窗口模型")
            self._model_cb.setEnabled(False)
            self._model_cb.blockSignals(False)
            return
        self._model_cb.setEnabled(True)
        chosen = 0
        for i, (label, name) in enumerate(_model_choices(pid)):
            _add_item(self._model_cb, label, name)
            if name == stored_m:
                chosen = i
        if stored_m and chosen == 0 and self._model_cb.count() > 0:
            # 如果 stored_m 不在列表里，保持补上
            found_exact = any(self._model_cb.itemData(i) == stored_m for i in range(self._model_cb.count()))
            if not found_exact:
                _add_item(self._model_cb, stored_m, stored_m)
                chosen = self._model_cb.count() - 1
        self._model_cb.setCurrentIndex(chosen)
        self._model_cb.blockSignals(False)

    def _on_prov_change(self, idx: int) -> None:
        if self._echo_block:
            return
        pid = str(self._prov_cb.itemData(idx) or "") if idx else ""
        self._store().set_values(PLUGIN_NAME, {"enhance_provider": pid, "enhance_model": ""})
        self._fill_models(pid)

    def _on_model_change(self, idx: int) -> None:
        if self._echo_block or self._prov_cb.currentIndex() <= 0:
            return
        val = str(self._model_cb.itemData(idx) or "")
        self._store().set_values(PLUGIN_NAME, {"enhance_model": val})

    def _open_tab_page(self) -> None:
        open_workshop_settings_tab()

    def _open_suspended_workshop(self) -> None:
        try:
            from app.plugins.registries.ui_plugin_registry import UIPluginRegistry

            reg = UIPluginRegistry.get_instance()
            reg.reveal_floating_card("prompt-enhancer-workshop")
            notify_user("提示词工坊", "已在输入框上方展开提示词优化工坊悬浮卡", "info")
        except Exception as e:  # noqa: BLE001
            notify_user("提示词工坊打开失败", str(e), "warning")
