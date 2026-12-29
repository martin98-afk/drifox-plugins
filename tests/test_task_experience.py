"""用真实命令路由、临时工作目录和临时 Git 仓库验证任务入口。"""

import importlib.util
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PLUGINS = ROOT / "plugins"
EXPERTS = sorted(PLUGINS.glob("experts-*"))


def load_file(path):
    spec = importlib.util.spec_from_file_location("_task_" + path.stem, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def load_hook(name):
    (path,) = (PLUGINS / name / "hooks").glob("*.py")
    return load_file(path)


def command_router(path):
    loader = pytest.importorskip(
        "plugins.conversation_engine.core.commands.builtin_commands"
    )
    command = loader._load_command_file(path)
    manager = loader.CommandManager()
    manager.register(
        command["name"],
        loader.CommandType.PROMPT,
        parameters=command["parameters"],
        prompt_text=command["prompt_text"],
        prompt_sections=command["prompt_sections"],
    )

    def route(options):
        result = manager.execute(f"/{command['name']} {options} 整理材料")
        return manager.select_prompt(result.command_name, result.remainder)

    return command, route


@pytest.mark.parametrize("plugin", EXPERTS, ids=lambda p: p.name)
def test_role_selection_matches_installed_agents(plugin):
    path = plugin / "commands" / f"{plugin.name}.md"
    assert list(PLUGINS.glob(f"*/commands/{path.name}")) == [path]
    command, route = command_router(path)
    choices = command["prompt_sections"]["--role="]
    assert set(choices) == set(command["parameters"][0].value_options)
    assert len(choices) == len(set(choices.values()))
    assert set(choices.values()) == {p.stem for p in (plugin / "agents").glob("*.md")}
    assert "指定职责「" not in route("")
    assert "指定职责「" not in route("--role=不存在")
    for label, agent in choices.items():
        text = route(f"--role={label} --brief")
        assert text.count("指定职责「") == 1
        assert f"指定职责「{label}」对应 @{agent}" in text
        assert "不要调用子智能体" in text
        assert "不要调用子智能体" not in route(f"--role={label}")


@pytest.mark.parametrize(
    "target",
    [
        "caveman/commands/brief-mode",
        "code-simplifier/commands/simplify-diff",
        "dsh-router/commands/route",
        "ecc/commands/ecc-guide",
        "expert-teams/commands/team-brief",
        "feature-dev/commands/feature-dev",
        "superclaude/commands/sc",
    ],
)
def test_command_choices_are_independent(target):
    command, route = command_router(PLUGINS / f"{target}.md")
    key, choices = next(iter(command["prompt_sections"].items()))
    assert set(command["parameters"][0].value_options) == set(choices)
    sections = {
        label: command["prompt_text"]
        .split(f"<!-- section:{marker} -->", 1)[1]
        .split("<!-- end -->", 1)[0]
        .strip()
        for label, marker in choices.items()
    }
    for option in choices:
        selected = route(f"{key}{option}")
        assert [label for label, body in sections.items() if body in selected] == [
            option
        ]


def test_validate_nested_sections(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "tools"))
    import validate_plugins as validator

    path = tmp_path / "commands/route.md"
    path.parent.mkdir()
    content = (PLUGINS / "dsh-router/commands/route.md").read_text(encoding="utf-8")
    manifest = {"components": {"commands": True}}
    for marker in ("spec", "missing"):
        path.write_text(
            content.replace("spec: spec", f"spec: {marker}"), encoding="utf-8"
        )
        errors, warnings = [], []
        validator.check_commands_dir(tmp_path, manifest, errors, warnings)
        assert not errors
        if marker == "spec":
            assert not warnings
        else:
            assert any("missing" in item for item in warnings)


def test_preset_switch_and_back_in_separate_sessions(tmp_path, monkeypatch):
    module = load_hook("dsh-presets")
    monkeypatch.setattr(module, "_state_path", lambda: tmp_path / "state.json")
    ctx = {"session_id": "demo"}
    other = {"session_id": "other"}

    def change(value):
        return module.hook_user_prompt_submit(
            "UserPromptSubmit", dict(ctx, message="/dsh-mode " + value)
        )

    assert "没有" in change("back")
    assert "code" in change("--preset=code")
    assert "已经" in change("code")
    assert (
        module.hook_build_system_prompt("BuildSystemPrompt", ctx)
        == module.PRESET_DECLARATIONS["code"]
    )
    assert module.get_preset(other) == "standard"
    assert change("--preset=back") and module.get_preset(ctx) == "standard"
    assert not change("error")


