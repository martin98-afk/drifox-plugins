# -*- coding: utf-8 -*-
"""手机远程对话自绘设置卡。

自绘原因：E1 自动卡放不下配对码、访问地址、已配对设备列表与吊销入口。
``priority=1`` 覆盖自动卡，故 ``config_schema`` 的全部字段都在本卡补回。
本模块在缺少宿主 UI SDK 时会 import 失败，由 ``ui/__init__.py`` 的
try/except 兜住并回退到 E1 自动卡。
"""

from __future__ import annotations

import io
import sys
import threading
from pathlib import Path
from typing import Any

from loguru import logger
from PyQt5.QtCore import QEvent, Qt, QTimer, pyqtSignal
from PyQt5.QtGui import QPixmap
from PyQt5.QtWidgets import (
    QLabel,
    QSizePolicy,
    QApplication,
    QHBoxLayout,
    QWidget,
    QWIDGETSIZE_MAX,
)
from drifox_zero.sdk import (
    BodyLabel,
    CaptionLabel,
    ComboBox,
    ExpandSettingCard,
    AppIcon,
    HyperlinkButton,
    LineEdit,
    PushButton,
    SwitchButton,
)

try:
    from drifox_zero.sdk import SpinBox as _SpinBox
except Exception:  # noqa: BLE001
    from PyQt5.QtWidgets import QSpinBox as _SpinBox  # type: ignore

PLUGIN_NAME = "mobile-remote"
LABEL_WIDTH = 120
_DEPS = Path(__file__).resolve().parents[1] / "deps"
if _DEPS.is_dir() and str(_DEPS) not in sys.path:
    sys.path.insert(0, str(_DEPS))


