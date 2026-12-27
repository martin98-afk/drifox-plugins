"""手机远程对话的 HTTP 与宿主契约回归。"""
import base64
import json
import sys
import threading
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugins/mobile-remote"))
from mobile_remote_core import auth, bridge, service
from mobile_remote_core.httpd import build_server


@pytest.fixture
def remote(monkeypatch, tmp_path):
    # 回环请求必须直连测试服务器，与机器上配置的代理隔离。
    monkeypatch.setenv("no_proxy", "127.0.0.1,localhost")
    monkeypatch.setattr(auth, "_cap", lambda cap: None)
    svc = service.RemoteService()
    monkeypatch.setattr(svc.auth, "data_dir", lambda: tmp_path)
    server = build_server("127.0.0.1", 0, svc)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    token = svc.auth.pair(svc.auth.pair_code())["token"]

    def request(path, data=None):
        body = json.dumps(data).encode() if data is not None else None
        req = Request(f"http://127.0.0.1:{server.server_port}{path}", data=body,
                      headers={"Authorization": "Bearer " + token, "Content-Type": "application/json"})
        try:
            response = urlopen(req, timeout=3)
        except HTTPError as exc:
            response = exc
        with response:
            return json.load(response)

    yield svc, request
    server.shutdown()
    server.server_close()
    thread.join()


def test_new_session_targets_current_session(remote, monkeypatch):
    def new(title, *, window_id="", expected_session_id=""):
        return (window_id, expected_session_id) == ("window", "current")

    monkeypatch.setattr(bridge, "_cap", lambda cap: new if cap == "session.new" else None)
    assert remote[1]("/api/session/new", {"window_id": "window", "session_id": "current"})["ok"]
    assert not remote[1]("/api/session/new", {"window_id": "window", "session_id": "stale"})["ok"]


def test_closed_window_falls_back_to_live_window(remote, monkeypatch):
    row = dict(window_id="live", session_id="session", permission_id="", question_id="")
    monkeypatch.setattr(service, "list_windows", lambda: [row])
    monkeypatch.setattr(service, "current_window", lambda: {"window_id": "closed"})
    monkeypatch.setattr(service, "read_snapshot", lambda wid: {"session_id": row["session_id"]})
    assert remote[1]("/api/state?window_id=closed")["window_id"] == "live"


def test_credential_revocation_and_invite_replay(remote):
    svc, request = remote
    code = svc.auth.pair_code(renew=True)
    assert svc.auth.pair(code, "第二台手机")
    assert svc.auth.pair(code) is None
    assert request("/api/unpair", {})["ok"]
    assert not request("/api/state")["ok"]
    assert len(svc.auth.devices()) == 1


def test_fixed_url_and_tunnel_lifecycle(monkeypatch):
    from io import StringIO
    from threading import Event
    from mobile_remote_core import tunnel

    assert tunnel.https_origin(" https://chat.example.org:8443 ") == "https://chat.example.org:8443/"
    for value in ("http://host", "https://user@host", "https://host/path", "https://host/#pair=code"):
        with pytest.raises(ValueError):
            tunnel.https_origin(value)

    closed = Event()

    class Process:
        stdout = StringIO("allocated https://example-test.trycloudflare.com\nRegistered tunnel connection\n")

        def terminate(self):
            closed.set()

        def wait(self, timeout=None):
            assert closed.wait(3)
            return 0

    import time

    calls = []
    def launch(args, **kwargs):
        calls.append(args)
        return Process()

    monkeypatch.setattr(tunnel, "_executable", lambda: "/bin/cloudflared")
    monkeypatch.setattr(tunnel.subprocess, "Popen", launch)
    quick = tunnel.QuickTunnel()
    quick.start(8766)
    quick.start(8766)
    deadline = time.monotonic() + 2
    while not quick.snapshot()[1] and time.monotonic() < deadline:
        time.sleep(.01)
    assert quick.snapshot()[1] == "https://example-test.trycloudflare.com/"
    assert len(calls) == 1 and calls[0][-1] == "http://127.0.0.1:8766"
    quick.stop()
    assert quick.snapshot()[:2] == (False, "")


