"""用宿主工具执行器的上下文字段验证开发类钩子。"""
import runpy
from pathlib import Path

import pytest


PLUGINS = Path(__file__).resolve().parents[1] / "plugins"


@pytest.mark.parametrize(("command", "warn"), [
    ('git commit -am "fix(ui)!: 修复登录" -m "正文"', False),
    ('git commit --message="docs: Update README\n\n正文"', False),
    ('git commit --amend --no-edit', False),
    ('echo "git commit -m bad"', False),
    ('git add . && git commit -m "遗漏类型"', True),
    ('git commit --message=""', True),
])
def test_git_commit_uses_command_not_conversation(command, warn):
    hook = runpy.run_path(str(PLUGINS / "git-workflow/hooks/git-workflow_hook.py"))
    ctx = {"tool_name": "Bash", "tool_input": {"command": command}, "message": "对话内容"}
    assert bool(hook["hook_pre_tool_use"]("PreToolUse", ctx)) == warn


@pytest.mark.parametrize("tool", ["Write", "Edit", "MultiEdit"])
def test_lint_runs_only_after_successful_python_write(tmp_path, tool, monkeypatch):
    hook = runpy.run_path(str(PLUGINS / "python-pro/hooks/python-pro_hook.py"))
    handler = hook["hook_post_tool_use"]
    calls = []
    def check(path):
        calls.append(path)
        return False, "测试诊断"
    monkeypatch.setitem(handler.__globals__, "run_ruff_check", check)
    file = tmp_path / "demo.py"
    file.touch()
    ctx = {"tool_name": tool, "tool_input": {"file_path": file.name}, "project_root": str(tmp_path)}
    handler("PostToolUse", dict(ctx, result_success=False))
    assert not calls
    handler("PostToolUse", dict(ctx, result_success=True))
    assert calls == [file]
    assert "测试诊断" in (tmp_path / "memory/python-pro.log").read_text(encoding="utf-8")
