"""在真实 SDK WebView 中操作两个平台的内存数据，禁用 CLI 和真实网络请求。"""

import json
import os
import sys
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

from test_review import GH, GL, PATCH, api, native


class Platform:
    def __init__(self):
        self.writes = []
        self.reads = []

    def __call__(self, url, method, json_body, **kwargs):
        link = urlsplit(url)
        gh = link.hostname == "api.github.com"
        path = link.path if gh else link.path.removeprefix("/api/v4")
        ref = api.parse(GH if gh else GL)
        data = dict(
            title="检查行定位",
            created_at="2026-01-01T10:00:00Z",
            state="open",
            labels=[],
            user={"login": "author", "id": 8},
            html_url=ref.url,
        )
        if method != "GET":
            self.writes.append((path, method, json_body))
            response = {}
        else:
            self.reads.append(url)
            if path == "/user":
                response = {"login": "tester", "id": 7}
            elif path == "/search/issues":
                response = {"items": [data] if "author" in url else []}
            elif path == "/merge_requests":
                response = [data] if "created_by_me" in url and "opened" in url else []
            elif path == ref.path and gh:
                response = dict(
                    data,
                    head={"ref": "dev", "sha": "b" * 40},
                    base={"ref": "main", "sha": "a" * 40},
                    additions=2,
                    deletions=1,
                    changed_files=1,
                    comments=0,
                    review_comments=0,
                    commits=1,
                    body="**说明**",
                )
            elif path == ref.path:
                response = dict(
                    data,
                    sha="b" * 40,
                    changes_count="1",
                    source_branch="dev",
                    target_branch="main",
                    diff_refs={"base_sha": "a" * 40, "start_sha": "c" * 40},
                    description="",
                )
            elif path.endswith(("/files", "/diffs")):
                response = [dict(filename="src/a.py", old_path="src/a.py", patch=PATCH)]
            elif path.endswith("/check-runs"):
                response = {"check_runs": []}
            elif path.endswith("/status"):
                response = {}
            else:
                response = []
        return {"text": json.dumps(response), "status": 200}


def run(folder, host):
    os.environ["DRIFOX_DATA_DIR"] = folder
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    sys.path.insert(0, str(host))
    import drifox_zero

    drifox_zero.configure(host)
    from PyQt5.QtCore import QEvent
    from PyQt5.QtTest import QTest
    from PyQt5.QtWidgets import QApplication
    from review_test_ui.page import ReviewPage

    app = QApplication([])
    platform = Platform()
    api.cli = lambda _: None
    page = ReviewPage()
    page.set_context_provider(
        lambda: {
            "capabilities": {
                "net.http": platform,
                "storage.data_dir": folder,
                "secret.read": lambda _: "fixture",
            }
        }
    )
    page.resize(849, 872)

    def js(expression):
        out = []
        page.view.page().runJavaScript(expression, out.append)
        for _ in range(80):
            QTest.qWait(20)
            if out:
                return out[0]
        raise ValueError(expression)

    def wait(expression):
        for _ in range(100):
            if js("Boolean(" + expression + ")"):
                return
            QTest.qWait(60)
        raise AssertionError((expression, js("document.body.innerText")))

    def click(cmd):
        selector = json.dumps('[data-act="' + cmd + '"]')
        wait("document.querySelector(" + selector + ")")
        js("document.querySelector(" + selector + ").click()")
        QTest.qWait(100)

    def fill(name, text):
        js(
            "(()=>{const t=document.getElementById("
            + json.dumps(name)
            + ");t.value="
            + json.dumps(text)
            + ";t.dispatchEvent(new Event('input',{bubbles:true}))})()"
        )

    try:
        page.show()
        wait('document.querySelectorAll(".entry").length===2')
        n = len(platform.reads)
        fill("query", "仅本地搜索")
        QTest.qWait(650)
        assert len(platform.reads) == n
        fill("query", "")
        click("settings")
        click("display")
        click("compact:1")
        wait('document.getElementById("inbox").classList.contains("dense")')
        click("compact:0")
        click("dismiss")
        for idx, url in enumerate([GH, GL]):
            click("select:" + str(idx))
            wait('document.querySelector(".overview")')
            wait("current.url===" + json.dumps(url))
            click("diff")
            wait('document.querySelector("td.code")')
            click("tree")
            click("jump:0")
            click("line:0:3")
            fill("inline", "请添加测试")
            click("pending")
            click("options")
            click("refresh")
            wait('document.querySelector(".pending")')
            click("review")
            fill("body", "意见")
            js("""document.querySelector('input[value="APPROVE"]').click()""")
            wait("""document.querySelector('input[name="decision"]:checked').value==="APPROVE" """)
            click("submit")
            wait('!sending&&!current.drafts.length&&document.getElementById("layer").hidden')
        assert len(platform.writes) == 4, platform.writes
        gh, gl, note, approve = platform.writes
        assert gh[0].endswith("/reviews") and gh[2]["event"] == "APPROVE"
        assert gh[2]["comments"] == [dict(body="请添加测试", path="src/a.py", side="RIGHT", line=9)]
        assert gl[0].endswith("/discussions") and gl[2]["position"]["new_line"] == 9
        assert note[2] == {"body": "意见"} and approve[2] == {"sha": "b" * 40}

        def wait_for_stop(root, target, stop, update, **kwargs):
            if stop.wait(10):
                raise native.Cancelled
            raise TimeoutError

        native.review = wait_for_stop
        page.resize(850, 640)
        click("options")
        click("startPrivate")
        click("private")
        wait("working")
        wait(
            'document.getElementById("drawer").getBoundingClientRect().bottom<=document.getElementById("composer").getBoundingClientRect().top'
        )
        click("stop")
        wait('!working&&current.chat[1].text==="已取消"')
        print("通过左右栏、文件树、行评论、刷新恢复、GitHub 和 GitLab 提交审查、矮窗口聊天和停止。")
    finally:
        page.shutdown()
        page.close()
        page.deleteLater()
        app.sendPostedEvents(None, QEvent.DeferredDelete)
        QTest.qWait(400)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        run(tmp, Path(sys.argv[1]).resolve())
