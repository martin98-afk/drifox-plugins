# -*- coding: utf-8 -*-
"""手机远程对话自绘设置卡。

自绘原因：E1 自动卡放不下配对码、访问地址、已配对设备列表与吊销入口。
``priority=1`` 覆盖自动卡，故 ``config_schema`` 的四个字段都在本卡补回。
本模块在宿主缺 qfluentwidgets 时会 import 失败，由 ``ui/__init__.py`` 的
try/except 兜住并回退到 E1 自动卡。
"""

from __future__ import annotations

import threading
from typing import Any

from loguru import logger
from PyQt5.QtCore import Qt, QTimer, pyqtSignal
from PyQt5.QtWidgets import QApplication, QHBoxLayout, QMessageBox, QWidget
from qfluentwidgets import (
    BodyLabel,
    CaptionLabel,
    ExpandSettingCard,
    FluentIcon,
    HyperlinkButton,
    LineEdit,
    PushButton,
    SwitchButton,
)

try:
    from qfluentwidgets import SpinBox as _SpinBox
except Exception:  # noqa: BLE001
    from PyQt5.QtWidgets import QSpinBox as _SpinBox  # type: ignore

PLUGIN_NAME = "mobile-remote"
LABEL_WIDTH = 120


class MobileRemoteConfigCard(ExpandSettingCard):
    """开关 + 端口 + 局域网 + 配对码 + 设备管理 + 外网指引。"""

    _applied = pyqtSignal(bool, str)

    def __init__(self, parent=None):
        super().__init__(
            getattr(FluentIcon, "PHONE", None) or FluentIcon.SETTING,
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
        self.card.addWidget(self._switch)

        self._port = _SpinBox(self.view)
        self._port.setRange(1024, 65535)
        self._port.setValue(8766)
        self.viewLayout.addWidget(self._row("监听端口", self._port))

        self._lan = SwitchButton(self.view)
        self._lan.setOnText("允许局域网访问")
        self._lan.setOffText("允许局域网访问")
        self.viewLayout.addWidget(self._row("网络范围", self._lan))

        self._poll = _SpinBox(self.view)
        self._poll.setRange(100, 3000)
        self._poll.setSingleStep(50)
        self._poll.setValue(400)
        self._poll.setSuffix(" ms")
        self.viewLayout.addWidget(self._row("流式刷新间隔", self._poll))

        self._status = CaptionLabel("未启用", self.view)
        self.viewLayout.addWidget(self._row("状态", self._status))

        self._url_edit = LineEdit(self.view)
        self._url_edit.setReadOnly(True)
        self._url_edit.setClearButtonEnabled(False)
        self._copy_btn = PushButton("复制", self.view)
        self._copy_btn.setFixedWidth(96)
        self._copy_btn.clicked.connect(self._on_copy)
        self.viewLayout.addWidget(self._row("访问地址", self._url_edit, self._copy_btn))

        self._code_label = BodyLabel("—", self.view)
        self._code_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self._new_code_btn = PushButton("重新生成", self.view)
        self._new_code_btn.setFixedWidth(120)
        self._new_code_btn.clicked.connect(self._on_new_code)
        self.viewLayout.addWidget(self._row("配对码", self._code_label, self._new_code_btn))

        self._devices_box = QWidget(self.view)
        self._devices_layout = QHBoxLayout(self._devices_box)
        self._devices_layout.setContentsMargins(0, 0, 0, 0)
        self._devices_layout.setSpacing(8)
        self._devices_label = CaptionLabel("暂无已配对设备", self._devices_box)
        self._devices_layout.addWidget(self._devices_label, 1)
        self._revoke_btn = PushButton("全部吊销", self._devices_box)
        self._revoke_btn.setFixedWidth(120)
        self._revoke_btn.clicked.connect(self._on_revoke_all)
        self._devices_layout.addWidget(self._revoke_btn, 0)
        self.viewLayout.addWidget(self._row("已配对设备", self._devices_box))

        guide = CaptionLabel(
            "外网访问不在本插件内完成：先在电脑上装 Tailscale 并登录同一账号，"
            "手机用 Tailscale 分配的地址访问上面的端口；或用 Cloudflare Tunnel 把该端口"
            "映射成 https 域名。两种方式都建议只在需要时开启。",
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
        save_layout.addStretch(1)
        self._save_btn = PushButton("保存并应用", save_row)
        self._save_btn.setFixedWidth(140)
        self._save_btn.clicked.connect(self._on_save)
        save_layout.addWidget(self._save_btn, 0)
        self.viewLayout.addWidget(save_row)

        self._applied.connect(self._on_applied)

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
        layout.addWidget(control, 1)
        if tail is not None:
            layout.addWidget(tail, 0)
        return row

    def _adjustViewSize(self) -> None:
        height = self.viewLayout.sizeHint().height()
        try:
            self.spaceWidget.setFixedHeight(0)
        except Exception:  # noqa: BLE001
            pass
        width = self.width() - 96
        if width > 200 and self.viewLayout.hasHeightForWidth():
            height = max(height, self.viewLayout.heightForWidth(width))
        self.setFixedHeight(self.card.height() + (height if self.isExpand else 0))

    def setExpand(self, isExpand: bool) -> None:
        if self.isExpand == isExpand:
            return
        self.isExpand = isExpand
        self.setProperty("isExpand", isExpand)
        self.setStyle(QApplication.style())
        self.card.expandButton.setExpand(isExpand)
        self._adjustViewSize()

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
        self._port.setValue(int(cfg["port"]))
        self._poll.setValue(int(cfg["poll_ms"]))

    def _refresh(self) -> None:
        svc = self._get_service()
        if svc.running():
            urls = svc.urls()
            self._status.setText(f"运行中 · {svc.host}:{svc.port} · {self._subscriber_text(svc)}")
            self._url_edit.setText(urls[0] if urls else "")
            self._url_edit.setToolTip("\n".join(urls))
            left = svc.auth.pair_code_left()
            if left <= 0:
                svc.auth.pair_code()
                left = svc.auth.pair_code_left()
            self._code_label.setText(f"{svc.auth.pair_code()}（{left} 秒后失效）")
        else:
            self._status.setText("未启用")
            self._url_edit.setText("")
            self._code_label.setText("启用服务后生成")
        devices = svc.auth.devices()
        if devices:
            names = "、".join(d["name"] for d in devices[:4])
            more = f" 等 {len(devices)} 台" if len(devices) > 4 else ""
            self._devices_label.setText(names + more)
            self._revoke_btn.setEnabled(True)
        else:
            self._devices_label.setText("暂无已配对设备")
            self._revoke_btn.setEnabled(False)

    @staticmethod
    def _subscriber_text(svc: Any) -> str:
        count = svc.hub.subscriber_count()
        return f"{count} 台手机在线" if count else "等待手机连接"

    # ── 动作 ──

    def _on_toggle(self, checked: bool) -> None:
        self._get_service().write_config("enabled", bool(checked))
        self._apply_async()

    def _on_save(self) -> None:
        svc = self._get_service()
        svc.write_config("enabled", bool(self._switch.isChecked()))
        svc.write_config("port", int(self._port.value()))
        svc.write_config("lan_access", bool(self._lan.isChecked()))
        svc.write_config("poll_ms", int(self._poll.value()))
        self._apply_async()

    def _apply_async(self) -> None:
        self._status.setText("应用中…")
        threading.Thread(target=self._apply_worker, name="mobile-remote-apply", daemon=True).start()

    def _apply_worker(self) -> None:
        try:
            ok, message = self._apply_config()
        except Exception as exc:  # noqa: BLE001
            logger.warning(f"[{PLUGIN_NAME}] 应用配置失败: {exc}")
            ok, message = False, str(exc)
        self._applied.emit(ok, message)

    def _on_applied(self, ok: bool, message: str) -> None:
        self._status.setText(message if ok else f"失败：{message}")
        self._refresh()

    def _on_new_code(self) -> None:
        svc = self._get_service()
        if not svc.running():
            self._status.setText("先启用服务再生成配对码")
            return
        svc.auth.pair_code(renew=True)
        self._refresh()

    def _on_copy(self) -> None:
        text = self._url_edit.text().strip()
        if not text:
            return
        QApplication.clipboard().setText(text)
        self._status.setText("地址已复制")

    def _on_revoke_all(self) -> None:
        svc = self._get_service()
        count = len(svc.auth.devices())
        if not count:
            return
        answer = QMessageBox.question(
            self,
            "吊销全部设备",
            f"将清除 {count} 台设备的访问凭证，手机端需重新配对才能访问。确定继续？",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return
        svc.auth.revoke_all()
        self._refresh()
