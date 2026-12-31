from pathlib import Path
import runpy, threading, tempfile
from types import SimpleNamespace

src = Path(__file__).resolve().parent


def complete(messages, tools):
    assert {t["name"] for t in tools} == {"read", "example"}, tools
    step = sum(m["role"] == "tool" for m in messages)
    assert [m["content"] for m in messages if m["role"] == "user"] == (
        ["交互体验", "第二轮插话"] if step else ["交互体验"]
    )
    if step == 2:
        services.emit(dict(type="delta", text="结束"))
        return dict(
            text="结束", calls=[], usage={"prompt_tokens": 12, "completion_tokens": 2}
        )
    assert step < 2
    return dict(
        text="",
        usage={},
        calls=[
            dict(
                id=f"trial_{step}",
                name=["read", "example"][step],
                arguments={"path": "sample.txt"},
            )
        ],
    )


done = threading.Event()
with tempfile.TemporaryDirectory() as d:
    (Path(d) / "sample.txt").write_bytes(b"DRIFOX_DEMO_READ_OK")
    model = dict(id="local-test", context_window=100000, max_tokens=4096)
    config = dict(
        temporary=True,
        cwd=d,
        messages=[dict(role="user", content="交互体验")],
        session_id="sim",
        tools=[
            dict(
                name=n,
                parameters=dict(
                    type="object", properties=dict(path=dict(type="string"))
                ),
            )
            for n in ("read", "example")
        ],
        native=["read"],
    )
    events = []
    hooks = []
    errors = []

    def pending():
        if hooks.count("PreAssistantMessage") == 2 and hooks[-1] == "PreAssistantMessage":
            return [{"role": "user", "content": "第二轮插话"}]
        return []

    def hook(event, data):
        hooks.append(event)
        if event == "PreToolUse" and data["id"] == "trial_0" and blocked:
            return {"blocked": "TEST_BLOCKED"}
        return {}

    services = SimpleNamespace(
        hook=hook,
        pending=pending,
        model_info=lambda: model,
        complete=complete,
        emit=lambda e: (events.append(e), print(str(e)[:190])),
        invoke=lambda *a: dict(ok=True, content="外部工具执行"),
        authorize=lambda *a: dict(ok=True),
        close=lambda e: (errors.append(e), done.set()),
        cancelled=lambda: False,
    )
    provider = runpy.run_path(str(src / "agent_runtimes/pi.py"))["PiRuntime"]()
    for blocked in (False, True):
        events.clear()
        hooks.clear()
        errors.clear()
        done.clear()
        session = provider.create_session(config, services)
        session.start()
        try:
            assert done.wait(timeout=20)
        finally:
            session.dispose()
        assert errors == [""], errors
        assert any("DRIFOX_DEMO_READ_OK" in str(e) for e in events) != blocked
        assert any("TEST_BLOCKED" in str(e) for e in events) == blocked
        assert hooks.count("PreToolUse") == 2 and hooks.count("PostToolUse") == 2 - int(
            blocked
        ), hooks
        assert (
            hooks.count("PreAssistantMessage")
            == hooks.count("PostAssistantMessage")
            == 3
        ), hooks
        assert hooks[-1] == "Stop"
        assert any("外部工具执行" in str(e) for e in events)
        assert any(e.get("type") == "delta" for e in events)

print("Pi SDK smoke passed")
