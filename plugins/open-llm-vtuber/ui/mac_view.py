"""只为虚拟伙伴使用支持摄像头、麦克风和 AudioWorklet 的系统网页视图。"""

import sys
import uuid
import weakref

import AppKit
import Foundation
import WebKit
import objc
from PyQt5 import sip
from PyQt5.QtCore import QTimer, Qt, pyqtSignal
from PyQt5.QtWidgets import QWidget


class MacView(QWidget):
    loadFinished = pyqtSignal(bool)
    renderProcessTerminated = pyqtSignal()

    def __init__(self, parent, run):
        if getattr(sys, "frozen", False):
            bundle = Foundation.NSBundle.mainBundle()
            if not all(bundle.objectForInfoDictionaryKey_(key) for key in
                       ("NSCameraUsageDescription", "NSMicrophoneUsageDescription")):
                raise RuntimeError("此构建未声明摄像头和麦克风权限，请用浏览器打开。")
        super().__init__(parent)
        self.setAttribute(Qt.WA_NativeWindow)
        self.setFocusPolicy(Qt.StrongFocus)
        self.origin = run.origin
        self.container = objc.objc_object(c_void_p=int(self.winId()))
        config = WebKit.WKWebViewConfiguration.alloc().init()
        config.setMediaTypesRequiringUserActionForPlayback_(WebKit.WKAudiovisualMediaTypeNone)
        stores = WebKit.WKWebsiteDataStore
        if hasattr(stores, "dataStoreForIdentifier_"):
            key = uuid.uuid5(uuid.NAMESPACE_URL, str(run.base) + "/" + self.origin)
            uid = Foundation.NSUUID.alloc().initWithUUIDString_(str(key))
            store = stores.dataStoreForIdentifier_(uid)
        else:
            store = stores.nonPersistentDataStore()
        config.setWebsiteDataStore_(store)
        view = WebKit.WKWebView.alloc().initWithFrame_configuration_(self.container.bounds(), config)
        view.setAutoresizingMask_(AppKit.NSViewWidthSizable | AppKit.NSViewHeightSizable)
        self.container.addSubview_(view)
        self.native = view
        self.poll = QTimer(self)
        self.poll.timeout.connect(self._ready)
        # 只在用户通过系统网页授权后才允许采集。切离时同步关闭设备。
        self.destroyed.connect(lambda: _dispose(view))

    def page(self):
        return self

    def setUserContent(self, scripts, *, remote):
        controller = self.native.configuration().userContentController()
        controller.removeAllUserScripts()
        for source in scripts:
            script = WebKit.WKUserScript.alloc().initWithSource_injectionTime_forMainFrameOnly_(
                source, WebKit.WKUserScriptInjectionTimeAtDocumentStart, True)
            controller.addUserScript_(script)

    def setUrl(self, url):
        if url.toString() != self.origin + "/":
            raise ValueError("只允许虚拟伙伴的本机首页。")
        nsurl = Foundation.NSURL.URLWithString_(url.toString())
        self.native.loadRequest_(Foundation.NSURLRequest.requestWithURL_(nsurl))
        self.poll.start(160)

    def _ready(self):
        if not self.native.isLoading():
            self.runJavaScript("document.readyState !== 'loading' && !!document.querySelector('#root')",
                               self._loaded)

    def _loaded(self, ok):
        if ok and self.poll.isActive():
            self.poll.stop()
            self.loadFinished.emit(True)

    def runJavaScript(self, source, callback):
        ref = weakref.ref(self)

        def completed(value, error):
            owner = ref()
            if owner is not None and not sip.isdeleted(owner):
                callback(None if error else value)

        self.native.evaluateJavaScript_completionHandler_(source, completed)

    def hideEvent(self, event):
        self.native.evaluateJavaScript_completionHandler_(
            "window.dispatchEvent(new Event('drifox-hide'))", None)
        _stop_capture(self.native)
        super().hideEvent(event)


def _stop_capture(view):
    for method in ("setCameraCaptureState_completionHandler_", "setMicrophoneCaptureState_completionHandler_"):
        stop = getattr(view, method, None)
        if stop:
            stop(WebKit.WKMediaCaptureStateNone, None)


def _dispose(view):
    _stop_capture(view)
    view.stopLoading()
    view.removeFromSuperview()