def test_ponytail_resets_to_preferences(tmp_path, monkeypatch):
    module = load_hook("ponytail")
    path = tmp_path / "mode"
    monkeypatch.setattr(module, "_state_path", lambda: path)
    monkeypatch.setattr(module, "_default_mode", lambda: "lite")
    for level in ("ultra", "off", "reset"):
        result = module.hook_user_prompt_submit(
            "UserPromptSubmit", {"message": f"/ponytail --level={level}"}
        )
        assert ("lite" if level == "reset" else level) in result
        assert path.exists() == (level != "reset")
    assert module._current_or_default() == "lite"


def test_hookify_uses_project_rules(tmp_path, monkeypatch):
    # 规则文件只能从本次临时工作目录读取。
    monkeypatch.setattr(sys, "path", sys.path.copy())
    rules = tmp_path / ".claude"
    rules.mkdir()
    rule = rules / "hookify.test.local.md"
    rule_text = "---\nname: test\nenabled: true\nevent: prompt\npattern: 例会\n---\n\n请附议程。"
    rule.write_text(rule_text, encoding="utf-8")
    module = load_file(PLUGINS / "hookify/hooks/hook_eval.py")
    ctx = dict(project_root=str(tmp_path), message="准备例会")
    assert "请附议程" in module.eval_userprompt("UserPromptSubmit", ctx)
    assert not module.eval_userprompt("UserPromptSubmit", dict(ctx, message="整理文件"))
    assert not module.eval_userprompt(
        "UserPromptSubmit", dict(ctx, project_root=str(rules))
    )
    for event, handler, args in [
        (
            "file",
            module.eval_posttooluse,
            dict(tool_name_native="write", tool_input='{"content": "例会"}'),
        ),
        ("stop", module.eval_stop, dict(reason="例会")),
    ]:
        rule.write_text(
            rule_text.replace("event: prompt", "event: " + event), encoding="utf-8"
        )
        assert "请附议程" in handler(
            "Stop" if event == "stop" else "PostToolUse", dict(ctx, **args)
        )


def test_native_tool_input_and_invalid_edits(monkeypatch):
    monkeypatch.setattr(sys, "path", sys.path.copy())
    module = load_file(PLUGINS / "security-guidance/hooks/security_guidance_hook.py")
    ctx = dict(
        tool_name_native="multi_edit",
        tool_input=json.dumps({"edits": [None, {"new_string": 5}]}),
    )
    assert not module.hook_post_tool_use("PostToolUse", ctx)
    monkeypatch.setattr(
        module, "_check_patterns", lambda path, text: [(path, text)] * 2
    )
    ctx["tool_input"] = {"path": "demo", "edits": [None, {"new_string": "示例行"}]}
    assert module.hook_post_tool_use("PostToolUse", ctx).count("示例行") == 1
    assert not module.hook_post_tool_use("PostToolUse", dict(ctx, result_success=False))


@pytest.mark.skipif(not shutil.which("ruff"), reason="需要 ruff 命令")
def test_ruff_check_and_recovery(tmp_path):
    module = load_hook("python-pro")
    ctx = dict(
        project_root=str(tmp_path),
        tool_input=json.dumps({"path": "a.py"}),
        tool_name_native="write",
    )
    path = tmp_path / "a.py"
    path.write_text("import os\n", encoding="utf-8")
    assert "F401" in module.hook_post_tool_use("PostToolUse", ctx)
    path.write_text("print(1)\n", encoding="utf-8")
    assert not module.hook_post_tool_use("PostToolUse", ctx)


