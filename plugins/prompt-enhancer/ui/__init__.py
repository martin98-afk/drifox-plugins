# -*- coding: utf-8 -*-
"""提示词增强 UI 插件（闭包实现，不修改主程序）。

输入框按钮「优化提示词」：点击后用 LLM（复用主程序当前会话模型配置）把
输入框原文优化为更清晰、结构化、高信息密度的提示词，并追加到原问题之后（保留原问题，不替换）。

体验完善（v0.2.1）：
- 系统配置开放增强指令：注册「提示词增强」设置卡（多行编辑 + 即时保存 + 恢复默认），
  覆盖主程序 E1 自动卡（单行 LineEdit），长指令编辑不再痛苦；
- 防任务积压：同一窗口同时只允许一个优化任务，运行中重复点击给出提示并忽略；
- 进度可感知：优化中按钮图标转为旋转圆环动画（QPainter 自绘，浅色/深色主题自适应），
  并常驻 InfoBar「正在优化提示词…」，完成/失败后恢复并给出结果提示。

实现要点：
- 通过 UI 扩展点 context["main_widget"] 读取输入框（input_area）与当前模型配置；
- 通过 PluginConfigStore 读写插件配置（enhance_prompt / enhance_provider / enhance_model，
  服务商与模型分开存，对齐 vision-proxy）；enhance_model 存旧格式
  「ProviderName:ModelName」时按兼容路径拆分。
- 请求发出走宿主 services["create_engine_session"]（EP3 契约）：经 ModelAdapter /
  Serializer / Transport 三层分派，服务商伪装头、responses 协议、思考参数映射、
  智能重试全部自动生效，插件零协议知识；
- 后台 QRunnable + 信号桥接，结果在主线程注回输入框，避免 UI 卡死。

模型配置来自能力池 model.config_for / model.config（内存态已解锁明文，
按名五级解析；服务商与模型均未配置时沿用调用方当前 provider/model）。"""

import os
import re
import threading
from typing import Any, Dict, List, Optional, Tuple

from loguru import logger
from PyQt5 import sip
from PyQt5.QtCore import QObject, QRectF, QRunnable, QThreadPool, QTimer, Qt, pyqtProperty, pyqtSignal
from PyQt5.QtGui import QColor, QIcon, QPainter, QPen, QPixmap, QTextCharFormat, QTextCursor
from PyQt5.QtWidgets import QApplication, QHBoxLayout, QLabel, QPlainTextEdit, QWidget

from app.plugins.managers.plugin_config_store import PluginConfigStore
from app.plugins.registries.ui_plugin_registry import UIPluginRegistry

try:  # 模块级导入设置卡基类；失败则跳过自定义设置卡注册
    from qfluentwidgets import BodyLabel, ComboBox, ExpandSettingCard, TextEdit
except Exception:  # noqa: BLE001
    ExpandSettingCard = None  # type: ignore
    BodyLabel = None  # type: ignore
    ComboBox = None  # type: ignore
    TextEdit = None  # type: ignore

PLUGIN_NAME = "prompt-enhancer"

# 增强任务的采样/上限（与原一次性调用逐点一致：temperature=0.3 / max_tokens=2000）。
# 输出上限必须写「最大输出」（发送侧只读该键）：「最大Token」在宿主是上下文窗口键，
# 写 2000 会把本次上下文预算压到 2000，再被当前窗口模型漏进来的「最大输出」相减
# 归零 → 请求投影直接报「系统指令与工具定义已占满输入预算」。
# 思考模式显式关闭：EngineSession 的 model_config_override 是顶层浅合并，
# override 里没有的键会从「当前窗口模型配置」漏进来（思考模式/思考等级等），
# 增强模型不支持思考时会在 extra_body 里塞无效参数 → 特殊服务商 400。
# 交给主程序注入：o1/o3 等拒收 temperature 的模型由 transport 的 skip_params 自动剔除。
_ENHANCE_PARAMS = {"温度": 0.3, "最大输出": 2000, "思考模式": False}
# turn() 内部超时（秒）与硬看门狗缓冲：daemon 线程下内部超时收尾可能整链未发生
# （cron-tasks 实测），超时后放弃等待直接报错，避免按钮永久卡在「优化中」
_TURN_TIMEOUT = 120.0
_WATCHDOG_GRACE = 30.0

