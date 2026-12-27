"""平台随 IM 服务绑定和释放，设置页重载不重启连接。"""

REGISTER = "service.system-im:register_platform"


def register_services(pool):
    def attach(ready):
        from .dingtalk import PLUGIN_NAME, definition

        platform = definition(ready["plugin.config.read"], ready["plugin.config.write"])
        return ready[REGISTER](PLUGIN_NAME, platform)

    pool.inject([REGISTER, "plugin.config.read", "plugin.config.write"], attach)
