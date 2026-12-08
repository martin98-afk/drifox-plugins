# -*- coding: utf-8 -*-
"""meeting-notes 自绘设置卡：识别模型下拉、纪要模型下拉、提示词可视化编辑。

为什么不用 E1 自动卡：
- 「纪要模型」需要按用户实际配置的服务商/模型动态出下拉项，config_schema
  的 select 是静态 JSON，列不出来；
- 「纪要提示词」需要把内置模板直接铺出来让人就地微调，自动卡的空 textarea
  只会显示一行占位符，用户不知道该写什么。

保存策略与自动卡一致：改动即时落盘，无确认按钮。提示词走 600ms 防抖。
"""

from __future__ import annotations

from typing import Any, Dict, List, Tuple

from loguru import logger

_UI_AVAILABLE = False
try:
    from PyQt5.QtCore import Qt, QTimer
    from PyQt5.QtWidgets import QHBoxLayout, QWidget
    from qfluentwidgets import (
        BodyLabel,
        ComboBox,
        ExpandSettingCard,
        FluentIcon,
        HyperlinkButton,
        PasswordLineEdit,
        PushButton,
        SpinBox,
        SwitchButton,
        TextEdit,
    )

    _UI_AVAILABLE = True
except Exception:  # noqa: BLE001
    ExpandSettingCard = None  # type: ignore

PLUGIN_NAME = "meeting-notes"

_LABEL_MIN_WIDTH = 132
_SF_KEY_URL = "https://cloud.siliconflow.cn/account/ak"

# 识别模型（与 config_schema 保持一致）
_ASR_MODELS: List[Tuple[str, str]] = [
    ("XingChenAGI/XingChenASR-Diarize-V3.0", "星尘 ASR 说话人分离（免费，推荐）"),
    ("XingChenAGI/XingChenASR-V3.2", "星尘 ASR V3.2（免费，无说话人）"),
    ("FunAudioLLM/SenseVoiceSmall", "SenseVoice Small（免费，无说话人）"),
    ("Qwen/Qwen3-ASR-1.7B", "Qwen3-ASR（约 0.79 元/小时）"),
]


def _save(values: dict) -> None:
    try:
        from app.plugins.managers.plugin_config_store import PluginConfigStore

        PluginConfigStore().set_values(PLUGIN_NAME, values)
    except Exception as e:  # noqa: BLE001 — 配置写失败不崩设置页
        logger.warning(f"[meeting-notes] 保存配置失败: {e}")


def _load(key: str, default: Any = "") -> Any:
    try:
        from app.plugins.managers.plugin_config_store import PluginConfigStore

        value = PluginConfigStore().get(PLUGIN_NAME, key)
    except Exception:  # noqa: BLE001
        return default
    return default if value is None or value == "" else value


