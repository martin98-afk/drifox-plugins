# -*- coding: utf-8 -*-
"""voice-reply 自绘设置卡：引擎 / 服务商 / 地址 / 模型 / 音色 / API Key。

为什么不用主程序 E1 自动卡（plugin.json config_schema）：
宿主 PluginConfigCard 只把字段渲染成 text/password/bool/select/number/textarea，
「音色」需要随模型换批并允许手填，主程序当前没有对应字段类型（FIELD_TYPES 闭集），
故按 prompt-enhancer 的范式自绘设置卡，用更高 priority 覆盖 E1 自动卡。

布局口径（与宿主 PluginConfigCard 一致）：每行「定宽 label + 控件撑满剩余宽度」，
控件不再右对齐限宽，避免长模型名/平台名被裁成一截。

「服务商」是纯粹的界面辅助行，不落盘：选中即把端点填进「API 地址」（仍可手改），
并联动 API Key 行的「获取 Key」链接（跳到该平台控制台的密钥管理页）。
地址被手改成已知平台域名时，服务商下拉自动跟随；认不出则显示「自定义」并收起链接。
"""

from __future__ import annotations

from typing import Any, List

from loguru import logger

from .host_source import HOST_CONFIG_ERROR, HOST_MODEL_KEY, HOST_PROVIDER_KEY, host_models, host_providers, resolve_override
from .voice_presets import (
    DEFAULT_API_URL,
    DEFAULT_MODEL,
    DEFAULT_VOICE_NAME,
    ENDPOINT_PRESETS,
    MODEL_PRESETS,
    VoicePreset,
    default_voice_value,
    find_endpoint,
    find_model,
    split_voice,
)

_UI_AVAILABLE = False
try:  # 宿主可能未装 qfluentwidgets（理论上必然有），缺失时降级不注册卡
    from PyQt5.QtCore import Qt, QObject, QThread, pyqtProperty, pyqtSignal
    from PyQt5.QtWidgets import QHBoxLayout, QWidget
    from qfluentwidgets import (
        BodyLabel,
        ComboBox,
        EditableComboBox,
        ExpandSettingCard,
        FluentIcon,
        HyperlinkButton,
        LineEdit,
        PasswordLineEdit,
        PushButton,
    )

    _UI_AVAILABLE = True
except Exception:  # noqa: BLE001 — 导入失败时 _ConfigCardBase 退化为空基类
    ExpandSettingCard = None  # type: ignore

# 标签列宽度（与主程序 PluginConfigCard._FieldRow 的 120 一致，视觉对齐）
_LABEL_MIN_WIDTH = 120
# 底部动作按钮宽度（定宽，不撑满整行）
_TEST_BTN_WIDTH = 110
_RESET_BTN_WIDTH = 120
# 自定义服务商项的标识（userData 为空串）
_CUSTOM_PROVIDER = ""