def test_qt_dispatches_http_worker_to_ui_thread():
    import importlib.util
    import time
    qt = pytest.importorskip("PyQt5.QtCore")
    spec = importlib.util.spec_from_file_location("remote_dispatch", Path(bridge.__file__).parents[1] / "ui/dispatch.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    app = qt.QCoreApplication.instance() or qt.QCoreApplication([])
    dispatcher = module.HostDispatcher()
    seen = []
    worker = threading.Thread(target=lambda: seen.append(dispatcher.call(threading.get_ident)))
    worker.start()
    deadline = time.monotonic() + 3
    while worker.is_alive() and time.monotonic() < deadline:
        app.processEvents()
        worker.join(.005)
    assert seen == [threading.get_ident()]


def test_revoking_device_closes_existing_event_stream(monkeypatch, tmp_path):
    monkeypatch.setattr(auth, "_cap", lambda cap: None)
    monkeypatch.setattr(service, "subscribe_activity", lambda callback: False)
    monkeypatch.setattr(service, "list_windows", lambda: [])
    monkeypatch.setattr(service, "active_window_id", lambda: "")
    svc = service.RemoteService()
    monkeypatch.setattr(svc.auth, "data_dir", lambda: tmp_path)
    assert svc.start(port=0)[0]
    try:
        device = svc.auth.pair(svc.auth.pair_code())
        req = Request(f"http://127.0.0.1:{svc.port}/api/events",
                      headers={"Authorization": "Bearer " + device["token"]})
        with urlopen(req, timeout=3) as response:
            assert b'"hello"' in response.readline()
            response.readline()
            assert svc.auth.revoke(device["device_id"])
            svc.hub.publish({"type": "message", "content": "吊销后内容"})
            assert b"message" not in response.read()
        assert svc.hub.subscriber_count() == 0
    finally:
        svc.stop()


def test_library_search_pages_within_project(remote, monkeypatch):
    caps = {"projects": lambda: ["已有项目", "空项目"],
            "list": lambda project: [{"session_id": str(i), "project": project, "title": f"Draft {i}"}
                                     for i in range(33)] if project == "已有项目" else []}
    monkeypatch.setattr(bridge, "_cap", lambda cap: caps)
    from urllib.parse import urlencode

    request = remote[1]
    assert request("/api/projects")["projects"] == ["已有项目", "空项目"]
    path = "/api/history?" + urlencode({"project": "已有项目", "q": "draft"})
    first = request(path)
    assert first["more"] and len(first["sessions"]) == 30
    second = request(path + "&offset=30")
    assert not second["more"] and second["sessions"][0]["session_id"] == "30"
    assert not request(path + "&offset=-1")["ok"]


def test_new_session_in_existing_project_checks_target(remote, monkeypatch):
    changes = []
    caps = {"session.history": {"projects": lambda: ["甲", "乙"]},
            "window.current": lambda: {"window_id": "w"},
            "conversation.activity": {"sessions": lambda: [{"window_id": "w", "session_id": "s"}]},
            "project.write": {"switch": lambda name: changes.append(name) or True}}
    monkeypatch.setattr(bridge, "_cap", caps.get)
    def create(**data):
        return remote[1]("/api/session/new", dict(window_id="w", **data))["ok"]

    assert create(session_id="s", project="乙")
    assert not create(session_id="old", project="甲")
    assert not create(session_id="s", project="不存在")
    assert changes == ["乙"]


def test_older_messages_keep_indices_and_reject_changed_session(remote, monkeypatch):
    def read(wid):
        return {"session_id": "s", "messages": [{"content": str(i)} for i in range(135)]}

    monkeypatch.setattr(bridge, "_cap", lambda cap: read)
    request = remote[1]
    page = request("/api/messages?window_id=w&session_id=s&before=75")
    assert [m["index"] for m in page["messages"]] == list(range(15, 75))
    assert not request("/api/messages?window_id=w&session_id=old&before=75")["ok"]


def test_hook_filter_uses_visible_indices_for_live_and_history(monkeypatch):
    rows = [
        {"role": "user", "_hook_event": "SessionStart", "content": "内部通知"},
        {"role": "user", "_hook_event": "TeamMail", "content": "普通任务邮件"},
        {"role": "user", "_hook_event": "TeamMail", "content": "<team-mail-hook>内部邮件</team-mail-hook>"},
        {"role": "user", "content": [{"type": "text", "text": "<system-reminder><old-hook>旧通知</old-hook></system-reminder>"}]},
        {"role": "user", "_turn_id": "turn", "_hook_event": "SessionSend", "content": "独立提问"},
        {"role": "assistant", "content": "讨论 hook 的回复"},
    ]
    record = {"session_id": "s", "messages": rows}
    caps = {"session.read": lambda w: record, "session.history": {"session": lambda sid: record},
            "conversation.activity": {"sessions": lambda: [{"window_id": "w", "session_id": "s"}]}}
    monkeypatch.setattr(bridge, "_cap", caps.get)
    for read in (lambda w: record, lambda w: {}):
        caps["session.read"] = read
        snap = bridge.snapshot("w", tail=2)
        assert (snap["offset"], snap["total"]) == (1, 3)
        assert [m["content"] for m in snap["messages"]] == ["独立提问", "讨论 hook 的回复"]
        page = bridge.snapshot("w", before=1)["messages"]
        assert [(m["index"], m["content"]) for m in page] == [(0, "普通任务邮件")]


def test_model_switch_binds_session_and_provider(remote, monkeypatch):
    calls = []
    def apply(**args):
        calls.append(args)
        return {"ok": True, "model": args["model"]}

    caps = {"window.current": lambda: {"window_id": "w1"},
            "conversation.activity": {"sessions": lambda: [{"window_id": "w2", "session_id": "s2"}]},
            "provider.list": lambda: [{"id": "copy", "display_name": "实例", "is_current": True},
                                      {"id": "image", "capability_type": "image_generation"}],
            "model.enumerate": lambda provider: [{"name": "chat", "is_current": True}],
            "model.set": apply}
    monkeypatch.setattr(bridge, "_cap", caps.get)
    request = remote[1]
    target = dict(window_id="w2", session_id="s2", provider="copy", model="chat")
    choices = request("/api/models?window_id=w2&session_id=s2")
    assert choices["current"] == "" and choices["providers"] == [{"id": "copy", "label": "实例"}]
    for override in ({"session_id": "stale"}, {"provider": "image"}, {"model": "removed"}):
        assert not request("/api/model", {**target, **override})["ok"]
    assert request("/api/model", target)["ok"]
    assert calls == [{"model": "chat", "config_id": "copy", "window_id": "w2"}]


def test_project_belongs_to_viewed_session(remote, monkeypatch):
    rows = [{"window_id": f"w{i}", "session_id": f"s{i}"} for i in range(3)]
    current = {"window_id": "w0", "session_id": "s0", "project": "桌面项目"}
    reads = []
    def metadata(project):
        reads.append(project)
        return [{"session_id": "s1", "project": "历史项目"}]

    caps = {"window.current": lambda: current, "conversation.activity": {"sessions": lambda: rows},
            "session.read": lambda wid: {"session_id": "s" + wid[1:]}, "session.history": {"list": metadata}}
    monkeypatch.setattr(bridge, "_cap", caps.get)
    request = remote[1]
    assert request("/api/state")["snapshot"]["project"] == "桌面项目"
    current["project"] = "新项目"
    assert request("/api/state")["snapshot"]["project"] == "新项目"
    assert request("/api/state?window_id=w1")["snapshot"]["project"] == "历史项目"
    assert request("/api/state?window_id=w2")["snapshot"]["project"] == ""
    assert reads == [None]


def test_upload_sends_bytes_only_to_target_session(remote, monkeypatch, tmp_path):
    captured = []
    def enqueue(text, *, mode, window_id, expected_session_id, attachments):
        assert mode == "queue"
        if (window_id, expected_session_id) != ("w", "s"):
            return False
        captured.append((text, [Path(path) for path in attachments]))
        return True

    monkeypatch.setattr(bridge, "_cap", lambda key: enqueue if key == "session.send" else None)
    blobs = [b"\x00\xff\x89", "第二份".encode()]
    files = [{"name": "手机照片.png", "data": base64.b64encode(blob).decode()} for blob in blobs]
    body = {"window_id": "w", "session_id": "s", "files": files}
    _, request = remote
    for text in ("", "请看附件"):
        assert request("/api/send-files", dict(body, text=text))["ok"]
        actual, paths = captured[-1]
        assert text == actual and all(p.is_relative_to(tmp_path / "uploads") for p in paths)
        assert [p.read_bytes() for p in paths] == blobs
        assert [p.name for p in paths] == ["手机照片.png"] * 2
    batches = set((tmp_path / "uploads").iterdir())
    for overrides in ({"session_id": "stale"}, {"files": [{"name": "bad", "data": "!invalid"}]},
                      {"files": files + [{"name": "../outside", "data": ""}]},
                      {"files": files * 5}, {"files": [], "attachments": [str(tmp_path)]}):
        assert not request("/api/send-files", {**body, **overrides})["ok"]
        assert set((tmp_path / "uploads").iterdir()) == batches
    from mobile_remote_core import uploads
    monkeypatch.setattr(uploads, "MAX_BYTES", len(blobs[0]))
    assert not request("/api/send-files", body)["ok"]
    assert set((tmp_path / "uploads").iterdir()) == batches
    assert request("/api/unpair", {})["ok"]
    assert not request("/api/send-files", body)["ok"]
    assert len(captured) == 2

def test_single_window_lists_background_and_idle_sessions(remote, monkeypatch):
    """单窗口并发会话：sessions() 只列当前会话，后台与空闲会话由活动表与 session.list 补齐。"""
    rows = [{"window_id": "w", "session_id": "cur", "title": "当前", "state": "idle",
             "question_id": "", "permission_id": ""}]
    caps = {
        "window.current": lambda: {"window_id": "w", "session_id": "cur"},
        "conversation.activity": {
            "sessions": lambda: rows,
            "states": lambda: {"bg": "streaming"},
        },
        "session.list": lambda: [{"session_id": "cur", "title": "当前"},
                                 {"session_id": "bg", "title": "后台任务"},
                                 {"session_id": "idle", "title": "空闲会话"}],
        "session.read": lambda wid, sid="": {"session_id": sid, "messages": [{"content": sid}]},
    }
    monkeypatch.setattr(bridge, "_cap", caps.get)
    data = remote[1]("/api/state?session_id=bg")
    assert data["session_id"] == "bg" and data["window_id"] == "w"
    assert [w["session_id"] for w in data["windows"]] == ["cur", "bg", "idle"]
    assert data["windows"][1]["state"] == "streaming"
    assert data["snapshot"]["messages"][0]["content"] == "bg"
