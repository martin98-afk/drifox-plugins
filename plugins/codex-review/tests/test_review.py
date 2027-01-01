"""公开写入均使用内存传输，测试不会访问账号或向平台发消息。"""

import base64
import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    "review_test_ui", ROOT / "ui/__init__.py", submodule_search_locations=[str(ROOT / "ui")]
)
ui = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = ui
spec.loader.exec_module(ui)
from review_test_ui import (  # noqa: E402
    actions,
    api,
    model_review,
    pulls,
    service,
    snapshot,
    storage,
    management,
    suggestions,
    pending,
)

GH = "https://github.com/acme/foo/pull/42"
GL = "https://gitlab.com/group/sub/foo/-/merge_requests/8"
PATCH = "@@ -8,2 +8,2 @@\n before\n-from old\n+from new\n@@ -21 +21,2 @@\n xx\n+ok"
FILE = {"name": "new.py", "before": "old.py", "patch": PATCH}
FILES = {"new.py": FILE}
DRAFT = {"path": "new.py", "index": 3, "line": 9, "text": "新的评论"}
ITEM = {"head": "b" * 40, "base": "a" * 40, "start": "c" * 40, "author": {"name": "owner"}}


class Client:
    user = {"name": "reviewer", "id": 5}

    def __init__(self):
        self.sent = []
        self.failure = None

    def call(self, endpoint, method="GET", body=None, **params):
        if method != "GET":
            if len(self.sent) == self.failure:
                raise RuntimeError("平台拒绝")
            self.sent.append((endpoint, method, body))
        return {}


