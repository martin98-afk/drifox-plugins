# -*- coding: utf-8 -*-
"""bili-scroll 自绘设置卡（priority>0，完整覆盖 E1 自动卡）。

为什么要自绘：
- 「值班模型」需要按用户实际配置的服务商/模型动态出下拉项，config_schema 的
  select 是静态 JSON，只能让用户手拼「服务商:模型名」；
- 账号登录要按钮 + 后台轮询扫码结果 + 在线校验 cookie 是否仍有效；
- 自动卡把 12 个字段平铺，长标签被截断、没有分组，读起来很乱。

布局口径遵循 docs/settings-card.md：分组卡片 + 「label 最小宽 120 + 控件撑满」，
不适用字段整行置灰（不隐藏）。保存策略同自动卡：改动即时落盘。
"""
from __future__ import annotations

import json
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from loguru import logger

try:
    from PyQt5.QtCore import QThread, Qt, QTimer
    from PyQt5.QtWidgets import QFrame, QHBoxLayout, QLabel, QScrollArea, QVBoxLayout, QWidget
    from drifox_zero.sdk import (
        BodyLabel,
        CaptionLabel,
        ComboBox,
        AppIcon,
        LineEdit,
        PrimaryPushButton,
        PushButton,
        SpinBox,
        SwitchButton,
        TextEdit,
        ToolButton,
        isDarkTheme,
        on_theme_changed,
    )

    _UI_AVAILABLE = True
except Exception:  # noqa: BLE001 — headless 环境不阻断插件加载
    _UI_AVAILABLE = False
    QWidget = object  # type: ignore

PLUGIN_NAME = "bili-scroll"
_LABEL_MIN_WIDTH = 120
_NAV_URL = "https://api.bilibili.com/x/web-interface/nav"
_UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/122.0 Safari/537.36"
)
_REPORT_MODES = [("full", "完整：标题 / UP 主 / 为什么值得"), ("thin", "精简：只列标题与链接"), ("none", "只判重，不写日报")]
_DELIVERIES = [("comment", "只发公开评论"), ("dm_only", "只发私信"), ("both", "公开评论 + 私信")]


# ── 配置读写 ────────────────────────────────────────────
def _load_all() -> Dict[str, Any]:
    try:
        from drifox_zero.sdk import caps_for

        return caps_for("plugin.config.read", plugin=PLUGIN_NAME, surface="ui")() or {}
    except Exception:  # noqa: BLE001 — 读失败按默认值
        return {}


def _save(values: Dict[str, Any]) -> None:
    try:
        from drifox_zero.sdk import caps_for

        save = caps_for("plugin.config.write", plugin=PLUGIN_NAME, surface="ui")
        if not save or not save(values):
            raise RuntimeError("未能写入插件配置")
    except Exception as e:  # noqa: BLE001 — 写失败不崩设置页
        logger.warning(f"[bili-scroll] 保存配置失败: {e}")


# ── 凭证与在线校验 ──────────────────────────────────────
def credential_path() -> Optional[Path]:
    try:
        from biliscroll_core.bili_impl import _cred_path

        return Path(_cred_path())
    except Exception:  # noqa: BLE001 — 回退规范路径
        try:
            from biliscroll_core.paths import plugin_data_root

            root = plugin_data_root()
            return (Path(root) / "bili_credential.json") if root else None
        except Exception:
            return None


def read_credential() -> Dict[str, Any]:
    path = credential_path()
    if not path or not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:  # noqa: BLE001 — 损坏按无凭证
        return {}


