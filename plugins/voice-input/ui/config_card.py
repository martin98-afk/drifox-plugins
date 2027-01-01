# -*- coding: utf-8 -*-
"""voice-input 自绘设置卡：听写引擎 + 双平台 Key/模型 + 连通性测试。

为什么不用 E1 自动卡（plugin.json config_schema）：
自动卡只有 text/password/select/link 等字段，塞不进「测试连接」按钮——
而这一卡的配置全是外部服务凭据，填完不验证，用户只能等到真说话时才发现
Key 无效或模型名写错。自绘卡按更高 priority 覆盖自动卡，config_schema 里
两条 link 字段（获取 Key）在本卡内以行尾外链形式补回。

测试语义（真实请求，可能计费）：
- 生成 1 秒 440Hz 音调 WAV → 上传到当前引擎的识别端点
- 响应含识别字段且无错误时判可用；识别文本为空属正常（测试音频不是人声）
- auto 模式下按链依次试，任一成功即通过，全失败时合并展示两条原因
"""

from __future__ import annotations

from typing import Any, List, Tuple

from loguru import logger

from .local_recognizer import LOCAL_KEY, LOCAL_SERVICE, local_enabled, recognize, supported
from .host_source import HOST_CONFIG_ERROR, HOST_MODEL_KEY, HOST_PROVIDER_KEY, host_models, host_providers, resolve_override

_UI_AVAILABLE = False
try:  # 宿主提供 UI SDK；缺失时降级不注册卡
    from PyQt5.QtCore import QEvent, QObject, Qt, pyqtSignal
    from PyQt5.QtWidgets import QGridLayout, QHBoxLayout, QSizePolicy, QWidget, QWIDGETSIZE_MAX
    from drifox_zero.sdk import (
        BodyLabel,
        ComboBox,
        ExpandSettingCard,
        AppIcon,
        HyperlinkButton,
        PasswordLineEdit,
        PrimaryPushButton,
        PushButton,
        SwitchButton,
    )

    _UI_AVAILABLE = True
except Exception:  # noqa: BLE001
    ExpandSettingCard = None  # type: ignore

PLUGIN_NAME = "voice-input"

_LABEL_MIN_WIDTH = 120
_TEST_BTN_WIDTH = 110
_RESET_BTN_WIDTH = 120

# 语音识别模型预设（与 config_schema 保持一致）
_MODEL_PRESETS: List[Tuple[str, str]] = [
    ("Qwen/Qwen3-ASR-1.7B", "Qwen3-ASR（推荐）"),
    ("FunAudioLLM/SenseVoiceSmall", "SenseVoice-Small"),
    ("XingChenAGI/XingChenASR-V3.2", "星尘 ASR V3.2"),
    ("XingChenAGI/XingChenASR-V3.2-Ultra", "星尘 ASR V3.2 Ultra"),
    ("XingChenAGI/XingChenASR-Diarize-V3.0", "星尘 ASR 说话人分离"),
]
_DEFAULT_MODEL = "Qwen/Qwen3-ASR-1.7B"

# Key 获取页（与 config_schema 的 link 字段同源）
_SF_KEY_URL = "https://cloud.siliconflow.cn/account/ak"
_MM_KEY_URL = "https://platform.minimaxi.com/user-center/basic-information/interface-key"


