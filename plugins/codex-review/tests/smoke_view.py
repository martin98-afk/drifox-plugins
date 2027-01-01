"""在真实 SDK WebView 中操作两个平台的内存数据，禁用 CLI 和真实网络请求。"""

import json
import os
import sys
import tempfile
import threading
from pathlib import Path
from urllib.parse import urlencode, urlsplit

from test_review import GH, GL, PATCH, api


class Platform:
    def __init__(self):
        self.writes = []
        self.files_ready = threading.Event()
        self.files_ready.set()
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
                assert self.files_ready.wait(8)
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
    calls = []
    config = {"review_model": ""}

    finish = threading.Event()

    def complete(prompt, on_progress=None, **options):
        calls.append((prompt, options))
        if "模拟余额不足" in prompt:
            on_progress({"error": "billing"})
            return ""
        if "测试流式" in prompt:
            on_progress({"delta": "<b>第一段</b> " + "x" * 1300})
            assert finish.wait(8)
            return "修改 `src/a.py:9-12` " + "`" + "x" * 180 + "`"
        on_progress({"delta": "审查中"})
        if "等候停止" in prompt:
            import time

            for _ in range(500):
                if options["cancelled"]():
                    return ""
                time.sleep(0.01)
            raise TimeoutError
        return "审查完成 src/a.py:9"

    local = None
    attempts = []

    def review(path="", **options):
        nonlocal local
        identity = {"login": "tester", "generation": 3}
        action = options.get("action")
        if action == "saved":
            return local
        if action == "login":
            attempts.append(options["cancel"])
            options["progress"]("ABCD-TEST")
            if len(attempts) == 1:
                if options["cancel"].wait(8):
                    raise RuntimeError("已取消")
                raise TimeoutError
            local = {"login": "tester", "local": "fixture-local"}
            return local
        if action == "logout":
            assert options["identity"] == local
            local = None
            return True
        if not path:
            return identity
        assert options["identity"] in (identity, local)
        query = urlencode(options["params"])
        url = "https://api.github.com" + path + ("?" + query if query else "")
        return platform(url, options["method"], options["body"])

    page = ReviewPage()
    page.set_context_provider(
        lambda: {
            "session_id": "fixture-session",
            "capabilities": {
                "model.complete": complete,
                "model.metadata": lambda: {"model": "会话模型"},
                "plugin.config.read": config.get,
                "net.http": platform,
                "storage.data_dir": folder,
                "secret.read": lambda provider: "fixture" if provider == "gitlab" else "",
                "service.integrations:github_review": review,
            },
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
        wait('github.method==="drifox" && account.github.name==="tester"')
        click("settings")
        click("githubAccount")
        wait('document.getElementById("modal").textContent.includes("@tester")')
        click("githubSource:guest")
        wait('github.method==="guest"&&!account.github')
        click("settings")
        click("githubAccount")
        click("githubLogin")
        wait('document.getElementById("deviceCode").textContent==="ABCD-TEST"')
        click("dismiss")
        assert attempts[0].is_set() and local is None
        click("settings")
        click("githubAccount")
        click("githubLogin")
        wait('github.method==="oauth" && account.github.name==="tester"')
        click("settings")
        click("githubAccount")
        click("githubLogout")
        click("githubForget")
        wait('github.method==="guest"&&!account.github')
        assert local is None
        click("settings")
        click("githubAccount")
        click("githubSource:drifox")
        wait('github.method==="drifox" && github.source==="drifox" && listing.length===2')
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

        click("privateSettings")
        wait('document.getElementById("modal").textContent.includes("会话模型")')
        click("dismiss")
        fill("private", "第一次审查")
        click("private")
        wait('!working&&current.chat[1].text.includes("审查完成")')
        assert calls[0][1]["model_query"] == ""
        assert calls[0][1]["session_id"] == "fixture-session"
        assert "from new" in calls[0][0]
        config["review_model"] = "自选:模型"
        fill("private", "举例说明")
        click("private")
        wait("!working&&current.chat.length===4")
        assert calls[1][1]["model_query"] == "自选:模型"
        assert calls[1][1]["history"] == [
            {"role": "user", "content": "第一次审查"},
            {"role": "assistant", "content": "审查完成 src/a.py:9"},
        ]
        click("closeDrawer")
        page.resize(850, 640)
        fill("private", "等候停止")
        click("private")
        wait("working")
        wait(
            'document.getElementById("drawer").getBoundingClientRect().bottom<=document.getElementById("composer").getBoundingClientRect().top'
        )
        click("stop")
        wait('!working&&current.chat[5].text==="已取消"')
        assert len(calls) == 3
        click("closeDrawer")
        fill("private", "检查全部")
        js("current.files[0].patch+='x'.repeat(40000)")
        key = next(k for k in page.service.cache if k[0] == GL)
        page.service.cache[key][1]["src/a.py"]["patch"] += "x" * 40000
        click("private")
        wait('document.getElementById("confirmBatches")')
        assert len(calls) == 3
        click("dismiss")
        wait('!working&&current.chat[7].text==="已取消"')
        assert len(calls) == 3
        fill("private", "检查全部")
        click("private")
        wait('document.getElementById("confirmBatches")&&!document.getElementById("layer").hidden')
        click("approveBatches")
        wait('!working&&current.chat[9].text.includes("审查完成")')
        assert len(calls) == 5
        click("closeDrawer")
        click("select:0")
        wait("current && current.url===" + json.dumps(GH))
        # 尚未加载完补丁时立即发送、取消并重发，始终共用同一个文件请求。
        platform.files_ready.clear()
        before = len([url for url in platform.reads if "/files" in url])
        js('current.files=[];current.pages.clear();current.moreFiles=true;current.filePage=0;loadFiles(current)')
        wait("current.loadingFiles")
        fill("private", "加载中取消")
        click("private")
        wait('working && activeReview.phase.includes("加载")')
        click("stop")
        wait('!working && $("private").value==="加载中取消"')
        assert len(calls) == 5
        fill("private", "测试流式")
        click("private")
        js("privateReview()")
        platform.files_ready.set()
        wait('working && $("drawer").textContent.includes("<b>第一段</b>")')
        assert len([url for url in platform.reads if "/files" in url]) == before + 1
        assert len(calls) == 6 and not calls[-1][1]["history"]
        assert js('$("drawer").scrollWidth===$("drawer").clientWidth'), js(
            '[$("drawer"),...$("drawer").querySelectorAll(".note,.text")].map(x=>[x.className,x.scrollWidth,x.clientWidth,'
            'getComputedStyle(x).wordBreak,getComputedStyle(x).overflowWrap])'
        )
        click("closeDrawer")
        click("chat")
        wait('$("drawer").textContent.includes("第一段")')
        js('$("drawer").scrollTop=0')
        finish.set()
        wait('!working && document.querySelector(".source")')
        assert js('$("drawer").scrollTop===0 && $("drawer").scrollWidth===$("drawer").clientWidth')
        click("chatFile:0")
        wait('$("drawer").hidden && document.querySelector(".located")')
        fill("private", "模拟余额不足")
        click("private")
        wait('!working && $("drawer").textContent.includes("余额") && $("private").value==="模拟余额不足"')
        assert len(calls) == 7 and len(calls[-1][1]["history"]) == 2
        assert not js("!!current.chat.at(-1).turn")
        assert len(platform.writes) == 4
        print(
            "通过 DriFox 账号、GitHub 设备授权和取消、独立退出、访客切换、会话模型、自选模型、追问、分批确认与取消、左右栏、文件树、行评论、刷新恢复、GitHub 和 GitLab 提交审查、矮窗口聊天、流式预览、加载中发送与取消、定位文件、错误恢复和停止。"
        )
    finally:
        page.shutdown()
        page.close()
        page.deleteLater()
        app.sendPostedEvents(None, QEvent.DeferredDelete)
        QTest.qWait(400)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        run(tmp, Path(sys.argv[1]).resolve())
