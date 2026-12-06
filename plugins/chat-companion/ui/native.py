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

from PySide6.QtWidgets import QApplication

# NSWindowLevel：普通 0、浮动 3、模态面板 8（Qt 置顶）、状态栏 25、菜单 101
FLOATING_LEVEL = 3
STATUS_LEVEL = 25
# NSWindowCollectionBehavior
CAN_JOIN_ALL_SPACES = 1 << 0
STATIONARY = 1 << 4
IGNORES_CYCLE = 1 << 6
FULL_SCREEN_AUXILIARY = 1 << 8
STICKY = CAN_JOIN_ALL_SPACES | STATIONARY | IGNORES_CYCLE
# NSTrackingAreaOptions
TRACK_ENTER_EXIT = 1 << 0
TRACK_MOUSE_MOVED = 1 << 1
TRACK_CURSOR_UPDATE = 1 << 2
TRACK_ACTIVE_ALWAYS = 1 << 7
TRACK_IN_VISIBLE_RECT = 1 << 9

class _NSRect(ctypes.Structure):
    _fields_ = [("x", ctypes.c_double), ("y", ctypes.c_double),
                ("width", ctypes.c_double), ("height", ctypes.c_double)]

_bridge = False


def _bind():
    lib = ctypes.CDLL(ctypes.util.find_library("objc"))
    lib.sel_registerName.restype = ctypes.c_void_p
    lib.sel_registerName.argtypes = [ctypes.c_char_p]
    lib.objc_getClass.restype = ctypes.c_void_p
    lib.objc_getClass.argtypes = [ctypes.c_char_p]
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
        lib.objc_getClass,
        # initWithRect:options:owner:userInfo: 的 NSRect 按值传递。
        ctypes.CFUNCTYPE(pointer, pointer, pointer, _NSRect, number, pointer, pointer)(raw),
        ctypes.CFUNCTYPE(None, pointer, pointer, pointer)(raw),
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
    select, send, send_number, send_byte, set_integer, set_number, set_boolean, send_void = bridge[:8]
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

def track_hover(window):
    """应用不在前台时也让窗口投递鼠标进出事件，返回是否已生效。

    Qt 5 的 cocoa 平台给 QNSView 挂的 NSTrackingArea 是
    NSTrackingActiveInActiveApp，应用非激活时整个 area 不活动，hover 才
    显示的按钮（活动气泡上的快捷追问、停止）要等点击激活应用后才出现。
    这里用原 area 的 owner（Qt 的 QNSViewMouseMoveHelper）重建一个
    ActiveAlways 的 area：owner 不变，事件仍由 Qt 自己分发到 QWidget。
    """
    bridge = _load()
    if bridge is None:
        return False
    (select, send, send_number, _byte, _integer, _number, _boolean,
     send_void, get_class, init_area, send_id) = bridge
    try:
        handle = int(window.winId())
    except RuntimeError:
        return False
    if not handle:
        return False
    native = ctypes.c_void_p(send(ctypes.c_void_p(handle), select(b"window")))
    if not native.value:
        return False
    view = ctypes.c_void_p(send(native, select(b"contentView")))
    if not view.value:
        return False
    areas = ctypes.c_void_p(send(view, select(b"trackingAreas")))
    if not areas.value:
        return False
    area = ctypes.c_void_p(send(areas, select(b"firstObject")))
    if not area.value:
        return False
    if send_number(area, select(b"options")) & TRACK_ACTIVE_ALWAYS:
        return True
    owner = ctypes.c_void_p(send(area, select(b"owner")))
    if not owner.value:
        return False
    klass = ctypes.c_void_p(get_class(b"NSTrackingArea"))
    fresh = ctypes.c_void_p(send(klass, select(b"alloc")))
    if not fresh.value:
        return False
    options = (TRACK_ENTER_EXIT | TRACK_MOUSE_MOVED | TRACK_CURSOR_UPDATE
               | TRACK_ACTIVE_ALWAYS | TRACK_IN_VISIBLE_RECT)
    fresh = ctypes.c_void_p(init_area(
        fresh, select(b"initWithRect:options:owner:userInfo:"), _NSRect(), options, owner, None))
    if not fresh.value:
        return False
    send_id(view, select(b"addTrackingArea:"), fresh)
    send_id(view, select(b"removeTrackingArea:"), area)
    send_void(fresh, select(b"release"))
    return True
