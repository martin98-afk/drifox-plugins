"""DriFox 工具按需发现、会话提示和下载拦截的实际回归。"""

import importlib.util
import json
import shutil
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1] / "plugins" / "blender"
TASK = "参考项目的图标\n用Blender建模吉祥物"
MISSING = "没有找到匹配的工具。可用 queries 换中英文关键词或用 tool_names 精确查找。"
DOWNLOAD = (
    "curl -L https://download.blender.org/release/Blender4.5/blender-4.5.18-macos-arm64.dmg -o blender.dmg"
)
NOTICE = """<system-reminder>
插件变更:
<plugin-changed-hook>
来源：blender
新增工具：blender_assemble、blender_build、blender_doctor、blender_loft、blender_prepare、blender_run、blender_scene、blender_setup、blender_view
使用新增或变更的工具前，先用 tool_search 查询最新参数，再用 tool_execute 调用。
</plugin-changed-hook>
</system-reminder>"""
OUTPUT_COMMANDS = [
    'cd "项目/Blender" && rm -rf "三角圆边桌-85728_j3" && ls -la "三角圆边桌-bz5gbr3u"',
    'rm -rf "Blender/三角圆边桌-85728_j3"',
    'cd Blender&&rm -rf "三角圆边桌-85728_j3"',
    r"Remove-Item -Recurse -Force '.\Blender\边桌-85728_j3'",
    "cd \"项目/Blender/三角圆边桌-bz5gbr3u\" && python3 -c \"open('三角圆边桌.glb','rb')\"",
    "cd Blender && python3 -c \"print(open('三角圆边桌-bz5gbr3u/report.json').read())\"",
]


@pytest.fixture(scope="module")
def hook():
    spec = importlib.util.spec_from_file_location("blender_hook", ROOT / "hooks/blender_hook.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.mark.parametrize(
    "text", [TASK, "按附件建模一把椅子", "给我做个3D小狐狸", "导出为GLB", "Edit my model in Blender"]
)
def test_blender_routes_requests_without_command(hook, text):
    guidance = hook.route("PreUserMessage", {"message": text})
    assert "mcp_manage" not in guidance
    for word in (
        "blender:blender-modeling",
        "tool_search",
        "tool_execute",
        "blender_doctor",
        "blender_build",
        "code_file",
        "edits",
    ):
        assert word in guidance


@pytest.mark.parametrize(
    "text",
    [
        "用 MCP 建一个 Blender 吉祥物",
        "查看已打开的 Blender",
        "检查我当前打开的 Blender 窗口",
        "把 Blender 里选中的圆环改成蓝色",
        "在 Blender 窗口中移动椅子",
        "看看我打开着的 Blender",
        "通过 BlenderMCP 查看物体",
        "Read the active scene in Blender",
        "Show my Blender viewport",
    ],
)
def test_blender_routes_live_session_to_on_demand_mcp(hook, text):
    guidance = hook.route("PreUserMessage", {"message": text})
    for word in (
        "mcp_manage",
        "action=list",
        "action=enable",
        "action=disable",
        "mcp__blender-live__get_scene_info",
    ):
        assert word in guidance
    assert "blender_build" not in guidance


@pytest.mark.parametrize(
    "text",
    [
        "打开附件中的 .blend 文件导出 GLB",
        "用 Blender 建模，不要用 MCP",
        "只在后台建模，别碰 Blender 窗口",
        "Use Blender to model a toy without MCP",
        "不用 Bash，用 Blender 做一台收音机",
    ],
)
def test_blender_prefers_files_and_respects_opt_out(hook, text):
    guidance = hook.route("PreUserMessage", {"message": text})
    assert "blender_build" in guidance and "mcp_manage" not in guidance


def test_blender_explicit_native_window_request_does_not_change_background(hook):
    guidance = hook.route("PreUserMessage", {"message": "不用 MCP，直接读取已打开的 Blender 窗口"})
    assert "blender_scene" in guidance and "mcp_manage" not in guidance and "blender_build" not in guidance