DEFAULT_ENHANCE_PROMPT = (
    "你是一个提示词优化专家。请把用户输入的粗略想法改写成清晰、结构化、高信息密度的提示词："
    "明确角色与任务目标，补充必要上下文与约束、规定输出格式，将复杂要求拆解为有序步骤，"
    "消除歧义并保留用户原意，使用简洁专业的表达。"
    "只输出优化后的提示词本身，不要解释、不要用 Markdown 代码块包裹，"
    "不要输出 <think> 等思考过程内容。"
)

# 模型配置空值 = 跟随当前会话（该语义只在服务商下拉表达，模型下拉无空值项）
DEFAULT_ENHANCE_MODEL_VALUE = ""

# 预设下拉最多直接展示的项数（超出滚动查看，对齐主程序子智能体模板下拉）
MAX_MODEL_VISIBLE_ITEMS = 8

# 同一窗口运行中的优化任务（window_id -> True），防重复点击积压
_busy_windows: Dict[str, bool] = {}
# 当前常驻进度 InfoBar（window_id -> InfoBar 实例），完成/失败时关闭
_progress_bars: Dict[str, Any] = {}
# 按钮转圈动画（window_id -> _RotatingButtonIcon），完成/失败时停止
_button_spinners: Dict[str, Any] = {}

# 输入按钮 tooltip（与 register_input_button 保持一致，用于回查按钮控件）
_BUTTON_TOOLTIP = "优化提示词（LLM 一键增强）"


def _plugin_root() -> str:
    # ui/__init__.py -> 插件根目录
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _caps(name: str) -> Any:
    """取宿主能力（设置卡无 ctx，走 caps_for 按插件名解析到活跃窗口）。"""
    try:
        from app.plugins.sdk import caps_for

        return caps_for(name, plugin=PLUGIN_NAME, surface="ui")
    except Exception as e:  # noqa: BLE001
        logger.debug(f"[PromptEnhancer] 取能力 {name} 失败: {e}")
        return None


def _load_provider_entries() -> List[Dict[str, Any]]:
    """内存态服务商清单（provider.list 能力）；不可用返回 []（下拉留空保已存值）。"""
    fn = _caps("provider.list")
    if not callable(fn):
        return []
    try:
        items = fn() or []
    except Exception as e:  # noqa: BLE001
        logger.warning(f"[PromptEnhancer] provider.list 调用失败: {e}")
        return []
    return [p for p in items if isinstance(p, dict)]


def _load_models_of(provider_id: str) -> List[Tuple[str, bool]]:
    """指定服务商的模型列表 [(name, is_current)]（model.enumerate 能力）；不可用返回 []。"""
    if not provider_id:
        return []
    fn = _caps("model.enumerate")
    if not callable(fn):
        return []
    try:
        items = fn(provider_id) or []
    except Exception as e:  # noqa: BLE001
        logger.warning(f"[PromptEnhancer] model.enumerate 调用失败: {e}")
        return []
    return [
        (str(m.get("name")), bool(m.get("is_current")))
        for m in items if isinstance(m, dict) and m.get("name")
    ]


def _load_provider_tree() -> List[Tuple[str, str]]:
    """服务商两级下拉第一级选项：[(display, config_id)]。

    走 provider.list（内存态，用户刚加的服务商立即可见）；能力不可用
    （旧宿主 / 无活跃窗口）返回 []，由设置卡回显逻辑保住已存值。
    """
    out: List[Tuple[str, str]] = []
    for p in _load_provider_entries():
        pid = str(p.get("id") or "")
        if not pid:
            continue
        label = str(p.get("display_name") or pid)
        if p.get("is_current"):
            label = f"{label}（当前）"
        out.append((label, pid))
    return out


def _load_models_by_tree(provider_id: str) -> List[Tuple[str, bool]]:
    """服务商两级下拉第二级选项：[(模型名, 是否当前)]（model.enumerate 能力）。

    能力不可用返回 []，由设置卡回显逻辑保住已存值。
    """
    return _load_models_of(provider_id)


def _parse_enhance_model(value: str) -> Optional[Tuple[str, str]]:
    """解析旧格式「enhance_model」合并值「服务商:模型名」→ (provider, model) 或 None。

    仅用于兼容历史存量配置；有效性由 model.config_for 五级解析兜底
    （拆开的两键与设置卡新写入的完全同构），不再预校验 SavedProviders。
    """
    if not value or ":" not in value:
        return None
    provider, model = value.split(":", 1)
    provider, model = provider.strip(), model.strip()
    if provider and model:
        return provider, model
    return None