@pytest.mark.skipif(not shutil.which("git"), reason="需要 git 命令")
def test_git_changes_conflict_limits_and_detached_head(tmp_path, monkeypatch):
    module = load_hook("git-status")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(tmp_path / "empty-config"))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    ctx = {"project_root": str(tmp_path)}
    assert not module.hook("PreUserMessage", ctx)

    def git(*args, expected=0):
        proc = subprocess.run(
            [
                "git",
                "-c",
                "user.name=Demo",
                "-c",
                "user.email=demo@example.invalid",
                *args,
            ],
            cwd=tmp_path,
            capture_output=True,
        )
        assert proc.returncode == expected, proc.stderr

    git("init", "-b", "main")
    name = " 有空格的 文件.txt"
    path = tmp_path / name
    path.write_text("a\n", encoding="utf-8")
    git("add", "--", name)
    git("commit", "-m", "初稿")
    git("checkout", "-b", "second")
    path.write_text("b\n", encoding="utf-8")
    git("add", "--", name)
    path.write_text("c\n", encoding="utf-8")
    info, files = module._collect_status(str(tmp_path))
    assert info["branch"] == "second"
    assert files["staged"] == files["unstaged"] == [("M", name)]
    git("commit", "-am", "第二版")
    git("checkout", "main")
    path.write_text("d\n", encoding="utf-8")
    git("commit", "-am", "主线变更")
    git("merge", "second", expected=1)
    assert module._collect_status(str(tmp_path))[1]["conflict"] == [name]
    assert "待解决冲突" in module.hook("PreUserMessage", ctx)
    git("merge", "--abort")
    git("checkout", "--detach")
    for i in range(module._MAX_UNTRACKED_ITEMS + 2):
        (tmp_path / f"新建文件 {i}").touch()
    report = module.hook("PreUserMessage", ctx)
    assert "detached @" in report and "还有 2 项" in report


def test_evolver_starts_without_downloads(tmp_path, monkeypatch):
    module = load_hook("evolver")
    monkeypatch.setattr(module.shutil, "which", lambda name: None)
    monkeypatch.setattr(
        module.subprocess, "run", lambda *a, **k: pytest.fail("会话启动不应启动进程")
    )
    ctx = dict(project_root=str(tmp_path))
    module.hook_session_start("SessionStart", ctx)
    log = next((tmp_path / "memory").glob("session*.jsonl"))
    event = json.loads(log.read_bytes())
    assert event["evolver_installed"] is False
    manifest = json.loads((PLUGINS / "evolver/.drifox-plugin/plugin.json").read_bytes())
    assert event["plugin_version"] == manifest["version"]
    assert "--install" in module.run_evolver(tmp_path)


def test_shortcuts_do_not_rewrite_exact_format_and_long_inputs():
    module = load_hook("kim-service")
    for value in ("只返回 JSON，不要附加说明。", "只输出 CSV", "/review"):
        assert not module.hook("UserPromptSubmit", {"message": value})
    hint = module.hook("UserPromptSubmit", {"message": "正文" * 2500})
    assert "原文较长" in hint and len(hint) < 120
    assert module.hook("UserPromptSubmit", {"message": "请帮我看看这个界面为什么报错"})


def test_superpowers_guide_is_available_and_brief():
    module = load_hook("superpowers")
    guide = module.hook_session_start("SessionStart", {})
    assert "superpowers:using-superpowers" in guide and len(guide) < 400


@pytest.mark.parametrize(
    "target,option",
    [
        ("code-reviewer/commands/review", "--file=src/ui.py"),
        ("git-workflow/commands/branch", "--type=feature"),
        ("git-workflow/commands/commit", "--amend"),
        ("git-workflow/commands/pr", "--target=main"),
        ("evolver/commands/evolver", "--status"),
        ("tailwind-pro/commands/tailwind-init", "--check"),
        ("context7/commands/get-docs", "--version=3"),
    ],
)
def test_command_entry_and_selected_section(target, option):
    command, route = command_router(PLUGINS / f"{target}.md")
    key = option.split("=")[0] + ("=" if "=" in option else "")
    assert key in [param.name for param in command["parameters"]]
    prompt = route(option)
    if not command.get("prompt_sections"):
        assert prompt is None and option.split("=")[0] in command["prompt_text"]
        return
    assert prompt.strip()
    if target.startswith("code-reviewer/"):
        assert "## 审查报告格式" in prompt and "## --full 模式" not in prompt
        assert "## 审查报告格式" in route("")
    section = (command.get("prompt_sections") or {}).get(key)
    if section:
        expected = (
            command["prompt_text"]
            .split(f"<!-- section:{section} -->")[1]
            .split("<!-- end -->")[0]
        )
        assert expected.strip() in prompt
