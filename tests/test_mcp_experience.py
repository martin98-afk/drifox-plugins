"""连接器的首次使用路径。宿主集成用例仅使用本地命令解析器和模拟凭据。"""

import json
import re
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

PLUGINS = Path(__file__).resolve().parents[1] / "plugins"
CONNECTORS = {
    path.parents[1].name: path.parents[1]
    for path in sorted(PLUGINS.glob("*/.drifox-plugin/plugin.json"))
    if "connector" in json.loads(path.read_bytes()).get("keywords", [])
}


def command_file(plugin):
    (path,) = (plugin / "commands").glob("mcp-*.md")
    return path


def config(plugin):
    return json.loads((plugin / ".mcp.json").read_bytes())["mcpServers"][plugin.name]


def test_shortcuts_have_unique_names():
    assert CONNECTORS
    commands = [command_file(plugin).stem for plugin in CONNECTORS.values()]
    assert len(set(commands)) == len(commands)
    assert not set(commands).intersection(p.parent.name for p in PLUGINS.glob("*/skills/*/SKILL.md"))


@pytest.mark.parametrize("name", CONNECTORS)
def test_shortcut_targets_its_own_server_and_has_runnable_examples(name):
    plugin = CONNECTORS[name]
    manifest = json.loads((plugin / ".drifox-plugin/plugin.json").read_bytes())
    assert manifest["components"]["mcp"] and manifest["components"]["commands"]
    path = command_file(plugin)
    text = path.read_text(encoding="utf-8")
    guide = (plugin / "README.md").read_text(encoding="utf-8")
    assert set(re.findall(r'mcp_manage\(action="\w+", name="([^"]+)"\)', text)) == {name}
    assert set(re.findall(r"mcp__([\w-]+)__", text)) == {name}
    examples = re.findall(rf"`/{re.escape(path.stem)} (--[\w-]+) [^`\n]+`", guide)
    assert len(set(examples)) == 2
    for option in ["--setup", *examples]:
        assert f'name: "{option}"' in text
        assert f"<!-- section:{option[2:]} -->" in text
    server = config(plugin)
    if cred := server.get("credential"):
        assert cred["getUrl"] in guide
        assert "自动保存" in guide and "获取 Key" in text
        assert cred["label"] in text
        if cred["inject"]["type"] == "url":
            assert "https://" in cred["placeholder"]
        if cred["inject"]["type"] == "header":
            assert "Bearer" in cred["placeholder"]


@pytest.mark.parametrize("name", CONNECTORS)
def test_host_routes_each_task_independently(name):
    loader = pytest.importorskip("plugins.conversation_engine.core.commands.builtin_commands")
    command = loader._load_command_file(command_file(CONNECTORS[name]))
    manager = loader.CommandManager()
    manager.register(
        command["name"],
        loader.CommandType.PROMPT,
        parameters=command["parameters"],
        prompt_text=command["prompt_text"],
        prompt_sections=command["prompt_sections"],
    )
    flags = [p.name for p in command["parameters"]]
    assert len(flags) == 3 and flags[0] == "--setup"
    assert all(not p.required and p.mutex_group == "task" for p in command["parameters"])
    body = command["prompt_text"]
    sections = {
        flag: body.split(f"<!-- section:{marker} -->", 1)[1].split("<!-- end -->", 1)[0].strip()
        for flag, marker in command["prompt_sections"].items()
    }
    for args in ["", *flags, " ".join(flags)]:
        result = manager.execute(f"/{command['name']} {args}")
        selected = manager.select_prompt(result.command_name, result.remainder)
        assert f'mcp_manage(action="list", name="{name}")' in selected
        assert [flag for flag, content in sections.items() if content in selected] == args.split()[:1]


@pytest.mark.parametrize("name", [name for name, plugin in CONNECTORS.items() if config(plugin).get("credential")])
def test_host_injects_saved_value_once(name, monkeypatch):
    runtime = pytest.importorskip("plugins.tool_runtime.toolkit.mcp_tools")
    host = pytest.importorskip("plugins.extension_host.managers.plugin_manager")
    plugin = CONNECTORS[name]
    entry = host.PluginManager._build_mcp_entry(None, name, config(plugin), plugin / ".mcp.json")
    inject = entry["credential"]["inject"]
    value = "https://example.invalid/mock" if inject["type"] == "url" else "mock-value"
    monkeypatch.setattr(runtime, "get_credential", lambda p, s: value if (p, s) == (name, name) else "")
    resolved = runtime._resolve_mcp_credentials(entry)
    assert value not in str(entry)
    if inject["type"] == "url":
        assert resolved["url"] == value
    elif inject["type"] == "query":
        assert parse_qs(urlsplit(resolved["url"]).query)[inject["name"]] == [value]
    else:
        expected = value if name == "tencent-docs" else f"Bearer {value}"
        assert resolved["headers"]["Authorization"] == expected
