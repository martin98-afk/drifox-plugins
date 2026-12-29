"""只提供工作页容器。各应用在自己的清单中申请权限。"""

from weakref import WeakSet

SERVICE = "service.local-web-runtime:workspace"
PAGES = WeakSet()


class Factory:
    def release(self, app):
        from .local import release

        release(app)

    def mount(self, parent, app):
        from .page import Workspace

        page = Workspace(parent, app)
        PAGES.add(page)
        return page


def register_ui(registry):
    from drifox_zero.sdk import pool_for

    pool = pool_for(plugin="local-web-runtime", surface="ui")
    if pool is not None and SERVICE in (pool.declared() or ()):
        registry.publish_service(SERVICE, pool, Factory(), methods=("mount", "release"))


def unload_ui(registry):
    from PyQt5 import sip
    from .local import close_all

    try:
        for page in list(PAGES):
            if sip.isdeleted(page) or page.closed:
                continue
            page.shutdown()
            page.hide()
            retry = getattr(page.parentWidget(), "retry", None)
            if retry is not None and not sip.isdeleted(retry):
                retry.show()
    finally:
        close_all()