def register_ui(registry: "UIPluginRegistry") -> None:
    icon_path = os.path.join(_plugin_root(), "ui", "icons", "enhance.svg")
    registry.register_input_button(
        PLUGIN_NAME,
        "enhance",
        icon_path=icon_path if os.path.exists(icon_path) else "",
        tooltip=_BUTTON_TOOLTIP,
        on_click=_on_enhance_clicked,
    )
    _register_config_card(registry)


def unload_ui(registry: "UIPluginRegistry") -> None:
    """卸载时停止所有残留转圈动画（任务若仍在跑，按钮恢复原图标）。"""
    for window_id in list(_button_spinners.keys()):
        _stop_button_spinner(window_id)


def _register_config_card(registry: "UIPluginRegistry") -> None:
    """注册多行编辑设置卡，覆盖主程序 E1 自动卡（同 card_id、更高 priority）。

    主程序 PluginConfigCard 将 text 字段渲染为单行 LineEdit，增强指令很长不便编辑；
    插件自带多行 QPlainTextEdit + 即时保存 + 恢复默认，体验更佳。
    注册失败（旧版主程序无此扩展点）时降级为 E1 自动卡，不影响按钮功能。
    """
    try:
        registry.register_settings_card(
            PLUGIN_NAME,
            f"{PLUGIN_NAME}-config",
            "提示词增强",
            _EnhanceConfigCard,
            priority=1,
        )
    except Exception as e:  # noqa: BLE001
        logger.warning(f"[PromptEnhancer] 设置卡注册失败（降级 E1 自动卡）: {e}")


_ConfigCardBase = ExpandSettingCard if ExpandSettingCard is not None else object  # type: ignore


class _CardHeightDriver(QObject):
    """把动画值写成卡片 fixedHeight（QPropertyAnimation 不能直接驱动 setFixedHeight）。"""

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

# 标签列宽度与重置按钮宽度（与主程序 PluginConfigCard._FieldRow 一致，全卡对齐）
_LABEL_MIN_WIDTH = 120
_RESET_BTN_WIDTH = 140


def _field_row(label_text: str, control: QWidget, parent=None, valign=Qt.AlignVCenter) -> QWidget:
    """字段行：左侧定宽 label，右侧控件撑满剩余宽度（不固定窄宽、不右对齐）。

    多行控件（TextEdit）传 valign=Qt.AlignTop，标签顶对齐更好看。
    """
    row = QWidget(parent)
    layout = QHBoxLayout(row)
    layout.setContentsMargins(0, 4, 0, 4)
    layout.setSpacing(12)
    label = BodyLabel(label_text, row) if BodyLabel is not None else QLabel(label_text, row)
    label.setMinimumWidth(_LABEL_MIN_WIDTH)
    layout.addWidget(label, 0, Qt.AlignLeft | valign)
    layout.addWidget(control, 1)
    return row


def _reset_row(button: QWidget, parent=None) -> QWidget:
    """重置按钮行：右对齐定宽，不撑满整行。"""
    row = QWidget(parent)
    layout = QHBoxLayout(row)
    layout.setContentsMargins(0, 4, 0, 4)
    button.setFixedWidth(_RESET_BTN_WIDTH)
    layout.addStretch(1)
    layout.addWidget(button)
    return row


class _RotatingButtonIcon(QObject):
    """按钮图标转圈动画：QPainter 自绘圆环，QTimer 驱动旋转。

    样式对齐主程序「执行中」图标：开口圆环 + 圆头笔帽，缺口随角度旋转。
    纯自绘不依赖任何资源文件，主题适配：浅色主题深灰圆环，深色主题浅灰圆环，
    tick 时检测主题切换自动变色。start() 后按钮图标持续旋转，stop() 恢复原图标。
    """

    def __init__(self, button, size: int = 18, parent=None):
        super().__init__(parent)
        self._button = button
        self._size = size
        self._angle = 0
        self._orig_icon = button.icon() if hasattr(button, "icon") else QIcon()
        self._pixmap = QPixmap(size, size)
        self._pixmap.fill(Qt.transparent)
        self._timer = QTimer(self)
        self._timer.setInterval(30)  # 与子智能体一致：30ms/帧
        self._timer.timeout.connect(self._tick)

    @staticmethod
    def _ring_color(light: bool) -> str:
        """圆环颜色：浅色主题深灰（#555555），深色主题浅灰（#e6e6e6）。"""
        return "#555555" if light else "#e6e6e6"

    def start(self):
        self._angle = 0
        self._timer.start()
        self._tick()  # 立即画首帧，避免等待首个 timeout

    def stop(self):
        self._timer.stop()
        # 恢复原始图标
        try:
            self._button.setIcon(self._orig_icon)
        except RuntimeError:
            pass  # 按钮已销毁

    def _tick(self):
        self._angle = (self._angle + 12) % 360
        light = _is_light_theme()
        self._pixmap.fill(Qt.transparent)
        p = QPainter(self._pixmap)
        try:
            p.setRenderHint(QPainter.Antialiasing)
            pen = QPen(QColor(self._ring_color(light)), 2.0)
            pen.setCapStyle(Qt.RoundCap)
            p.setPen(pen)
            # 开口圆环：缺口 60°，随角度旋转
            margin = 3.0
            rect = QRectF(margin, margin, self._size - 2 * margin, self._size - 2 * margin)
            p.drawArc(rect, -self._angle * 16, 300 * 16)
        finally:
            p.end()
        try:
            self._button.setIcon(QIcon(self._pixmap))
        except RuntimeError:
            self._timer.stop()  # 按钮已销毁，停止动画


