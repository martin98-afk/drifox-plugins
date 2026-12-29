# -*- coding: utf-8 -*-
"""gateway-feishu 自绘设置卡：扫码登录 + 凭据显示 + 网关开关。

为什么自绘：扫码登录要弹二维码并持续轮询（设备授权 → 展示 → 轮询确认 → 写凭据），
宿主 E1 自动卡的 action 字段只能「调一个已注册工具」，本插件不提供工具组件。
priority=1 覆盖 E1 自动卡，故 enabled / app_id / app_secret 与扫码入口都在本卡补回。

布局口径与 gateway-wechat 同构：label 定宽 120 + 控件撑满，底部按钮右对齐定宽。
"""

from __future__ import annotations

import time
from typing import Any

from loguru import logger

_UI_AVAILABLE = False
try:  # 缺少宿主 UI SDK 时整卡退化为占位类，插件其余组件不受影响
    from PyQt5.QtCore import Qt, QThread, QTimer, pyqtSignal
    from PyQt5.QtGui import QPixmap
    from PyQt5.QtWidgets import (
        QScrollArea,
        QHBoxLayout,
        QLabel,
        QVBoxLayout,
        QWidget,
    )
    from drifox_zero.sdk import (
        BodyLabel,
        CaptionLabel,
        ExpandSettingCard,
        AppIcon,
        IndeterminateProgressBar,
        PasswordLineEdit,
        PrimaryPushButton,
        PushButton,
        SwitchButton,
    )

    _UI_AVAILABLE = True
except Exception:  # noqa: BLE001
    ExpandSettingCard = None  # type: ignore

from .login import (  # noqa: E402 — 须在 _UI_AVAILABLE 探测后导入，避免无 Qt 环境连锁失败
    DEFAULT_POLL_INTERVAL,
    FEISHU_BASE_URL,
    PLUGIN_NAME,
    fetch_qr,
    poll_once,
    save_credentials,
    wait_gateway_connected,
)

_LABEL_MIN_WIDTH = 120
_QR_DISPLAY_WIDTH = 280
_SCAN_BTN_WIDTH = 120
_MAX_POLL_SECONDS = 300  # 扫码时长上限（服务端 expires_in 600s）


def _read_config() -> dict:
    from drifox_zero.sdk import caps_for

    read = caps_for("plugin.config.read", plugin=PLUGIN_NAME, surface="ui")
    return {
        "enabled": bool(read("enabled")),
        "app_id": str(read("app_id") or ""),
        "app_secret": str(read("app_secret") or ""),
    }


def _write_config(values: dict) -> None:
    from drifox_zero.sdk import caps_for

    write = caps_for("plugin.config.write", plugin=PLUGIN_NAME, surface="ui")
    if not write or not write(values):
        raise RuntimeError("保存网关配置失败")