def check_online(cred: Dict[str, Any]) -> Tuple[bool, str]:
    """请求导航接口判断 cookie 是否仍有效。返回 (是否有效, 展示文案)。"""
    sessdata = str(cred.get("sessdata") or "").strip()
    if not sessdata:
        return False, "未登录：点右侧按钮扫码"
    request = urllib.request.Request(
        _NAV_URL,
        headers={
            "Cookie": f"SESSDATA={sessdata}",
            "User-Agent": _UA,
            "Referer": "https://www.bilibili.com/",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=8) as resp:  # noqa: S310 — 固定 https 域名
            payload = json.loads(resp.read().decode("utf-8", "replace"))
    except Exception as e:  # noqa: BLE001 — 网络失败与未登录分开表述
        return False, f"无法校验（网络问题：{type(e).__name__}）"
    data = payload.get("data") or {}
    if payload.get("code") == 0 and data.get("isLogin"):
        name = str(data.get("uname") or "").strip() or "已登录"
        return True, f"已登录：{name}（UID {data.get('mid', '?')}）"
    return False, "凭证已失效，请重新扫码登录"


def _login_once() -> str:
    from .mcp_handler import mcp_handle

    result = mcp_handle({"name": "bili_login", "arguments": {}}, show_login=False)
    text = str(result.get("text") or "")
    if result.get("isError"):
        raise RuntimeError(text or "生成二维码失败")
    return text


def _login_check() -> Tuple[bool, str]:
    from .mcp_handler import mcp_handle

    result = mcp_handle({"name": "bili_login_check", "arguments": {}}, show_login=False)
    text = str(result.get("text") or "")
    if result.get("isError"):
        raise RuntimeError(text or "检查登录状态失败")
    status = json.loads(text).get("status")
    return status in ("done", "success", "logged_in", "already_logged_in"), status


def _left(widget: QWidget, parent: QWidget) -> QWidget:
    """定宽控件包一层，保证贴左而不是被 stretch 推到行尾。"""
    box = QWidget(parent)
    line = QHBoxLayout(box)
    line.setContentsMargins(0, 0, 0, 0)
    line.setSpacing(8)
    line.addWidget(widget, 0, Qt.AlignLeft)
    line.addStretch(1)
    return box


def _row(label: str, widget: QWidget, parent: QWidget, hint: str = "") -> QWidget:
    """一行：label 最小宽 + 控件撑满 + 可选说明。"""
    row = QWidget(parent)
    outer = QVBoxLayout(row)
    outer.setContentsMargins(0, 6, 0, 6)
    outer.setSpacing(4)
    line = QHBoxLayout()
    line.setSpacing(12)
    text = BodyLabel(label, row)
    text.setMinimumWidth(_LABEL_MIN_WIDTH)
    line.addWidget(text, 0, Qt.AlignVCenter)
    line.addWidget(widget, 1)
    outer.addLayout(line)
    if hint:
        tip = CaptionLabel(hint, row)
        tip.setWordWrap(True)
        tip.setContentsMargins(_LABEL_MIN_WIDTH + 12, 0, 0, 0)
        outer.addWidget(tip)
    return row


def _group(title: str, parent: QWidget) -> Tuple[QFrame, QVBoxLayout]:
    """分组容器：标题 + 细边框卡片，内部可放任意行控件。

    不用 SettingCardGroup：它只接受 SettingCard 子类（普通行控件无高度语义），
    且稳定可用的写入接口是 addSettingCard，没有 viewLayout。
    """
    frame = QFrame(parent)
    frame.setObjectName("biliSettingsGroup")
    frame.setAttribute(Qt.WA_StyledBackground, True)
    outer = QVBoxLayout(frame)
    outer.setContentsMargins(16, 12, 16, 14)
    outer.setSpacing(2)
    head = BodyLabel(title, frame)
    head.setStyleSheet("font-size: 14px; font-weight: 650;")
    outer.addWidget(head)
    outer.addSpacing(2)
    return frame, outer


# ── 卡片 ────────────────────────────────────────────────
class BiliSettingsCard(QWidget):
    """设置 → 插件 → B站日报：账号、模型、筛选、自动化、评论。"""

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._thread: Optional[QThread] = None
        self._pending_callback = None
        self._poll_timer: Optional[QTimer] = None
        self._poll_left = 0
        self._polling = False
        self._cfg = _load_all()
        self._setup_ui()
        self._apply_theme()
        on_theme_changed(self._apply_theme)
        self._fill_account()
        self._fill_models()

    def _apply_theme(self):
        dark = isDarkTheme()
        surface = "#24252b" if dark else "#ffffff"
        text = "#eff1f7" if dark else "#252834"
        border = "#3e414d" if dark else "#e2e4ec"
        self.setStyleSheet(
            "QFrame#biliSettingsGroup {"
            f" background: {surface}; border: 1px solid {border}; border-radius: 12px; }}"
            f"QFrame#biliSettingsGroup QLabel:enabled {{ color: {text}; }}"
        )
        self._status_lb.setStyleSheet("")

    # ── 组装 ────────────────────────────────────────────
    def _setup_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 8, 0, 8)
        root.setSpacing(14)

        # 账号
        account, account_layout = _group("账号", self)
        self._status_lb = CaptionLabel("正在检查登录状态…", self)
        self._status_lb.setWordWrap(True)
        self._status_lb.setTextFormat(Qt.PlainText)
        self._login_btn = PrimaryPushButton("扫码登录", self)
        self._login_btn.setFixedWidth(120)
        self._login_btn.clicked.connect(self.start_login)
        self._refresh_btn = ToolButton(AppIcon.SYNC, self)
        self._refresh_btn.setToolTip("重新校验登录有效性")
        self._refresh_btn.clicked.connect(self.refresh_status)
        status_box = QWidget(self)
        status_line = QHBoxLayout(status_box)
        status_line.setContentsMargins(0, 0, 0, 0)
        status_line.setSpacing(8)
        status_line.addWidget(self._status_lb, 1)
        status_line.addWidget(self._refresh_btn, 0)
        status_line.addWidget(self._login_btn, 0)
        account_layout.addWidget(_row("登录状态", status_box, self))
        self._login_preview = QLabel(account)
        self._login_preview.setAccessibleName("B站登录二维码")
        self._login_preview.setAlignment(Qt.AlignCenter)
        self._login_preview.setStyleSheet("background: white; padding: 8px; border-radius: 8px;")
        self._login_preview.hide()
        account_layout.addWidget(self._login_preview, 0, Qt.AlignHCenter)
        self._account_group = account
        root.addWidget(account)

        # 值班模型（服务商 + 模型两级联动，跟随只在服务商层）
        model_group, model_layout = _group("值班模型", self)
        self._model_provider_combo = ComboBox(self)
        self._model_provider_combo.currentIndexChanged.connect(self._on_model_provider_changed)
        model_layout.addWidget(_row(
            "使用服务商", self._model_provider_combo, self,
            "选「跟随当前会话」表示沿用当前会话模型；其余为已配置的服务商",
        ))
        self._model_combo = ComboBox(self)
        self._model_combo.setPlaceholderText("选择具体模型")
        self._model_combo.currentIndexChanged.connect(self._on_model_changed)
        refresh_models = PushButton("刷新列表", self)
        refresh_models.setFixedWidth(96)
        refresh_models.clicked.connect(self._fill_models)
        model_box = QWidget(self)
        model_line = QHBoxLayout(model_box)
        model_line.setContentsMargins(0, 0, 0, 0)
        model_line.setSpacing(8)
        model_line.addWidget(self._model_combo, 1)
        model_line.addWidget(refresh_models, 0)
        model_layout.addWidget(
            _row(
                "使用模型",
                model_box,
                self,
                "只列所选服务商的具体模型；跟随态下不可用",
            )
        )
        root.addWidget(model_group)

        # 内容筛选
        pick_group, pick_layout = _group("内容筛选", self)
        self._keywords = TextEdit(self)
        self._keywords.setMinimumHeight(88)
        self._keywords.setPlaceholderText("一行一个关键词；留空则刷账号首页推荐流")
        self._keywords.textChanged.connect(lambda: self._debounce("keywords", self._keywords.toPlainText()))
        pick_layout.addWidget(_row("关注关键词", self._keywords, self))
        self._quota = SpinBox(self)
        self._quota.setRange(0, 50)
        self._quota.setSuffix(" 条 / 天")
        self._quota.valueChanged.connect(lambda v: _save({"daily_quota": int(v)}))
        pick_layout.addWidget(_row("每天最多挑几条", self._quota, self, "0 表示只在手动点「跑一轮」时才挑"))
        self._report_mode = ComboBox(self)
        for value, label in _REPORT_MODES:
            self._report_mode.addItem(label, userData=value)
        self._report_mode.currentIndexChanged.connect(
            lambda _i: _save({"report_mode": self._report_mode.currentData()})
        )
        pick_layout.addWidget(_row("日报详细程度", self._report_mode, self))
        root.addWidget(pick_group)

        # 自动运行
        auto_group, auto_layout = _group("自动运行", self)
        self._peak_noon = SwitchButton(self)
        self._peak_noon.setOnText("开")
        self._peak_noon.setOffText("关")
        self._peak_noon.checkedChanged.connect(lambda v: _save({"peak_noon": bool(v)}))
        auto_layout.addWidget(_row("午间窗口（12:00–14:00）", _left(self._peak_noon, self), self))
        self._peak_night = SwitchButton(self)
        self._peak_night.setOnText("开")
        self._peak_night.setOffText("关")
        self._peak_night.checkedChanged.connect(lambda v: _save({"peak_night": bool(v)}))
        auto_layout.addWidget(_row("夜间窗口（18:00–次日 09:00）", _left(self._peak_night, self), self))
        root.addWidget(auto_group)

        # 自动评论
        comment_group, comment_layout = _group("自动评论", self)
        self._auto_comment = SwitchButton(self)
        self._auto_comment.setOnText("开")
        self._auto_comment.setOffText("关")
        self._auto_comment.checkedChanged.connect(self._on_auto_comment)
        comment_layout.addWidget(
            _row("自动评论并 @ 我", _left(self._auto_comment, self), self, "用你的账号发言，默认关闭；关闭时下面三项置灰")
        )
        self._comment_quota = SpinBox(self)
        self._comment_quota.setRange(1, 20)
        self._comment_quota.setSuffix(" 条 / 轮")
        self._comment_quota.valueChanged.connect(lambda v: _save({"comment_quota": int(v)}))
        self._comment_quota_row = _row("每轮最多几条", self._comment_quota, self)
        comment_layout.addWidget(self._comment_quota_row)
        self._delivery = ComboBox(self)
        for value, label in _DELIVERIES:
            self._delivery.addItem(label, userData=value)
        self._delivery.currentIndexChanged.connect(
            lambda _i: _save({"delivery": self._delivery.currentData()})
        )
        self._delivery_row = _row("投递方式", self._delivery, self)
        comment_layout.addWidget(self._delivery_row)
        self._uid = LineEdit(self)
        self._uid.setPlaceholderText("自动评论 @ 与私信投递的目标 UID")
        self._uid.textChanged.connect(lambda: self._debounce("my_uid", self._uid.text()))
        self._uid_row = _row("我的 B站 UID", self._uid, self)
        comment_layout.addWidget(self._uid_row)
        self._reply_comments = SwitchButton(self)
        self._reply_comments.setOnText("开")
        self._reply_comments.setOffText("关")
        self._reply_comments.checkedChanged.connect(lambda v: _save({"reply_comments": bool(v)}))
        comment_layout.addWidget(_row("回复别人对我的回复", _left(self._reply_comments, self), self))
        root.addWidget(comment_group)

        # 说话风格
        style_group, style_layout = _group("说话风格", self)
        self._persona = TextEdit(self)
        self._persona.setMinimumHeight(88)
        self._persona.setPlaceholderText("留空按中性口吻，例如：简短、具体、不吹捧")
        self._persona.textChanged.connect(lambda: self._debounce("persona", self._persona.toPlainText()))
        style_layout.addWidget(_row("它按什么说话", self._persona, self))
        root.addWidget(style_group)

        root.addStretch(1)
        self._json_timer: Optional[QTimer] = None
        self._pending_save: Dict[str, str] = {}
        self._apply_values()

    # ── 回显 ────────────────────────────────────────────
    def _apply_values(self):
        cfg = self._cfg
        widgets = [
            (self._keywords, cfg.get("keywords", "")),
            (self._persona, cfg.get("persona", "")),
            (self._uid, cfg.get("my_uid", "")),
        ]
        for widget, value in widgets:
            widget.blockSignals(True)
            widget.setPlainText(str(value or "")) if isinstance(value, str) and isinstance(widget, TextEdit) else widget.setText(str(value or ""))
            widget.blockSignals(False)
        numeric = [
            (self._quota, cfg.get("daily_quota", 5) or 0),
            (self._comment_quota, cfg.get("comment_quota", 1) or 1),
        ]
        for widget, value in numeric:
            widget.blockSignals(True)
            widget.setValue(int(float(value or 0)))
            widget.blockSignals(False)
        switches = [
            (self._peak_noon, cfg.get("peak_noon")),
            (self._peak_night, cfg.get("peak_night")),
            (self._auto_comment, cfg.get("auto_comment")),
            (self._reply_comments, cfg.get("reply_comments")),
        ]
        for widget, value in switches:
            widget.blockSignals(True)
            widget.setChecked(str(value).lower() in ("1", "true", "yes", "on"))
            widget.blockSignals(False)
        for combo, value in (
            (self._report_mode, cfg.get("report_mode") or "full"),
            (self._delivery, cfg.get("delivery") or "comment"),
        ):
            index = combo.findData(value)
            combo.blockSignals(True)
            combo.setCurrentIndex(index if index >= 0 else 0)
            combo.blockSignals(False)
        self._sync_comment_enabled()

    def _debounce(self, key: str, text: str):
        """按字段合并短时间内的编辑，避免切到下一行时丢掉前一项。"""
        if self._json_timer is None:
            self._json_timer = QTimer(self)
            self._json_timer.setSingleShot(True)
            self._json_timer.setInterval(500)
            self._json_timer.timeout.connect(self._flush_pending)
        self._pending_save[key] = (text or "").strip()
        self._json_timer.start()

    def _flush_pending(self):
        if self._pending_save:
            values, self._pending_save = self._pending_save, {}
            _save(values)

    def _on_auto_comment(self, checked: bool):
        _save({"auto_comment": bool(checked)})
        self._sync_comment_enabled()

    def _sync_comment_enabled(self):
        enabled = self._auto_comment.isChecked()
        for row in (self._comment_quota_row, self._delivery_row, self._uid_row):
            row.setEnabled(enabled)
            row.setStyleSheet("" if enabled else "color: rgba(128,128,128,0.6);")

    # ── 账号 ────────────────────────────────────────────
    def _fill_account(self):
        self.refresh_status()

    def refresh_status(self):
        if self._polling:
            return
        self._status_lb.setText("正在检查登录状态…")
        cred = read_credential()
        self._start(lambda: check_online(cred), self._on_status)

    def _on_status(self, result):
        ok, text = result
        self._status_lb.setText(text)
        color = ("#76da9c" if ok else "#ffd07a") if isDarkTheme() else ("#157344" if ok else "#865719")
        self._status_lb.setStyleSheet(f"color: {color};")
        self._login_btn.setText("重新扫码" if ok else "扫码登录")

    def start_login(self):
        if self._polling:
            self._finish_login("已停止扫码，可重新登录", False)
            return
        self._polling = True
        self._refresh_btn.setEnabled(False)
        self._login_btn.setText("取消扫码")
        self._status_lb.setStyleSheet("")
        self._status_lb.setText("正在获取二维码…")
        self._start(_login_once, self._begin_poll)

    def hideEvent(self, event):
        self._flush_pending()
        if self._polling:
            self._finish_login("已停止扫码，可重新登录", False)
        super().hideEvent(event)

    def _begin_poll(self, text):
        from .qrcode_popup import decode_qrcode

        if not self._polling or not self.isVisible():
            return
        result = json.loads(text)
        if result.get("status") == "already_logged_in":
            self._finish_login("已有登录凭证，正在校验…", True)
            return
        image = decode_qrcode(result.get("qrcode_image"))
        if image is None:
            self._finish_login("二维码生成失败，请重试", False)
            return
        in_view = not self._login_btn.visibleRegion().isEmpty()
        self._login_preview.setPixmap(image.scaled(192, 192, Qt.KeepAspectRatio, Qt.FastTransformation))
        self._login_preview.show()
        self._status_lb.setText("用 B站 App 扫码，在手机上确认登录")
        if in_view:
            QTimer.singleShot(0, self._reveal_preview)
        self._poll_left = 90
        if self._poll_timer is None:
            self._poll_timer = QTimer(self)
            self._poll_timer.setInterval(2000)
            self._poll_timer.timeout.connect(self._poll_once)
        self._poll_timer.start()
        self._poll_once()

    def _reveal_preview(self):
        if not self._polling or not self._login_preview.isVisible():
            return
        parent = self.parentWidget()
        while parent is not None:
            if isinstance(parent, QScrollArea):
                parent.ensureWidgetVisible(self._login_preview, 4, 8)
                return
            parent = parent.parentWidget()

    def _poll_once(self):
        if not self._polling:
            return
        self._poll_left -= 1
        if self._poll_left <= 0:
            self._finish_login("扫码超时，请重新点「扫码登录」", False)
            return
        if self._thread is not None:
            return
        self._start(_login_check, self._on_login_check)

    def _on_login_check(self, result):
        done, status = result
        if done:
            self._finish_login("登录成功，正在校验有效性…", True)
        elif status in ("timeout", "expired", "no_session"):
            self._finish_login("二维码已过期，请重新扫码", False)
        elif status == "scanning":
            self._status_lb.setText("已扫码，请在手机上确认")
        elif status == "confirming":
            self._status_lb.setText("已确认，正在完成登录…")

    def _finish_login(self, message: str, success: bool):
        self._polling = False
        self._thread = None
        self._pending_callback = None
        self._login_preview.hide()
        self._login_preview.clear()
        self._refresh_btn.setEnabled(True)
        if self._poll_timer is not None:
            self._poll_timer.stop()
        self._login_btn.setText("扫码登录")
        self._status_lb.setText(message)
        if success:
            self.refresh_status()

    # ── 模型下拉 ────────────────────────────────────────
    def _models_from_host(self) -> List[Dict[str, Any]]:
        """已配置服务商及其具体模型（chat 实例），供两级下拉填充。"""
        try:
            from drifox_zero.sdk import pool_for

            pool = pool_for(plugin=PLUGIN_NAME, surface="ui")
            if pool is None or "provider.list" not in pool or "model.enumerate" not in pool:
                return []
            out: List[Dict[str, Any]] = []
            for provider in pool["provider.list"]() or []:
                pid = str(provider.get("id") or "")
                if not pid or str(provider.get("capability_type") or "chat") != "chat":
                    continue
                pname = str(provider.get("display_name") or provider.get("provider_name") or pid)
                try:
                    models = pool["model.enumerate"](pid) or []
                except Exception as e:  # noqa: BLE001 — 单个服务商失败不影响其他
                    logger.debug(f"[bili-scroll] 枚举 {pid} 模型失败: {e}")
                    continue
                for model in models:
                    name = str(model.get("name") or "")
                    if name:
                        out.append({
                            "provider_id": pid,
                            "provider_label": pname,
                            "model_name": name,
                            "is_current": bool(provider.get("is_current") and model.get("is_current")),
                        })
            return out
        except Exception as e:  # noqa: BLE001 — 拉取失败退化为手填
            logger.debug(f"[bili-scroll] 拉取模型列表失败: {e}")
            return []

    def _fill_models(self, *_args):
        """回显 duty_model（格式「服务商:模型名」）；跟随态落到服务商首项并置灰模型。"""
        current = str(_load_all().get("duty_model") or "").strip()
        provider_id, _, model_name = current.partition(":")
        self._model_entries = self._models_from_host()

        providers: list = []
        seen = set()
        for item in self._model_entries:
            pid = str(item.get("provider_id") or "")
            if pid and pid not in seen:
                seen.add(pid)
                providers.append((pid, str(item.get("provider_label") or pid)))
        self._model_provider_combo.blockSignals(True)
        self._model_provider_combo.clear()
        self._model_provider_combo.addItem("跟随当前会话", userData="")
        for pid, label in providers:
            self._model_provider_combo.addItem(label, userData=pid)
        # 存量值可能是配置 ID / 服务商名，findData 找不到时保持跟随态不丢配置
        pidx = self._model_provider_combo.findData(provider_id)
        self._model_provider_combo.setCurrentIndex(pidx if pidx >= 0 else 0)
        self._model_provider_combo.blockSignals(False)

        self._refill_models(str(self._model_provider_combo.currentData() or ""), model_name)
        if pidx < 0 and current:
            # 服务商认不出（存量配置 ID / 旧手填值）：模型层只显示原始存量，不丢配置
            self._model_combo.blockSignals(True)
            self._model_combo.clear()
            self._model_combo.addItem(current, userData=current)
            self._model_combo.blockSignals(False)

    def _refill_models(self, provider_id: str, selected_model: str = "") -> None:
        """按服务商重填模型下拉；跟随态置灰，存量值不在列表时补一项保住显示。"""
        self._model_combo.blockSignals(True)
        self._model_combo.clear()
        self._model_combo.setPlaceholderText("选择具体模型")
        for item in getattr(self, "_model_entries", []):
            if str(item.get("provider_id") or "") != provider_id:
                continue
            name = str(item.get("model_name") or "")
            label = f"{name}（当前）" if item.get("is_current") else name
            self._model_combo.addItem(label, userData=name)
        self._model_combo.setEnabled(bool(provider_id))
        if selected_model:
            idx = self._model_combo.findData(selected_model)
            if idx < 0:
                self._model_combo.insertItem(0, selected_model, userData=selected_model)
                idx = 0
            self._model_combo.setCurrentIndex(idx)
        self._model_combo.blockSignals(False)

    def _on_model_provider_changed(self, _index: int) -> None:
        """切换服务商：重填模型并立即落盘（跟随态清空 duty_model）。"""
        provider_id = str(self._model_provider_combo.currentData() or "")
        self._refill_models(provider_id)
        if not provider_id:
            _save({"duty_model": ""})
        elif self._model_combo.count() > 0:
            _save({"duty_model": f"{provider_id}:{self._model_combo.currentData()}"})

    def _on_model_changed(self, _index: int):
        data = self._model_combo.currentData()
        provider_id = str(self._model_provider_combo.currentData() or "")
        if data is None or not provider_id:
            return
        _save({"duty_model": f"{provider_id}:{data}"})

    # ── 线程 ────────────────────────────────────────────
    def _start(self, fn, on_done):
        # 与工作台共用线程保活机制，面板销毁时由 Qt 断开接收槽。
        from .cards import _Worker

        thread = _Worker(fn)
        self._thread = thread
        self._pending_callback = on_done
        thread.finished.connect(self._on_done, Qt.QueuedConnection)
        thread.active.add(thread)
        thread.start()

    def _on_done(self):
        thread = self.sender()
        if thread is not self._thread:
            return
        callback = self._pending_callback
        self._thread = self._pending_callback = None
        try:
            if thread.error or not thread.has_result:
                raise RuntimeError("账号服务暂不可用")
            callback(thread.result)
        except Exception as exc:
            logger.warning(f"[bili-scroll] 账号操作失败: {type(exc).__name__}")
            if self._polling:
                self._finish_login("登录失败，请检查网络后重新扫码", False)
            else:
                self._status_lb.setText("校验失败，请检查网络后重试")
