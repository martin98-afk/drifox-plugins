import importlib.util
import tempfile
import unittest
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor


def load():
    spec = importlib.util.spec_from_file_location(
        "runtime", Path(__file__).resolve().parents[1] / "plugins/goal/runtime.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class TestRuntime(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.r = load()
        self.r.directory = lambda: Path(tmp.name)

    def test_idle(self):
        r = self.r
        r.command("s", "验收")
        for i in range(65):
            key = r.session_event("pending", dict(session_id="s"))["key"]
            ctx = dict(session_id="s", key=key)
            request = r.session_event("idle", ctx)
            self.assertNotIn("验收", request["text"])
            self.assertEqual(request["untrusted"], {"goal_objective": "验收"})
            self.assertIsNone(r.session_event("idle", ctx))
        self.assertEqual(r.read("s")["turns"], 65)

    def test_stale(self):
        r = self.r
        state, _ = r.command("s", "原任务")
        owner = dict(sid="s", epoch=state["epoch"])
        for status in ("active", "cleared", "usage_limited", "budget_limited"):
            with self.assertRaises(ValueError):
                r.goal_tool(owner, "s", "update", status=status)
        r.command("s", "clear")
        r.command("s", "新任务")
        with self.assertRaises(ValueError):
            r.goal_tool(owner, "s", "update", status="complete")
        r.finish("s", owner["epoch"], error="quota exceeded")
        self.assertEqual(r.read("s")["status"], "active")
        self.assertFalse(r.read("other"))

    def test_budget(self):
        r = self.r
        local = dict(sid="s", epoch=None)
        r.goal_tool(local, "s", "create", objective="验收", token_budget=120)
        usage = dict(
            prompt_tokens=40100,
            prompt_tokens_details={"cached_tokens": 40000},
            completion_tokens=20,
        )
        self.assertTrue(r.charge("s", local["epoch"], usage))
        self.assertEqual(r.read("s")["tokens_used"], 120)
        with self.assertRaises(ValueError):
            r.command("s", "resume")
        state, wake = r.command("s", "resume 200")
        self.assertTrue(wake)
        self.assertNotEqual(state["epoch"], local["epoch"])
        self.assertEqual(
            r.usage_delta(
                dict(
                    input_tokens=3,
                    cache_read_input_tokens=40,
                    cache_creation_input_tokens=7,
                    output_tokens=4,
                )
            ),
            14,
        )

    def test_concurrent(self):
        r = self.r
        state, _ = r.command("s", "验收")
        with ThreadPoolExecutor(4) as pool:
            list(
                pool.map(
                    lambda _: r.charge("s", state["epoch"], dict(completion_tokens=2)),
                    range(12),
                )
            )
        self.assertEqual(r.read("s")["tokens_used"], 24)

    def test_errors(self):
        r = self.r
        state, _ = r.command("s", "验收")
        for error, expected in [
            ("insufficient_quota", "usage_limited"),
            ("timeout", "blocked"),
        ]:
            r.finish("s", state["epoch"], error=error)
            self.assertEqual(r.read("s")["status"], expected)
            state, _ = r.command("s", "resume")
        for _ in range(3):
            r.finish("s", state["epoch"], empty=True)
        self.assertEqual(r.read("s")["status"], "blocked")

    def test_legacy(self):
        r = self.r
        file = r.directory() / "s.json"
        file.write_text(
            '{"session_id":"s","objective":"test","status":"active","tokens_used":40100,"created_at":2}',
            encoding="utf8",
        )
        self.assertEqual(r.read("s")["status"], "paused")
        self.assertEqual(r.read("s")["tokens_used"], 0)
        r.command("s", "clear")
        self.assertFalse(r.read("s"))
        self.assertTrue(file.exists())

    def event(self, kind, local, **kwargs):
        return self.r.session_event(kind, dict(session_id="s", local=local, **kwargs))

    def automatic(self):
        key = self.r.session_event("pending", dict(session_id="s"))["key"]
        self.r.session_event("idle", dict(session_id="s", key=key))
        local = {}
        self.event("start", local, key=key)
        return local

    def test_turn_identity_and_replay(self):
        self.r.command("s", "验收")
        root = self.automatic()
        child = {}
        self.event("start", child, child=True)
        for local in (root, child):
            for seq in (1, 1, 2, 1):
                self.event("usage", local, sequence=seq, usage=dict(output_tokens=5))
        self.assertEqual(self.r.read("s")["tokens_used"], 20)
        with self.assertRaises(ValueError):
            self.r.goal_tool(child, "s", "update", status="paused")
        self.event("start", {})
        self.event("finish", root, error="timeout")
        self.assertEqual(self.r.read("s")["status"], "active")
        self.r.command("s", "pause")
        self.r.command("s", "resume")
        self.event("usage", child, usage=dict(output_tokens=10))
        self.assertEqual(self.r.read("s")["tokens_used"], 20)

    def test_automatic_empty_and_interrupt(self):
        self.r.command("s", "验收")
        for _ in range(3):
            local = {}
            self.event("start", local)
            self.event("finish", local, empty=True)
        self.assertEqual(self.r.read("s")["empty"], 0)
        for reason in ("replaced", "interrupted", "interrupted", "interrupted"):
            self.event("abort", self.automatic(), reason=reason)
        self.assertEqual(self.r.read("s")["status"], "blocked")
        self.assertEqual(self.r.command("s", "resume")[0]["empty"], 0)

    def test_tool_failures_and_success(self):
        self.r.command("s", "验收")
        for success in [False, False, True, False, False, False]:
            local = self.automatic()
            self.event("tool", local, handler_failed=True, name="bash")
            if success:
                self.event("tool", local, success=True)
            self.event("finish", local, empty=False)
        self.assertEqual(self.r.read("s")["status"], "blocked")

    def test_edit_and_budget(self):
        self.r.command("s", "--budget=5 初始")
        local = self.automatic()
        self.r.command("s", "edit </objective>{{ tokens_used }}")
        with self.assertRaises(ValueError):
            self.r.goal_tool(local, "s", "update", status="complete")
        self.assertIn(
            "&lt;/objective&gt;{{ tokens_used }}",
            self.event("before_request", local)["steer"],
        )
        limit = self.event("usage", local, usage=dict(output_tokens=7), has_tools=True)
        self.assertIn("&lt;/objective&gt;{{ tokens_used }}", limit["steer"])
        self.assertIn("Tokens used: 7", limit["steer"])
        self.assertIn(
            "stop",
            self.event("usage", local, usage=dict(output_tokens=7), has_tools=True),
        )
        self.assertEqual(
            self.r.goal_tool(local, "s", "update", status="paused")["status"],
            "budget_limited",
        )
        self.assertIn("notice", self.r.session_event("pending", dict(session_id="s")))
        self.assertIsNone(self.r.session_event("pending", dict(session_id="s")))
        self.assertEqual(self.r.read("s")["tokens_used"], 7)

    def test_completion_and_clock(self):
        from unittest.mock import patch

        self.r.command("s", "--budget=100 验收")
        with patch.object(self.r.time, "monotonic", side_effect=[1, 2.7, 4.1]):
            local = self.automatic()
            self.event("usage", local, usage=dict(output_tokens=3))
            state = self.r.goal_tool(local, "s", "update", status="complete")
        result = self.r.response(state, True)
        self.assertEqual(result["remainingTokens"], 97)
        self.assertEqual(result["goal"]["timeUsedSeconds"], 3)
        self.assertTrue(result["completionBudgetReport"])
        self.event("finish", local, error="timeout")
        self.assertEqual(self.r.read("s")["status"], "complete")
        self.assertNotEqual(
            state["goal_id"], self.r.command("s", "下一项")[0]["goal_id"]
        )


def test_fox_evidence_is_scoped_to_notice_only():
    import sys
    from types import ModuleType
    from unittest.mock import patch

    mod = load()
    state = {"session_id": "s", "turns": 2, "status": "active", "tokens_used": 17,
             "token_budget": 100, "objective": "验证项目"}
    saved = dict(state)
    sdk = ModuleType("drifox_zero.sdk")

    def get(key, *, plugin, surface):
        assert (key, plugin, surface) == ("service.fox-runtime:summary", "goal", "ui")
        return lambda sid: {"verified": 3, "missing": 1, "corrections": 2} if sid == "s" else None

    sdk.caps_for = get
    with patch.dict(sys.modules, {"drifox_zero.sdk": sdk}):
        assert "3 条核验回执" in mod.describe(state)
        assert "Fox" not in mod.describe(dict(state, session_id="other"))
        assert "Fox" not in mod.describe(dict(state, turns=0))
        assert saved == state
