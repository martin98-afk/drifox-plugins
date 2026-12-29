"""夜间观测面板，使用宿主已有 Qt 环境。"""

STYLE = """
QWidget#observatory {background:#0b1220;}
#observatory QLabel {color:#ced9ee; font-size:13px; background:transparent;}
#observatory QLabel[role="heading"] {font-size:20px; font-weight:600; color:#f0f5ff;}
#observatory QLabel[role="muted"] {font-size:12px; color:#a0b3cf;}
#observatory QLabel[role="status"] {font-size:13px; color:#efce8c;}
#observatory QFrame#panel {background:#121e32; border-radius:14px;}
#observatory QPushButton, #observatory QToolButton {
    color:#e4ecfc; background:#1b2c47; border:1px solid #2d4364;
    padding:6px 11px; border-radius:8px; min-height:18px; font-size:13px;
}
#observatory QPushButton:hover {background:#294063; border-color:#4f6991;}
#observatory QPushButton:checked {background:#22486a; color:#beebff; border-color:#5799cc;}
#observatory QPushButton[role="primary"] {background:#93c4ff; color:#0a1a2e; border-color:#93c4ff; font-weight:600;}
#observatory QPushButton[role="primary"]:hover {background:#c1deff;}
#observatory QPushButton:disabled {background:#182438; border-color:#263650; color:#8193ae;}
#observatory QLineEdit, #observatory QAbstractSpinBox, #observatory QComboBox {
    background:#091324; color:#e9f2ff; border:1px solid #304463; border-radius:7px;
    min-height:24px; padding:4px 6px; font-size:13px; selection-background-color:#376aa8;
}
#observatory QLineEdit:focus, #observatory QAbstractSpinBox:focus, #observatory QPushButton:focus {border:1px solid #89bfff;}
#observatory QAbstractSpinBox QLineEdit {border:none; padding:0px; min-height:0px;}
#observatory QScrollArea {border:0; background:transparent;}
#observatory QScrollBar:vertical {width:8px; background:#121e32;}
#observatory QScrollBar::handle:vertical {background:#425879; min-height:20px; border-radius:4px;}
#observatory QScrollBar::add-line:vertical,#observatory QScrollBar::sub-line:vertical {height:0px;}
"""
