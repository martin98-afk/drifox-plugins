"""技能命令按宿主实际路径解析，媒体预检不得读取密钥或联网。"""
import importlib.util
import json
import re
import sys
import wave
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1] / "plugins"
GUIDES = sorted(
    path for path in ROOT.glob("*/commands/*.md")
    if "## DriFox 快速命令" in (path.parents[1] / "README.md").read_text(encoding="utf-8")
    and (path.parents[1] / "skills").is_dir()
)
EXISTING = "frontend-pro i-have-adhd minimax-h3 react-pro seo-audit test-scaffold voice-clone".split()


@pytest.mark.parametrize("path", GUIDES, ids=lambda path: path.stem)
def test_quick_command_can_be_discovered(path):
    yaml = pytest.importorskip("yaml")
    plugin = path.parents[1]
    manifest = json.loads((plugin / ".drifox-plugin/plugin.json").read_text(encoding="utf-8"))
    assert manifest["components"]["commands"] and manifest["components"]["skills"]
    _, header, prompt = path.read_text(encoding="utf-8").split("---", 2)
    raw = yaml.safe_load(header)
    assert raw["type"] == "prompt"
    option = raw["parameters"][0]
    assert option["param_type"] == "value"
    assert len(set(option["value_options"])) >= 2
    example = "/" + path.stem + " " + option["name"]
    assert example in (plugin / "README.md").read_text(encoding="utf-8")
    assert any(example + value + " " in prompt for value in option["value_options"])
    skills = re.findall(rf"{re.escape(plugin.name)}:([a-z0-9-]+)", prompt)
    assert skills and all((plugin / "skills" / skill / "SKILL.md").is_file() for skill in skills)
    assert not list(ROOT.glob(f"*/skills/{path.stem}/SKILL.md"))
    assert list(ROOT.glob(f"*/commands/{path.name}")) == [path]


def test_host_command_routing():
    commands = pytest.importorskip("plugins.conversation_engine.core.commands.builtin_commands")
    from plugins.conversation_engine.core.commands.command_manager import CommandManager, CommandType

    mgr = CommandManager()
    paths = GUIDES + [p for name in EXISTING for p in (ROOT / name / "commands").glob("*.md")]
    for path in paths:
        parsed = commands._load_command_file(path)
        assert parsed, path
        assert parsed.pop("type") == "prompt"
        mgr.register(command_type=CommandType.PROMPT, **parsed)
        result = mgr.execute(f"/{path.stem} 示例输入")
        assert result and result.command_name == path.stem and result.remainder == "示例输入"
        for param in parsed["parameters"]:
            for option in param.value_options:
                assert mgr.parse_param_value(param.name + option, param.name) == option
    markers = dict(react="Button.tsx", vue="UserCard.vue", svelte="Toggle.svelte", vanilla="Counter.js")
    for choice, marker in markers.items():
        selected = mgr.select_prompt("component", f"--framework={choice} 测试")
        assert "输出要求" in selected
        assert [m for m in markers.values() if m in selected] == [marker]
    assert "UserCard.vue" not in mgr.select_prompt("component", "")
    assert "unverified" not in mgr.select_prompt("seo-audit", "./page.html")
    assert "unverified" in mgr.select_prompt("seo-audit", "./page.html --json")
    assert "隐藏" in mgr.select_prompt("react-review", "--severity=warning")


def _run_cli(monkeypatch, file, *args):
    pytest.importorskip("requests")
    spec = importlib.util.spec_from_file_location("media_cli", ROOT / file)
    script = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(script)
    monkeypatch.setattr(script, "get_api_key", lambda *_: pytest.fail("预检读取了密钥"))
    monkeypatch.setattr(script.requests.sessions.Session, "request", lambda *a, **k: pytest.fail("预检联网"))
    monkeypatch.setattr(sys, "argv", [file, *args])
    script.main()


def test_voice_precheck(monkeypatch, tmp_path, capsys):
    for seconds in (10, 9):
        sample = tmp_path / "样本.wav"
        with wave.open(str(sample), "wb") as target:
            target.setparams((1, 2, 8000, 0, "NONE", "NONE"))
            target.writeframes(bytes(seconds * 16000))
        args = ("voice-clone/scripts/voice_clone.py", "check", "--audio", str(sample))
        if seconds == 10:
            _run_cli(monkeypatch, *args)
            assert "未上传" in capsys.readouterr().out
        else:
            with pytest.raises(SystemExit, match="时长"):
                _run_cli(monkeypatch, *args)


def test_h3_offline_precheck(monkeypatch, capsys):
    args = ("minimax-h3/scripts/h3_video.py", "create", "--prompt", "雨后", "--dry-run")
    _run_cli(monkeypatch, *args, "--ratio", "16:9")
    assert "未提交" in capsys.readouterr().out
    for extra, error in [
        ([], "ratio"), (["--ratio", "5:0"], "宽高比"), (["--duration", "3"], "时长"),
        (["--ref-video", "a.mp4"] * 4, "参考视频最多"),
    ]:
        with pytest.raises(SystemExit, match=error):
            _run_cli(monkeypatch, *args, *extra)
