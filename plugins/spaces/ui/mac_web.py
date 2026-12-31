"""用 macOS 的 WebKit 承载原站。登录、站点权限和网页存储均由系统管理。"""

import uuid
import weakref
from pathlib import Path

import AppKit
import Foundation
import objc
from PyQt5 import sip
from PyQt5.QtCore import QTimer, Qt, QUrl, pyqtSignal
from PyQt5.QtWidgets import QDialog, QFileDialog, QVBoxLayout, QWidget

# 部分发布包仅有 Cocoa 的 PyObjC 绑定。直接加载系统框架，无需安装新模块。
objc.loadBundle(
    "WebKit",
    {},
    bundle_path="/System/Library/Frameworks/WebKit.framework",
    scan_classes=False,
)
WKView = objc.lookUpClass("WKWebView")
WKConfig = objc.lookUpClass("WKWebViewConfiguration")
Stores = objc.lookUpClass("WKWebsiteDataStore")
NSURL = Foundation.NSURL


def owner(delegate):
    panel = delegate.ref()
    return (
        panel
        if panel is not None and not sip.isdeleted(panel) and panel.native is not None
        else None
    )


def delegate_type():
    # 热重载不能向 ObjC 重复注册同名类。只使用 WebKit 的公开委托方法。
    name = "DriFoxSpace" + uuid.uuid4().hex
    base = type(name, (Foundation.NSObject,), {})
    methods = {}

    def method(signature, block=None):
        def wrap(fn):
            selector = fn.__name__.replace("_", ":").encode()
            if block:
                index = selector.count(b":") + 1
                info = {
                    "retval": {"type": b"v"},
                    "arguments": {0: {"type": b"^v"}, 1: {"type": block}},
                }
                objc.registerMetaDataForSelector(
                    name.encode(), selector, {"arguments": {index: {"callable": info}}}
                )
            methods[fn.__name__] = objc.selector(
                fn, selector=selector, signature=signature
            )
            return fn

        return wrap

    @method(b"v@:@@@?", b"q")
    def webView_decidePolicyForNavigationAction_decisionHandler_(
        self, view, action, done
    ):
        url = action.request().URL()
        scheme = url.scheme() if url else ""
        if scheme not in ("https", "about", "blob", "data"):
            done(0)
        elif getattr(action, "shouldPerformDownload", lambda: False)():
            done(2)
        else:
            done(1)

    @method(b"v@:@@@?", b"q")
    def webView_decidePolicyForNavigationResponse_decisionHandler_(
        self, view, response, done
    ):
        http = response.response()
        header = (
            getattr(http, "valueForHTTPHeaderField_", lambda key: None)(
                "Content-Disposition"
            )
            or ""
        )
        done(
            2
            if not response.canShowMIMEType() or header.lower().startswith("attachment")
            else 1
        )

    @method(b"v@:@@@")
    def webView_navigationAction_didBecomeDownload_(self, view, action, download):
        download.setDelegate_(self)

    @method(b"v@:@@@")
    def webView_navigationResponse_didBecomeDownload_(self, view, response, download):
        download.setDelegate_(self)

    @method(b"v@:@@@@?", b"@")
    def download_decideDestinationUsingResponse_suggestedFilename_completionHandler_(
        self, download, response, filename, done
    ):
        dest = None
        try:
            panel = owner(self)
            if panel:
                name = Path(str(filename or "下载")).name
                target = QFileDialog.getSaveFileName(panel, "保存下载文件", name)[0]
                if target:
                    # WKDownload 只能写入尚不存在的路径，不移除现有文件。
                    path = Path(target)
                    n = 1
                    while path.exists():
                        path = Path(target).with_name(
                            f"{Path(target).stem} ({n}){Path(target).suffix}"
                        )
                        n += 1
                    dest = NSURL.fileURLWithPath_(str(path))
        finally:
            done(dest)

    @method(b"v@:@@@@?", b"@")
    def webView_runOpenPanelWithParameters_initiatedByFrame_completionHandler_(
        self, view, params, frame, done
    ):
        urls = None
        try:
            panel = owner(self)
            if panel:
                if getattr(params, "allowsDirectories", lambda: False)():
                    paths = [QFileDialog.getExistingDirectory(panel, "选择文件夹")]
                elif params.allowsMultipleSelection():
                    paths = QFileDialog.getOpenFileNames(panel, "选择文件")[0]
                else:
                    paths = [QFileDialog.getOpenFileName(panel, "选择文件")[0]]
                urls = [NSURL.fileURLWithPath_(p) for p in paths if p] or None
        finally:
            done(urls)

    @method(b"@@:@@@@")
    def webView_createWebViewWithConfiguration_forNavigationAction_windowFeatures_(
        self, view, config, action, features
    ):
        panel = owner(self)
        if panel:
            return panel.popup(config)
        return None

    @method(b"v@:@")
    def webViewDidClose_(self, view):
        panel = owner(self)
        if panel and isinstance(panel.parentWidget(), QDialog):
            panel.parentWidget().close()

    @method(b"v@:@")
    def webViewWebContentProcessDidTerminate_(self, view):
        panel = owner(self)
        if panel:
            panel.renderProcessTerminated.emit(1, 0)

    @method(b"v@:@@")
    def webView_didFinishNavigation_(self, view, nav):
        panel = owner(self)
        if panel:
            panel.sync_url()
            panel.loadFinished.emit(True)

    @method(b"v@:@@@")
    def webView_didFailProvisionalNavigation_withError_(self, view, nav, error):
        panel = owner(self)
        if panel and error.code() != -999:
            panel.loadFinished.emit(False)

    return type(name + "Delegate", (base,), methods)