def _is_light_theme() -> bool:
    """当前是否浅色主题（失败默认深色，对齐主程序 _is_current_theme_light）。"""
    try:
        from app.utils.utils import _is_current_theme_light

        return _is_current_theme_light()
    except Exception:  # noqa: BLE001
        return False


def _find_button(main_widget):
    """按 tooltip 回查输入区插件按钮控件（主程序私有结构 _plugin_input_buttons）。"""
    try:
        for w in getattr(main_widget, "_plugin_input_buttons", []) or []:
            if getattr(w, "toolTip", lambda: "")() == _BUTTON_TOOLTIP:
                return w
    except Exception:  # noqa: BLE001
        return None
    return None


def _start_button_spinner(main_widget, window_id: str):
    """任务开始：把按钮图标切换为旋转圆环动画。"""
    try:
        button = _find_button(main_widget)
        if button is None:
            return
        spinner = _RotatingButtonIcon(button, size=18)
        _button_spinners[window_id] = spinner
        spinner.start()
    except Exception as e:  # noqa: BLE001
        logger.warning(f"[PromptEnhancer] 按钮转圈启动失败: {e}")


def _stop_button_spinner(window_id: str):
    """任务结束：停止动画并恢复按钮原图标。"""
    spinner = _button_spinners.pop(window_id, None)
    if spinner is not None:
        try:
            spinner.stop()
        except Exception as e:  # noqa: BLE001
            logger.warning(f"[PromptEnhancer] 按钮转圈停止失败: {e}")


