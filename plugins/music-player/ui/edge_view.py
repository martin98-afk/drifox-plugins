"""在工作区 QWidget 的 HWND 中承载系统 WebView2，使用原生 CSS 和音频解码。"""

import ctypes as ct
import weakref
from uuid import UUID
from ctypes import wintypes
from pathlib import Path

from PyQt5.QtCore import Qt, pyqtSignal
from PyQt5.QtWidgets import QWidget

PTR = ct.c_void_p
HRESULT = ct.c_long
COM = ct.WINFUNCTYPE
_CALLBACKS = {}


def method(obj, slot, *args):
    table = ct.cast(obj, ct.POINTER(ct.POINTER(PTR))).contents
    return COM(HRESULT, PTR, *args)(table[slot])


def completed(fn, result_type=PTR, iid="49511172-cc67-4bca-9923-137112f4c4cc"):
    """持有 COM 回调直至调用者和运行时均释放引用。"""
    supported = {UUID(iid).bytes_le, UUID("00000000-0000-0000-C000-000000000046").bytes_le}
    refs = 1

    @COM(ct.c_ulong, PTR)
    def add_ref(_):
        nonlocal refs
        refs += 1
        return refs

    @COM(ct.c_ulong, PTR)
    def release(this):
        nonlocal refs
        refs -= 1
        if not refs:
            _CALLBACKS.pop(this, None)
        return refs

    @COM(HRESULT, PTR, PTR, ct.POINTER(PTR))
    def query(this, iid, out):
        if ct.string_at(iid, 16) not in supported:
            out[0] = None
            return -2147467262
        out[0] = this
        add_ref(this)
        return 0

    @COM(HRESULT, PTR, HRESULT, result_type)
    def invoke(this, status, result):
        fn(status, result)
        return 0

    callbacks = (query, add_ref, release, invoke)
    table = (PTR * 4)(*(ct.cast(cb, PTR) for cb in callbacks))
    interface = ct.pointer(ct.cast(table, PTR))
    addr = ct.cast(interface, PTR).value
    _CALLBACKS[addr] = (interface, table, callbacks)
    return addr, lambda: release(addr)


class EdgeView(QWidget):
    failed = pyqtSignal(str)
    ready = pyqtSignal()

    def __init__(self, parent):
        super().__init__(parent)
        self.setAttribute(Qt.WA_NativeWindow)
        self.setFocusPolicy(Qt.StrongFocus)
        self.controller = None
        self.core = PTR()
        self.disposed = False
        self._loader = None

    def navigate(self, url, profile):
        if self.core:
            method(self.core, 5, ct.c_wchar_p)(self.core, url)
            return
        dll = Path(__file__).resolve().parents[1] / 'player/webview2/WebView2Loader.dll'
        self._loader = ct.WinDLL(str(dll))
        create = self._loader.CreateCoreWebView2EnvironmentWithOptions
        create.argtypes = [ct.c_wchar_p, ct.c_wchar_p, PTR, PTR]
        hwnd = int(self.winId())
        owner = weakref.ref(self)

        def controller_ready(status, controller):
            view = owner()
            if not view or view.disposed:
                return
            if status < 0 or not controller:
                view.failed.emit(f'WebView2 控件初始化失败（{status:#x}）')
                return
            method(controller, 1)(controller)
            view.controller = controller
            method(controller, 25, ct.POINTER(PTR))(controller, ct.byref(view.core))
            view.fit()
            method(controller, 4, ct.c_int)(controller, 1)
            method(view.core, 5, ct.c_wchar_p)(view.core, url)
            view.ready.emit()

        def environment_ready(status, env):
            view = owner()
            if not view or view.disposed:
                return
            if status < 0 or not env:
                view.failed.emit(f'请检查 Microsoft Edge WebView2 Runtime（{status:#x}）')
                return
            cb, release = completed(controller_ready, iid="6c4819f3-c9b7-4260-8127-c9f5bde7f68c")
            result = method(env, 3, PTR, PTR)(env, hwnd, cb)
            release()
            if result < 0:
                view.failed.emit(f'无法创建工作区播放器（{result:#x}）')

        cb, release = completed(environment_ready, iid="4e8a3389-c9d8-4bd2-b6b5-124fee6cc14d")
        result = create(None, str(profile), None, cb)
        release()
        if result < 0:
            self.failed.emit(f'请检查 Microsoft Edge WebView2 Runtime（{result:#x}）')

    def fit(self):
        if self.controller:
            rect = wintypes.RECT()
            ct.windll.user32.GetClientRect(PTR(int(self.winId())), ct.byref(rect))
            method(self.controller, 6, wintypes.RECT)(self.controller, rect)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.fit()

    def execute(self, script, callback=None):
        if not self.core:
            return
        cb, release = completed(lambda hr, value: callback(value) if callback and hr >= 0 else None, ct.c_wchar_p)
        method(self.core, 29, ct.c_wchar_p, PTR)(self.core, script, cb)
        release()

    def dispose(self):
        self.disposed = True
        if self.controller:
            method(self.controller, 24)(self.controller)
            method(self.core, 2)(self.core)
            method(self.controller, 2)(self.controller)
            self.core = PTR()
            self.controller = None
