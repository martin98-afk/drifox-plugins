"""按 Gradio 接口元数据创建输入控件。只从本机文件选择器取得附件。"""

import json
import math
from pathlib import Path

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QWidget,
)
from drifox_zero.sdk import PushButton


def label(text, parent):
    item = QLabel(parent)
    item.setTextFormat(Qt.PlainText)
    item.setText(str(text))
    item.setWordWrap(True)
    return item


class Attachment(QWidget):
    def __init__(self, parent):
        super().__init__(parent)
        self.path = None
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        self.name = label("尚未选择", self)
        row.addWidget(self.name, 1)
        choose = PushButton("选择文件", self)
        choose.clicked.connect(self.choose)
        row.addWidget(choose)
        clear = PushButton("清除", self)
        clear.clicked.connect(lambda: self.set_path(None))
        row.addWidget(clear)

    def choose(self):
        path, _ = QFileDialog.getOpenFileName(self, "选择要提交给此应用的文件")
        if path:
            self.set_path(Path(path))

    def set_path(self, path):
        self.path = path
        self.name.setText(path.name if path else "尚未选择")
        self.name.setToolTip(str(path or ""))


def _field(parent, spec, values):
    schema = spec.get("type") or {}
    component = spec.get("component", "").lower()
    value = values.get(spec.get("parameter_name"), spec.get("parameter_default"))
    field_type = schema.get("type")
    options = schema.get("enum")
    if component in ("file", "image", "audio", "video", "uploadbutton") and field_type != "array":
        field = Attachment(parent)
        return field, lambda: field.path
    if isinstance(options, list) and options:
        field = QComboBox(parent)
        for choice in options:
            field.addItem(str(choice), choice)
        if value in options:
            field.setCurrentIndex(options.index(value))
        return field, field.currentData
    if field_type == "boolean" or component == "checkbox":
        field = QCheckBox(parent)
        field.setChecked(value is True)
        return field, field.isChecked
    if field_type in ("number", "integer") or component in ("number", "slider"):
        field = QLineEdit(parent)
        if value is not None:
            field.setText(str(value))
        field.setPlaceholderText("整数" if field_type == "integer" else "数值")

        def number():
            if not field.text().strip() and spec.get("parameter_has_default"):
                return spec.get("parameter_default")
            val = (int if field_type == "integer" else float)(field.text())
            if not math.isfinite(val):
                raise ValueError
            return val

        return field, number
    text = field_type == "string" or component in ("textbox", "code", "colorpicker")
    field = QPlainTextEdit(parent)
    field.setMinimumHeight(72)
    field.setMaximumHeight(130)
    field.setProperty("plain", text)
    field.setPlaceholderText("输入文本" if text else "按接口格式输入 JSON")
    if value is not None:
        field.setPlainText(str(value) if text else json.dumps(value, ensure_ascii=False))

    def read():
        raw = field.toPlainText()
        if text:
            return raw
        if not raw.strip() and spec.get("parameter_has_default"):
            return spec.get("parameter_default")
        return json.loads(raw)

    return field, read


class Parameters(QWidget):
    def __init__(self, parent, specs, values):
        super().__init__(parent)
        self.fields = []
        form = QFormLayout(self)
        form.setContentsMargins(2, 8, 12, 8)
        form.setSpacing(12)
        form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
        form.setRowWrapPolicy(QFormLayout.WrapLongRows)
        if not specs:
            form.addRow(label("此接口不需要输入参数。", self))
        if len(specs) > 100:
            raise ValueError("参数过多，请在原网页中运行。")
        for spec in specs:
            name = spec.get("parameter_name") or "参数"
            title = label(spec.get("label") or name, self)
            title.setToolTip(str(name))
            title.setMinimumWidth(120)
            title.setMaximumWidth(195)
            field, read = _field(self, spec, values)
            form.addRow(title, field)
            self.fields.append((name, field, read))

    def read(self):
        result = []
        for name, field, reader in self.fields:
            try:
                result.append(reader())
            except (TypeError, ValueError, OverflowError, RecursionError) as exc:
                field.setFocus()
                raise ValueError(f"请检查参数 {name} 的格式。") from exc
        return result

    def append_draft(self, text):
        for _, field, _ in self.fields:
            if field.property("plain"):
                field.appendPlainText(text)
                field.setFocus()
                return True
        return False