class MobileRemoteConfigCard(ExpandSettingCard):
    """开关 + 端口 + 局域网 + 配对码 + 设备管理 + 外网指引。"""

    _applied = pyqtSignal(bool, str)

    def __init__(self, parent=None):
        super().__init__(
            AppIcon.CONNECT,
            "手机远程对话",
            "配对后手机浏览器即可查看并继续当前对话",
            parent,
        )
        self.viewLayout.setContentsMargins(48, 8, 48, 8)
        self.viewLayout.setSpacing(4)

        from . import apply_config, get_service

        self._get_service = get_service
        self._apply_config = apply_config

        self._switch = SwitchButton(self.card)
        self._switch.setOnText("启用服务")
        self._switch.setOffText("启用服务")
        self._switch.checkedChanged.connect(self._on_toggle)
        self.addWidget(self._switch)

        self._lan = SwitchButton(self.view)
        self._lan.setOnText("允许局域网访问")
        self._lan.setOffText("允许局域网访问")
        self._lan.checkedChanged.connect(self._on_lan_toggle)
        self.viewLayout.addWidget(self._row("网络范围", self._lan))

        self._tunnel_status = CaptionLabel("使用 Cloudflare 临时地址", self.view)
        self._tunnel_btn = PushButton("开启临时公网", self.view)
        self._tunnel_btn.setFixedWidth(140)
        self._tunnel_btn.clicked.connect(self._on_tunnel)
        self._tunnel_row = self._row("公网隧道", self._tunnel_status, self._tunnel_btn)
        self.viewLayout.addWidget(self._tunnel_row)
        self._apply_error = ""
        self._applying = False
        self._status = CaptionLabel("未启用", self.view)
        self._status.setStyleSheet("background: rgba(62,135,210,0.10); border-radius: 6px; padding: 7px 10px;")
        self.viewLayout.addWidget(self._row("状态", self._status))

        self._addresses = ComboBox(self.view)
        self._addresses.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self._addresses.currentIndexChanged.connect(self._show_qr)
        self._copy_btn = PushButton("复制", self.view)
        self._copy_btn.setFixedWidth(96)
        self._copy_btn.clicked.connect(self._on_copy)
        self.viewLayout.addWidget(self._row("访问地址", self._addresses, self._copy_btn))

        self._qr = QLabel(self.view)
        self._qr.setTextFormat(Qt.PlainText)
        self._qr.setWordWrap(True)
        self._qr_key = None
        self._code = ""
        self._mode = "once"
        self._mode_label = CaptionLabel("", self.view)
        self._security_btn = PushButton("设置固定码", self.view)
        self._security_btn.setFixedWidth(140)
        self._security_btn.clicked.connect(lambda: self._security())
        self.viewLayout.addWidget(self._row("连接验证", self._mode_label, self._security_btn))
        self.viewLayout.addWidget(self._row("扫码连接", self._qr))
        self._code_label = BodyLabel("—", self.view)
        self._code_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self._new_code_btn = PushButton("重新生成", self.view)
        self._new_code_btn.setFixedWidth(140)
        self._new_code_btn.clicked.connect(self._on_new_code)
        self.viewLayout.addWidget(self._row("配对码", self._code_label, self._new_code_btn))

        self._port = _SpinBox(self.view)
        self._port.setRange(1024, 65535)
        self._port.setValue(8766)
        self.viewLayout.addWidget(self._row("监听端口", self._port))

        self._poll = _SpinBox(self.view)
        self._poll.setRange(100, 3000)
        self._poll.setSingleStep(50)
        self._poll.setValue(200)
        self._poll.setSuffix(" ms")
        self.viewLayout.addWidget(self._row("流式刷新间隔", self._poll))

        self._public_url = LineEdit(self.view)
        self._public_url.setPlaceholderText("https://chat.example.com（可选）")
        self.viewLayout.addWidget(self._row("固定公网地址", self._public_url))
        self._devices_box = QWidget(self.view)
        self._devices_layout = QHBoxLayout(self._devices_box)
        self._devices_layout.setContentsMargins(0, 0, 0, 0)
        self._devices_layout.setSpacing(8)
        self._devices_label = CaptionLabel("暂无已配对设备", self._devices_box)
        self._devices_label.setWordWrap(True)
        self._devices_label.setTextFormat(Qt.PlainText)
        self._devices_layout.addWidget(self._devices_label, 1)
        self._pending_revoke = ()
        self._confirm_revoke = PushButton("确认吊销", self._devices_box)
        self._confirm_revoke.clicked.connect(self._commit_revoke)
        self._devices_layout.addWidget(self._confirm_revoke, 0)
        self._revoke_btn = PushButton("全部吊销", self._devices_box)
        self._revoke_btn.setFixedWidth(120)
        self._revoke_btn.clicked.connect(self._on_revoke_all)
        self._devices_layout.addWidget(self._revoke_btn, 0)
        self.viewLayout.addWidget(self._row("已配对设备", self._devices_box))

        guide = CaptionLabel(
            "同一 Wi-Fi 下开启局域网访问；使用手机流量可开启临时公网。"
            "已有 Cloudflare Tunnel、Tailscale Serve/Funnel 或 ngrok 地址时，填入固定公网地址并保存。",
            self.view,
        )
        guide.setWordWrap(True)
        self.viewLayout.addWidget(guide)

        links = QWidget(self.view)
        links_layout = QHBoxLayout(links)
        links_layout.setContentsMargins(0, 0, 0, 0)
        links_layout.setSpacing(12)
        tailscale = HyperlinkButton("https://tailscale.com/", "Tailscale", links)
        tunnel = HyperlinkButton(
            "https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/",
            "Cloudflare Tunnel",
            links,
        )
        links_layout.addWidget(tailscale, 0)
        links_layout.addWidget(tunnel, 0)
        links_layout.addStretch(1)
        self.viewLayout.addWidget(links)

        save_row = QWidget(self.view)
        save_layout = QHBoxLayout(save_row)
        save_layout.setContentsMargins(0, 4, 0, 0)
        self._draft = CaptionLabel("", save_row)
        self._draft.setWordWrap(True)
        self._draft.setTextFormat(Qt.PlainText)
        save_layout.addWidget(self._draft, 1)
        self._discard = PushButton("撤销编辑", save_row)
        self._discard.setFixedWidth(104)
        self._discard.clicked.connect(self._discard_changes)
        save_layout.addWidget(self._discard)
        self._save_btn = PushButton("保存并应用", save_row)
        self._save_btn.setFixedWidth(140)
        self._save_btn.clicked.connect(self._on_save)
        save_layout.addWidget(self._save_btn, 0)
        self.viewLayout.addWidget(save_row)

        self._applied.connect(self._on_applied)
        self._port.valueChanged.connect(self._show_draft)
        self._poll.valueChanged.connect(self._show_draft)
        self._public_url.textChanged.connect(self._show_draft)

        self._timer = QTimer(self)
        self._timer.setInterval(2000)
        self._timer.timeout.connect(self._refresh)
        self._timer.start()

        self._echo()
        self._refresh()

    # ── 布局 ──

    def _row(self, label_text: str, control: Any, tail: Any = None) -> QWidget:
        row = QWidget(self.view)
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 4, 0, 4)
        layout.setSpacing(12)
        label = BodyLabel(label_text, row)
        label.setMinimumWidth(LABEL_WIDTH)
        layout.addWidget(label, 0, Qt.AlignLeft | Qt.AlignVCenter)
        if isinstance(control, QLabel):
            control.setWordWrap(True)
            control.setTextFormat(Qt.PlainText)
        layout.addWidget(control, 1)
        if tail is not None:
            layout.addWidget(tail, 0)
        return row

    def _target_height(self, is_expand: bool) -> int:
        # 二维码在 QLabel 内从文本切成 pixmap 后，布局缓存不会立即失效，
        # sizeHint/heightForWidth 会返回上一状态的旧高度，导致卡片被压扁。
        # 先同步派发挂起的布局请求，再取高度。
        QApplication.sendPostedEvents(None, QEvent.LayoutRequest)
        height = self.viewLayout.sizeHint().height()
        width = self.viewport().width()
        if width > 200 and self.viewLayout.hasHeightForWidth():
            # heightForWidth 只按换行文本算，pixmap 行会被算矮，取两者较大值。
            height = max(height, self.viewLayout.heightForWidth(width))
        return self.card.height() + (height if is_expand else 0)


    # ── 回显与刷新 ──

    def _echo(self) -> None:
        cfg = self._get_service().config()
        for widget, value in (
            (self._switch, cfg["enabled"]),
            (self._lan, cfg["lan_access"]),
        ):
            widget.blockSignals(True)
            widget.setChecked(bool(value))
            widget.blockSignals(False)
        self._public_url.setText(cfg["public_url"])
        self._fixed_url = cfg["public_url"]
        self._public_url.setCursorPosition(0)
        self._port.setValue(int(cfg["port"]))
        self._poll.setValue(int(cfg["poll_ms"]))
        self._baseline = self._edited_values()
        self._show_draft()

    def _edited_values(self):
        return self._port.value(), self._poll.value(), self._public_url.text().strip()

    def _show_draft(self):
        dirty = self._edited_values() != getattr(self, "_baseline", None)
        self._discard.setEnabled(dirty and not self._applying)
        self._draft.setText("有未应用的修改，扫码仍使用当前地址" if dirty else "开关即时生效，其他修改需保存")

    def _discard_changes(self):
        self._port.setValue(self._baseline[0])
        self._poll.setValue(self._baseline[1])
        self._public_url.setText(self._baseline[2])
        self._public_url.setCursorPosition(0)
        self._apply_error = ""
        self._refresh()

    def _refresh(self) -> None:
        svc = self._get_service()
        running = svc.running()
        opened, quick_url, tunnel_status = svc.tunnel.snapshot()
        self._tunnel_row.setEnabled(running and not self._applying)
        self._tunnel_status.setText(tunnel_status or "使用 Cloudflare 临时地址")
        self._tunnel_btn.setText("关闭临时公网" if opened else "开启临时公网")
        self._mode = svc.auth.pairing_mode()
        fixed = self._mode != "once"
        self._mode_label.setText({"fixed": "固定安全码 · 仅限 HTTPS 隧道或本机", "once": "一次性配对码 · 5 分钟有效",
                                  "locked": "验证记录异常，请重设安全码"}[self._mode])
        self._security_btn.setText("重设安全码" if fixed else "设置固定安全码")
        self._security_btn.setEnabled(not self._applying)
        self._new_code_btn.setText("改用一次性码" if fixed else "重新生成")
        self._new_code_btn.parentWidget().setEnabled((running or fixed) and not self._applying)
        urls = []
        if running:
            local = [f"http://127.0.0.1:{svc.port}/"] if fixed else svc.urls()
            urls = [u for u in (quick_url, self._fixed_url, *local) if u]
            self._status.setText(self._apply_error or f"运行中 · {svc.host}:{svc.port}")
            # 配对成功、过期或尝试次数耗尽后须手动生成下一张邀请。
            self._code, left = svc.auth.current_invite()
            self._code_label.setText(f"{self._code}（{left} 秒后失效）" if self._code else "请重新生成配对码")
        else:
            self._status.setText(self._apply_error or "未启用")
            self._code = ""
            self._code_label.setText("启用服务后生成")
        if fixed:
            self._code_label.setText("已停用随机码" if self._mode == "fixed" else "暂时无法配对")
        urls = list(dict.fromkeys(urls))
        old = [self._addresses.itemText(i) for i in range(self._addresses.count())]
        if urls != old:
            selected = self._addresses.currentText()
            self._addresses.blockSignals(True)
            self._addresses.clear()
            self._addresses.addItems(urls)
            if selected in urls and urls[0] in old:
                self._addresses.setCurrentText(selected)
            self._addresses.blockSignals(False)
        self._addresses.parentWidget().setEnabled(running and bool(urls) and not self._applying)
        if self._applying:
            self._status.setText("正在应用设置，完成后将更新配对地址…")
        self._addresses.setToolTip(self._addresses.currentText())
        self._show_qr()
        devices = svc.auth.devices()
        if self._pending_revoke != self._device_ids(devices):
            self._pending_revoke = ()
        pending = bool(self._pending_revoke)
        self._confirm_revoke.setVisible(pending)
        self._revoke_btn.setText("取消" if pending else "全部吊销")
        if pending:
            self._devices_label.setText(f"吊销 {len(devices)} 台设备的访问凭证后，手机需重新配对。")
        elif devices:
            names = "、".join(d["name"] for d in devices[:4])
            more = f" 等 {len(devices)} 台" if len(devices) > 4 else ""
            self._devices_label.setText(names + more)
            self._revoke_btn.setEnabled(True)
        else:
            self._devices_label.setText("暂无已配对设备")
            self._revoke_btn.setEnabled(False)
        if self.isExpand:
            self._adjustViewSize()

    def _show_qr(self):
        base = self._addresses.currentText()
        key = (base, self._mode, self._code)
        if key == self._qr_key:
            return
        self._qr_key = key
        self._qr.clear()
        self._qr.setMinimumSize(0, 0)
        self._qr.setMaximumSize(QWIDGETSIZE_MAX, QWIDGETSIZE_MAX)
        if not base or base.startswith("http://127.") or (not self._code and self._mode != "fixed"):
            if not base:
                hint = "启用服务后可配对手机。"
            elif self._mode == "locked":
                hint = "请先重设安全码。"
            elif base.startswith("http://127.") and self._mode == "fixed":
                hint = "开启临时公网，或填写已配置的 HTTPS 固定地址。"
            elif base.startswith("http://127."):
                hint = "当前仅本机可访问。打开上方局域网开关，或连接公网隧道。"
            else:
                hint = "手机地址已就绪。点下方「重新生成」显示新的二维码。"
            self._qr.setText(hint)
            return
        try:
            import segno

            qr = segno.make_qr(base if self._mode == "fixed" else base + "#pair=" + self._code, error="m")
            output = io.BytesIO()
            qr.save(output, kind="png", scale=max(2, 190 // qr.symbol_size()[0]), border=4)
            pix = QPixmap()
            pix.loadFromData(output.getvalue(), "PNG")
            # 先锁尺寸再放图：QLabel 在 wordWrap 下切到 pixmap 时
            # heightForWidth 返回 -1，锁死尺寸让布局按固定高度计算。
            self._qr.setFixedSize(pix.size())
            self._qr.setPixmap(pix)
        except Exception as exc:
            self._qr.setText(f"二维码生成失败，请复制地址并输入配对码。{exc}")

    def _on_tunnel(self):
        self._get_service().toggle_tunnel()
        self._refresh()

    # ── 动作 ──

    def _on_lan_toggle(self, checked: bool) -> None:
        if self._get_service().write_config("lan_access", bool(checked)):
            self._apply_async()
        else:
            self._apply_error = "局域网开关保存失败，请点保存并应用重试"
            self._echo()
            self._refresh()

    def _on_toggle(self, checked: bool) -> None:
        if not self._get_service().write_config("enabled", bool(checked)):
            self._apply_error = "服务开关保存失败，请重试"
            self._echo()
            self._refresh()
            return
        self._apply_async()

    def _on_save(self) -> None:
        svc = self._get_service()
        from mobile_remote_core.tunnel import https_origin

        try:
            public_url = https_origin(self._public_url.text())
        except ValueError as exc:
            self._apply_error = str(exc)
            self._draft.setText(self._apply_error)
            self._public_url.setFocus()
            self._public_url.selectAll()
            self._refresh()
            return
        fields = {
            "public_url": public_url, "port": int(self._port.value()),
            "lan_access": bool(self._lan.isChecked()), "poll_ms": int(self._poll.value()),
            "enabled": bool(self._switch.isChecked()),
        }
        if not svc.write_fields(fields):
            self._apply_error = "保存失败，已保留本次编辑。请检查插件配置授权后重试"
            self._draft.setText(self._apply_error)
            self._refresh()
            return
        self._public_url.setText(public_url)
        self._public_url.setCursorPosition(0)
        self._fixed_url = public_url
        self._baseline = self._edited_values()
        self._apply_async()

    def _set_applying(self, busy: bool):
        self._applying = busy
        self._switch.setEnabled(not busy)
        self._save_btn.setEnabled(not busy)
        self._save_btn.setText("应用中…" if busy else "保存并应用")
        for control in (self._lan, self._port, self._public_url, self._poll):
            control.parentWidget().setEnabled(not busy)
        self._show_draft()
        self._refresh()

    def _apply_async(self) -> None:
        if self._applying:
            return
        self._set_applying(True)
        threading.Thread(target=self._apply_worker, name="mobile-remote-apply", daemon=True).start()

    def _apply_worker(self) -> None:
        try:
            ok, message = self._apply_config()
        except Exception as exc:  # noqa: BLE001
            logger.warning(f"[{PLUGIN_NAME}] 应用配置失败: {exc}")
            ok, message = False, str(exc)
        try:
            self._applied.emit(ok, message)
        except RuntimeError:
            pass  # 设置页已关闭

    def _on_applied(self, ok: bool, message: str) -> None:
        self._apply_error = "" if ok else message
        self._set_applying(False)
        self._draft.setText("设置已应用" if ok else message or "应用失败，请重试")

    def _security(self, reset=False):
        from .security import SecurityDialog

        dialog = SecurityDialog(self._get_service(), self, reset=reset)
        dialog.setAttribute(Qt.WA_DeleteOnClose)
        dialog.accepted.connect(self._refresh)
        dialog.open()

    def _on_new_code(self) -> None:
        if self._mode != "once":
            self._security(reset=True)
            return
        svc = self._get_service()
        if not svc.running():
            self._status.setText("先启用服务再生成配对码")
            return
        svc.auth.pair_code(renew=True)
        self._refresh()

    def _on_copy(self) -> None:
        text = self._addresses.currentText()
        if not text:
            return
        QApplication.clipboard().setText(text)
        self._status.setText("地址已复制")

    @staticmethod
    def _device_ids(devices):
        return tuple(sorted(d["device_id"] for d in devices))

    def _on_revoke_all(self) -> None:
        devices = self._get_service().auth.devices()
        self._pending_revoke = () if self._pending_revoke else self._device_ids(devices)
        self._refresh()

    def _commit_revoke(self) -> None:
        svc = self._get_service()
        expected, self._pending_revoke = self._pending_revoke, ()
        # 配对列表在确认期间可能变化，不能把新加入的设备一起吊销。
        if expected and self._confirm_revoke.isVisible() and expected == self._device_ids(svc.auth.devices()):
            try:
                svc.auth.revoke_all()
                self._apply_error = ""
            except OSError:
                self._apply_error = "吊销失败，请检查插件数据目录的写入权限"
        self._refresh()

    def setExpand(self, isExpand):
        if not isExpand:
            self._pending_revoke = ()
        super().setExpand(isExpand)
        if isExpand:
            self._refresh()

    def hideEvent(self, event):
        self._pending_revoke = ()
        self._confirm_revoke.hide()
        self._revoke_btn.setText("全部吊销")
        super().hideEvent(event)