@pytest.mark.parametrize(
    "text",
    [
        "修复 Blender 插件安装故障",
        "推荐一台 3D 打印机",
        "帮我做数据库建模",
        "用 Three.js 做一个 3D 场景",
        "不要用 Blender，帮我做个立体模型",
        "3D 电影几点上映",
        "升级依赖",
        "blender:blender-modeling 已经加载",
        "做一个3D网页",
        "做一个 GitHub MCP",
        "用命令行运行 Blender 渲染",
        "为什么 Blender 不会主动使用 MCP？",
        "介绍一下 Blender MCP 的配置",
        "What is Blender MCP?",
    ],
)
def test_blender_does_not_change_other_tasks(hook, text):
    assert not hook.route("PreUserMessage", {"message": text})
    assert not hook.route("PreUserMessage", {"message": TASK, "is_subagent_call": True})


@pytest.mark.parametrize(
    "command",
    [
        DOWNLOAD,
        "wget https://mirror.example/blender-4.5.1-linux-x64.tar.xz",
        "uv pip install bpy==4.5",
        "brew install --cask blender",
        "winget install BlenderFoundation.Blender",
        "curl -fsSL https://example.test/Blender.dmg",
        "uvx --python 3.11 mcp-for-blender",
        "python3 -m pip install mcp-for-blender",
        "uv tool run blender-mcp",
        "Invoke-WebRequest -Uri https://example.test/Blender-4.5-windows-x64.zip -OutFile b.zip",
    ],
)
def test_blender_download_command_redirects_to_prompt(hook, command):
    context = {"tool_name": "Bash", "message": TASK, "tool_input": {"command": command}}
    decision = hook.guard("PreToolUse", context)
    assert decision["decision"] == "block" and "blender_prepare" in decision["output"]
    assert not hook.guard("PreToolUse", {**context, "message": "维护我的发布脚本"})
    assert not hook.guard("PreToolUse", {**context, "tool_name": "Read"})


@pytest.mark.parametrize(
    "command",
    [
        '"/Applications/Blender.app/Contents/MacOS/Blender" --background --python model.py',
        "blender -b thing.blend -P model.py",
        "python3 -c 'import bpy; print(bpy.app.version)'",
        "python <<'PY'\nfrom bpy import data\nPY",
        "blender.exe scene.blend --python-expr 'import bpy'",
        "cd Blender && python3 -c \"import json; print(json.load(open('report.json')))\"",
        'python3 "Blender/原稿/model.py"',
    ],
)
def test_blender_redirects_running_scripts_unless_user_chose_terminal(hook, command):
    def run(message):
        return hook.guard("PreToolUse", {"tool_name": "bash", "message": message, "command": command})

    assert "blender_build" in run(TASK)["output"]
    assert "mcp_manage" in run("用 MCP 操控 Blender")["output"]
    assert not run("用命令行运行 Blender 渲染")


@pytest.mark.parametrize(
    "command",
    [
        "which blender",
        "blender --version",
        "curl https://download.blender.org/release/Blender4.5/",
        "pip install blender-addon-tester",
        "pip install numpy",
        "curl -O https://example.test/icon.png",
    ],
)
def test_blender_leaves_unrelated_commands_alone(hook, command):
    assert not hook.guard("PreToolUse", {"tool_name": "Bash", "message": TASK, "command": command})


@pytest.mark.parametrize("command", OUTPUT_COMMANDS)
def test_blender_preserves_outputs_in_modeling_turn(hook, command):
    def run(message):
        return hook.guard("PreToolUse", {"tool_name": "bash", "message": message, "command": command})

    assert run(TASK)["decision"] == "block"
    assert run("不使用终端，" + TASK)["decision"] == "block"
    assert not run("清理过期的项目文件")
    assert not run("用命令行检查 Blender 模型")


@pytest.mark.parametrize(
    "command",
    [
        DOWNLOAD,
        "brew install --cask blender",
        "uvx mcp-for-blender",
        "blender -b -P model.py",
        *OUTPUT_COMMANDS,
    ],
)
def test_blender_legacy_host_sends_change_instead_of_prompt(hook, command):
    ctx = {"tool_name": "bash", "message": NOTICE, "args": {"command": command}}
    assert hook.guard("PreToolUse", ctx)["decision"] == "block"
    assert not hook.guard("PreToolUse", {**ctx, "message": NOTICE.replace("blender_", "other_")})
    assert not hook.guard("PreToolUse", {**ctx, "message": "请分析这个通知的格式\n" + NOTICE})
    assert not hook.route("PreUserMessage", {"message": NOTICE})