class _EnhanceConfigCard(_ConfigCardBase):
    """提示词增强配置卡：多行编辑增强指令 + 服务商/模型两级下拉 + 恢复默认。

    构造签名 (parent=None) 满足 register_settings_card 的 widget_class 约定；
    保存语义与 PluginConfigStore 一致：空内容=清除→回默认。
    服务商首项「跟随当前会话」= 空值；模型下拉只列具体模型，
    跟随态下置灰（完全沿用当前会话模型）。
    """

    def __init__(self, parent=None):
        from qfluentwidgets import FluentIcon, PushButton

        super().__init__(FluentIcon.EDIT, "提示词增强", "自定义改写指令与模型，更改自动保存", parent)
        self.viewLayout.setContentsMargins(48, 8, 48, 8)
        self.viewLayout.setSpacing(4)

        self._edit = TextEdit(self.view) if TextEdit is not None else QPlainTextEdit(self.view)
        self._edit.setPlaceholderText("描述你希望模型如何改写提示词，留空使用默认指令")
        self._edit.setMinimumHeight(140)
        self.viewLayout.addWidget(_field_row("增强指令", self._edit, self.view, Qt.AlignTop))

        # ── 提示词增强模型选择（服务商/模型两级联动，对齐 vision-proxy）──
        self._provider_combo: Optional[ComboBox] = None
        self._model_combo: Optional[ComboBox] = None
        if ComboBox is not None:
            self._providers = _load_provider_tree()

            self._provider_combo = ComboBox(self.view)
            self._provider_combo.setMaxVisibleItems(MAX_MODEL_VISIBLE_ITEMS)
            self._provider_combo.addItem("跟随当前会话", userData="")
            for label, pid in self._providers:
                # 关键字 userData：qfluentwidgets.addItem 第二参数是 icon，
                # 位置传参 userData 会丢失 → currentData() 恒 None → 配置不固化
                self._provider_combo.addItem(label, userData=pid)
            self._provider_combo.setToolTip(
                "选择用于优化提示词的服务商，默认跟随当前会话。"
            )
            self._provider_combo.currentIndexChanged.connect(self._on_provider_changed)
            self.viewLayout.addWidget(_field_row("服务商", self._provider_combo, self.view))

            self._model_combo = ComboBox(self.view)
            self._model_combo.setMaxVisibleItems(MAX_MODEL_VISIBLE_ITEMS)
            self._model_combo.setToolTip(
                "执行提示词优化的模型（清单随上方服务商联动）。服务商选「跟随当前会话」时不可用。"
            )
            self._model_combo.currentIndexChanged.connect(self._on_model_changed)
            self._model_row = _field_row("模型", self._model_combo, self.view)
            self.viewLayout.addWidget(self._model_row)

        self._reset_btn = PushButton("恢复默认设置", self.view)
        self._reset_btn.setToolTip("恢复内置指令，并跟随当前会话的模型（服务商选「跟随当前会话」）")
        self._reset_btn.clicked.connect(self._on_reset)
        self.viewLayout.addWidget(_reset_row(self._reset_btn, self.view))

        self._echo()

    def _target_height(self, is_expand: bool) -> int:
        """目标高度：空白占位归零后，header + 内容。"""
        try:
            self.spaceWidget.setFixedHeight(0)
        except Exception:  # noqa: BLE001
            pass
        return self.card.height() + (self.viewLayout.sizeHint().height() if is_expand else 0)

    def _adjustViewSize(self):
        """内容尺寸变化后直接定格（不动画，供基类/回显后调用）。"""
        self.setFixedHeight(self._target_height(self.isExpand))

    def setExpand(self, isExpand: bool):
        """覆写：不用基类的 spaceWidget 滚动动画（占位已归零），改走高度动画。"""
        if self.isExpand == isExpand:
            return
        self.isExpand = isExpand
        self.setProperty("isExpand", isExpand)
        self.setStyle(QApplication.style())
        self.card.expandButton.setExpand(isExpand)
        _animate_card_height(self, self._target_height(isExpand))

    def _echo(self) -> None:
        """回显当前生效值（默认兜底可见）；阻断信号循环。"""
        # 多行编辑框
        while True:
            try:
                self._edit.textChanged.disconnect()
            except TypeError:
                break
        val = PluginConfigStore().get(PLUGIN_NAME, "enhance_prompt")
        text = str(val) if val else DEFAULT_ENHANCE_PROMPT
        self._edit.setPlainText(text)
        self._edit.textChanged.connect(self._on_changed)

        # 服务商/模型两级下拉回显（旧格式「服务商:模型」合并值拆开，不丢配置）
        if self._provider_combo is None:
            return
        stored_provider = str(PluginConfigStore().get(PLUGIN_NAME, "enhance_provider") or "")
        stored_model = str(PluginConfigStore().get(PLUGIN_NAME, "enhance_model") or "")
        if not stored_provider and ":" in stored_model:
            parsed_old = _parse_enhance_model(stored_model)
            if parsed_old is not None:
                stored_provider, stored_model = parsed_old

        self._provider_combo.blockSignals(True)
        idx = self._provider_combo.findData(stored_provider)
        if idx < 0 and stored_provider:
            # 已存值不在清单里（服务商被删/能力降级）：插到首位保住它
            self._provider_combo.insertItem(0, stored_provider, userData=stored_provider)
            idx = 0
        self._provider_combo.setCurrentIndex(max(0, idx))
        self._provider_combo.blockSignals(False)

        self._fill_models(str(self._provider_combo.currentData() or ""), stored_model)

    def _fill_models(self, provider_id: str, selected: str = "") -> None:
        """按服务商重填模型下拉；只列具体模型，跟随态（provider_id 空）置灰。"""
        if self._model_combo is None:
            return
        self._model_combo.blockSignals(True)
        self._model_combo.clear()
        for name, is_current in _load_models_by_tree(provider_id):
            label = f"{name}（当前）" if is_current else name
            self._model_combo.addItem(label, userData=name)
        idx = self._model_combo.findData(selected)
        if idx < 0 and selected:
            # 已存模型不在清单里（服务商模型变更）：插到首位保住它
            self._model_combo.insertItem(0, selected, userData=selected)
            idx = 0
        self._model_combo.setCurrentIndex(max(0, idx))
        self._model_combo.blockSignals(False)
        # 跟随态 = 完全沿用当前会话模型，模型下拉置灰
        self._model_row.setEnabled(bool(provider_id) and self._model_combo.count() > 0)

    def _on_changed(self) -> None:
        PluginConfigStore().set_values(PLUGIN_NAME, {"enhance_prompt": self._edit.toPlainText().strip()})

    def _on_provider_changed(self, _index: int) -> None:
        if self._provider_combo is None:
            return
        pid = str(self._provider_combo.currentData() or "")
        # 换服务商后模型清单全变，清空模型值避免指向不存在的模型
        PluginConfigStore().set_values(PLUGIN_NAME, {"enhance_provider": pid, "enhance_model": ""})
        self._fill_models(pid)

    def _on_model_changed(self, _index: int) -> None:
        if self._model_combo is None:
            return
        value = self._model_combo.currentData() or DEFAULT_ENHANCE_MODEL_VALUE
        PluginConfigStore().set_values(PLUGIN_NAME, {"enhance_model": str(value)})

    def _on_reset(self) -> None:
        PluginConfigStore().set_values(
            PLUGIN_NAME,
            {
                "enhance_prompt": DEFAULT_ENHANCE_PROMPT,
                "enhance_provider": "",
                "enhance_model": DEFAULT_ENHANCE_MODEL_VALUE,
            },
        )
        self._echo()


