"""用真实 SDK、WebChannel 和 Servo 测试鼠标、输入、存储以及助手工具。"""

import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def run(work, shots):
    from PyQt5.QtCore import QPoint, Qt
    from PyQt5.QtTest import QTest
    from PyQt5.QtWidgets import QApplication
    from ui import register_ui, unload_ui
    from library import Library

    _app = QApplication([])
    slots = []
    register_ui({"ui.slots": lambda *a, **kw: slots.append(kw)})
    assert slots[0]["container"] == "full"
    store = Library(work)
    calls = []
    file = work / "作品.txt"
    file.write_text("随会话添加的成果", encoding="utf-8")
    history = {
        "list": lambda: [{"session_id": "one", "title": "聊天测试"}],
        "message_window": lambda *args, **kwargs: {
            "messages": [{"role": "tool", "artifacts": [{"path": str(file)}]}]
        },
    }
    from types import SimpleNamespace

    class Session:
        def turn(self, *, messages, tools, timeout):
            assert not tools and "查询资料" in messages[-1]["content"]
            return SimpleNamespace(text="下一步：整理调研结论")

        def cancel(self):
            pass

    cap = {
        "engine.session": lambda name, **kw: Session(),
        "storage.data_dir": lambda: work,
        "session.history": history,
        "input.write": lambda *a, **kw: calls.append(kw),
    }
    page = slots[0]["widget_class"](context={"capabilities": cap})
    page.resize(795, 872)
    page.show()
    view = page.view
    assert view, page.message.text()

    def js(s):
        replies = []
        view.page().runJavaScript(s, replies.append)
        for _ in range(160):
            QTest.qWait(15)
            if replies:
                return replies[0]
        raise AssertionError("页面无回应")

    def wait(s):
        for _ in range(85):
            if js("Boolean(" + s + ")"):
                return
            QTest.qWait(30)
        raise AssertionError((s, js("document.body.innerText.slice(-600)")))

    def click(selector):
        expr = "document.querySelector(" + json.dumps(selector) + ")"
        wait(expr)
        coord = js(
            "JSON.stringify((()=>{const r="
            + expr
            + ".getBoundingClientRect();return [r.left+r.width/2,r.top+r.height/2]})())"
        )
        x, y = json.loads(coord)
        assert 0 < x < page.width() and 0 < y < page.height(), (x, y, selector)
        QTest.mouseClick(
            view._view, Qt.LeftButton, Qt.NoModifier, QPoint(round(x), round(y))
        )
        QTest.qWait(120)

    def action(name):
        click('[data-a="' + name + '"]')

    def snap(name):
        if shots:
            QTest.qWait(180)
            page.grab().save(str(shots / (name + ".png")))

    def input_text(selector, text):
        wait("document.querySelector(" + json.dumps(selector) + ")")
        js(
            "(()=>{const n=document.querySelector("
            + json.dumps(selector)
            + ");n.value="
            + json.dumps(text)
            + ";n.dispatchEvent(new Event('input',{bubbles:true}));})()"
        )
        QTest.qWait(120)

    try:
        QTest.qWait(900)
        wait("document.querySelector('.examples')")
        assert js("document.querySelectorAll('.sample-card').length") == 3
        wait("document.querySelector('[data-a^=\"suggest:\"]')")
        assert not store.request("index")["items"]
        snap("empty")
        click(".recent-row")
        wait("document.querySelector('.modal')")
        action("cancel")
        action("switch")
        action("recommend")
        wait("!document.querySelector('.recent-row')")
        action("switch")
        action("recommend")
        wait("document.querySelector('.recent-row')")
        click(".recent-row")
        click('.modal [data-a^="take:"]')
        wait("document.querySelector('#body pre').textContent.includes('随会话添加')")
        assert store.request("search", query="随会话添加")[0]["source"] == "created"
        action("back")
        action("create")
        snap("create")
        action("new:space")
        input_text("#newName", "项目空间")
        action("nameSave")
        wait("document.querySelector('.space-heading')")
        snap("space")
        action("create")
        action("new:page")
        wait("document.querySelector('#docTitle')")
        input_text("#docTitle", "行动计划")
        click("[data-block]")
        wait("document.querySelector('#line')")
        QTest.keyClicks(view._view, "Plan")
        QTest.qWait(250)
        assert js("document.querySelector('#line').value") == "Plan"
        QTest.keyClick(view._view, Qt.Key_Return)
        QTest.qWait(180)
        input_text("#line", "/待办")
        wait("document.querySelector('#popup button')")
        QTest.keyClick(view._view, Qt.Key_Return)
        wait("document.querySelector('#line').value==='- [ ] '")
        input_text("#line", "@项目")
        wait("document.querySelector('#popup button')")
        click("#popup button")
        wait(
            "document.querySelector('#line').value.startsWith('[项目空间](drifox-space:')"
        )
        input_text("#line", "- [ ] 查询资料")
        QTest.qWait(500)
        rows = store.request("search", query="查询资料")
        assert len(rows) == 1 and rows[0]["title"] == "行动计划", rows
        key = rows[0]["id"]
        assert rows[0]["parent"]
        action("comments")
        input_text("#noteText", "完成后归档")
        action("comment")
        wait("document.querySelector('.note')")
        snap("page")
        action("sideClose")
        action("ask")
        wait("document.querySelector('#question')")
        input_text("#question", "下一步做什么？")
        action("submitQuestion")
        wait("document.querySelector('.turn')")
        snap("discussion")
        action("append:0")
        action("applyAnswer")
        wait("document.querySelector('#body').innerText.includes('整理调研结论')")
        action("ask")
        wait("document.querySelector('.turn')")
        action("schedule")
        input_text(".plan textarea", "整理当前计划")
        action("planSave")
        wait("document.querySelector('.writing').innerText.includes('管理自动更新')")
        action("schedule")
        snap("schedule")
        action("unschedule")
        wait("document.querySelector('.writing').innerText.includes('设置自动更新')")
        action("sideClose")
        action("tick:1")
        action("quote:" + key)
        wait("document.querySelector('.tick.done')")
        assert calls and "[x]" in calls[0]["context_text"], calls
        action("more:" + key)
        action("history:" + key)
        wait("document.querySelector('[data-a^=\"version:\"]')")
        snap("history")
        action("sideClose")
        action("back")
        wait("document.querySelector('.space-heading')")
        action("home")
        action("create")
        action("chats")
        action("pickChat:0")
        click(".pickFiles input")
        action("collect")
        wait("document.querySelector('.recent-row')")
        assert len(store.request("search", query="随会话添加")) == 2
        action("grid")
        wait("document.querySelector('.cards')")
        snap("grid")
        action("list")
        input_text("#find input", "行动")
        wait("document.querySelectorAll('.recent-row').length===1")
        action("more:" + key)
        action("trash:" + key)
        action("confirm")
        wait("document.querySelector('.empty')")
        action("filter")
        click('#popup [data-a="view:trash"]')
        action("more:" + key)
        action("restore:" + key)
        wait("document.querySelector('.empty')")
        action("back")
        action("clear")
        action("template:0")
        wait("document.querySelector('.task')")
        action("back")
        action("create")
        action("new:sheet")
        click("[data-cell='0,0']")
        QTest.keyClicks(view._view, "31")
        wait("document.querySelector('[data-cell=\"0,0\"]').value === '31'")
        action("back")
        wait("document.querySelector('.recent-row')")
        assert store.request("search", query="31")[0]["kind"] == "sheet"
        action("create")
        action("new:slides")
        action("addSlide")
        action("present")
        action("prev")
        action("cancel")
        action("back")
        action("create")
        action("new:canvas")
        wait("document.querySelector('canvas')")
        click("canvas")
        QTest.qWait(480)
        assert js("document.querySelector('#state').textContent") == "已保存"
        action("back")
        page.send("theme", dark=True)
        page.resize(400, 645)
        QTest.qWait(400)
        snap("narrow")
        assert js("document.querySelector('#scroll').scrollWidth<=innerWidth+1")
        page.resize(795, 872)
        QTest.qWait(450)
        snap("dark")
        spec = importlib.util.spec_from_file_location(
            "spaces_tools", ROOT / "tools" / "spaces.py"
        )
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        reg = {}

        class Registry:
            def register(self, name, schema, **kw):
                reg[name] = kw["impl"]

        module.register(Registry())
        ctx = {"capabilities": cap}
        result = reg["spaces_read"](ctx, action="read", id=key)
        assert result.success, result
        edit = reg["spaces_write"](
            ctx,
            action="edit",
            id=key,
            rev=result.data["rev"],
            find="查询资料",
            body="检索项目",
        )
        assert edit.success, edit
        page.on_card_revealed({"id": key})
        wait(
            "document.querySelector('.task') && document.querySelector('.task').innerText.includes('检索项目')"
        )
        assert not reg["spaces_read"](ctx, action="trash", id=key).success
        print(
            "通过：整页、推荐、模板、空间、编辑、评论、历史、聊天、收集、筛选、回收、表格、演示、画布、窄屏、工具联动"
        )
    except Exception:
        snap("failure")
        print(js("document.body.innerText.slice(-800)"))
        raise
    finally:
        unload_ui({})
        assert page._stopped and page.view is None
        page.close()
        QTest.qWait(200)


if __name__ == "__main__":
    host = Path(sys.argv[1]).resolve()
    sys.path[:0] = [str(host), str(ROOT)]
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    os.environ.update(DRIFOX_NO_CODEBUDDY_REFRESH="1", DRIFOX_SERVO_SWEEP="0")
    with tempfile.TemporaryDirectory() as folder:
        os.environ["DRIFOX_DATA_DIR"] = folder
        from drifox_zero import configure

        configure(host)
        run(Path(folder), Path(sys.argv[2]) if len(sys.argv) > 2 else None)