if _UI_AVAILABLE:

    class _CardHeightDriver(QObject):
        """把动画值写成卡片 fixedHeight。

        QPropertyAnimation 不能直接驱动 setFixedHeight（min/max 两个属性），
        所以用中间对象的 value 属性驱动，setter 里写 fixedHeight。
        """

        def __init__(self, card):
            super().__init__(card)
            self._card = card
            self._value = 0

        def _get_value(self) -> int:
            return self._value

        def _set_value(self, value) -> None:
            self._value = int(value)
            try:
                self._card.setFixedHeight(self._value)
            except RuntimeError:  # 卡片已销毁（设置面板关闭）
                pass

        value = pyqtProperty(int, _get_value, _set_value)

    def _animate_card_height(card, target: int, duration: int = 180) -> None:
        """展开/折叠高度动画：逐帧写 fixedHeight，避免高度瞬移。"""
        from PyQt5.QtCore import QEasingCurve, QPropertyAnimation

        ani = getattr(card, "_expand_height_ani", None)
        if ani is None:
            driver = _CardHeightDriver(card)
            ani = QPropertyAnimation(driver, b"value", card)
            ani.setDuration(duration)
            ani.setEasingCurve(QEasingCurve.OutCubic)
            card._expand_height_driver = driver
            card._expand_height_ani = ani
        ani.stop()
        ani.setStartValue(int(card.height()))
        ani.setEndValue(max(0, int(target)))
        ani.start()

    class _FieldRow(QWidget):
        """字段行：左侧定宽 label，右侧控件撑满剩余宽度。"""

        def __init__(self, label_text: str, control: Any, parent=None):
            super().__init__(parent)
            layout = QHBoxLayout(self)
            layout.setContentsMargins(0, 4, 0, 4)
            layout.setSpacing(12)
            label = BodyLabel(label_text, self)
            label.setObjectName("fieldLabel")
            label.setMinimumWidth(_LABEL_MIN_WIDTH)
            layout.addWidget(label, 0, Qt.AlignLeft | Qt.AlignVCenter)
            layout.addWidget(control, 1)

    class _InlineRow(QWidget):
        """一行放两个控件：主轴控件撑满，尾部控件固定宽（API Key + 获取链接）。"""

        def __init__(self, control: Any, tail: Any, parent=None):
            super().__init__(parent)
            layout = QHBoxLayout(self)
            layout.setContentsMargins(0, 0, 0, 0)
            layout.setSpacing(8)
            layout.addWidget(control, 1)
            layout.addWidget(tail, 0, Qt.AlignRight | Qt.AlignVCenter)

    class _TtsProbeWorker(QThread):
        """连通性探测：用当前配置真实合成一句短文本（真埋请求，能确认 key/端点/模型/音色）。

        只用合成不播放：拿到 RIFF 字节即算可用，不骚扰扬声器。
        """

        done = pyqtSignal(bool, str)

        def __init__(self, url: str, model: str, voice: str, key: str, parent=None):
            super().__init__(parent)
            self._url = url
            self._model = model
            self._voice = voice
            self._key = key

        def run(self) -> None:
            import time

            from .tts_engine import synthesize_wav

            started = time.monotonic()
            try:
                data = synthesize_wav(self._url, self._model, self._voice, self._key, "测试")
            except Exception as e:  # noqa: BLE001 — 失败原因一律人话展示
                self.done.emit(False, str(e))
                return
            elapsed = int((time.monotonic() - started) * 1000)
            self.done.emit(True, f"可用 · {elapsed} ms · {len(data) / 1024:.0f} KB")

    class _VoiceConfigCard(ExpandSettingCard):
        """语音播报配置卡：引擎 + 服务商 + 端点 + 模型 + 音色 + API Key。

        保存语义与主程序 PluginConfigStore 一致：空内容 = 清除 → 回退默认。
        构造签名 (parent=None) 满足 register_settings_card 的 widget_class 约定。
        """

        def __init__(self, parent=None):
            super().__init__(
                FluentIcon.VOLUME,
                "语音播报配置",
                "本地引擎零配置；在线引擎按服务商填 Key（可一键跳转获取）",
                parent,
            )
            self.viewLayout.setContentsMargins(48, 8, 48, 8)
            self.viewLayout.setSpacing(4)

            self._custom_rows: List[QWidget] = []

            # ── 语音引擎 ──
            self._engine_combo = ComboBox(self.view)
            self._engine_combo.addItem("本地系统语音（免费，Windows SAPI5 / macOS say）", userData="local")
            self._engine_combo.addItem("在线 API（OpenAI 兼容 /audio/speech）", userData="api")
            self._engine_combo.currentIndexChanged.connect(self._on_engine_changed)
            self.viewLayout.addWidget(_FieldRow("语音引擎", self._engine_combo, self.view))

            # ── 配置来源（宿主服务商 / 插件内手填） ──
            self._source_combo = ComboBox(self.view)
            self._source_combo.addItem("插件自定义", userData="")
            for config_id, label in host_providers("voice-reply"):
                self._source_combo.addItem(label, userData=config_id)
            self._source_combo.setToolTip(
                "选「语音合成 · xxx」则直接用主程序服务商设置里那条实例的端点与 Key；\n"
                "选「插件内手填」则用下面自己的配置（行为与旧版一致）"
            )
            self._source_combo.currentIndexChanged.connect(self._on_source_changed)
            self._source_row = _FieldRow("配置来源", self._source_combo, self.view)
            self.viewLayout.addWidget(self._source_row)

            self._source_model_combo = ComboBox(self.view)
            self._source_model_combo.setToolTip("所选语音合成实例的具体模型；插件内手填时不可用。")
            self._source_model_combo.currentIndexChanged.connect(self._on_source_model_changed)
            self._source_model_row = _FieldRow("实例模型", self._source_model_combo, self.view)
            self.viewLayout.addWidget(self._source_model_row)

            # ── 服务商（界面辅助：填地址 + 决定 Key 链接） ──
            self._provider_combo = ComboBox(self.view)
            for preset in ENDPOINT_PRESETS:
                self._provider_combo.addItem(preset.label, userData=preset.url)
            self._provider_combo.addItem("自定义（手填地址）", userData=_CUSTOM_PROVIDER)
            self._provider_combo.currentIndexChanged.connect(self._on_provider_changed)
            self._provider_row = _FieldRow("服务商", self._provider_combo, self.view)
            self._custom_rows.append(self._provider_row)

            # ── API 地址（纯输入框：显示真实 URL，服务商下拉负责预填） ──
            self._url_edit = LineEdit(self.view)
            self._url_edit.setPlaceholderText("OpenAI 兼容 /audio/speech 端点")
            self._url_edit.setClearButtonEnabled(True)
            self._url_edit.editingFinished.connect(self._on_url_finished)
            self._url_row = _FieldRow("API 地址", self._url_edit, self.view)
            self._custom_rows.append(self._url_row)

            # ── 模型（普通下拉：只列预置模型） ──
            self._model_combo = ComboBox(self.view)
            self._model_combo.setPlaceholderText(DEFAULT_MODEL)
            for preset in MODEL_PRESETS:
                self._model_combo.addItem(preset.model, userData=preset.model)
            self._model_combo.setToolTip(
                "预置：" + "；".join(p.model + " — " + p.label for p in MODEL_PRESETS)
            )
            self._model_combo.currentIndexChanged.connect(self._on_model_changed)
            self._model_row = _FieldRow("模型", self._model_combo, self.view)
            self._custom_rows.append(self._model_row)
            for row in self._custom_rows:
                self.viewLayout.addWidget(row)

            # ── 音色（可编辑下拉：随模型换批 + 手填） ──
            self._voice_combo = EditableComboBox(self.view)
            self._voice_combo.setPlaceholderText(default_voice_value())
            self._voice_combo.textChanged.connect(self._on_voice_changed)
            self._voice_row = _FieldRow("音色", self._voice_combo, self.view)
            self.viewLayout.addWidget(self._voice_row)

            # ── API Key（行尾挂「获取 Key」外链，随服务商联动） ──
            self._key_edit = PasswordLineEdit(self.view)
            self._key_edit.setClearButtonEnabled(True)
            self._key_edit.setPlaceholderText("仅在线引擎需要")
            self._key_edit.editingFinished.connect(self._on_key_finished)
            self._key_link = HyperlinkButton(self.view)
            self._key_link.setIcon(FluentIcon.LINK)
            self._key_link.setText("获取 Key")
            self._key_link.setVisible(False)
            self._key_row = _FieldRow("API Key", _InlineRow(self._key_edit, self._key_link, self.view), self.view)
            self._custom_rows.append(self._key_row)
            self.viewLayout.addWidget(self._key_row)

            # ── 底部：测试连接（左） + 结果（中） + 恢复默认（右） ──
            action_row = QWidget(self.view)
            action_layout = QHBoxLayout(action_row)
            action_layout.setContentsMargins(0, 4, 0, 4)
            action_layout.setSpacing(12)
            self._test_btn = PushButton("测试连接", action_row)
            self._test_btn.setFixedWidth(_TEST_BTN_WIDTH)
            self._test_btn.clicked.connect(self._on_test)
            self._test_result = BodyLabel("", action_row)
            self._reset_btn = PushButton("恢复默认", action_row)
            self._reset_btn.setFixedWidth(_RESET_BTN_WIDTH)
            self._reset_btn.clicked.connect(self._on_reset)
            action_layout.addWidget(self._test_btn)
            action_layout.addWidget(self._test_result, 1)
            action_layout.addWidget(self._reset_btn)
            self.viewLayout.addWidget(action_row)

            self._probe = None
            self._echo()

        # ── 回显 ────────────────────────────────────────────

        def _echo(self) -> None:
            """回显当前生效值（默认兜底可见）；blockSignals 阻断写盘循环。"""
            from app.plugins.sdk import caps_for

            read = caps_for("plugin.config.read")
            engine = str(read("engine", "") or "local")
            url = str(read("api_url", "") or "")
            model = str(read("api_model", "") or "") or DEFAULT_MODEL
            voice = str(read("api_voice", "") or "") or default_voice_value(model)
            api_key = str(read("api_key", "") or "")

            for combo, value in (
                (self._engine_combo, engine),
                (self._model_combo, model),
            ):
                combo.blockSignals(True)
                self._select_or_add(combo, value)
                combo.blockSignals(False)
            self._move_cursor_to_start(self._engine_combo)

            self._url_edit.blockSignals(True)
            self._url_edit.setText(url)
            self._url_edit.blockSignals(False)
            self._sync_provider_from_url()

            self._key_edit.blockSignals(True)
            self._key_edit.setText(api_key)
            self._key_edit.blockSignals(False)

            host_provider = str(read(HOST_PROVIDER_KEY, "") or "").strip()
            host_model = str(read(HOST_MODEL_KEY, "") or "").strip()
            if not host_model and ":" in host_provider:
                host_provider, host_model = host_provider.split(":", 1)
            self._echo_source(host_provider)
            self._refill_source_models(str(self._source_combo.currentData() or ""), host_model)

            self._refresh_voice_choices(split_voice(voice)[1] or voice)
            self._apply_engine_state()

        def _echo_source(self, host_provider: str) -> None:
            """回显来源，保留被删除的实例，不修改存量配置。"""
            index = self._source_combo.findData(host_provider) if host_provider else 0
            if host_provider and index < 0:
                self._source_combo.addItem(
                    f"⚠ 已失效的宿主实例（{host_provider[:8]}）", userData=host_provider
                )
                index = self._source_combo.count() - 1
            self._source_combo.blockSignals(True)
            self._source_combo.setCurrentIndex(index if index >= 0 else 0)
            self._source_combo.blockSignals(False)

        def _refill_source_models(self, config_id: str, selected: str = "") -> None:
            """按语音合成实例重填模型下拉；插件内手填（config_id 空）时置灰。"""
            self._source_model_combo.blockSignals(True)
            self._source_model_combo.clear()
            if config_id:
                self._source_model_combo.addItem("使用实例默认模型", userData="")
            current_name = None
            for name, is_current in host_models("voice-reply", config_id):
                label = f"{name}（当前）" if is_current else name
                self._source_model_combo.addItem(label, userData=name)
                if is_current and current_name is None:
                    current_name = name
            if selected:
                idx = self._source_model_combo.findData(selected)
                if idx < 0:
                    self._source_model_combo.insertItem(0, selected, userData=selected)
                    idx = 0
                self._source_model_combo.setCurrentIndex(idx)
            elif current_name:
                # 没存过实例模型：显示实例当前模型，与实际生效一致（不写盘）
                self._source_model_combo.setCurrentIndex(self._source_model_combo.findData(current_name))
            self._source_model_combo.blockSignals(False)
            self._source_model_row.setEnabled(bool(config_id) and self._source_model_combo.count() > 0)

        @staticmethod
        def _select_or_add(combo, value: str) -> None:
            """普通下拉回显：有该项则选中，没有则补一项并选中。

            普通 ComboBox 没有自由文本态，直接 setText 只改按钮文字、
            currentData() 仍为 None，会把存量配置洗成空值。
            """
            index = combo.findData(value) if value else -1
            if index < 0 and value:
                combo.addItem(value, userData=value)
                index = combo.count() - 1
            if index >= 0:
                combo.setCurrentIndex(index)

        @staticmethod
        def _select_or_set_text(combo, value: str) -> None:
            """下拉里有该项则选中，否则直接填文本（手填值回显）。

            EditableComboBox.findData 只在预设项里找，找不到时 setText 让用户看到
            自己的历史值，避免回显把配置「洗」成第一项。
            """
            index = combo.findData(value) if value else -1
            if index >= 0:
                combo.setCurrentIndex(index)
            else:
                combo.setText(value or "")

        @staticmethod
        def _move_cursor_to_start(combo) -> None:
            """可编辑下拉的文本超出可视宽时，默认光标停在末尾会显示成「后半截」。

            回显后把光标拨到开头：长模型名（FunAudioLLM/CosyVoice2-0.5B）能读到前缀。
            EditableComboBox 自身就是 QLineEdit，普通 ComboBox 没有 setCursorPosition。
            """
            try:
                combo.setCursorPosition(0)
            except Exception:  # noqa: BLE001 — 不可编辑下拉没有光标概念
                return

        # ── 音色包重建 ──────────────────────────────────────

        def _rebuild_voices(self, model: str, select_name: str = "") -> None:
            """按模型重建音色下拉项（该模型无预置音色时清空，仅留手填）。"""
            preset = find_model(model)
            voices: List[VoicePreset] = preset.voices if preset else []
            self._voice_combo.blockSignals(True)
            self._voice_combo.clear()
            for vp in voices:
                self._voice_combo.addItem(vp.label, userData=vp.value)
            if voices:
                # 预置音色的 userData 存短名（alex），选中后按当前模型拼 voice 值
                target = select_name if select_name in [v.value for v in voices] else voices[0].value
                index = self._voice_combo.findData(target)
                self._voice_combo.setCurrentIndex(index if index >= 0 else 0)
            self._voice_combo.blockSignals(False)

        # ── 服务商 / Key 链接 ───────────────────────────────

        def _set_provider_index(self, url: str) -> None:
            """按地址定位服务商项（认不出则落到「自定义」），不触发写盘。"""
            preset = find_endpoint(url or DEFAULT_API_URL)
            target = preset.url if preset else _CUSTOM_PROVIDER
            index = self._provider_combo.findData(target)
            self._provider_combo.blockSignals(True)
            self._provider_combo.setCurrentIndex(index if index >= 0 else 0)
            self._provider_combo.blockSignals(False)

        def _sync_provider_from_url(self) -> None:
            """地址 → 服务商 + Key 链接（用户手改地址后调用）。"""
            self._set_provider_index(self._url_edit.text())
            self._update_key_link()

        def _update_key_link(self) -> None:
            """Key 链接跟随当前地址所属平台；认不出平台（自部署端点）时收起。

            地址为空 = 运行时回退默认端点，链接也按默认平台展示。
            """
            preset = find_endpoint(self._url_edit.text().strip() or DEFAULT_API_URL)
            if preset is None:
                self._key_link.setVisible(False)
                return
            self._key_link.setUrl(preset.key_url)
            self._key_link.setText("获取 Key")
            self._key_link.setToolTip(f"{preset.key_label}\n{preset.key_url}")
            self._key_link.setVisible(True)

        # ── 引擎状态 ────────────────────────────────────────

        def _refresh_voice_choices(self, name: str) -> None:
            model = self._current_model()
            if self._source_combo.currentData():
                model = str(self._source_model_combo.currentData() or "")
            self._rebuild_voices(model, select_name=name)
            self._voice_combo.blockSignals(True)
            self._select_or_set_text(self._voice_combo, name)
            self._voice_combo.blockSignals(False)
            self._move_cursor_to_start(self._voice_combo)

        def _apply_engine_state(self) -> None:
            online = self._engine_combo.currentData() == "api"
            host_mode = bool(self._source_combo.currentData())
            self._source_row.setVisible(online)
            self._source_model_row.setVisible(online and host_mode)
            for row in self._custom_rows:
                row.setVisible(online and not host_mode)
            self._voice_row.setVisible(online)
            self._test_btn.setVisible(online)
            self._test_result.setVisible(online)
            self._adjustViewSize()

        def _on_source_changed(self, _index: int) -> None:
            config_id = str(self._source_combo.currentData() or "")
            self._save(HOST_PROVIDER_KEY, config_id)
            # 换实例后模型清单全变，清空实例模型避免指向别的实例
            self._save(HOST_MODEL_KEY, "")
            self._refill_source_models(config_id)
            self._refresh_voice_choices(split_voice(self._current_voice())[1])
            self._test_result.clear()
            self._apply_engine_state()

        def _on_source_model_changed(self, _index: int) -> None:
            self._save(HOST_MODEL_KEY, str(self._source_model_combo.currentData() or ""))
            self._refresh_voice_choices(split_voice(self._current_voice())[1])
            self._test_result.clear()

        # ── 事件 ────────────────────────────────────────────

        def _on_engine_changed(self, _index: int) -> None:
            self._save("engine", str(self._engine_combo.currentData() or "local"))
            self._apply_engine_state()

        def _on_provider_changed(self, _index: int) -> None:
            url = str(self._provider_combo.currentData() or "")
            if url:
                self._url_edit.blockSignals(True)
                self._url_edit.setText(url)
                self._url_edit.blockSignals(False)
                self._save("api_url", url)
            self._update_key_link()

        def _on_url_finished(self) -> None:
            """地址编辑完成：保存真实 URL，并让服务商与链接跟着走。"""
            url = self._url_edit.text().strip()
            if url:
                self._save("api_url", url)
            self._sync_provider_from_url()

        def _on_model_changed(self, _index: int) -> None:
            model = str(self._model_combo.currentData() or "")
            if not model:
                return
            self._save("api_model", model)
            self._rebuild_voices(model)
            # 切模型后音色值的前缀必须跟着换，否则 API 用旧模型音色名报错
            voice_name = str(self._voice_combo.currentData() or DEFAULT_VOICE_NAME)
            self._save("api_voice", f"{model}:{voice_name}")

        def _on_voice_changed(self, text: str) -> None:
            """选中或手填音色：存完整 voice 值（模型名:音色名）。

            从下拉选中时 lineEdit 文本是 label（「沉稳男声 alex」），真正的音色名在
            userData；手填时 currentIndex 为 -1，只能解析文本。优先取 userData，
            否则会把 label 整串当音色名存进配置，请求时报「音色不存在」。
            """
            data = self._voice_combo.currentData()
            if data:
                name = str(data)
            else:
                value = text.strip()
                if not value:
                    return
                _, name = split_voice(value)
                name = name or value
            self._save("api_voice", f"{self._current_model()}:{name}")

        def _current_model(self) -> str:
            """当前生效模型名：取选中项 userData，无选中项时回退默认模型。

            存量手填值回显时会补成一项，所以这里正常能拿到 currentData。
            """
            data = self._model_combo.currentData()
            if data:
                return str(data)
            return self._model_combo.text().strip() or DEFAULT_MODEL

        def _on_key_finished(self) -> None:
            self._save("api_key", self._key_edit.text().strip())

        # ── 连通性测试 ────────────────────────────────────

        def _current_voice(self) -> str:
            """当前音色值（模型名:音色名），手填与下拉两种情形都补齐模型前缀。"""
            data = self._voice_combo.currentData()
            if data:
                return f"{self._current_model()}:{data}"
            _model, name = split_voice(self._voice_combo.text().strip())
            return f"{self._current_model()}:{name or DEFAULT_VOICE_NAME}"

        def _on_test(self) -> None:
            """测试连接：用当前生效值真发一次合成请求（宿主模式下取宿主配置）。"""
            url = self._url_edit.text().strip() or DEFAULT_API_URL
            model = self._current_model()
            voice = self._current_voice()
            key = self._key_edit.text().strip()
            host_provider = str(self._source_combo.currentData() or "").strip()
            host_model = str(self._source_model_combo.currentData() or "").strip()
            if host_provider:
                full_query = f"{host_provider}:{host_model}" if host_model else host_provider
                override = resolve_override("voice-reply", full_query, voice)
                if not override:
                    self._show_probe(False, HOST_CONFIG_ERROR)
                    return
                url = override["api_url"]
                key = override["api_key"]
                model = override.get("api_model", model)
                voice = override.get("api_voice", voice)
            if not key:
                self._show_probe(False, "未填写 API Key")
                return
            self._test_btn.setEnabled(False)
            self._test_btn.setText("测试中…")
            self._test_result.setText("")
            self._probe = _TtsProbeWorker(url, model, voice, key, self)
            self._probe.done.connect(self._on_probe_done)
            self._probe.start()

        def _on_probe_done(self, ok: bool, message: str) -> None:
            self._test_btn.setEnabled(True)
            self._test_btn.setText("测试连接")
            self._show_probe(ok, message)

        def _show_probe(self, ok: bool, message: str) -> None:
            """结果行：卡片内一行短结论 + tooltip 全文，不弹窗不遮界面。"""
            short = message if len(message) <= 44 else message[:44] + "…"
            self._test_result.setText(("✓ " if ok else "✗ ") + short)
            self._test_result.setToolTip(message)
            self._test_result.setStyleSheet("color: #3ea76a;" if ok else "color: #e5484d;")

        def _on_reset(self) -> None:
            from app.plugins.sdk import caps_for

            write = caps_for("plugin.config.write")
            for key in ("engine", "api_url", "api_model", "api_voice", "api_key", HOST_PROVIDER_KEY, HOST_MODEL_KEY):
                write(key, "")  # api_key 是 password 字段，存储层自动清密钥库
            self._source_combo.blockSignals(True)
            self._source_combo.setCurrentIndex(0)
            self._source_combo.blockSignals(False)
            self._echo()

        # ── 存储 ────────────────────────────────────────────

        @staticmethod
        def _save(key: str, value: str) -> None:
            try:
                from app.plugins.sdk import caps_for

                caps_for("plugin.config.write")(key, value)
            except Exception as e:  # noqa: BLE001 — 写盘失败不影响界面操作
                logger.warning(f"[voice-reply] 配置保存失败({key}): {e}")

        # ── 折叠动画（对齐主程序 PluginConfigCard 的处理） ──

        def _target_height(self, is_expand: bool) -> int:
            """目标高度：空白占位归零后，header + 内容。"""
            try:
                self.spaceWidget.setFixedHeight(0)
            except Exception:  # noqa: BLE001 — 旧版宿主无该成员时跳过
                pass
            return self.card.height() + (self.viewLayout.sizeHint().height() if is_expand else 0)

        def _adjustViewSize(self):
            """内容尺寸变化后直接定格（不动画，供基类/回显后调用）。"""
            self.setFixedHeight(self._target_height(self.isExpand))

        def setExpand(self, isExpand: bool):
            if self.isExpand == isExpand:
                return
            self.isExpand = isExpand
            self.setProperty("isExpand", isExpand)
            from PyQt5.QtWidgets import QApplication

            self.setStyle(QApplication.style())
            self.card.expandButton.setExpand(isExpand)
            _animate_card_height(self, self._target_height(isExpand))

else:  # pragma: no cover — 仅在没有 qfluentwidgets 的环境走到

    class _VoiceConfigCard:  # type: ignore[no-redef]
        def __init__(self, parent=None):
            raise RuntimeError("qfluentwidgets 不可用，无法构建语音播报配置卡")
