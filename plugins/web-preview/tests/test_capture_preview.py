"""页面预览只能通过已授权的会话工具执行，不能仅凭模型或命令输出登记成果。"""

import json
import os
import shutil
import subprocess
import sys
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from types import SimpleNamespace

import pytest


def _load(name):
    spec = spec_from_file_location(name.split("/")[-1], Path(__file__).resolve().parents[1] / name)
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


if host := os.environ.get("DRIFOX_HOST_ROOT"):
    from drifox_zero import configure

    configure(Path(host))

capture = _load("tools/capture_preview.py")
preview = _load("hooks/preview.py")


def test_registration():
    entries = {}
    capture.register({"tool.provider.register": lambda name, schema, **options: entries.update({name: options})})
    assert set(entries) == {"capture_preview"}
    assert entries["capture_preview"]["metadata"]["nested_tools"] == {"bash": "plugin:system-core"}


def test_hint_follows_tool_availability_and_user_preference(monkeypatch):
    ctx = dict(
        current_role="primary",
        session_id="html-test",
        file="index.HTML",
        tool_name_native="write",
        tool_result={"success": True, "content": "ok"},
    )
    hook = preview.hook
    monkeypatch.setattr(preview, "_available", lambda: False)
    assert not hook("BuildSystemPrompt", ctx)
    assert not hook("PostToolUse", ctx)
    monkeypatch.setattr(preview, "_available", lambda: True)
    assert "H.264 MP4" in hook("BuildSystemPrompt", ctx)
    assert not hook("BuildSystemPrompt", dict(ctx, current_role="subagent"))
    hook("PreUserMessage", ctx)
    for message in [
        "只要文字",
        "不要截图",
        "不要录屏",
        "JSON only",
        "行内输出",
        "内联展示",
        "不用落盘",
    ]:
        assert not hook("PostToolUse", dict(ctx, message=message))
    assert "capture_preview" in hook("PostToolUse", ctx)
    assert not hook("PostToolUse", ctx)
    hook("PreUserMessage", ctx)
    assert not hook("PostToolUse", dict(ctx, tool_name_native="capture_preview"))
    assert not hook("PostToolUse", ctx)
    hook("PreUserMessage", ctx)
    assert "capture_preview" in hook("PostToolUse", ctx)


@pytest.fixture
def page(tmp_path, monkeypatch):
    (tmp_path / "网页 1.html").write_bytes(b"<!doctype html><h1>Preview</h1>")
    monkeypatch.setattr(capture, "uuid4", lambda: SimpleNamespace(hex="abcdef0123456789"))
    monkeypatch.setattr(capture, "_node", lambda: Path("/test/node"))
    monkeypatch.setattr(capture, "_driver", lambda dispatch, node: Path("/test/cli.js"))
    return {"workdir": str(tmp_path)}


@pytest.mark.parametrize(
    ("mode", "movie", "expected"),
    [
        ("video", "motion.mp4", 2),
        ("video", "motion.webm", 2),
        ("auto", "motion.gif", 2),
        ("image", "", 1),
        ("video", "", 1),
    ],
)
def test_capture_verified_files_only(page, tmp_path, mode, movie, expected):
    def dispatch(name, args, deadline):
        assert name == "bash" and "preview.cjs" in args["command"] and "python" not in args["command"].split()[0]
        assert args["command"].endswith("preview-abcdef012345 " + mode)
        assert args["timeout"] <= 55
        dest = tmp_path / "preview-abcdef012345"
        dest.mkdir()
        (dest / "preview.png").write_bytes(b"\x89PNG\r\n\x1a\nPNG content")
        if movie == "motion.mp4":
            (dest / movie).write_bytes(b"\x00\x00\x00\x10ftypisom\x00\x00\x00\x01data")
            (dest / "motion.webm").write_bytes(b"\x1aE\xdf\xa3WebM")  # 同时存在时只发布 MP4
        elif movie:
            (dest / movie).write_bytes(b"GIF89a" if movie.endswith("gif") else b"\x1aE\xdf\xa3WebM")
        else:
            (dest / "motion.webm").write_bytes(b"invalid")
            (dest / "motion.mp4").write_bytes(b"\x1aE\xdf\xa3WebM")
        return {"text": ("image" if mode == "image" else "video") + ": page errors: 0"}

    result = capture._capture_impl(dict(page, dispatch_tool=dispatch), path="网页 1.html", mode=mode)
    assert result.success and len(result.artifacts) == expected
    for item in result.artifacts:
        assert Path(item["path"]).as_uri() in result.content
        assert item["size"] == Path(item["path"]).stat().st_size
    assert "![页面预览]" in result.content
    assert ("[播放录屏]" in result.content) == (movie in ("motion.mp4", "motion.webm"))
    assert "![播放录屏]" not in result.content
    assert ("已保留 WebM" in result.content) == (movie == "motion.webm")
    if movie:
        assert Path(result.artifacts[1]["path"]).name == movie
    assert ("![动画预览]" in result.content) == (movie == "motion.gif")
    assert ("只生成了截图" in result.content) == (mode == "video" and not movie)


@pytest.mark.parametrize("failure", [PermissionError, InterruptedError, TimeoutError])
def test_capture_respects_denial_and_cancellation(page, failure):
    def denied(*args):
        raise failure("停止")

    assert not capture._capture_impl(page, "网页 1.html").success
    result = capture._capture_impl(dict(page, dispatch_tool=denied), "网页 1.html")
    assert not result.success and "停止" in result.error and not result.artifacts