if _UI_AVAILABLE:


    class _FieldRow(QWidget):
        """窄卡把输入控件放在标签下方，获取密钥的链接随标签走。"""

        def __init__(self, label_text: str, control: Any, parent=None, link=None):
            super().__init__(parent)
            self.label = BodyLabel(label_text, self)
            self.label.setMinimumWidth(_LABEL_MIN_WIDTH)
            self.label.setBuddy(control)
            self.control = control
            self.link = link
            self.grid = QGridLayout(self)
            self.grid.setContentsMargins(0, 4, 0, 4)
            self.grid.setHorizontalSpacing(10)
            self.grid.setVerticalSpacing(4)
            self.stacked = None
            if not isinstance(control, SwitchButton):
                control.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
            self.arrange(False)

        def arrange(self, narrow):
            stacked = narrow and not isinstance(self.control, SwitchButton)
            if self.stacked == stacked:
                return
            self.stacked = stacked
            for item in (self.label, self.control, self.link):
                if item is not None:
                    self.grid.removeWidget(item)
            self.grid.setColumnStretch(0, int(stacked))
            self.grid.setColumnStretch(1, int(not stacked))
            self.grid.addWidget(self.label, 0, 0, Qt.AlignLeft | Qt.AlignVCenter)
            if stacked:
                self.grid.addWidget(self.control, 1, 0, 1, 2)
            else:
                self.grid.addWidget(self.control, 0, 1)
            if self.link:
                self.grid.addWidget(self.link, 0, 1 if stacked else 2, Qt.AlignRight | Qt.AlignVCenter)
            self.grid.invalidate()
            self.updateGeometry()

    class _AsrProbeWorker(QObject):
        """连通性探测：按引擎链依次发真实上传请求。"""

        done = pyqtSignal(bool, str)

        def __init__(self, chain: List[Tuple[str, str, str, str]], parent=None):
            super().__init__(parent)
            self._chain = list(chain)

        def start(self):
            from threading import Thread

            Thread(target=self.run, name="voice-input-probe", daemon=True).start()

        def run(self) -> None:  # noqa: C901 — 单链短流程，拆开反而碎
            import os
            import time

            from .cloud_recognizer import make_probe_wav, probe_asr

            if not self._chain:
                self.done.emit(False, "未配置任何引擎的 API Key")
                return

            errors: List[str] = []
            for url, model, key, name in self._chain:
                wav = ""
                started = time.monotonic()
                try:
                    if url is None:
                        detail = recognize()
                    else:
                        wav = make_probe_wav()
                        detail = probe_asr(url, model, key, wav)
                except Exception as e:  # noqa: BLE001 — 逐条收集，最后合并展示
                    detail = str(e).replace(key, "••••") if key else str(e)
                    errors.append(f"{name}：{detail}")
                    continue
                finally:
                    if wav:
                        try:
                            os.remove(wav)
                        except OSError:
                            pass
                elapsed = int((time.monotonic() - started) * 1000)
                self.done.emit(True, f"{name} {detail} · {elapsed} ms")
                return
            self.done.emit(False, "；".join(errors))

    class _VoiceInputConfigCard(ExpandSettingCard):
        """语音听写配置卡：引擎 + 双平台 Key/模型 + 测试连接 + 恢复默认。"""

        def __init__(self, parent=None):
            super().__init__(
                AppIcon.MUSIC,
                "语音听写配置",
                "本机普通话识别不上传音频。测试云端连接会上传 1 秒合成音调。",
                parent,
            )
            self.card.contentLabel.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
            self._layout_width = 0
            self._result_ok = None
            self.viewLayout.setContentsMargins(48, 8, 48, 8)
            self.viewLayout.setSpacing(4)

            self._probe = None
            self._sf_rows: List[QWidget] = []
            self._mm_rows: List[QWidget] = []

            # ── 配置来源（主程序服务商 / 插件自定义） ──
            self._local = SwitchButton("仅在这台 Mac 上识别普通话", self.view)
            self._local.setToolTip("需要 macOS 26、Xcode 命令行工具和已安装的简体中文语音模型。关闭后恢复原云端配置。")
            self._local.checkedChanged.connect(self._on_local_changed)
            self._local_row = _FieldRow("本机识别", self._local, self.view)
            self.viewLayout.addWidget(self._local_row)
            self._source_combo = ComboBox(self.view)
            self._source_combo.addItem("插件自定义", userData="")
            for config_id, label in host_providers(PLUGIN_NAME):
                self._source_combo.addItem(label, userData=config_id)
            self._source_combo.setToolTip(
                "选主程序语音识别实例时，仅使用该实例的端点、模型和 Key。"
            )
            self._source_combo.currentIndexChanged.connect(self._on_source_changed)
            self._source_row = _FieldRow("云端配置来源", self._source_combo, self.view)
            self.viewLayout.addWidget(self._source_row)

            self._source_model_combo = ComboBox(self.view)
            self._source_model_combo.setToolTip("所选语音识别实例的具体模型；不使用宿主实例时不可用。")
            self._source_model_combo.currentIndexChanged.connect(self._on_source_model_changed)
            self._source_model_row = _FieldRow("实例模型", self._source_model_combo, self.view)
            self.viewLayout.addWidget(self._source_model_row)

            # ── 识别引擎 ──
            self._provider_combo = ComboBox(self.view)
            self._provider_combo.addItem("自动 · 硅基流动 → MiniMax", userData="auto")
            self._provider_combo.addItem("仅硅基流动", userData="siliconflow")
            self._provider_combo.addItem("仅 MiniMax", userData="minimax")
            self._provider_combo.currentIndexChanged.connect(self._on_provider_changed)
            self._provider_row = _FieldRow("识别引擎", self._provider_combo, self.view)
            self.viewLayout.addWidget(self._provider_row)

            # ── 硅基流动 ──
            self._sf_key = PasswordLineEdit(self.view)
            self._sf_key.setClearButtonEnabled(True)
            self._sf_key.setPlaceholderText("免费模型不消耗余额")
            self._sf_key.editingFinished.connect(
                lambda: self._save("siliconflow_api_key", self._sf_key.text().strip())
            )
            sf_link = HyperlinkButton(_SF_KEY_URL, "获取 Key", self.view, icon=AppIcon.LINK)
            sf_link.setToolTip("前往硅基流动创建 API Key")
            self._sf_rows.append(
                _FieldRow("硅基流动 Key", self._sf_key, self.view, sf_link)
            )

            self._sf_model = ComboBox(self.view)
            for value, label in _MODEL_PRESETS:
                self._sf_model.addItem(label, userData=value)
            self._sf_model.setToolTip("预置项均为免费模型")
            self._sf_model.currentIndexChanged.connect(self._on_sf_model_changed)
            self._sf_rows.append(_FieldRow("硅基流动模型", self._sf_model, self.view))

            # ── MiniMax ──
            self._mm_key = PasswordLineEdit(self.view)
            self._mm_key.setClearButtonEnabled(True)
            self._mm_key.setPlaceholderText("自动模式下作为备用引擎")
            self._mm_key.editingFinished.connect(
                lambda: self._save("minimax_api_key", self._mm_key.text().strip())
            )
            mm_link = HyperlinkButton(_MM_KEY_URL, "获取 Key", self.view, icon=AppIcon.LINK)
            mm_link.setToolTip("前往 MiniMax 开放平台创建 API Key")
            self._mm_rows.append(
                _FieldRow("MiniMax Key", self._mm_key, self.view, mm_link)
            )

            for row in self._sf_rows + self._mm_rows:
                self.viewLayout.addWidget(row)

            # ── 底部：测试连接 + 结果 + 恢复默认 ──
            action_row = QWidget(self.view)
            action_layout = QHBoxLayout(action_row)
            action_layout.setContentsMargins(0, 4, 0, 4)
            action_layout.setSpacing(12)
            self._test_btn = PrimaryPushButton("测试连接", action_row)
            self._test_btn.setFixedWidth(_TEST_BTN_WIDTH)
            self._test_btn.clicked.connect(self._on_test)
            self._test_result = BodyLabel("", self.view)
            self._test_result.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
            self._test_result.hide()
            self._test_result.setTextFormat(Qt.PlainText)
            self._test_result.setWordWrap(True)
            self._test_result.setTextInteractionFlags(Qt.TextSelectableByMouse)
            self._revision = 0
            self._tested_revision = None
            for control in (self._sf_key, self._mm_key):
                control.textChanged.connect(self._invalidate_probe)
            self._reset_btn = PushButton("恢复默认", action_row)
            self._reset_btn.setFixedWidth(_RESET_BTN_WIDTH)
            self._reset_btn.clicked.connect(self._on_reset)
            action_layout.addWidget(self._test_btn)
            action_layout.addStretch(1)
            action_layout.addWidget(self._reset_btn)
            self.viewLayout.addWidget(action_row)
            self.viewLayout.addWidget(self._test_result)
            self._rows = self.view.findChildren(_FieldRow)
            self.card.titleLabel.installEventFilter(self)
            self._sync_colors()
            self._echo()
            self._layout_for_width(self.width())

        def eventFilter(self, source, event):
            if (event.type() == QEvent.PaletteChange and hasattr(self, "_rows")
                    and source is self.card.titleLabel):
                self._sync_colors()
            return super().eventFilter(source, event)

        def _sync_colors(self):
            self._dark = self.card.titleLabel.palette().windowText().color().lightness() > 128
            label, muted = ("#d5d9e1", "#9aa1ae") if self._dark else ("#394250", "#6a707b")
            self.card.contentLabel.setStyleSheet(f"color: {muted};")
            for row in self._rows:
                row.label.setStyleSheet(f"QLabel {{color:{label};}} QLabel:disabled {{color:{muted};}}")
            if not self._test_result.isHidden():
                self._style_result()

        def resizeEvent(self, event):
            super().resizeEvent(event)
            if hasattr(self, "_rows") and self.width() != self._layout_width:
                self._layout_for_width(self.width())

        def _layout_for_width(self, width):
            self._layout_width = width
            margin = 48 if width >= 600 else 20 if width >= 400 else 14
            self.viewLayout.setContentsMargins(margin, 12, margin, 14)
            self.viewLayout.setSpacing(6 if width < 500 else 4)
            for row in self._rows:
                row.arrange(width < 500)
            switch_text = "普通话" if width < 460 else "仅在这台 Mac 上识别普通话"
            self._local.setOnText(switch_text)
            self._local.setOffText(switch_text)
            self._test_btn.setFixedWidth(96 if width < 360 else _TEST_BTN_WIDTH)
            self._reset_btn.setFixedWidth(100 if width < 360 else _RESET_BTN_WIDTH)
            self._caption()
            self._size_result()
            self._adjustViewSize()

        def _caption(self):
            if self._local.isChecked():
                self.setContent("本机普通话 · 音频不上传")
            elif self.width() < 500:
                self.setContent("云端测试上传 1 秒合成音")
            else:
                self.setContent("云端听写 · 测试连接将上传 1 秒合成音调")

        def _size_result(self):
            if self._test_result.isHidden():
                return
            margins = self.viewLayout.contentsMargins()
            width = self._layout_width - margins.left() - margins.right()
            result = self._test_result
            result.setMinimumHeight(0)
            result.setMaximumHeight(QWIDGETSIZE_MAX)
            result.setFixedHeight(max(36, result.heightForWidth(max(1, width))))

        # ── 回显 ────────────────────────────────────────────

        def _echo(self) -> None:
            from drifox_zero.sdk import caps_for

            read = caps_for("plugin.config.read", plugin="voice-input", surface="ui")
            self._local.blockSignals(True)
            self._local.setChecked(local_enabled(read))
            self._local.blockSignals(False)
            provider = str(read("provider", "") or "auto")
            sf_key = str(read("siliconflow_api_key", "") or "")
            sf_model = str(read("siliconflow_model", "") or "") or _DEFAULT_MODEL
            mm_key = str(read("minimax_api_key", "") or "")

            index = self._provider_combo.findData(provider)
            self._provider_combo.blockSignals(True)
            self._provider_combo.setCurrentIndex(index if index >= 0 else 0)
            self._provider_combo.blockSignals(False)

            self._sf_key.blockSignals(True)
            self._sf_key.setText(sf_key)
            self._sf_key.blockSignals(False)
            self._mm_key.blockSignals(True)
            self._mm_key.setText(mm_key)
            self._mm_key.blockSignals(False)

            self._sf_model.blockSignals(True)
            model_index = self._sf_model.findData(sf_model)
            if model_index < 0:
                # 存量手填值不在预置表里：补一项保住显示，不静默换成其他模型
                self._sf_model.addItem(sf_model, userData=sf_model)
                model_index = self._sf_model.count() - 1
            self._sf_model.setCurrentIndex(model_index)
            self._sf_model.blockSignals(False)

            # 宿主语音实例（两级）：兼容旧值 `config_id:model` → 拆成实例 + 模型
            host_provider = str(read(HOST_PROVIDER_KEY, "") or "").strip()
            host_model = str(read(HOST_MODEL_KEY, "") or "").strip()
            if not host_model and ":" in host_provider:
                host_provider, host_model = host_provider.split(":", 1)
            source_index = self._source_combo.findData(host_provider) if host_provider else 0
            if host_provider and source_index < 0:
                self._source_combo.addItem(
                    f"⚠ 已失效的宿主实例（{host_provider[:8]}）", userData=host_provider
                )
                source_index = self._source_combo.count() - 1
            self._source_combo.blockSignals(True)
            self._source_combo.setCurrentIndex(source_index if source_index >= 0 else 0)
            self._source_combo.blockSignals(False)
            self._refill_source_models(str(self._source_combo.currentData() or ""), host_model)

            self._apply_engine_state()

        def _refill_source_models(self, config_id: str, selected: str = "") -> None:
            """按语音实例重填模型下拉；不使用宿主实例（config_id 空）时置灰。"""
            self._source_model_combo.blockSignals(True)
            self._source_model_combo.clear()
            if config_id:
                self._source_model_combo.addItem("使用实例默认模型", userData="")
            for name, is_current in host_models(PLUGIN_NAME, config_id):
                label = f"{name}（当前）" if is_current else name
                self._source_model_combo.addItem(label, userData=name)
            if selected:
                idx = self._source_model_combo.findData(selected)
                if idx < 0:
                    self._source_model_combo.insertItem(0, selected, userData=selected)
                    idx = 0
                self._source_model_combo.setCurrentIndex(idx)
            elif config_id:
                self._source_model_combo.setCurrentIndex(0)
            self._source_model_combo.blockSignals(False)
            self._source_model_row.setEnabled(bool(config_id) and self._source_model_combo.count() > 0)

        def _current_model(self) -> str:
            data = self._sf_model.currentData()
            return str(data) if data else _DEFAULT_MODEL

        # ── 引擎联动 ────────────────────────────────────────

        def _apply_engine_state(self) -> None:
            """切换来源时隐藏另一套配置；自定义模式下保留平台置灰规则。"""
            local = self._local.isChecked()
            self._caption()
            self._local_row.setEnabled(local or supported())
            self._source_row.setEnabled(not local)
            self._provider_row.setEnabled(not local)
            self._source_model_row.setEnabled(not local and self._source_model_combo.count() > 0)
            if self._test_btn.isEnabled():
                self._test_btn.setText("检查本机" if local else "测试连接")
            host_mode = bool(self._source_combo.currentData())
            self._source_model_row.setVisible(host_mode)
            self._provider_row.setVisible(not host_mode)
            provider = str(self._provider_combo.currentData() or "auto")
            for row in self._sf_rows:
                row.setVisible(not host_mode)
                row.setEnabled(not local and provider in ("auto", "siliconflow"))
            for row in self._mm_rows:
                row.setVisible(not host_mode)
                row.setEnabled(not local and provider in ("auto", "minimax"))
            self._adjustViewSize()

        # ── 事件 ────────────────────────────────────────────

        def _on_local_changed(self, checked: bool) -> None:
            if not self._save_fields({LOCAL_KEY: checked}):
                self._echo()
                return
            self._apply_engine_state()

        def _on_source_changed(self, _index: int) -> None:
            config_id = str(self._source_combo.currentData() or "")
            if not self._save_fields({HOST_PROVIDER_KEY: config_id, HOST_MODEL_KEY: ""}):
                self._echo()
                return
            self._refill_source_models(config_id)
            self._apply_engine_state()

        def _on_source_model_changed(self, _index: int) -> None:
            model = str(self._source_model_combo.currentData() or "")
            config_id = str(self._source_combo.currentData() or "")
            if not self._save_fields({HOST_PROVIDER_KEY: config_id, HOST_MODEL_KEY: model}):
                self._echo()

        def _on_provider_changed(self, _index: int) -> None:
            if not self._save("provider", str(self._provider_combo.currentData() or "auto")):
                self._echo()
                return
            self._apply_engine_state()

        def _on_sf_model_changed(self, _index: int) -> None:
            data = str(self._sf_model.currentData() or "")
            if data and not self._save("siliconflow_model", data):
                self._echo()

        # ── 连通性测试 ──────────────────────────────────────

        def _probe_chain(self) -> List[Tuple[str, str, str, str]]:
            """按当前 UI 值（不是已存值）组装探测链：[(url, model, key, 名称), ...]。"""
            from . import _build_chain

            if self._local.isChecked():
                return [LOCAL_SERVICE]
            provider = str(self._provider_combo.currentData() or "auto")
            host_query = str(self._source_combo.currentData() or "").strip()
            host_model = str(self._source_model_combo.currentData() or "").strip()
            if host_query:
                full_query = f"{host_query}:{host_model}" if host_model else host_query
                host = resolve_override(PLUGIN_NAME, full_query)
                if not host:
                    return []
                return [(host["api_url"], host["api_model"], host["api_key"], host["name"])]
            return _build_chain({
                "provider": provider,
                "sf_key": self._sf_key.text().strip(),
                "sf_model": self._current_model(),
                "mm_key": self._mm_key.text().strip(),
            })

        def _on_test(self) -> None:
            chain = self._probe_chain()
            if not chain:
                provider = self._provider_combo.currentData()
                if self._source_combo.currentData():
                    message = HOST_CONFIG_ERROR
                elif provider == "minimax":
                    message = "请先填写 MiniMax Key"
                    self._mm_key.setFocus()
                else:
                    message = "请先填写硅基流动 Key" if provider == "siliconflow" else "请至少填写一个引擎的 Key"
                    self._sf_key.setFocus()
                self._show_probe(False, message)
                return
            self._tested_revision = self._revision
            self._test_btn.setEnabled(False)
            self._test_btn.setText("测试中…")
            self._clear_result()
            self._probe = _AsrProbeWorker(chain)
            self._probe.done.connect(self._on_probe_done, Qt.QueuedConnection)
            self._probe.start()

        def _on_probe_done(self, ok: bool, message: str) -> None:
            self._probe = None
            self._test_btn.setEnabled(True)
            self._test_btn.setText("检查本机" if self._local.isChecked() else "测试连接")
            if self._tested_revision == self._revision:
                self._show_probe(ok, message)
            elif not self._test_result.text():
                self._show_probe(None, "配置已变更，请重新测试")

        def _show_probe(self, ok: bool | None, message: str) -> None:
            prefix = "" if ok is None else "✓  " if ok else "✗  "
            self._test_result.setText(prefix + message)
            self._test_result.setToolTip(message)
            self._result_ok = ok
            self._style_result()
            self._test_result.show()
            self._size_result()
            self._adjustViewSize()

        def _style_result(self):
            dark = self._dark
            fg, bg = {
                True: ("#9ce7c7", "#203e36") if dark else ("#136447", "#e5f6ef"),
                False: ("#ffc4c1", "#492d34") if dark else ("#9b2936", "#fcecef"),
                None: ("#cbdcf9", "#27384e") if dark else ("#274e83", "#e9f2ff"),
            }[self._result_ok]
            self._test_result.setStyleSheet(
                f"color:{fg}; background:{bg}; border-radius:7px; padding:8px 12px;"
            )

        def _clear_result(self):
            self._test_result.hide()
            self._test_result.clear()
            self._test_result.setToolTip("")
            self._adjustViewSize()

        def _invalidate_probe(self):
            self._revision += 1
            self._clear_result()

        def _on_reset(self) -> None:
            keys = ("provider", "siliconflow_model", "siliconflow_api_key", "minimax_api_key", HOST_PROVIDER_KEY, HOST_MODEL_KEY)
            if self._save_fields({**dict.fromkeys(keys, ""), LOCAL_KEY: supported()}):
                self._echo()

        def _save(self, key: str, value: str) -> bool:
            return self._save_fields({key: value})

        def _save_fields(self, values) -> bool:
            self._invalidate_probe()
            try:
                from drifox_zero.sdk import caps_for

                write = caps_for("plugin.config.write", plugin="voice-input", surface="ui")
                if write and write(values):
                    return True
            except Exception:
                logger.warning("[voice-input] 配置保存失败")
            self._show_probe(False, "设置未保存，请检查配置写入授权后重试")
            return False


else:  # pragma: no cover — 仅在宿主缺少 UI SDK 时走到

    class _VoiceInputConfigCard:  # type: ignore[no-redef]
        def __init__(self, parent=None):
            raise RuntimeError("宿主 UI SDK 不可用，无法构建语音听写配置卡")