def _pool_resolve_config(provider: str = "", model: str = "") -> Optional[Dict[str, Any]]:
    """能力池解析完整模型配置（含明文 key）；不可用返回 None。

    model.config_for 按名五级解析（「服务商:模型 / 服务商 / 模型名」，
    capability_type 缺省 chat）；provider/model 均空时走 model.config
    无参调用沿用当前会话模型。旧 model.config 带参是 config_id 匹配、
    空 config_id 忽略 model，语义不符，不走。
    """
    try:
        from app.plugins.sdk import pool_for

        pool = pool_for(plugin=PLUGIN_NAME, surface="ui")
    except Exception as e:  # noqa: BLE001
        logger.debug(f"[PromptEnhancer] 取能力池失败: {e}")
        return None
    if pool is None:
        return None
    try:
        if provider or model:
            resolve = pool["model.config_for"]
            if not callable(resolve):
                return None
            query = f"{provider}:{model}" if provider and model else (provider or model)
            cfg = resolve(query)
        else:
            resolve = pool["model.config"]
            if not callable(resolve):
                return None
            cfg = resolve()
    except Exception as e:  # noqa: BLE001
        logger.warning(f"[PromptEnhancer] 模型配置解析失败: {e}")
        return None
    # 「配置非空」判据：免鉴权服务商 API_KEY 本就为空；服务返回空
    # （服务商不存在 / 宿主未就绪）→ None，指名的 provider 失效不串别的服务商
    return cfg if isinstance(cfg, dict) and cfg else None