def test_reject_unsafe_paths_and_mode(page, tmp_path):
    def dispatch(*args):
        pytest.fail("不应调用命令工具")

    page["dispatch_tool"] = dispatch
    (tmp_path / ".internal.html").write_bytes(b"hidden")
    (tmp_path / "a;echo.html").write_bytes(b"shell")
    for path in (".internal.html", "a;echo.html", "missing.html", ".", __file__, 7):
        assert not capture._capture_impl(page, path).success
    assert not capture._capture_impl(page, "网页 1.html", mode="desktop").success


def test_disallow_link_to_external_html(page, tmp_path):
    work = tmp_path / "project"
    work.mkdir()
    try:
        (work / "page.html").symlink_to(tmp_path / "网页 1.html")
    except OSError:
        pytest.skip("当前环境无法创建符号链接")
    page.update(workdir=str(work), dispatch_tool=lambda *a: pytest.fail("不能访问外部项目"))
    assert not capture._capture_impl(page, "page.html").success


@pytest.mark.parametrize("bad_page", [True, False])
def test_no_publish_on_page_error_or_missing_output(page, tmp_path, bad_page):
    def dispatch(*args):
        dest = tmp_path / "preview-abcdef012345"
        dest.mkdir()
        if bad_page:
            (dest / "preview.png").write_bytes(b"\x89PNG\r\n\x1a\nbody")
        return {"text": "video: page errors: 1" if bad_page else "已生成 preview.png 和 motion.webm"}

    result = capture._capture_impl(dict(page, dispatch_tool=dispatch), "网页 1.html")
    assert not result.success and not result.artifacts


def test_requires_node_runtime():
    manifest = json.loads((capture._ROOT / ".drifox-plugin/plugin.json").read_text(encoding="utf-8"))
    assert manifest["dependencies"] == {"plugins": {"node-runtime": ">=1.0.4"}}


@pytest.mark.parametrize("enabled", [True, False])
def test_upstream_node_before_path(tmp_path, monkeypatch, enabled):
    from drifox_zero import sdk

    exe = tmp_path / "deps" / sys.platform / ("node.exe" if os.name == "nt" else "bin/node")
    exe.parent.mkdir(parents=True)
    exe.touch(mode=0o755)
    api = {"get": lambda name: SimpleNamespace(path=tmp_path), "is_enabled": lambda name: enabled}
    monkeypatch.setattr(sdk, "caps_for", lambda *a, **k: lambda: api)
    if enabled:
        assert capture._node() == exe
    else:
        with pytest.raises(RuntimeError, match="上游插件"):
            capture._node()


@pytest.mark.parametrize("approved", [True, False])
def test_browser_setup_is_separate_and_only_once(page, tmp_path, approved):
    calls = []

    def dispatch(name, args, deadline):
        calls.append(args["command"])
        if len(calls) == 1:
            return {"text": "Exit code: 0\nDRIFOX_PREVIEW_NEEDS_BROWSER"}
        if len(calls) == 2:
            assert "install chromium --only-shell" in calls[-1]
            if not approved:
                raise PermissionError("拒绝下载")
            return {"text": "ok"}
        assert calls[0] == calls[2]
        dest = tmp_path / "preview-abcdef012345"
        dest.mkdir()
        (dest / "preview.png").write_bytes(b"\x89PNG\r\n\x1a\nPNG content")
        return {"text": "image: page errors: 0"}

    result = capture._capture_impl(dict(page, dispatch_tool=dispatch), "网页 1.html")
    assert result.success == approved
    assert len(calls) == (3 if approved else 2)
    if not approved:
        assert "拒绝下载" in result.error and not result.artifacts


@pytest.mark.skipif(not shutil.which("ffprobe"), reason="需要 ffprobe 检查真实视频流")
def test_recording_is_playable_h264(tmp_path):
    """有 Playwright 和 libx264 时走真实采集，检查编码而非只看扩展名。"""
    if not shutil.which("node") or not (capture._BUNDLED / "node_modules/playwright-core").exists():
        pytest.skip("需要先构建 Node 预览依赖")
    ffmpeg = shutil.which("ffmpeg")
    if (
        not ffmpeg
        or "libx264 "
        not in subprocess.run(
            [ffmpeg, "-hide_banner", "-encoders"],
            capture_output=True,
            text=True,
            errors="replace",
        ).stdout
    ):
        pytest.skip("需要带 libx264 的 FFmpeg")
    (tmp_path / "index.html").write_text(
        "<style>@keyframes slide{to{transform:translateX(450px)}}"
        "div{width:80px;height:80px;background:green;animation:slide 2s infinite}</style><div></div>"
    )
    run = subprocess.run(
        ["node", str(capture._ADAPTER / "preview.cjs"), "index.html", "preview-000000000001", "video"],
        cwd=tmp_path,
        capture_output=True,
        timeout=45,
    )
    if capture._BROWSER_NEEDED.encode() in run.stdout:
        pytest.skip("需要 Playwright Chromium 或 Chrome")
    assert run.returncode == 0, run.stderr
    dest = tmp_path / "preview-000000000001"
    assert {f.name for f in dest.iterdir()} == {"preview.png", "motion.mp4"}
    stream = subprocess.check_output(
        [
            "ffprobe",
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-show_entries",
            "stream=codec_name,pix_fmt",
            "-of",
            "csv=p=0",
            str(dest / "motion.mp4"),
        ]
    )
    assert stream.strip() == b"h264,yuv420p"
