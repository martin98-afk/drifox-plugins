"""按需 MCP 读写协议测试。使用独立 Python 进程和本机模拟应答，不安装依赖。"""

import base64
import importlib.util
import json
import subprocess
import sys
from pathlib import Path
from unittest.mock import Mock

import pytest

ROOT = Path(__file__).resolve().parents[1] / "plugins" / "blender"


@pytest.fixture(scope="module")
def mcp():
    spec = importlib.util.spec_from_file_location("blender_live", ROOT / "mcp/blender_live.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def rpc(method, **params):
    return {"jsonrpc": "2.0", "id": 8, "method": method, "params": params}


def test_blender_mcp_isolated_stdio_and_offline_legacy(tmp_path):
    configs = json.loads((ROOT / ".mcp.json").read_text(encoding="utf-8"))["mcpServers"]
    live = configs["blender-live"]
    assert not live["enabled"] and live["onDemand"] and live["command"] == "python3"
    assert not configs["blender"]["enabled"]
    assert {"--offline", "--no-python-downloads"} <= set(configs["blender"]["args"])
    args = [s.replace("${CLAUDE_PLUGIN_ROOT}", str(ROOT)) for s in live["args"]]
    assert "-S" in args and "-I" in args
    hello = rpc("initialize", protocolVersion="2025-06-18")
    ready = {"jsonrpc": "2.0", "method": "notifications/initialized"}
    lines = [json.dumps(v) for v in [hello, ready, rpc("tools/list"), rpc("unknown")]]
    lines += ["{", "x" * (1024**2 + 5), json.dumps(rpc("ping"))]
    result = subprocess.run(
        [sys.executable, *args],
        input="\n".join(lines) + "\n",
        cwd=tmp_path,
        capture_output=True,
        timeout=15,
        check=True,
        encoding="utf-8",
    )
    assert not result.stderr
    init, listing, unknown, broken, oversized, pong = map(json.loads, result.stdout.splitlines())
    assert init["result"]["protocolVersion"] == "2025-06-18"
    assert init["result"]["capabilities"] == {"tools": {}}
    tools = {t["name"]: t for t in listing["result"]["tools"]}
    assert set(tools) == {
        "get_addon_info",
        "get_scene_info",
        "list_scene_items",
        "get_object_info",
        "get_viewport_screenshot",
        "execute_blender_code",
    }
    for name, tool in tools.items():
        assert not tool["inputSchema"]["additionalProperties"]
        assert tool["annotations"]["readOnlyHint"] == (name != "execute_blender_code")
    assert [r["error"]["code"] for r in [unknown, broken, oversized]] == [-32601, -32700, -32600]
    assert pong == {"jsonrpc": "2.0", "id": 8, "result": {}}
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize(
    "name,args",
    [
        ("bad_tool", {}),
        ("get_scene_info", {"host": "example.test"}),
        ("list_scene_items", {"limit": 0}),
        ("list_scene_items", {"limit": True}),
        ("get_object_info", {}),
        ("get_object_info", {"name": "  "}),
        ("execute_blender_code", {"code": "x" * 100001}),
        ("execute_blender_code", []),
        ("get_viewport_screenshot", {"max_size": 1601}),
        ("get_viewport_screenshot", {"filepath": "view.png"}),
    ],
)
def test_blender_mcp_invalid_args_and_notifications_never_call_blender(mcp, monkeypatch, name, args):
    request = Mock(side_effect=AssertionError("不应访问 Blender"))
    monkeypatch.setattr(mcp.live, "request", request)
    reply = mcp.respond(rpc("tools/call", name=name, arguments=args))
    assert reply["id"] == 8 and reply["error"]["code"] == -32602
    notification = rpc("tools/call", name="execute_blender_code", arguments={"code": "pass"})
    notification.pop("id")
    assert mcp.respond(notification) is None
    request.assert_not_called()


def test_blender_mcp_read_write_and_missing_window(mcp, monkeypatch):
    request = Mock(
        side_effect=[
            {"name": "五角星"},
            {"result": "完成"},
            ConnectionRefusedError(),
            RuntimeError("缺少对象"),
        ]
    )
    monkeypatch.setattr(mcp.live, "request", request)
    read = mcp.call("get_object_info", {"name": "五角星"})
    assert not read["isError"] and json.loads(read["content"][0]["text"])["name"] == "五角星"
    request.assert_called_once_with("get_object_info", {"name": "五角星"})
    edited = mcp.call("execute_blender_code", {"code": "print('完成')"})
    request.assert_called_with("execute_code", {"code": "print('完成')"}, timeout=120)
    assert edited["content"][0]["text"] == "完成"
    error = mcp.call("get_scene_info", {})
    assert error["isError"] and "blender_doctor" in error["content"][0]["text"]
    error = mcp.call("get_object_info", {"name": "test"})
    assert error["isError"] and "缺少对象" in error["content"][0]["text"]


@pytest.mark.parametrize("valid", [False, True])
def test_blender_mcp_temporary_viewport_image(mcp, monkeypatch, valid):
    paths = []
    image = bytes.fromhex("89504e470d0a1a0a") if valid else b"invalid"

    def request(name, params, timeout):
        assert name == "get_viewport_screenshot" and params["max_size"] == 300
        paths.append(Path(params["filepath"]))
        paths[-1].write_bytes(image)
        return {"width": 300, "height": 240}

    monkeypatch.setattr(mcp.live, "request", request)
    reply = mcp.call("get_viewport_screenshot", {"max_size": 300})
    assert not paths[0].parent.exists()
    assert reply["isError"] != valid
    if valid:
        info, content = reply["content"]
        assert "300x240" in info["text"]
        assert content["mimeType"] == "image/png" and base64.b64decode(content["data"]) == image
