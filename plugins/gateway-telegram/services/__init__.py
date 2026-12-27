"""平台随 IM 服务绑定和释放，设置页重载不重启连接。"""

REGISTER = "service.system-im:register_platform"
CAPTURE = "service.system-im:capture_group"


def register_services(pool):
    def attach(ready):
        from .telegram import PLUGIN_NAME, definition

        platform = definition(ready["plugin.config.read"], ready["plugin.config.write"], ready.get(CAPTURE))
        return ready[REGISTER](PLUGIN_NAME, platform)

    pool.inject([REGISTER, "plugin.config.read", "plugin.config.write"], attach, optional=[CAPTURE])