class ReviewTests(unittest.TestCase):
    def setUp(self):
        self.client = Client()
        self.github = api.parse(GH + "/files#diff-abc")
        self.gitlab = api.parse(GL + "/diffs?x=y")
        self.data = {"drafts": [DRAFT], "decision": "COMMENT", "text": "总体意见"}

    def test_links(self):
        self.assertEqual(self.github.url, GH)
        self.assertEqual(self.gitlab.path, "/projects/group%2Fsub%2Ffoo/merge_requests/8")
        for bad in (
            GH.replace("github.com", "github.com.evil"),
            GH.replace("acme", ".."),
            GH.replace("https:", "http:"),
            GL.replace("group", "%2F"),
            GL.replace("/8", "/0"),
        ):
            with self.assertRaises(ValueError):
                api.parse(bad)

    def test_gitlab_author_separate_from_permissions(self):
        data = {"author": {"username": "name"}, "user": {"can_merge": False}, "title": "hi", "created_at": ""}
        self.assertEqual(api.summary(data, GL)["author"]["name"], "name")

    def test_no_bearer_in_query(self):
        seen = []

        def http(url, **values):
            seen.append((url, values))
            return {"status": 200, "text": '{"login":"someone","id":13}'}

        client = api.Client(http, "github", "test-value")
        self.assertEqual(client.login()["name"], "someone")
        self.assertEqual(seen[0][0], "https://api.github.com/user")
        self.assertEqual(seen[0][1]["headers"]["Authorization"], "Bearer test-value")

    def test_drifox_login_before_cli_and_no_fallback(self):
        seen = []
        profile = {"login": "tester", "generation": 5}

        def review(path="", **kwargs):
            if not path:
                return profile.copy()
            if kwargs["identity"] != profile:
                raise RuntimeError("账号变化")
            seen.append((path, kwargs))
            return {"status": 200, "text": '{"login":"tester","id":13}'}

        with patch.object(api, "cli", side_effect=lambda k: "gh" if k == "github" else None):
            app = service.Service(None, "", {}, review)
            result = app.connect()
            self.assertEqual(result["accounts"]["github"]["name"], "tester")
            self.assertEqual(result["github"]["method"], "drifox")
            self.assertNotIn("generation", json.dumps(result))
            client = app.clients["github"]
            self.assertIsNone(client.program)
            self.assertFalse(client.token)
            client.call("/repos/acme/foo/pulls/42/reviews", "POST", {"event": "APPROVE"})
            self.assertEqual(seen[-1][1]["body"], {"event": "APPROVE"})
            profile["generation"] += 1
            with self.assertRaisesRegex(RuntimeError, "账号变化"):
                client.call("/user")
            self.assertEqual(len(seen), 2)

    def test_account_source_and_older_host(self):
        def review():
            return {"login": "tester", "generation": 5}

        with patch.object(api, "cli", return_value="gh"):
            keys = {"github": "saved"}
            client = service.Service(None, "", keys, review).clients["github"]
            self.assertEqual(client.token, "saved")
            self.assertFalse(client.oauth)
            client = service.Service(None, "", keys, review, "drifox").clients["github"]
            self.assertIs(client.oauth, review)
            self.assertFalse(client.token)
            self.assertEqual(service.Service(None, "", {}).clients["github"].program, "gh")
            for source in ("drifox", "guest"):
                client = service.Service(None, "", keys, None, source).clients["github"]
                self.assertFalse(client.program or client.token or client.oauth)
        with tempfile.TemporaryDirectory() as folder:
            store = storage.Store(folder)
            self.assertEqual(store.github_source(), "auto")
            store.set_github_source("drifox")
            self.assertEqual(storage.Store(folder).github_source(), "drifox")
            with self.assertRaises(ValueError):
                store.set_github_source("invalid")

    def test_lines(self):
        for index, old, new in [(1, 8, 8), (2, 9, None), (3, None, 9), (6, None, 22)]:
            note = pulls.line_at(FILE, index)
            self.assertEqual((note["old"], note["new"]), (old, new))
        for index in (-1, 0, 4, 200):
            with self.assertRaises(ValueError):
                pulls.line_at(FILE, index)

    def test_github_single_review(self):
        self.data["drafts"].append({**DRAFT, "index": 2})
        for decision in ("APPROVE", "COMMENT", "REQUEST_CHANGES"):
            self.client.sent.clear()
            with patch.object(pulls, "detail", return_value=ITEM):
                actions.submit(self.client, self.github, ITEM, FILES, {**self.data, "decision": decision})
            self.assertEqual(len(self.client.sent), 1)
            path, method, body = self.client.sent[0]
            self.assertEqual((path, method), ("/repos/acme/foo/pulls/42/reviews", "POST"))
            self.assertEqual(body["commit_id"], ITEM["head"])
            self.assertEqual(body["event"], decision)
            self.assertEqual([x["side"] for x in body["comments"]], ["RIGHT", "LEFT"])

    def test_gitlab_review(self):
        with patch.object(pulls, "detail", return_value=ITEM):
            actions.submit(self.client, self.gitlab, ITEM, FILES, {**self.data, "decision": "APPROVE"})
        discussion, note, approve = self.client.sent
        self.assertTrue(discussion[0].endswith("/discussions"))
        where = discussion[2]["position"]
        self.assertEqual(
            (where["base_sha"], where["head_sha"], where["start_sha"]),
            (ITEM["base"], ITEM["head"], ITEM["start"]),
        )
        self.assertEqual((where["old_path"], where["new_path"], where["new_line"]), ("old.py", "new.py", 9))
        self.assertNotIn("old_line", where)
        self.assertEqual(note[2], {"body": "总体意见"})
        self.assertEqual(approve[2], {"sha": ITEM["head"]})

    def test_multiline(self):
        note = actions.position(FILES, dict(DRAFT, startIndex=1, startLine=8))
        gh = actions.github_note(note)
        self.assertEqual((gh["start_line"], gh["start_side"], gh["line"]), (8, "RIGHT", 9))
        gl = actions.gitlab_note(note, ITEM)["position"]["line_range"]
        self.assertEqual((gl["start"]["new_line"], gl["end"]["new_line"]), (8, 9))
        self.assertEqual(gl["end"]["type"], "new")
        with self.assertRaisesRegex(ValueError, "连续行"):
            actions.position(FILES, dict(DRAFT, startIndex=1, startLine=8, index=6, line=22))

    def test_remote_pending_changed(self):
        old = {"notes": [{"id": 1, "body": "old"}]}
        changed = {"notes": [{"id": 1, "body": "new"}]}
        with patch.object(pending, "verify"), patch.object(pending, "read", return_value=changed):
            with self.assertRaisesRegex(ValueError, "变化"):
                pending.submit(self.client, self.github, ITEM, {"expected": old, "action": "dropRemote"})
        self.assertEqual(self.client.sent, [])

    def test_remote_draft_gitlab(self):
        state = {"notes": [{"id": 3}, {"id": 6}]}
        with patch.object(pending, "verify"), patch.object(pending, "read", return_value=state):
            pending.submit(self.client, self.gitlab, ITEM, {"expected": state, "action": "sendRemote"})
        self.assertEqual(
            [x[0] for x in self.client.sent],
            [self.gitlab.path + "/draft_notes/" + i + "/publish" for i in ("3", "6")],
        )
        self.assertTrue(all(x[1] == "PUT" for x in self.client.sent))

    def test_remote_draft_github(self):
        state = {"notes": [{"id": 4}], "review": 88}
        with patch.object(pending, "verify"), patch.object(pending, "read", return_value=state):
            pending.submit(
                self.client,
                self.github,
                ITEM,
                {"expected": state, "action": "sendRemote", "decision": "COMMENT", "text": "意见"},
            )
        self.assertEqual(
            self.client.sent,
            [(self.github.path + "/reviews/88/events", "POST", {"event": "COMMENT", "body": "意见"})],
        )

    def test_partial_review(self):
        self.data["drafts"].append({**DRAFT, "index": 2})
        self.client.failure = 1
        with patch.object(pulls, "detail", return_value=ITEM):
            res = actions.submit(self.client, self.gitlab, ITEM, FILES, self.data)
        self.assertTrue(res["partial"])
        self.assertEqual(res["sent"], 1)
        self.assertFalse(res["summarySent"])

    def test_stale(self):
        for name in ("head", "base"):
            with patch.object(pulls, "detail", return_value={**ITEM, name: "changed"}):
                with self.assertRaisesRegex(ValueError, "新提交"):
                    actions.submit(self.client, self.github, ITEM, FILES, self.data)
        with self.assertRaisesRegex(ValueError, "行号"):
            actions.position(FILES, {**DRAFT, "line": 2})
        self.assertEqual(self.client.sent, [])

    def test_comment_reply_and_direct(self):
        def send(action, **kw):
            actions.publish(self.client, self.github, ITEM, FILES, {"action": action, **kw})

        send("comment", text="note")
        send("reply", text="reply", id="88")
        with patch.object(pulls, "detail", return_value=ITEM):
            send("line", **DRAFT)
        self.assertEqual(
            [x[0] for x in self.client.sent],
            [
                "/repos/acme/foo/issues/42/comments",
                "/repos/acme/foo/pulls/42/comments/88/replies",
                "/repos/acme/foo/pulls/42/comments",
            ],
        )
        self.assertEqual(self.client.sent[-1][2]["commit_id"], ITEM["head"])

    def test_no_invalid_writes(self):
        with self.assertRaises(ValueError):
            actions.submit(
                self.client,
                self.github,
                ITEM,
                FILES,
                {**self.data, "decision": "REQUEST_CHANGES", "text": ""},
            )
        with self.assertRaises(ValueError):
            actions.submit(
                self.client,
                self.github,
                {**ITEM, "author": self.client.user},
                FILES,
                {**self.data, "decision": "APPROVE"},
            )
        self.client.user = None
        with self.assertRaises(ValueError):
            actions.publish(self.client, self.github, ITEM, FILES, {"action": "comment", "text": "x"})
        self.assertEqual(self.client.sent, [])

    def test_storage(self):
        with tempfile.TemporaryDirectory() as folder:
            store = storage.Store(folder)
            accounts = {"github": {"id": 42}}
            current = {**ITEM, "url": GH, "review": "意见", "drafts": [DRAFT]}
            store.write(accounts, current, draft=True)
            self.assertEqual(store.read(accounts, current)["drafts"], [DRAFT])
            self.assertEqual(store.read({}, current), {})
            self.assertEqual(store.read(accounts, {**current, "head": "different"}), {})
            store.write(accounts, {**current, "drafts": [], "review": ""}, draft=True)
            self.assertEqual(store.read(accounts, current), {})

    def test_private_context_lifecycle(self):
        calls = []

        def complete(prompt, **kwargs):
            calls.append((prompt, kwargs))
            return "new.py:9"

        data = {
            "url": GH,
            **ITEM,
            "prompt": "核对",
            "paths": ["new.py"],
            "attachment": "用户选中的一条评论",
            "history": [{"question": "之前的问题", "answer": "之前的报告"}],
        }
        with (
            patch.object(api, "cli", return_value=None),
            patch.object(pulls, "detail", return_value=dict(ITEM, files=1)),
        ):
            app = service.Service(None, "", {})
            app.detail(None, self.github)
            app.cache[(GH, ITEM["head"], ITEM["base"])][1].update(FILES)
            app.review = model_review.Review({"model.complete": complete}, "current-session")
            with patch("subprocess.Popen", side_effect=AssertionError("私下审查不应启动进程")):
                result = app.perform("private", data, lambda _: None)
            self.assertIsNone(app.review)
        self.assertEqual(result["text"], "new.py:9")
        prompt, options = calls[0]
        self.assertIn("from new", prompt)
        self.assertIn("用户选中的一条评论", prompt)
        self.assertNotIn("之前的报告", prompt)
        self.assertEqual(options["model_query"], "")
        self.assertEqual(options["session_id"], "current-session")
        self.assertEqual(
            options["history"],
            [{"role": "user", "content": "之前的问题"}, {"role": "assistant", "content": "之前的报告"}],
        )
        self.assertFalse(options["cancelled"]())

    def test_stream_flush_reset_and_no_resend_on_older_host(self):
        events = []

        def complete(prompt, on_progress, **options):
            on_progress({"delta": "旧"})
            on_progress({"delta": "过期缓冲"})
            on_progress({"reset": True})
            on_progress({"phase": "reasoning", "text": "不可展示"})
            on_progress({"delta": "新"})
            on_progress({"delta": "回"})
            on_progress({"delta": "答"})
            return "新回答"

        review = model_review.Review({"model.complete": complete}, "s")
        with patch.object(model_review.time, "monotonic", return_value=0):
            result = review.run([FILE], {"prompt": "核对"}, events.append)
        self.assertEqual(result["text"], "新回答")
        self.assertEqual(events[2:], [
            {"delta": "旧"}, {"reset": True}, {"phase": "reasoning"}, {"delta": "新"}, {"delta": "回答"},
        ])
        calls = []

        def previous(prompt, **options):
            calls.append(options)
            return "完整正文"

        review = model_review.Review({"model.complete": previous}, "s")
        review.run([FILE], {"prompt": "核对"}, events.append)
        self.assertEqual(len(calls), 1)
        self.assertNotIn("on_progress", calls[0])

    def test_failure_after_preview_never_becomes_a_complete_turn(self):
        def complete(prompt, on_progress, **options):
            on_progress({"delta": "不完整"})
            on_progress({"error": "billing", "details": "不可展示"})
            return ""

        review = model_review.Review({"model.complete": complete}, "s")
        with self.assertRaisesRegex(ValueError, "余额") as err:
            review.run([FILE], {"prompt": "核对"}, lambda _: None)
        self.assertNotIn("不可展示", str(err.exception))

    def test_cancelled_worker_does_not_consume_or_clear_next_request(self):
        with patch.object(api, "cli", return_value=None):
            app = service.Service(None, "", {})
        first = model_review.Review({"model.complete": self.fail}, "s")
        first.stop.set()
        second = app.review = model_review.Review({"model.complete": self.fail}, "s")
        with self.assertRaises(model_review.Cancelled):
            app.perform("private", {}, self.fail, review=first)
        self.assertIs(app.review, second)
        with self.assertRaisesRegex(ValueError, "版本"):
            app.perform("private", {"url": GH}, self.fail, review=second)
        self.assertIsNone(app.review)

    def test_cancellation(self):
        review = model_review.Review({"model.complete": self.fail}, "s")
        review.stop.set()
        with self.assertRaises(model_review.Cancelled):
            review.run([FILE], {"prompt": "review"}, self.fail)

    def test_model_selection(self):
        from unittest.mock import Mock

        complete = Mock(return_value="OK")
        pool = {
            "model.complete": complete,
            "plugin.config.read": lambda key, _: "服务商:模型" if key == "review_model" else "",
            "model.enumerate": lambda name: (
                [{"name": "模型", "context_limit": 8192}] if name == "服务商" else []
            ),
        }
        review = model_review.Review(pool, "abc")
        self.assertEqual(review.limit, 8192)
        review.run([FILE], {"prompt": "核对"}, lambda v: None)
        self.assertEqual(complete.call_args.kwargs["model_query"], "服务商:模型")

    def test_no_model_fallback(self):
        with self.assertRaisesRegex(ValueError, "DriFox"):
            model_review.Review({}, "s")
        for model in (lambda *a, **kw: "", lambda *a, **kw: 1 / 0):
            review = model_review.Review({"model.complete": model}, "s")
            with self.assertRaisesRegex(ValueError, "未返回结果"):
                review.run([FILE], {"prompt": "核对"}, lambda v: None)

    def test_full_local_diff_has_paths(self):
        raw = b"diff --git a/foo.txt b/foo.txt\n+++ b/foo.txt\n@@ -1 +1 @@\n-1\n+2\ndiff --git a/b b/b\nBinary files differ\n"
        with patch.object(snapshot, "git", return_value=raw):
            files = snapshot.all_files((".", [], [{"name": "foo.txt"}, {"name": "b"}]))
        self.assertEqual(files, [{"name": "foo.txt", "patch": "@@ -1 +1 @@\n-1\n+2\n"}])

    def test_batches_keep_unicode(self):
        data = "旧内容\n" + "改" * 6000 + "end"
        parts = list(model_review.batches([dict(FILE, patch=data)], 2048))
        self.assertTrue(all(len(p.encode()) <= 2048 for p in parts))
        self.assertEqual("".join(p.split("\n", 2)[2] for p in parts), data)

    def test_approval_before_large_model_bill(self):
        files = [dict(FILE, patch="长" * 15000)]
        review = model_review.Review({"model.complete": self.fail}, "session")
        with self.assertRaises(model_review.Cancelled):
            review.run(files, {"prompt": "核对"}, lambda v: review.stop.set())
        calls = []

        def complete(*a, **kwargs):
            calls.append(a)
            return "首批完成" if len(calls) == 1 else ""

        review = model_review.Review({"model.complete": complete}, "s")

        def update(info):
            if isinstance(info, dict):
                self.assertGreater(info["count"], 1)
                self.assertEqual(len(calls), 0)
                review.approved.set()

        result = review.run(files, {"prompt": "核对"}, update)
        self.assertTrue(result["partial"])
        self.assertIn("首批完成", result["text"])
        self.assertEqual(len(calls), 2)

    def test_late_result_dropped(self):
        def complete(*a, **kw):
            review.stop.set()
            return "迟到的结果"

        review = model_review.Review({"model.complete": complete}, "s")
        with self.assertRaises(model_review.Cancelled):
            review.run([FILE], {"prompt": "核对"}, lambda v: None)

    def test_route_and_cache(self):
        def http(url, **kwargs):
            self.assertTrue(url.startswith("https://api.github.com/"))
            self.assertEqual(kwargs["method"], "GET")
            return {"status": 200, "text": json.dumps({"login": "test", "id": 1})}

        with patch.object(api, "cli", return_value=None):
            app = service.Service(http, "", {"github": "test"})
            self.assertEqual(app.connect()["accounts"]["github"]["name"], "test")
            with self.assertRaisesRegex(ValueError, "版本"):
                app.perform("publish", {"url": GH}, None)
            app.close()
            with self.assertRaisesRegex(ValueError, "关闭"):
                app.perform("inbox", {}, None)

    def test_graphql_request_changes_gitlab(self):
        def answer(endpoint, method, body):
            self.client.sent.append((endpoint, method, body))
            if endpoint == "/graphql":
                return {"data": {"mergeRequestRequestChanges": {"errors": [], "mergeRequest": {"iid": "8"}}}}

        self.client.call = answer
        with patch.object(pulls, "detail", return_value=ITEM):
            response = actions.submit(
                self.client, self.gitlab, ITEM, FILES, dict(self.data, decision="REQUEST_CHANGES")
            )
        self.assertEqual(response, {"sent": 1})
        self.assertEqual(
            self.client.sent[-1][2]["variables"]["input"], {"iid": "8", "projectPath": "group/sub/foo"}
        )

    def test_gitlab_graphql_route(self):
        def http(url, **kwargs):
            self.assertEqual(url, "https://gitlab.com/api/graphql")
            return {"status": 200, "text": "{}"}

        api.Client(http, "gitlab").call("/graphql", "POST", {})

    def test_github_thread_identity(self):
        rows = [{"kind": "line", "id": k, "reply": None if k == "16" else 16} for k in ("16", "24")]
        node = {
            "comments": {"nodes": [{"databaseId": 16}]},
            "id": "thread",
            "isResolved": False,
            "viewerCanResolve": True,
        }
        page = {"pageInfo": {"hasNextPage": False}, "nodes": [node]}
        with patch.object(
            management, "graph", return_value={"repository": {"pullRequest": {"reviewThreads": page}}}
        ):
            management.threads(self.client, self.github, rows)
        self.assertEqual([x["thread"] for x in rows], ["thread", "thread"])
        self.assertEqual(rows[1]["reply"], 16)
        with patch.object(management, "mutate") as mutate:
            actions.publish(
                self.client, self.github, ITEM, FILES, {"action": "resolve", "id": "thread", "resolved": True}
            )
        self.assertEqual(mutate.call_args.args[1:3], ("resolveReviewThread", {"threadId": "thread"}))

    def test_status(self):
        item = dict(ITEM, merged=False, state="open", draft=False, node="pr")
        with patch.object(pulls, "detail", return_value=item), patch.object(management, "mutate") as mutate:
            for action, method in [
                ("draft", "convertPullRequestToDraft"),
                ("ready", "markPullRequestReadyForReview"),
                ("auto", "enablePullRequestAutoMerge"),
                ("cancelAuto", "disablePullRequestAutoMerge"),
            ]:
                actions.publish(
                    self.client, self.github, item, FILES, {"action": action, "mergeMethod": "squash"}
                )
                self.assertEqual(mutate.call_args.args[1], method)
                self.assertEqual(mutate.call_args.args[2]["pullRequestId"], "pr")
            actions.publish(
                self.client, self.gitlab, item, FILES, {"action": "auto", "mergeMethod": "squash"}
            )
            self.assertEqual(
                self.client.sent[-1][2], {"sha": ITEM["head"], "auto_merge": True, "squash": True}
            )
            with self.assertRaises(ValueError):
                actions.publish(
                    self.client, self.github, item, FILES, {"action": "merge", "mergeMethod": "unknown"}
                )

    def test_comments_block_stale_or_other_author(self):
        note = dict(action="delete", previous="abc", id="32", kind="line")
        for record in [dict(user={"id": 5}, body="xyz"), dict(user={"id": 6}, body="abc")]:
            with (
                patch.object(self.client, "call", return_value=record) as call,
                self.assertRaises(ValueError),
            ):
                management.update_comment(self.client, self.github, note)
            self.assertEqual(call.call_count, 1)

    def test_preserve_terminators_and_block_overlap(self):
        first = {"from": 1, "to": 2, "delete": False, "text": "x\ny"}
        last = {"from": 4, "to": 4, "delete": False, "text": "end"}
        out, _ = suggestions.replace("a\r\nb\r\nc\r\nd", [last, first])
        self.assertEqual(out, "x\r\ny\r\nc\r\nend")
        with self.assertRaisesRegex(ValueError, "重叠"):
            suggestions.replace("a\nb\nc\nd", [first, dict(last, **{"from": 2})])

    def test_apply_batch_pinned_commit(self):
        item = dict(
            ITEM, provider="github", source="dev", sourceRepo="example/repo", merged=False, state="open"
        )
        row = {
            "kind": "line",
            "line": 2,
            "path": "src/a",
            "commit": item["head"],
            "id": "28",
            "text": "建议\n" + chr(96) * 3 + "suggestion\nnew\n" + chr(96) * 3,
        }
        edit = suggestions.collect(row, item)[0]
        self.assertEqual(suggestions.collect(dict(row, commit="stale"), item), [])
        args = {"batch": [{"key": edit["key"]}], "message": "应用建议"}
        known = {edit["key"]: edit}
        with (
            patch.object(pulls, "detail", return_value=item),
            patch.object(suggestions, "load_file", return_value="a\nb\n"),
            patch.object(management, "mutate") as mutate,
        ):
            preview = suggestions.process(self.client, self.github, item, known, args)
            self.assertEqual(preview[0]["original"], "b\n")
            mutate.assert_not_called()
            suggestions.process(self.client, self.github, item, known, args, True)
            body = mutate.call_args.args[2]
            self.assertEqual(body["expectedHeadOid"], item["head"])
            self.assertEqual(base64.b64decode(body["fileChanges"]["additions"][0]["contents"]), b"a\nnew\n")

    def test_identical_line_number_wrong_side(self):
        with self.assertRaisesRegex(ValueError, "行号"):
            actions.position(FILES, dict(DRAFT, side=False))

    def test_refresh_cached_files(self):
        with (
            patch.object(api, "cli", return_value=None),
            patch.object(pulls, "detail", return_value=dict(ITEM, files=1)),
        ):
            app = service.Service(None, "", {})
            app.detail(None, self.github)
            app.cache[(GH, ITEM["head"], ITEM["base"])][1].update(FILES)
            app.detail(None, self.github)
            self.assertEqual(app.cache[(GH, ITEM["head"], ITEM["base"])][1], FILES)
            app.close()


if __name__ == "__main__":
    unittest.main()