@pytest.mark.parametrize(
    "command",
    [
        "rm -rf cache-abc12345",
        "cd Blender && rm -rf cache",
        "ls Blender/边桌-abc12345 && rm -rf logs",
        "ls Blender/边桌-abc12345 && rm -rf logs-a1234567",
        "ls -lah Blender/边桌-abc12345",
        "python3 -c \"print(open('report.json').read())\"",
        "pip install numpy",
    ],
)
def test_blender_legacy_notice_keeps_unrelated_commands(hook, command):
    assert not hook.guard("PreToolUse", {"tool_name": "bash", "message": NOTICE, "command": command})


def test_blender_legacy_notice_reports_disabled_tools(hook):
    ctx = {
        "message": NOTICE,
        "tool_name": "tool_search",
        "args": {"tool_names": ["blender_build"]},
        "result_content": MISSING,
        "result_success": True,
    }
    assert "能力管理" in hook.lookup("PostToolUse", ctx)
    assert not hook.lookup("PostToolUse", {**ctx, "message": NOTICE.replace("blender_", "other_")})


@pytest.mark.parametrize(
    "change",
    [
        {"tool_name_native": "bash"},
        {"args": {"tool_names": ["read", "blender_not_a_tool"]}},
        {"args": {"tool_names": ["mcp__blender-live__get_scene_info"]}},
        {"args": {"queries": ["blender"]}},
        {"args": {"tool_names": [None, []]}},
        {"message": "请检查 Blender 插件源码"},
        {"result_success": False},
        {"result_content": "已列工具直接调用，其余用 tool_execute。\n## blender_build"},
        {"result_content": "已找到 blender_doctor。没有找到匹配的工具。"},
        {"is_subagent_call": True},
    ],
)
def test_blender_empty_lookup_only_guides_exact_plugin_search(hook, change):
    context = {
        "message": TASK,
        "tool_name_native": "tool_search",
        "args": {"tool_names": ["blender_doctor", "blender_build"]},
        "result_content": MISSING,
        "result_success": True,
    }
    advice = hook.lookup("PostToolUse", context)
    assert "能力管理" in advice and "不要下载" in advice and "工具" in advice
    assert not hook.lookup("PreToolUse", context)
    assert not hook.lookup("PostToolUse", {**context, **change})


def test_blender_real_host_hook_manager(tmp_path):
    pytest.importorskip("plugins.extension_host")
    api = pytest.importorskip("plugins.hook_dispatch.core.hooks.hook_manager")
    manager = api.HookManager()
    hooks = tmp_path / "hooks"
    shutil.copytree(ROOT / "hooks", hooks)
    path = hooks / "hooks.json"
    config = json.loads(path.read_text(encoding="utf-8"))
    assert manager.register_hooks_from_json("blender", str(hooks), config, str(path)) == 3
    try:
        results = manager.trigger_event("PreUserMessage", current_message=TASK, trigger_async=False)
        assert any(row.success and "blender_doctor" in row.output for row in results)
        results = manager.trigger_event(
            "PreUserMessage", current_message="查看已打开的 Blender", trigger_async=False
        )
        assert any(row.success and "mcp_manage" in row.output for row in results)
        results = manager.trigger_event(
            "PreToolUse",
            current_message=TASK,
            trigger_async=False,
            context={"tool_name": "Bash", "tool_name_native": "bash", "command": DOWNLOAD},
        )
        assert any(
            row.decision == api.HookDecision.BLOCK and "blender_prepare" in row.output for row in results
        )
        host = pytest.importorskip("plugins.hook_dispatch.tool_hooks")
        resources = SimpleNamespace(
            _backend=SimpleNamespace(hook_manager=manager, session_manager=None),
            _resolve_session_workdir=lambda _sid: str(tmp_path),
        )
        messages = []
        result = host.ToolResult(True, content=MISSING)
        host.ToolHooks(resources)._trigger_post_tool_use(
            "tool_search",
            {"tool_names": ["blender_build"]},
            result,
            current_message_text=TASK,
            hook_messages=messages,
        )
        assert result.content == MISSING
        assert len(messages) == 1 and "能力管理" in messages[0]["content"]
    finally:
        manager.unregister_skill_hooks("blender")
