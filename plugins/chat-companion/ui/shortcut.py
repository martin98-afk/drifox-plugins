"""Windows 桌面唤醒快捷键，使用线程热键并随插件释放。"""

import ctypes
import sys
from ctypes import wintypes

from PySide6.QtCore import QAbstractNativeEventFilter, QTimer
from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import QApplication


class WakeShortcut(QAbstractNativeEventFilter):
    def __init__(self, wake):
        super().__init__()
        self.wake = wake
        self.atom = 0

    def bind(self, sequence):
        self.close()
        if not sequence or sys.platform != "win32":
            return True
        parts = QKeySequence(sequence).toString(QKeySequence.PortableText).upper().split("+")
        mods = {"CTRL": 2, "ALT": 1, "SHIFT": 4, "META": 8}
        if len(parts) < 2 or any(key not in mods for key in parts[:-1]):
            return False
        key = parts[-1]
        if len(key) == 1 and key.isascii() and key.isalnum():
            vk = ord(key)
        elif key == "SPACE":
            vk = 32
        elif key.startswith("F") and key[1:].isdigit() and 1 <= int(key[1:]) <= 24:
            vk = 111 + int(key[1:])
        else:
            return False
        kernel = ctypes.windll.kernel32
        self.atom = kernel.GlobalAddAtomW("DriFox.NullSignal.Wake")
        if not self.atom:
            return False
        if not ctypes.windll.user32.RegisterHotKey(None, self.atom, 0x4000 | sum(mods[k] for k in set(parts[:-1])), vk):
            kernel.GlobalDeleteAtom(self.atom)
            self.atom = 0
            return False
        QApplication.instance().installNativeEventFilter(self)
        return True

    def nativeEventFilter(self, event_type, message):
        if bytes(event_type) in (b"windows_generic_MSG", b"windows_dispatcher_MSG"):
            msg = wintypes.MSG.from_address(int(message))
            if msg.message == 0x312 and self.atom and msg.wParam == self.atom:
                QTimer.singleShot(0, self.wake)
                return True, 0
        return False, 0

    def close(self):
        if self.atom:
            QApplication.instance().removeNativeEventFilter(self)
            ctypes.windll.user32.UnregisterHotKey(None, self.atom)
            ctypes.windll.kernel32.GlobalDeleteAtom(self.atom)
            self.atom = 0
