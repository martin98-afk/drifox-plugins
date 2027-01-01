"""DriFox 工具按需发现、会话提示和下载拦截的实际回归。"""

import importlib.util
import json
import shutil
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1] / "plugins" / "blender"
TASK = "参考项目的图标\n用Blender建模吉祥物"
DOWNLOAD = (
    "curl -L https://download.blender.org/release/Blender4.5/blender-4.5.18-macos-arm64.dmg -o blender.dmg"
)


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


def test_blender_real_host_hook_manager(tmp_path):
    pytest.importorskip("plugins.extension_host")
    api = pytest.importorskip("plugins.hook_dispatch.core.hooks.hook_manager")
    manager = api.HookManager()
    hooks = tmp_path / "hooks"
    shutil.copytree(ROOT / "hooks", hooks)
    path = hooks / "hooks.json"
    config = json.loads(path.read_text(encoding="utf-8"))
    assert manager.register_hooks_from_json("blender", str(hooks), config, str(path)) == 2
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
    finally:
        manager.unregister_skill_hooks("blender")