def _get_llm_config(
    override_provider: Optional[str] = None,
    override_model: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """取执行本次提示词增强的模型配置（API_KEY / API_URL / 模型名称）。

    取配置的唯一正确通道是宿主内存态：能力池 model.config_for（按名五级
    解析）/ model.config（无参 = 当前会话模型）。

    绝不 json.load(app.config)：密钥模式下磁盘 API_KEY 是密文或空串。

    override_provider/override_model 均提供时优先用该服务商；否则沿用调用方
    当前 provider/model。返回 None 表示无可用配置（需提示用户先配置模型）。
    """
    cfg = _pool_resolve_config(override_provider or "", override_model or "")
    # 判据是「配置非空」而非「key 非空」：免鉴权服务商（如 OpenCode 免费
    # 模型）API_KEY 本就为空，build_openai_client 会剥掉 Authorization 头；
    # 服务返回空（服务商不存在 / 宿主未就绪）→ None，
    # 显式指名的 provider 失效时不静默串到别的服务商
    return cfg


def _resolve_enhance_model() -> Optional[Tuple[str, str]]:
    """读取 enhance_provider + enhance_model 配置 → (provider, model) 或 None。

    服务商、模型分开存（对齐 vision-proxy）；enhance_model 存旧格式
    「服务商:模型名」时拆分兼容。两键均空 → None（= 沿用调用方当前
    provider/model，由能力池 model.config_for / model.config 解析）。
    """
    provider = str(PluginConfigStore().get(PLUGIN_NAME, "enhance_provider") or "").strip()
    model = str(PluginConfigStore().get(PLUGIN_NAME, "enhance_model") or "").strip()
    if not provider and ":" in model:
        parsed_old = _parse_enhance_model(model)
        if parsed_old is not None:
            provider, model = parsed_old
    if not provider:
        # 跟随态：完全沿用当前会话模型，忽略可能残留的 model 键
        return None
    return provider, model


def _on_enhance_clicked(context: Dict[str, Any]) -> None:
    main_widget = context.get("main_widget")
    if main_widget is None:
        return
    input_area = getattr(main_widget, "input_area", None)
    if input_area is None:
        return
    window_id = context.get("window_id") or "default"

    # 防积压：同窗口已有优化任务 → 提示并忽略本次点击
    if _busy_windows.get(window_id):
        _notify(main_widget, "提示词增强", "正在优化中，请稍候…", "warning")
        return

    draft = input_area.toPlainText()
    text = draft.strip()
    if not text:
        _notify(main_widget, "提示词增强", "输入框为空，无可优化的内容", "warning")
        return

    enhance_prompt = (
        PluginConfigStore().get(PLUGIN_NAME, "enhance_prompt") or DEFAULT_ENHANCE_PROMPT
    ).strip()
    if not enhance_prompt:
        enhance_prompt = DEFAULT_ENHANCE_PROMPT

    # 模型选择：enhance_model 配置优先，否则沿用调用方当前模型
    override = _resolve_enhance_model()
    llm_config = _get_llm_config(
        override_provider=override[0] if override else None,
        override_model=override[1] if override else None,
    )
    if not llm_config:
        _notify(main_widget, "提示词增强", "未找到模型配置，请先在设置中配置模型", "warning")
        return
    llm_config = {**llm_config, **_ENHANCE_PARAMS}

    _busy_windows[window_id] = True
    _show_progress(main_widget, window_id, "正在优化提示词…")
    _start_button_spinner(main_widget, window_id)

    signals = _EnhanceSignals()
    signals.done.connect(
        lambda result: _on_done(main_widget, input_area, result, window_id, original_text=draft)
    )
    signals.error.connect(lambda err: _on_error(main_widget, err, window_id))

    task = _EnhanceTask(
        text=text,
        enhance_prompt=enhance_prompt,
        llm_config=llm_config,
        signals=signals,
        services=context.get("services"),
    )
    pool = getattr(main_widget, "_gen_thread_pool", None) or QThreadPool.globalInstance()
    pool.start(task)


class _EnhanceSignals(QObject):
    done = pyqtSignal(str)
    error = pyqtSignal(str)


class _EnhanceTask(QRunnable):
    """一次性增强任务 — 经宿主 EngineSession（EP3 契约）驱动。

    原实现自建 openai client 直发 chat.completions.create，绕过
    ModelAdapter / Serializer / Transport 三层分派，导致：
    - 服务商伪装头缺失（CodeBuddy X-Product + 动态 Authorization、
      OpenCode x-opencode-session）→ 401 / 400 MissingSessionID
    - GPT-5 系应走 /v1/responses、Code Assist 应走原生协议 → 400
    - 思考参数映射 / max_tokens 钳制 / 15 次智能重试全部失效

    改走 create_engine_session 后以上链路自动生效，插件零协议知识。
    """

    def __init__(self, text, enhance_prompt, llm_config, signals, services=None):
        super().__init__()
        self.text = text
        self.enhance_prompt = enhance_prompt
        self.llm_config = llm_config
        self.signals = signals
        self.services = services
        self.setAutoDelete(True)

    def run(self):
        holder: Dict[str, Any] = {}
        done = threading.Event()

        def _turn():
            try:
                create = (self.services or {}).get("create_engine_session")
                if not callable(create):
                    holder["error"] = "主程序未提供 create_engine_session 服务，请升级 DriFox 至 0.5.10+"
                    return
                session: Any = create(
                    "prompt-enhancer",
                    model_config_override=self.llm_config,
                    # 全局 hook 全跳过：BuildSystemPrompt 等注入会混进增强指令污染输出
                    hook_policy_id="none",
                )
                try:
                    result = session.turn(
                        system=self.enhance_prompt,
                        user=self.text,
                        tools=[],
                        timeout=_TURN_TIMEOUT,
                    )
                finally:
                    session.cleanup()
                if getattr(result, "timed_out", False):
                    holder["error"] = f"优化超时（>{int(_TURN_TIMEOUT)}s）"
                elif getattr(result, "cancelled", False):
                    holder["error"] = "已取消"
                elif getattr(result, "error", None):
                    holder["error"] = str(result.error)
                else:
                    holder["text"] = getattr(result, "text", "") or ""
            except Exception as e:  # 顶层屏障：后台线程静默死亡比报错更糟
                logger.exception(f"[PromptEnhancer] 增强失败: {e}")
                holder["error"] = f"{type(e).__name__}: {e}"
            finally:
                done.set()

        threading.Thread(target=_turn, daemon=True, name="pe-turn").start()

        # 硬看门狗：不信任 turn() 内部超时（cron-tasks 实测 daemon 线程下超时收尾
        # 可能整链不发生），到期放弃等待直接报错，避免按钮永久卡在「优化中」
        if not done.wait(_TURN_TIMEOUT + _WATCHDOG_GRACE):
            self.signals.error.emit(f"优化超时（>{int(_TURN_TIMEOUT)}s），已放弃等待")
            return
        err = holder.get("error")
        if err:
            self.signals.error.emit(str(err))
        else:
            self.signals.done.emit(_strip_thinking(holder.get("text", "")))


def _strip_thinking(text: str) -> str:
    """移除模型输出中的 <think>…</think> 思考内容（对齐主程序 history_compactor）。"""
    if not text:
        return text
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL)
    return text.strip()


