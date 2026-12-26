"""Windows 使用 DWM 同步指定窗口。此画面只显示在本机，不传给模型。"""

from __future__ import annotations

import ctypes
import sys
from ctypes import wintypes as w

from PyQt5.QtCore import QSize, Qt
from PyQt5.QtWidgets import QApplication


class _Properties(ctypes.Structure):
    # dwmapi.h 使用 pshpack1.h，BOOL 紧接在单字节 opacity 后。
    _pack_ = 1
    _fields_ = [
        ("flags", w.DWORD),
        ("destination", w.RECT),
        ("source", w.RECT),
        ("opacity", w.BYTE),
        ("visible", w.BOOL),
        ("client_only", w.BOOL),
    ]


class Thumbnail:
    def __init__(self):
        self.handle = w.HANDLE()
        self.api = None
        self.minimized = False
        self.source = None

    def close(self):
        if self.handle.value:
            self.api.DwmUnregisterThumbnail(self.handle)
            self.handle = w.HANDLE()
        self.source = None

    def update(self, window, view, target):
        self.minimized = False
        if sys.platform != "win32" or QApplication.platformName() != "windows":
            return False
        pid, hwnd = target
        if not all(type(i) is int and i > 0 for i in target) or hwnd == int(window.winId()):
            return False
        try:
            source = w.HWND(hwnd)
            owner = w.DWORD()
            user = ctypes.windll.user32
            if not user.GetWindowThreadProcessId(source, ctypes.byref(owner)) or owner.value != pid:
                self.close()
                return False
            self.minimized = bool(user.IsIconic(source))
            if self.minimized:
                self.close()
                return False
            if self.source != target:
                self.close()
                self.api = ctypes.windll.dwmapi
                if self.api.DwmRegisterThumbnail(w.HWND(int(window.winId())), source, ctypes.byref(self.handle)):
                    return False
                self.source = target
            size = w.SIZE()
            if self.api.DwmQueryThumbnailSourceSize(self.handle, ctypes.byref(size)) or min(size.cx, size.cy) <= 0:
                self.close()
                return False
            area = view.rect()
            area.moveTopLeft(view.mapTo(window, area.topLeft()))
            fit = QSize(size.cx, size.cy).scaled(area.size(), Qt.KeepAspectRatio)
            area.setSize(fit)
            area.moveCenter(view.mapTo(window, view.rect().center()))
            scale = window.devicePixelRatioF()
            props = _Properties()
            # DWM_TNP_RECTDESTINATION | DWM_TNP_OPACITY | DWM_TNP_VISIBLE
            props.flags = 0x01 | 0x04 | 0x08
            props.visible = True
            props.opacity = 255
            props.destination = w.RECT(
                *(round(v * scale) for v in (area.x(), area.y(), area.x() + fit.width(), area.y() + fit.height()))
            )
            if self.api.DwmUpdateThumbnailProperties(self.handle, ctypes.byref(props)) == 0:
                return True
        except OSError, AttributeError, OverflowError:
            pass
        self.close()
        return False