if _UI_AVAILABLE:

    # 存活的轮询线程强引用（QThread 被 GC 会崩：Destroyed while thread is still running）
    _WORKERS: set = set()


    class _FieldRow(QWidget):
        """字段行：左侧定宽 label，右侧控件撑满剩余宽度。"""

        def __init__(self, label_text: str, control: Any, parent=None):
            super().__init__(parent)
            layout = QHBoxLayout(self)
            layout.setContentsMargins(0, 4, 0, 4)
            layout.setSpacing(12)
            label = BodyLabel(label_text, self)
            label.setMinimumWidth(_LABEL_MIN_WIDTH)
            layout.addWidget(label, 0, Qt.AlignLeft | Qt.AlignVCenter)
            layout.addWidget(control, 1)

    class _LoginWorker(QThread):
        """后台扫码流程：设备授权取二维码 → 按 interval 轮询直到成功/拒绝/过期。

        飞书特例：slow_down 时轮询间隔 +5s（RFC 8628）；lark 品牌租户按服务端
        指示切 baseUrl 后继续 poll。只发信号不碰控件。
        """

        qr_ready = pyqtSignal(bytes)
        status_text = pyqtSignal(str)
        finished_state = pyqtSignal(bool, str)  # (成功, 文案)

        def __init__(self, parent=None):
            super().__init__(parent)
            self._cancelled = False
            self.saved = False
            self.finished.connect(self._retire)

        def _retire(self) -> None:
            # 扫码区可能已关闭，直到线程真正退出才释放强引用。
            _WORKERS.discard(self)
            self.deleteLater()

        def cancel(self) -> None:
            self._cancelled = True

        def run(self) -> None:
            try:
                device_code, _qr_url, png = fetch_qr()
            except Exception as e:  # noqa: BLE001 — 取码失败一律人话回显
                self.finished_state.emit(False, f"获取二维码失败：{e}")
                return
            if self._cancelled:
                return
            self.qr_ready.emit(png)
            self.status_text.emit("请用飞书 App 扫码，并在手机上确认创建应用")

            started = time.monotonic()
            interval = DEFAULT_POLL_INTERVAL
            base_url = FEISHU_BASE_URL
            failures = 0
            while True:
                if self._cancelled:
                    self.finished_state.emit(False, "已取消")
                    return
                if time.monotonic() - started > _MAX_POLL_SECONDS:
                    self.finished_state.emit(False, "等待超时，请点「刷新二维码」")
                    return
                try:
                    data = poll_once(device_code, base_url)
                except Exception as e:  # noqa: BLE001 — 网络/服务端抖动继续下一轮
                    failures += 1
                    logger.debug(f"[{PLUGIN_NAME}] 扫码轮询失败（{failures}）：{e}")
                    if failures >= 10:
                        self.finished_state.emit(False, f"轮询连续失败：{e}")
                        return
                    time.sleep(interval)
                    continue
                if self._cancelled:
                    return  # 等待网络期间关窗，丢弃迟到的登录结果。
                failures = 0
                base_url = data["base_url"]  # lark 品牌切换后沿用新 baseUrl

                status = data["status"]
                if status == "success":
                    try:
                        tip = save_credentials(data["app_id"], data["app_secret"])
                    except Exception as e:  # noqa: BLE001 — 写盘/重连失败单独提示
                        self.finished_state.emit(False, f"保存凭据失败：{e}")
                        return
                    tip += " 应用需到飞书开放平台完成发布审批后生效。"
                    self.saved = True
                    # 凭据已落盘；等网关真正连接成功再回成功态（未启用网关时直接成功）
                    self.status_text.emit("凭据已保存，正在连接网关…")
                    if wait_gateway_connected(cancel_check=lambda: self._cancelled):
                        self.finished_state.emit(True, tip)
                    else:
                        self.finished_state.emit(
                            False,
                            "网关连接超时（凭据已保存），可稍后在网关面板查看状态",
                        )
                    return
                if status == "access_denied":
                    reason = data.get("error_description") or "授权被拒绝"
                    self.finished_state.emit(False, f"登录未完成：{reason}")
                    return
                if status == "expired_token":
                    self.finished_state.emit(False, "二维码已过期，请点「刷新二维码」")
                    return
                if status == "slow_down":
                    interval += 5.0  # RFC 8628：服务端要求放慢轮询
                # waiting → 继续轮询
                time.sleep(interval)

            # pragma: no cover — 循环必经终态返回

    class _LoginDialog(QWidget):
        """在登录按钮下展开，随卡片关闭，异步结果只回到发起卡。"""

        def __init__(self, parent=None, on_success=None):
            super().__init__(parent.view if parent else None)
            self._owner = parent
            self._on_success = on_success
            self._closed = False
            layout = QVBoxLayout(self)
            layout.setContentsMargins(0, 4, 0, 8)
            layout.setSpacing(8)
            actions = QHBoxLayout()
            title = BodyLabel("飞书扫码登录", self)
            title.setStyleSheet("font-weight: 600; font-size: 15px;")
            actions.addWidget(title)
            actions.addStretch(1)
            self._retry = PrimaryPushButton("刷新二维码", self)
            self._retry.clicked.connect(self._start_login)
            actions.addWidget(self._retry)
            self._close = PushButton("关闭", self)
            self._close.clicked.connect(self.close)
            actions.addWidget(self._close)
            layout.addLayout(actions)

            self._status = BodyLabel("正在连接…", self)
            self._status.setWordWrap(True)
            self._status.setTextFormat(Qt.PlainText)
            self._status.setTextInteractionFlags(Qt.TextSelectableByMouse)
            layout.addWidget(self._status)
            self._image_label = QLabel(self)
            self._image_label.setAlignment(Qt.AlignCenter)
            self._image_label.setStyleSheet(
                "background: rgba(68,139,220,0.08); padding: 10px; border-radius: 10px;"
            )
            layout.addWidget(self._image_label)
            self._progress = IndeterminateProgressBar(self)
            layout.addWidget(self._progress)
            self._start_login()

        def _fit(self):
            if self._owner and not self._closed:
                self.layout().invalidate()
                self._owner._adjustViewSize()

        def _start_login(self) -> None:
            self._retry.hide()
            self._image_label.setMinimumHeight(_QR_DISPLAY_WIDTH + 20)
            self._image_label.setText("正在获取二维码…")
            self._status.setText("正在建立扫码会话…")
            self._progress.show()
            self._progress.start()
            self._worker = _LoginWorker()
            self._worker.qr_ready.connect(self._on_qr)
            self._worker.status_text.connect(self._status.setText)
            self._worker.finished_state.connect(self._on_finished)
            _WORKERS.add(self._worker)
            self._worker.start()
            self._fit()

        def _on_qr(self, png: bytes) -> None:
            if self._closed:
                return
            try:
                pm = QPixmap()
                if pm.loadFromData(png):
                    self._image_label.setPixmap(
                        pm.scaledToWidth(_QR_DISPLAY_WIDTH, Qt.SmoothTransformation)
                    )
                    self._fit()
                    return
            except Exception:  # noqa: BLE001 — 渲染失败退回文字提示
                pass
            self._image_label.setText("二维码渲染失败，请重试")

        def _on_finished(self, ok: bool, message: str) -> None:
            if self._closed:
                return
            self._progress.stop()
            self._progress.hide()
            self._status.setText(message)
            if not ok:
                self._image_label.setMinimumHeight(0)
                self._image_label.setText("凭据已保存" if self._worker.saved else "本次扫码已结束")
                self._retry.setVisible(not self._worker.saved)
                self._fit()
                return
            try:
                if self._on_success is not None:
                    self._on_success()
            except Exception:  # noqa: BLE001 — 回显失败不影响登录结果
                pass
            self._fit()
            QTimer.singleShot(1000, self.close)

        def keyPressEvent(self, event):
            if event.key() == Qt.Key_Escape:
                self.close()
                return
            super().keyPressEvent(event)

        def hideEvent(self, event):
            super().hideEvent(event)
            if self._closed:
                return
            self._closed = True
            self._worker.cancel()
            self._progress.stop()
            if self._owner:
                card = self._owner
                card._login = None
                card._scan_btn.setEnabled(True)
                card.viewLayout.removeWidget(self)
                self.deleteLater()
                card._adjustViewSize()

    class FeishuConfigCard(ExpandSettingCard):
        """飞书网关配置卡：开关 + 扫码登录 + 凭据显示。

        构造签名 (parent=None) 满足 register_settings_card 的 widget_class 约定。
        """

        def __init__(self, parent=None):
            super().__init__(
                AppIcon.MESSAGE,
                "飞书机器人配置",
                "扫码登录后打开开关即可收发消息",
                parent,
            )
            self.viewLayout.setContentsMargins(48, 8, 48, 8)
            self.viewLayout.setSpacing(4)

            # ── 开关（挂 header 右侧，与 E1 自动卡一致） ──
            self._switch = SwitchButton(self.card)
            self._switch.setOnText("启用飞书网关")
            self._switch.setOffText("启用飞书网关")
            self._switch.checkedChanged.connect(self._on_toggle)
            self.addWidget(self._switch)

            # ── 扫码登录 ──
            self._login = None
            self._scan_btn = PrimaryPushButton("扫码登录", self.view)
            self._scan_btn.setFixedWidth(_SCAN_BTN_WIDTH)
            self._scan_btn.clicked.connect(self._on_scan)
            holder = QWidget(self.view)
            holder_layout = QHBoxLayout(holder)
            holder_layout.setContentsMargins(0, 0, 0, 0)
            holder_layout.setSpacing(12)
            holder_layout.addWidget(self._scan_btn)
            self._state_hint = CaptionLabel("", holder)
            self._state_hint.setWordWrap(True)
            self._state_hint.setTextFormat(Qt.PlainText)
            holder_layout.addWidget(self._state_hint, 1)
            self.viewLayout.addWidget(_FieldRow("登录", holder, self.view))

            # ── 凭据（只读展示：写入只走扫码，避免手填格式错） ──
            self._app_id_edit = PasswordLineEdit(self.view)
            self._app_id_edit.setPlaceholderText("扫码登录后自动写入")
            self._app_id_edit.setEnabled(False)
            self.viewLayout.addWidget(_FieldRow("App ID", self._app_id_edit, self.view))

            self._app_secret_edit = PasswordLineEdit(self.view)
            self._app_secret_edit.setPlaceholderText("扫码登录后自动写入")
            self._app_secret_edit.setEnabled(False)
            self.viewLayout.addWidget(_FieldRow("App Secret", self._app_secret_edit, self.view))

            hint = CaptionLabel(
                "扫码将创建（或增量更新）飞书应用并申请收发消息所需权限；"
                "首次使用需到飞书开放平台完成发布审批。",
                self.view,
            )
            hint.setWordWrap(True)
            self.viewLayout.addWidget(_FieldRow("", hint, self.view))

            self._echo()

        # ── 回显 ────────────────────────────────────────────

        def _echo(self) -> None:
            cfg = _read_config()
            self._switch.blockSignals(True)
            self._ready = all(str(cfg.get(key) or "").strip() for key in ('app_id', 'app_secret'))
            self._switch.setChecked(cfg["enabled"])
            self._show_state()
            self._switch.blockSignals(False)
            self._app_id_edit.setText(cfg["app_id"])
            self._app_id_edit.setCursorPosition(0)
            self._app_secret_edit.setText(cfg["app_secret"])
            self._app_secret_edit.setCursorPosition(0)

        # ── 事件 ────────────────────────────────────────────

        def _show_state(self, error: str = "") -> None:
            self._scan_btn.setText("重新扫码" if self._ready else "扫码登录")
            if error:
                if not self.isExpand:
                    self.setExpand(True)
                message, color = error, "217,78,88"
            elif not self._ready:
                message, color = "等待扫码 · 登录后可启用网关", "62,132,215"
            elif self._switch.isChecked():
                message, color = "凭据已保存 · 网关开关已开启", "35,168,113"
            else:
                message, color = "凭据已保存 · 请开启右上方开关", "62,132,215"
            self._state_hint.setText(message)
            self._state_hint.setStyleSheet(
                f"background: rgba({color},0.12); padding: 7px 10px; border-radius: 6px;"
            )

        def _on_toggle(self, checked: bool) -> None:
            if checked and not self._ready:
                blocked = self._switch.blockSignals(True)
                self._switch.setChecked(False)
                self._switch.blockSignals(blocked)
                self._show_state("尚未登录，请先扫码再开启")
                self._scan_btn.setFocus()
                return
            # 保存后宿主按本次变更统一启停，避免重复连接。
            try:
                _write_config({"enabled": bool(checked)})
                self._show_state()
            except RuntimeError as exc:
                logger.warning(f"[{PLUGIN_NAME}] {exc}")
                blocked = self._switch.blockSignals(True)
                self._switch.setChecked(not checked)
                self._show_state("开关未保存，请检查配置授权后重试")
                self._switch.blockSignals(blocked)
                return

        def _on_scan(self) -> None:
            if self._login:
                return
            self._scan_btn.setEnabled(False)
            self._login = _LoginDialog(self, on_success=self._on_login_success)
            self.viewLayout.insertWidget(1, self._login)
            self._login.show()
            self._adjustViewSize()
            self._login._close.setFocus()
            # 只在主动展开时定位，后续异步结果不得改变用户滚动位置。
            outer = self.parentWidget()
            while outer:
                if isinstance(outer, QScrollArea):
                    outer.ensureWidgetVisible(self._login, 8, 24)
                    break
                outer = outer.parentWidget()

        def _on_login_success(self) -> None:
            self._echo()
            self._state_hint.setText("扫码成功 · " + self._state_hint.text())


else:  # pragma: no cover — 仅在宿主缺少 UI SDK 时走到

    class FeishuConfigCard:  # type: ignore[no-redef]
        def __init__(self, parent=None):
            raise RuntimeError("宿主 UI SDK 不可用，无法构建飞书网关配置卡")