if _UI_AVAILABLE:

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

    class _InlineRow(QWidget):
        def __init__(self, control: Any, tail: Any, parent=None):
            super().__init__(parent)
            layout = QHBoxLayout(self)
            layout.setContentsMargins(0, 0, 0, 0)
            layout.setSpacing(8)
            layout.addWidget(control, 1)
            layout.addWidget(tail, 0, Qt.AlignRight | Qt.AlignVCenter)

    class _MeetingNotesConfigCard(ExpandSettingCard):
        """会议纪要配置卡。"""

        def __init__(self, parent=None):
            super().__init__(
                FluentIcon.MICROPHONE,
                "会议纪要配置",
                "识别引擎与纪要模型：识别默认走免费的说话人分离模型，纪要跟随当前对话模型",
                parent,
            )
            self.viewLayout.setContentsMargins(48, 8, 48, 8)
            self.viewLayout.setSpacing(4)

            # ── 配置来源（宿主语音识别实例，两级：实例 + 模型） ──
            self._source = ComboBox(self.view)
            self._source.addItem("插件自定义", userData="")
            for config_id, label in _host_providers():
                self._source.addItem(label, userData=config_id)
            self._source.setToolTip(
                "选主程序语音识别实例时，仅使用该实例的端点、模型和 Key。"
            )
            self._source.currentIndexChanged.connect(self._on_source_changed)
            self.viewLayout.addWidget(_FieldRow("配置来源", self._source, self.view))

            self._source_model = ComboBox(self.view)
            self._source_model.setToolTip("所选语音识别实例的具体模型；不使用宿主实例时不可用。")
            self._source_model.currentIndexChanged.connect(self._on_source_model_changed)
            self._source_model_row = _FieldRow("实例模型", self._source_model, self.view)
            self.viewLayout.addWidget(self._source_model_row)

            # ── 硅基流动 Key ──
            self._key = PasswordLineEdit(self.view)
            self._key.setClearButtonEnabled(True)
            self._key.setPlaceholderText("留空则复用「语音输入」插件的 Key")
            self._key.editingFinished.connect(
                lambda: _save({"siliconflow_api_key": self._key.text().strip()})
            )
            link = HyperlinkButton(self.view)
            link.setIcon(FluentIcon.LINK)
            link.setText("获取 Key")
            link.setUrl(_SF_KEY_URL)
            self._key_row = _FieldRow("硅基流动 Key", _InlineRow(self._key, link, self.view), self.view)
            self.viewLayout.addWidget(self._key_row)

            # ── 复用开关 ──
            self._reuse = SwitchButton(self.view)
            self._reuse.checkedChanged.connect(
                lambda checked: _save({"reuse_voice_input_key": bool(checked)})
            )
            self._reuse_row = _FieldRow("复用语音输入 Key", self._reuse, self.view)
            self.viewLayout.addWidget(self._reuse_row)

            # ── 识别模型 ──
            self._asr_model = ComboBox(self.view)
            for value, label in _ASR_MODELS:
                self._asr_model.addItem(label, userData=value)
            self._asr_model.currentIndexChanged.connect(self._on_asr_model_changed)
            self._asr_model_row = _FieldRow("识别模型", self._asr_model, self.view)
            self.viewLayout.addWidget(self._asr_model_row)

            # ── 切片时长 ──
            self._chunk = SpinBox(self.view)
            self._chunk.setRange(10, 60)
            self._chunk.setSingleStep(5)
            self._chunk.setSuffix(" 秒")
            self._chunk.valueChanged.connect(
                lambda v: _save({"chunk_seconds": int(v)})
            )
            self.viewLayout.addWidget(_FieldRow("切片时长", self._chunk, self.view))

            # ── 纪要生成超时 ──
            from .config import SUMMARY_TIMEOUT_MAX, SUMMARY_TIMEOUT_MIN
            self._summary_timeout = SpinBox(self.view)
            self._summary_timeout.setRange(SUMMARY_TIMEOUT_MIN, SUMMARY_TIMEOUT_MAX)
            self._summary_timeout.setSingleStep(30)
            self._summary_timeout.setSuffix(" 秒")
            self._summary_timeout.valueChanged.connect(
                lambda v: _save({"summary_timeout_sec": int(v)})
            )
            self.viewLayout.addWidget(
                _FieldRow("纪要生成超时", self._summary_timeout, self.view)
            )

            # ── 保留录音 ──
            self._keep_audio = SwitchButton(self.view)
            self._keep_audio.checkedChanged.connect(
                lambda checked: _save({"keep_audio": bool(checked)})
            )
            self.viewLayout.addWidget(_FieldRow("保留录音文件", self._keep_audio, self.view))

            # ── 纪要模型（服务商 + 模型两级，跟随只在服务商层）──
            self._summary_provider_combo = ComboBox(self.view)
            self._summary_provider_combo.currentIndexChanged.connect(self._on_summary_provider_changed)
            self.viewLayout.addWidget(_FieldRow("纪要服务商", self._summary_provider_combo, self.view))

            self._summary_model = ComboBox(self.view)
            self._summary_model.setPlaceholderText("选择具体模型")
            self._summary_model.currentIndexChanged.connect(self._on_summary_model_changed)
            refresh = PushButton("刷新", self.view)
            refresh.setFixedWidth(72)
            refresh.clicked.connect(self._fill_models)
            self._summary_model_row = _FieldRow(
                "纪要模型", _InlineRow(self._summary_model, refresh, self.view), self.view
            )
            self.viewLayout.addWidget(self._summary_model_row)

            # ── 纪要提示词 ──
            self._prompt = TextEdit(self.view)
            self._prompt.setMinimumHeight(220)
            self._prompt.setPlaceholderText("留空使用内置模板")
            self._prompt_timer = QTimer(self)
            self._prompt_timer.setSingleShot(True)
            self._prompt_timer.setInterval(600)
            self._prompt_timer.timeout.connect(self._save_prompt)
            self._prompt.textChanged.connect(lambda: self._prompt_timer.start())
            self.viewLayout.addWidget(_FieldRow("纪要提示词", self._prompt, self.view))

            reset_row = QWidget(self.view)
            reset_layout = QHBoxLayout(reset_row)
            reset_layout.setContentsMargins(0, 0, 0, 4)
            reset_layout.addStretch(1)
            self._reset_prompt = PushButton("恢复内置模板", reset_row)
            self._reset_prompt.clicked.connect(self._on_reset_prompt)
            reset_layout.addWidget(self._reset_prompt)
            self.viewLayout.addWidget(reset_row)

            self._echo()

        # ── 回显 ──

        def _echo(self) -> None:
            from .summary import DEFAULT_PROMPT_TEMPLATE

            host_provider = str(_load("host_provider", "") or "").strip()
            host_model = str(_load("host_model", "") or "").strip()
            if not host_model and ":" in host_provider:
                host_provider, host_model = host_provider.split(":", 1)
            source_index = self._source.findData(host_provider) if host_provider else 0
            if host_provider and source_index < 0:
                self._source.addItem(
                    f"⚠ 已失效的宿主实例（{host_provider[:8]}）", userData=host_provider
                )
                source_index = self._source.count() - 1
            self._source.blockSignals(True)
            self._source.setCurrentIndex(source_index if source_index >= 0 else 0)
            self._source.blockSignals(False)
            self._refill_source_models(str(self._source.currentData() or ""), host_model)

            self._key.blockSignals(True)
            self._key.setText(str(_load("siliconflow_api_key", "")))
            self._key.blockSignals(False)

            self._reuse.blockSignals(True)
            self._reuse.setChecked(bool(_load("reuse_voice_input_key", True)))
            self._reuse.blockSignals(False)

            model = str(_load("asr_model", _ASR_MODELS[0][0]))
            idx = self._asr_model.findData(model)
            self._asr_model.blockSignals(True)
            self._asr_model.setCurrentIndex(idx if idx >= 0 else 0)
            self._asr_model.blockSignals(False)

            self._chunk.blockSignals(True)
            try:
                self._chunk.setValue(int(_load("chunk_seconds", 20)))
            except (TypeError, ValueError):
                self._chunk.setValue(20)
            self._chunk.blockSignals(False)

            from .config import DEFAULT_SUMMARY_TIMEOUT_SEC
            self._summary_timeout.blockSignals(True)
            try:
                self._summary_timeout.setValue(
                    int(_load("summary_timeout_sec", DEFAULT_SUMMARY_TIMEOUT_SEC))
                )
            except (TypeError, ValueError):
                self._summary_timeout.setValue(DEFAULT_SUMMARY_TIMEOUT_SEC)
            self._summary_timeout.blockSignals(False)

            self._keep_audio.blockSignals(True)
            self._keep_audio.setChecked(bool(_load("keep_audio", True)))
            self._keep_audio.blockSignals(False)

            self._fill_models()

            prompt = str(_load("summary_prompt", "") or "")
            self._prompt.blockSignals(True)
            self._prompt.setPlainText(prompt or DEFAULT_PROMPT_TEMPLATE)
            self._prompt.blockSignals(False)
            self._apply_source_state()

        # ── 纪要模型下拉 ──

        def _fill_models(self) -> None:
            """回显 summary_model（格式「服务商:模型」）；跟随态落到服务商首项。"""
            current = str(_load("summary_model", "") or "").strip()
            provider_id, _, model_name = current.partition(":")
            self._summary_entries = self._models_from_host()

            providers: list = []
            seen = set()
            for item in self._summary_entries:
                pid = str(item.get("provider_id") or "")
                if pid and pid not in seen:
                    seen.add(pid)
                    providers.append((pid, str(item.get("provider_label") or pid)))
            self._summary_provider_combo.blockSignals(True)
            self._summary_provider_combo.clear()
            self._summary_provider_combo.addItem("跟随当前会话", userData="")
            for pid, label in providers:
                self._summary_provider_combo.addItem(label, userData=pid)
            pidx = self._summary_provider_combo.findData(provider_id)
            self._summary_provider_combo.setCurrentIndex(pidx if pidx >= 0 else 0)
            self._summary_provider_combo.blockSignals(False)

            self._refill_summary_models(str(self._summary_provider_combo.currentData() or ""), model_name)
            if pidx < 0 and current:
                # 服务商认不出（存量配置 ID / 旧手填值）：模型层只显示原始存量
                self._summary_model.blockSignals(True)
                self._summary_model.clear()
                self._summary_model.addItem(current, userData=current)
                self._summary_model.blockSignals(False)

        def _models_from_host(self) -> List[Dict[str, Any]]:
            """列宿主已配置的 chat 服务商及其具体模型，供两级下拉填充。"""
            try:
                from app.plugins.sdk import pool_for

                pool = pool_for(plugin=PLUGIN_NAME, surface="ui")
                if pool is None or "provider.list" not in pool or "model.enumerate" not in pool:
                    return []
                out: List[Dict[str, Any]] = []
                for provider in pool["provider.list"]() or []:
                    pid = str(provider.get("id") or "")
                    if not pid or str(provider.get("capability_type") or "chat") != "chat":
                        continue
                    pname = str(
                        provider.get("display_name")
                        or provider.get("provider_name")
                        or pid
                    )
                    try:
                        models = pool["model.enumerate"](pid) or []
                    except Exception as e:  # noqa: BLE001 — 单个服务商失败不影响其他
                        logger.debug(f"[meeting-notes] 枚举 {pid} 模型失败: {e}")
                        continue
                    for m in models:
                        name = str(m.get("name") or "")
                        if name:
                            out.append({
                                "provider_id": pid,
                                "provider_label": pname,
                                "model_name": name,
                                "is_current": bool(provider.get("is_current") and m.get("is_current")),
                            })
                return out
            except Exception as e:  # noqa: BLE001
                logger.debug(f"[meeting-notes] 拉取模型列表失败: {e}")
                return []

        def _refill_summary_models(self, provider_id: str, selected_model: str = "") -> None:
            """按服务商重填纪要模型下拉；跟随态置灰，存量值不在列表时补一项。"""
            self._summary_model.blockSignals(True)
            self._summary_model.clear()
            self._summary_model.setPlaceholderText("选择具体模型")
            for item in getattr(self, "_summary_entries", []):
                if str(item.get("provider_id") or "") != provider_id:
                    continue
                name = str(item.get("model_name") or "")
                label = f"{name}（当前）" if item.get("is_current") else name
                self._summary_model.addItem(label, userData=name)
            self._summary_model.setEnabled(bool(provider_id))
            if selected_model:
                idx = self._summary_model.findData(selected_model)
                if idx < 0:
                    self._summary_model.insertItem(0, selected_model, userData=selected_model)
                    idx = 0
                self._summary_model.setCurrentIndex(idx)
            self._summary_model.blockSignals(False)

        @staticmethod
        def _move_cursor(combo) -> None:
            try:
                combo.setCursorPosition(0)
            except Exception:  # noqa: BLE001 — 不可编辑下拉无光标
                return

        def _refill_source_models(self, config_id: str, selected: str = "") -> None:
            """按语音识别实例重填模型下拉；不使用宿主实例（config_id 空）时置灰。"""
            self._source_model.blockSignals(True)
            self._source_model.clear()
            current_name = ""
            if config_id:
                self._source_model.addItem("使用实例默认模型", userData="")
            for name, is_current in _host_models(config_id):
                label = f"{name}（当前）" if is_current else name
                self._source_model.addItem(label, userData=name)
                if is_current and not current_name:
                    current_name = name
            if selected:
                idx = self._source_model.findData(selected)
                if idx < 0:
                    self._source_model.insertItem(0, selected, userData=selected)
                    idx = 0
                self._source_model.setCurrentIndex(idx)
            elif current_name:
                # 没存过实例模型：显示实例当前模型，与实际生效一致（不写盘）
                self._source_model.setCurrentIndex(self._source_model.findData(current_name))
            self._source_model.blockSignals(False)
            self._source_model_row.setEnabled(bool(config_id) and self._source_model.count() > 0)

        def _apply_source_state(self) -> None:
            host_mode = bool(self._source.currentData())
            self._source_model_row.setVisible(host_mode)
            for row in (self._key_row, self._reuse_row, self._asr_model_row):
                row.setVisible(not host_mode)
            self.viewLayout.activate()
            self._adjustViewSize()

        def _on_source_changed(self) -> None:
            config_id = str(self._source.currentData() or "")
            _save({"host_provider": config_id, "host_model": ""})
            self._refill_source_models(config_id)
            self._apply_source_state()

        def _on_source_model_changed(self, _index: int) -> None:
            _save({"host_model": str(self._source_model.currentData() or "")})

        def _on_asr_model_changed(self, _index: int) -> None:
            data = self._asr_model.currentData()
            if data:
                _save({"asr_model": str(data)})

        def _on_summary_provider_changed(self, _index: int) -> None:
            provider_id = str(self._summary_provider_combo.currentData() or "")
            self._refill_summary_models(provider_id)
            if not provider_id:
                _save({"summary_model": ""})
            elif self._summary_model.count() > 0:
                _save({"summary_model": f"{provider_id}:{self._summary_model.currentData()}"})

        def _on_summary_model_changed(self, _index: int) -> None:
            data = self._summary_model.currentData()
            provider_id = str(self._summary_provider_combo.currentData() or "")
            if data is None or not provider_id:
                return
            _save({"summary_model": f"{provider_id}:{data}"})

        # ── 提示词 ──

        def _save_prompt(self) -> None:
            from .summary import DEFAULT_PROMPT_TEMPLATE

            text = self._prompt.toPlainText().strip()
            # 与内置模板完全一致时存空，跟随未来版本的内置模板更新
            _save({"summary_prompt": "" if text == DEFAULT_PROMPT_TEMPLATE.strip() else text})

        def _on_reset_prompt(self) -> None:
            from .summary import DEFAULT_PROMPT_TEMPLATE

            self._prompt.blockSignals(True)
            self._prompt.setPlainText(DEFAULT_PROMPT_TEMPLATE)
            self._prompt.blockSignals(False)
            _save({"summary_prompt": ""})

