"""优先控制当前窗口的原版 Stellarium Web，桌面模式只操作已连接的本机服务。"""

import importlib.util
import json
import threading
import time
from concurrent.futures import Future, TimeoutError
from pathlib import Path

from drifox_zero.sdk import ToolResult, caps_for

_spec = importlib.util.spec_from_file_location(
    "stellarium_sky", Path(__file__).resolve().parents[1] / "ui" / "sky.py"
)
sky = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(sky)


def capability(ctx, key):
    pool = ctx.get("capabilities") or {}
    return pool.get(key) or caps_for(key, plugin="stellarium", surface="tool")


def connect(ctx):
    data = capability(ctx, "storage.data_dir")
    client = sky.Sky(capability(ctx, "plugin.config.read"), data() if callable(data) else data)
    client.connect()
    return client


def result(data):
    return ToolResult(True, content=json.dumps(data, ensure_ascii=False), data=data)


def failure(error):
    if isinstance(error, sky.Offline):
        return ToolResult(False, error="本机未连接 Stellarium。请在 /stellarium:sky 启动独立天文馆或连接已有实例。")
    if isinstance(error, (RuntimeError, ValueError, PermissionError)):
        return ToolResult(False, error=str(error))
    return ToolResult(False, error="星图服务返回异常，请检查设置或重新连接。")


def web_request(tool_ctx, action, **params):
    args = sky.web_command(action, params)
    show = capability(tool_ctx, "ui.card.show")
    if not show:
        raise RuntimeError("未取得当前窗口的星图工作页权限。")
    reply = Future()
    submitted = show("stellarium:sky", reveal=True, payload={"action": action, "args": args, "reply": reply})
    if not (submitted.get("submitted") if isinstance(submitted, dict) else submitted):
        raise RuntimeError("星图工作页未启用。")
    # 工作线程只传递命令与回执。主线程直调不能等待自己的事件循环。
    if action == "open" or (threading.current_thread() is threading.main_thread() and not reply.done()):
        return result({"状态": "已投递", "说明": "请在星图工作页查看进度，尚未确认执行完成。"})
    try:
        completed = reply.result(timeout=58)
    except TimeoutError:
        reply.cancel()
        raise RuntimeError("星图响应超时，请检查网络或在工作页重新加载。") from None
    if completed.get("error"):
        raise RuntimeError(completed["error"])
    return result(completed["data"])


def query(tool_ctx, action="status", keyword="", backend="web"):
    try:
        if action not in ("status", "objects", "cities", "info", "tour", "open"):
            raise ValueError("不支持的查询操作。")
        if backend == "web":
            return web_request(tool_ctx, action, keyword=keyword)
        if backend != "desktop":
            raise ValueError("请选择 web 或 desktop。")
        if action == "open":
            show = capability(tool_ctx, "ui.card.show")
            if show and show("stellarium:sky", reveal=True, payload={"backend": "desktop"}):
                return result({"说明": "已请求显示星图工作页。独立启动需在页面确认。"})
            raise RuntimeError("未能打开工作页，请使用 /stellarium:sky。")
        client = connect(tool_ctx)
        if action == "status":
            return result(client.snapshot())
        if action == "tour":
            return result({"地平线上方的精选天体": client.tour(), "说明": "未考虑日光、天气和光污染。"})
        if action in ("objects", "cities"):
            return result({"候选": client.search(keyword, action == "cities")})
        if action == "info":
            info = client.body(sky.text(keyword))
            if not info:
                raise ValueError("星表中未找到该天体，试试英文名或星表编号。")
            status = client._request("main/status")
            return result({"object": info, "location": status["location"], "time": status["time"]})
        raise ValueError("不支持的查询操作。")
    except Exception as exc:
        return failure(exc)


def guide(tool_ctx, target=None, city=None, moment=None, fov=None, running=None, coordinates=None, heading=None,
          layers=None, backend="web", restore=False):
    try:
        params = dict(target=target, city=city, moment=moment, fov=fov, running=running,
                      coordinates=coordinates, heading=heading, layers=layers)
        if type(restore) is not bool or (restore and any(v is not None for v in params.values())):
            raise ValueError("复原操作须单独使用。")
        if backend == "web":
            return web_request(tool_ctx, "restore" if restore else "view", **params)
        if backend != "desktop" or layers is not None or restore:
            raise ValueError("图层和复原工具仅支持 web 模式。")
        if not any((target, city, moment, coordinates, heading)) and fov is None and running is None:
            raise ValueError("请指定至少一项导览参数。")
        client = connect(tool_ctx)
        client.set_view(target=target, city=city, moment=moment, fov=fov,
                        running=running, coordinates=coordinates, heading=heading)
        time.sleep(1.05)
        return result(client.snapshot())
    except Exception as exc:
        return failure(exc)


def register(registry):
    backend = {"type": "string", "enum": ["web", "desktop"], "description": "默认 web。仅在用户指定独立桌面版时用 desktop。"}
    for name, title, impl, description, properties in (
        ("stellarium_query", "星图查询", query,
         "在当前窗口打开并查询 Stellarium Web。status 读观测状态，objects/cities 搜天体/地点，info 查一个天体，"
         "tour 列出当前地平线上方的精选天体，open 在用户要求时打开星图工作页。查询结果不代表实地能见度。",
         {
             "backend": backend,
             "action": {"type": "string", "enum": ["status", "objects", "cities", "info", "tour", "open"]},
             "keyword": {"type": "string", "description": "查询对象，支持常用中文名、英文地名、星表编号。"},
         }),
        ("stellarium_view", "星空导览", guide,
         "在当前窗口的 Stellarium Web 互动星图中调整地点、时间、视场、图层或居中天体，并回读状态。"
         "日期必须有明确时区，跳转后默认暂停。执行时会展示星图。",
         {
             "backend": backend,
             "layers": {"type": "object", "description": "Web 图层开关", "additionalProperties": False,
                        "properties": {k: {"type": "boolean"} for k in sky.WEB_LAYERS}},
             "restore": {"type": "boolean", "description": "单独传 true 恢复打开 Web 星图时的初始视图。"},
             "target": {"type": "string", "description": "天体名或编号，如月球、木星、M42"},
             "heading": {"type": "string", "enum": list(sky.HEADINGS), "description": "自由观测朝向，与 target 二选一。"},
             "city": {"type": "string", "description": "城市名，有歧义先查询 cities 并用完整地点 ID。"},
             "coordinates": {"type": "array", "minItems": 2, "maxItems": 2, "items": {"type": "number"},
                             "description": "与 city 二选一，依次为纬度、经度，北纬和东经为正。"},
             "moment": {"type": "string", "description": "含时区的 ISO 8601 时间或 now 回到现在。"},
             "running": {"type": "boolean", "description": "true 正常流逝，false 暂停。"},
             "fov": {"type": "number", "minimum": 0.01, "maximum": 180, "description": "视场角，单位度。"},
         }),
    ):
        schema = {"type": "function", "function": {
            "name": name, "description": description,
            "parameters": {"type": "object", "properties": properties, "additionalProperties": False},
        }}
        registry.register(name, schema, impl=impl, danger="safe" if impl is query else "dangerous",
                          group="星图", icon="star", cn_name=title, description=description)
