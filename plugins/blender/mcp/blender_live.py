"""DriFox 按需启动的本机 Blender MCP。标准输入输出只传一行一条的 JSON-RPC。"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path


def _channel():
    path = Path(__file__).resolve().parents[1] / "tools" / "_live.py"
    spec = importlib.util.spec_from_file_location("_blender_live", path)
    channel = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(channel)
    return channel


live = _channel()
VERSIONS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
MAX_LINE = 1024 * 1024


def _tool(name, description, fields=None, required=(), *, edit=False):
    schema = {"type": "object", "properties": fields or {}, "additionalProperties": False}
    if required:
        schema["required"] = list(required)
    return {
        "name": name,
        "description": description,
        "inputSchema": schema,
        "annotations": {
            "readOnlyHint": not edit,
            "destructiveHint": edit,
            "idempotentHint": not edit,
            "openWorldHint": edit,
        },
    }


TOOLS = [
    _tool("get_addon_info", "确认当前打开的 Blender 版本、addon 版本与支持的功能。"),
    _tool("get_scene_info", "先检查已打开窗口的场景名、物体总数、前 10 个物体和材质数。"),
    _tool(
        "list_scene_items",
        "按名称片段查找当前场景中的物体、材质和集合。若 total 超过条数，请缩小搜索范围。",
        {
            "query": {"type": "string", "maxLength": 256, "description": "名称片段，留空列出所有类型"},
            "limit": {"type": "integer", "minimum": 1, "maximum": 100, "default": 30},
        },
    ),
    _tool(
        "get_object_info",
        "按精确名称读取物体的位置、旋转、缩放、材质、网格统计和世界包围盒。",
        {"name": {"type": "string", "minLength": 1, "maxLength": 256}},
        ("name",),
    ),
    _tool(
        "get_viewport_screenshot",
        "截取 Blender 的 3D 视口，返回 PNG。不会截取整个桌面。",
        {"max_size": {"type": "integer", "minimum": 120, "maximum": 1600, "default": 900}},
    ),
    _tool(
        "execute_blender_code",
        "在已打开的 Blender 主线程执行 Python，能直接更改现场，具有本机用户权限。先查场景并审阅代码。"
        "已提供 bpy，没有 df。仅执行用户要求的操作，不清场、不自动保存、不联网或安装依赖。",
        {
            "code": {
                "type": "string",
                "minLength": 1,
                "maxLength": 100000,
                "description": "Blender Python 代码",
            }
        },
        ("code",),
        edit=True,
    ),
]
SCHEMAS = {t["name"]: t["inputSchema"] for t in TOOLS}


def _validate(name, args):
    if not isinstance(name, str) or name not in SCHEMAS:
        raise ValueError("未知工具，请先列出 blender-live 的工具")
    schema = SCHEMAS[name]
    fields = schema["properties"]
    if not isinstance(args, dict) or set(args) - fields.keys():
        raise ValueError("只接受本工具定义中的参数")
    if set(schema.get("required", ())) - args.keys():
        raise ValueError("缺少必填参数")
    for key, value in args.items():
        field = fields[key]
        if field["type"] == "integer":
            if type(value) is not int or not field["minimum"] <= value <= field["maximum"]:
                raise ValueError(f"{key} 要求 {field['minimum']} 到 {field['maximum']} 之间的整数")
        elif (
            not isinstance(value, str)
            or len(value) > field["maxLength"]
            or (field.get("minLength") and not value.strip())
        ):
            raise ValueError(f"{key} 需要符合长度要求的字符串")


def _text(text, error=False):
    return {"content": [{"type": "text", "text": text}], "isError": error}


def call(name, args):
    _validate(name, args)
    try:
        if name == "get_viewport_screenshot":
            summary, data = live.capture(args.get("max_size", 900))
            result = _text(summary)
            result["content"].append({"type": "image", "mimeType": "image/png", "data": data})
            return result
        if name == "execute_blender_code":
            data = live.request("execute_code", args, timeout=120)
            return _text(str(data.get("result") or "执行完成，无输出")[-16000:])
        return _text(json.dumps(live.request(name, args), ensure_ascii=False))
    except (TimeoutError, ConnectionError) as exc:
        return _text(
            f"Blender 窗口未响应（{type(exc).__name__}）。请用 blender_doctor(mode=live) 检查窗口、addon 和端口。"
            "不需要另行下载程序。写入超时请先复查场景，不要直接重放代码。",
            True,
        )
    except (OSError, ValueError, RuntimeError) as exc:
        return _text(f"Blender 操作失败。{str(exc)[:2000]}", True)


def _error(rid, code, message):
    return {"jsonrpc": "2.0", "id": rid, "error": {"code": code, "message": message}}


def respond(req):
    if not isinstance(req, dict) or req.get("jsonrpc") != "2.0" or not isinstance(req.get("method"), str):
        return _error(None, -32600, "无效的 JSON-RPC 请求")
    if "id" not in req:
        return None
    rid, method, params = req["id"], req["method"], req.get("params", {})
    if type(rid) not in (int, str) or not isinstance(params, dict):
        return _error(None, -32600, "请求 ID 或参数格式错误")
    if method == "initialize":
        version = params.get("protocolVersion")
        result = {
            "protocolVersion": version if version in VERSIONS else VERSIONS[0],
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "blender-live", "version": "1.0.0"},
        }
    elif method == "ping":
        result = {}
    elif method == "tools/list":
        result = {"tools": TOOLS}
    elif method == "tools/call":
        try:
            result = call(params.get("name"), params.get("arguments", {}))
        except ValueError as exc:
            return _error(rid, -32602, str(exc))
    else:
        return _error(rid, -32601, "未提供此方法")
    return {"jsonrpc": "2.0", "id": rid, "result": result}


def main():
    stream = sys.stdin.buffer
    while True:
        line = stream.readline(MAX_LINE + 1)
        if not line:
            return
        if len(line) > MAX_LINE:
            while line and not line.endswith(b"\n"):
                line = stream.readline(MAX_LINE + 1)
            reply = _error(None, -32600, "请求超过 1 MiB")
        else:
            try:
                reply = respond(json.loads(line.decode("utf-8")))
            except (ValueError, RecursionError):
                reply = _error(None, -32700, "无法解析 JSON")
        if reply is not None:
            sys.stdout.buffer.write(json.dumps(reply, ensure_ascii=False).encode("utf-8") + b"\n")
            sys.stdout.buffer.flush()


if __name__ == "__main__":
    main()
