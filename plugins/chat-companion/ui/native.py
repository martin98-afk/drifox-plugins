"""macOS 原生窗口层：让伙伴浮在其他应用窗口与全屏 Space 之上。

PyQt5 的 WindowStaysOnTopHint 在 cocoa 上只落到 NSModalPanelWindowLevel(8)，
每次 setWindowFlag 还会被 Qt 重设回默认层级；切 Space 或进全屏应用后伙伴
会留在原桌面。这里 ctypes 直调 libobjc 抬高 NSWindow 的 level 并补上
canJoinAllSpaces 等 collectionBehavior。

不走 pyobjc：宿主用 PyInstaller 打包只收集了部分框架，ctypes 直调系统库
不依赖打包结果。
"""

import ctypes
import ctypes.util
import sys

from PyQt5.QtWidgets import QApplication

# NSWindowLevel：普通 0、浮动 3、模态面板 8（Qt 置顶）、状态栏 25、菜单 101
FLOATING_LEVEL = 3
STATUS_LEVEL = 25
# NSWindowCollectionBehavior
CAN_JOIN_ALL_SPACES = 1 << 0
STATIONARY = 1 << 4
IGNORES_CYCLE = 1 << 6
FULL_SCREEN_AUXILIARY = 1 << 8
STICKY = CAN_JOIN_ALL_SPACES | STATIONARY | IGNORES_CYCLE

_bridge = False


def _bind():
    lib = ctypes.CDLL(ctypes.util.find_library("objc"))
    lib.sel_registerName.restype = ctypes.c_void_p
    lib.sel_registerName.argtypes = [ctypes.c_char_p]
    raw = ctypes.cast(lib.objc_msgSend, ctypes.c_void_p).value
    pointer, number = ctypes.c_void_p, ctypes.c_ulong
    return (
        lib.sel_registerName,
        # objc_msgSend 按调用签名分别转型，同签名复用同一函数指针。
        ctypes.CFUNCTYPE(pointer, pointer, pointer)(raw),
        ctypes.CFUNCTYPE(number, pointer, pointer)(raw),
        ctypes.CFUNCTYPE(ctypes.c_byte, pointer, pointer)(raw),
        ctypes.CFUNCTYPE(None, pointer, pointer, ctypes.c_long)(raw),
        ctypes.CFUNCTYPE(None, pointer, pointer, number)(raw),
        # BOOL 入参走 c_int：c_byte 与 c_bool 只占 1 字节，会越界写坏寄存器高位。
        ctypes.CFUNCTYPE(None, pointer, pointer, ctypes.c_int)(raw),
        ctypes.CFUNCTYPE(None, pointer, pointer)(raw),
    )


def _load():
    """首次调用时绑定 objc 消息发送函数；不可用时返回 None 并记住，不重复探测。"""
    global _bridge
    if _bridge is not False:
        return _bridge
    if QApplication.instance() is None:
        # 还没有 QApplication 时 platformName 不可信，不能把「不可用」缓存下来。
        return None
    _bridge = None
    if sys.platform == "darwin" and QApplication.platformName() == "cocoa":
        try:
            _bridge = _bind()
        except (OSError, AttributeError):
            _bridge = None
    return _bridge


def pin(window, on_top):
    """抬高或放平窗口的原生层级，返回是否改到了 NSWindow。

    setWindowFlag 会让 Qt 重设 NSWindow 的 level，调用方在改完 flag、
    窗口重新显示之后必须再 pin 一次。
    """
    bridge = _load()
    if bridge is None:
        return False
    select, send, send_number, send_byte, set_integer, set_number, set_boolean, send_void = bridge
    try:
        handle = int(window.winId())
    except RuntimeError:
        return False
    if not handle:
        return False
    native = ctypes.c_void_p(send(ctypes.c_void_p(handle), select(b"window")))
    if not native.value:
        return False
    set_boolean(native, select(b"setHidesOnDeactivate:"), 0)
    set_boolean(native, select(b"setCanHide:"), 0)
    behavior = send_number(native, select(b"collectionBehavior"))
    if on_top:
        set_integer(native, select(b"setLevel:"), STATUS_LEVEL)
        behavior |= STICKY | FULL_SCREEN_AUXILIARY
        if send_byte(native, select(b"respondsToSelector:"), select(b"setFloatingPanel:")):
            set_boolean(native, select(b"setFloatingPanel:"), 1)
        send_void(native, select(b"orderFrontRegardless"))
    else:
        # 复位到 Qt 给 Tool 窗口的浮动层级，压到 0 会掉到宿主主窗口下面。
        set_integer(native, select(b"setLevel:"), FLOATING_LEVEL)
        behavior &= ~STICKY
    set_number(native, select(b"setCollectionBehavior:"), behavior)
    return True