def _host_providers() -> List[Tuple[str, str]]:
    """主程序里 capability_type=speech_recognition 的实例（两级下拉第一级）。"""
    try:
        from app.plugins.sdk import pool_for

        pool = pool_for(plugin=PLUGIN_NAME, surface="ui")
        if pool is None or "provider.list" not in pool:
            return []
        out: List[Tuple[str, str]] = []
        for item in pool["provider.list"]() or []:
            if str(item.get("capability_type") or "") != "speech_recognition":
                continue
            config_id = str(item.get("id") or "").strip()
            if not config_id:
                continue
            name = str(item.get("display_name") or item.get("provider_name") or config_id)
            out.append((config_id, f"语音识别 · {name}"))
        return out
    except Exception as e:  # noqa: BLE001 — 宿主不可用不影响配置卡渲染
        logger.debug(f"[meeting-notes] 列宿主语音识别服务商失败: {e}")
        return []

def _host_models(config_id: str) -> List[Tuple[str, bool]]:
    """指定语音识别实例的具体模型 [(name, is_current)]（两级下拉第二级）。"""
    if not config_id:
        return []
    try:
        from app.plugins.sdk import pool_for

        pool = pool_for(plugin=PLUGIN_NAME, surface="ui")
        if pool is None or "model.enumerate" not in pool:
            return []
        models = pool["model.enumerate"](config_id) or []
        return [
            (str((m or {}).get("name") or ""), bool((m or {}).get("is_current")))
            for m in models if (m or {}).get("name")
        ]
    except Exception as e:  # noqa: BLE001 — 单个实例失败不影响其他
        logger.debug(f"[meeting-notes] 枚举 {config_id} 模型失败: {e}")
        return []