Delegate = delegate_type()


def release(view):
    view.setUIDelegate_(None)
    view.setNavigationDelegate_(None)
    view.stopLoading()
    view.removeFromSuperview()


class MacWeb(QWidget):
    loadFinished = pyqtSignal(bool)
    urlChanged = pyqtSignal(QUrl)
    renderProcessTerminated = pyqtSignal(int, int)

    def __init__(self, parent, base, config=None):
        super().__init__(parent)
        self.base = base
        self.setAttribute(Qt.WA_NativeWindow)
        self.setFocusPolicy(Qt.StrongFocus)
        self.container = objc.objc_object(c_void_p=int(self.winId()))
        if config is None:
            config = WKConfig.alloc().init()
            if hasattr(Stores, "dataStoreForIdentifier_"):
                key = uuid.uuid5(
                    uuid.NAMESPACE_URL, str(base.resolve()) + "/chatgpt.com/space"
                )
                uid = Foundation.NSUUID.alloc().initWithUUIDString_(str(key))
                config.setWebsiteDataStore_(Stores.dataStoreForIdentifier_(uid))
            else:
                config.setWebsiteDataStore_(Stores.nonPersistentDataStore())
            prefs = config.preferences()
            if hasattr(prefs, "setElementFullscreenEnabled_"):
                prefs.setElementFullscreenEnabled_(True)
        view = WKView.alloc().initWithFrame_configuration_(
            self.container.bounds(), config
        )
        self.native = view
        self.delegate = Delegate.alloc().init()
        self.delegate.ref = weakref.ref(self)
        view.setUIDelegate_(self.delegate)
        view.setNavigationDelegate_(self.delegate)
        view.setAutoresizingMask_(
            AppKit.NSViewWidthSizable | AppKit.NSViewHeightSizable
        )
        self.container.addSubview_(view)
        self.current = QUrl()
        self.watch = QTimer(self)
        self.watch.timeout.connect(self.sync_url)
        self.watch.start(350)
        self.destroyed.connect(lambda: release(view))

    def setUrl(self, url):
        target = NSURL.URLWithString_(url.toString(QUrl.FullyEncoded))
        self.native.loadRequest_(Foundation.NSURLRequest.requestWithURL_(target))

    def sync_url(self):
        if self.native and self.native.URL():
            u = QUrl(self.native.URL().absoluteString())
            if u != self.current:
                self.current = u
                self.urlChanged.emit(u)

    def url(self):
        return self.current

    def back(self):
        self.native.goBack()

    def forward(self):
        self.native.goForward()

    def reload(self):
        self.native.reload()

    def popup(self, config):
        dialog = QDialog(self)
        dialog.setAttribute(Qt.WA_DeleteOnClose)
        dialog.resize(780, 730)
        dialog.setWindowTitle("ChatGPT Space")
        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(0, 0, 0, 0)
        child = MacWeb(dialog, self.base, config)
        child.urlChanged.connect(
            lambda u: dialog.setWindowTitle(u.host() or "ChatGPT Space")
        )
        layout.addWidget(child)
        dialog.show()
        return child.native

    def hideEvent(self, event):
        super().hideEvent(event)
        if self.native:
            for name in (
                "setCameraCaptureState_completionHandler_",
                "setMicrophoneCaptureState_completionHandler_",
            ):
                if hasattr(self.native, name):
                    getattr(self.native, name)(0, None)

    def shutdown(self):
        self.watch.stop()
        if self.native:
            release(self.native)
            self.native = None