def _on_done(main_widget, input_area, result, window_id, original_text):
    _close_progress(window_id)
    _stop_button_spinner(window_id)
    _busy_windows.pop(window_id, None)
    if sip.isdeleted(input_area) or sip.isdeleted(main_widget):
        return
    if not result:
        _notify(main_widget, "提示词增强", "模型返回为空", "warning")
        return
    if input_area.toPlainText() != original_text:
        from qfluentwidgets import InfoBar, InfoBarIcon, InfoBarPosition, PushButton

        bar = InfoBar(InfoBarIcon.INFORMATION, "优化已完成", "草稿已更改，可单独复制结果。",
                      duration=-1, position=InfoBarPosition.BOTTOM, parent=main_widget)
        copy_btn = PushButton("复制结果", bar)

        def copy_result():
            QApplication.clipboard().setText(result)
            bar.close()

        copy_btn.clicked.connect(copy_result)
        bar.addWidget(copy_btn)
        bar.show()
        return

    # 只在末尾插入一次，保留原文中的附件胶囊与撤销历史。
    cursor = input_area.textCursor()
    cursor.movePosition(QTextCursor.End)
    cursor.beginEditBlock()
    cursor.insertText("\n\n" + result, QTextCharFormat())
    cursor.endEditBlock()
    input_area.setTextCursor(cursor)
    _notify(main_widget, "提示词增强", "已追加优化结果，可撤销本次追加", "success")


def _on_error(main_widget, err, window_id):
    _close_progress(window_id)
    _stop_button_spinner(window_id)
    _busy_windows.pop(window_id, None)
    _notify(main_widget, "提示词增强", f"增强失败：{err}", "error")


def _show_progress(main_widget, window_id, text):
    """常驻 InfoBar 提示，完成/失败时由 _close_progress 关闭。

    需持有 bar 引用控制生命周期，无法走 ui.notify；parent 直连当前标签页
    窗口（TabManagerWindow），避免多标签下弹到非激活页。
    """
    try:
        from qfluentwidgets import InfoBar, InfoBarPosition

        try:
            from app.plugins.sdk import TabManagerWindow

            parent = TabManagerWindow.get_instance() or main_widget
        except Exception:  # noqa: BLE001 — 旧宿主无多标签窗口时回退
            parent = main_widget
        bar = InfoBar.info(
            "提示词增强",
            text,
            parent=parent,
            duration=-1,
            isClosable=False,
            position=InfoBarPosition.BOTTOM,
        )
        _progress_bars[window_id] = bar
    except Exception as e:  # noqa: BLE001
        logger.warning(f"[PromptEnhancer] 进度提示失败: {e}")


def _close_progress(window_id):
    bar = _progress_bars.pop(window_id, None)
    if bar is not None:
        try:
            bar.close()
        except RuntimeError:
            pass


def _notify(main_widget, title, content, kind="info"):
    """通知优先走宿主 ui.notify 能力（parent=当前标签页窗口），旧宿主回退自绘。"""
    fn = _caps("ui.notify")
    if callable(fn):
        try:
            fn(title, content, kind=kind)
            return
        except Exception as e:  # noqa: BLE001
            logger.warning(f"[PromptEnhancer] ui.notify 失败: {e}")
    try:
        from qfluentwidgets import InfoBar, InfoBarPosition

        fallback = getattr(InfoBar, kind, InfoBar.info)
        fallback(title, content, parent=main_widget, position=InfoBarPosition.BOTTOM)
    except Exception as e:  # noqa: BLE001
        logger.warning(f"[PromptEnhancer] InfoBar 失败: {e}")
