"""独立测试本机资料空间的事务、历史和跨实例分享。"""

import importlib.util
import io
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import zipfile

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    "spaces_test_library", ROOT / "library.py"
)
lib = importlib.util.module_from_spec(spec)
spec.loader.exec_module(lib)


@pytest.fixture()
def store(tmp_path):
    return lib.Library(tmp_path)


def new(store, **data):
    return store.request("create", **data)["id"]


def test_storage_capability():
    with pytest.raises(PermissionError):
        lib.Library(None)


def test_persistence_search_and_view(store, tmp_path):
    key = new(store, title="Sprint 会议", body="项目资料\n本周跟进")
    assert store.request("open", id=key)["views"] == 1
    assert store.request("read", id=key)["views"] == 1
    store.request("prefs", values={"layout": "grid", "dismiss": True})
    other = lib.Library(tmp_path)
    assert other.request("search", query="sPrInt 项目 跟进")[0]["id"] == key
    assert not other.request("search", query="其他")
    assert other.request("index")["prefs"] == {"layout": "grid", "dismiss": True}
    assert not lib.Library(tmp_path / "second").request("index")["items"]


@pytest.mark.parametrize("kind", sorted(lib.EDITABLE))
def test_revisions_and_recovery(store, kind):
    key = new(store, kind=kind, title="原版", body="正文")
    r = store.request("edit", id=key, rev=1, title="编辑", body="新版", symbol="💡")
    assert r["rev"] == 2
    assert store.request("edit", id=key, rev=2, body="新版")["rev"] == 2
    with pytest.raises(ValueError, match="更新"):
        store.request("edit", id=key, rev=1, body="覆盖")
    assert store.request("version", id=key, version=1)["body"] == "正文"
    assert store.request("revert", id=key, rev=2, version=1)["title"] == "原版"
    assert store.request("read", id=key)["body"] == "正文"
    assert [v["rev"] for v in store.request("history", id=key)] == [2, 1]


def test_two_writers(store):
    key = new(store)

    def save(text):
        try:
            return store.request("edit", id=key, rev=1, body=text)["body"]
        except ValueError:
            return None

    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(save, ["窗口", "助手"]))
    assert results.count(None) == 1
    assert store.request("read", id=key)["body"] in results


def test_nesting_and_bulk_move_are_atomic(store):
    home = new(store, kind="space")
    folder = new(store, kind="folder", parent=home)
    parent = new(store, parent=folder)
    child = new(store, parent=parent)
    outside = new(store)
    with pytest.raises(ValueError):
        store.request("move", ids=[outside, folder], parent=child)
    assert store.request("read", id=outside)["parent"] == ""
    with pytest.raises(ValueError):
        new(store, kind="space", parent=home)
    store.request("move", ids=[parent, child], parent=outside)
    assert store.request("read", id=parent)["parent"] == outside
    assert store.request("read", id=child)["parent"] == parent
    with pytest.raises(ValueError):
        store.request("move", id=outside, parent=outside)


def test_trash_batches_and_expiry(store, tmp_path, monkeypatch):
    folder = new(store, kind="folder")
    a, b = [new(store, parent=folder) for _ in range(2)]
    store.request("trash", id=b)
    store.request("trash", ids=[folder, a])
    assert len(store.request("index")["items"]) == 2
    with pytest.raises(ValueError):
        store.request("read", id=a)
    store.request("restore", id=folder)
    assert store.request("read", id=folder)["children"] == [a]
    store.request("trash", id=folder)
    store.request("purge", id=folder)
    store.request("restore", id=b)
    assert store.request("read", id=b)["parent"] == ""
    store.request("trash", id=b)
    future = lib.now() + 31 * 86400000
    monkeypatch.setattr(lib, "now", lambda: future)
    assert not lib.Library(tmp_path).request("index")["items"]


def test_comments_replies_and_resolve(store):
    key = new(store)
    root = store.request(
        "comment", id=key, text="请复查", quote="标题", author="DriFox"
    )[0]
    assert store.request("notifications")[0]["text"] == "请复查"
    notes = store.request("comment", id=key, text="完成", thread=root["id"])
    assert notes[1]["thread"] == root["id"]
    store.request("resolve", id=key, thread=root["id"], value=True)
    assert not store.request("notifications")
    with pytest.raises(ValueError):
        store.request("comment", id=new(store), text="错页", thread=root["id"])
    assert not store.request("remove_comment", id=key, thread=root["id"])


def test_share_and_duplicate_remap(store, tmp_path):
    key = new(store, kind="space", title="项目")
    child = new(store, parent=key, title="资料", body="旧草稿")
    binary = store.request("import", parent=child, title="附件.zip", data=b"zip\x00")
    store.request("edit", id=child, rev=1, body="[附件](drifox-space:" + binary + ")")
    store.request("comment", id=child, text="有附件")
    imported = lib.Library(tmp_path / "other")
    bundle = store.request("bundle", id=key)
    with zipfile.ZipFile(io.BytesIO(bundle)) as z:
        assert "旧草稿" not in z.read("items.json").decode()
    fresh = imported.request("import", data=bundle, title="导出.dfspace")
    clone = store.request("duplicate", id=key)
    for db, parent in [(imported, fresh), (store, clone)]:
        row = db.request("read", id=db.request("read", id=parent)["children"][0])
        assert row["id"] != child
        attachment = row["children"][0]
        assert attachment != binary and attachment in row["body"]
        assert db.request("binary", id=attachment) == b"zip\x00"
        assert not db.request("history", id=row["id"])
        if db == imported:
            assert row["source"] == "shared"
            assert row["comments"][0]["text"] == "有附件"


def test_invalid_share_rollback(store):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr(
            "items.json",
            json.dumps(
                [
                    dict(id="a", kind="page", body="ok"),
                    dict(id="b", kind="page", body="", parent="absent"),
                ]
            ),
        )
    with pytest.raises((KeyError, ValueError)):
        store.request("import", title="坏包.dfspace", data=buf.getvalue())
    assert not store.request("index")["items"]


def test_pin_sort_favorite(store):
    a, b = new(store), new(store)
    store.request("pin", ids=[a, b], value=True)
    store.request("order", ids=[b, a])
    store.request("favorite", id=a, value=True)
    assert store.request("read", id=a)["pinned"] == 2
    assert store.request("read", id=a)["favorite"]
    assert store.request("read", id=b)["pinned"] == 1


def test_files_are_snapshots(store):
    key = store.request("import", title="资料.txt", data="文本".encode())
    assert store.request("search", query="文本")[0]["id"] == key
    assert store.request("read", id=key)["source"] == "uploaded"
    with pytest.raises(ValueError):
        new(store, parent=key)
    with pytest.raises(ValueError):
        store.request("edit", id=key, body="修改", rev=1)
    assert store.request("binary", id=key) == "文本".encode()


def test_size_and_type(store, monkeypatch):
    monkeypatch.setattr(lib, "MAX_FILE", 10)
    with pytest.raises(ValueError):
        store.request("import", title="大文件", data=b"0" * 11)
    with pytest.raises(ValueError):
        new(store, kind="file")
    with pytest.raises(ValueError):
        new(store, kind="unknown")


def test_html_export_is_standalone():
    spec = importlib.util.spec_from_file_location(
        "spaces_publish", ROOT / "ui" / "publish.py"
    )
    publish = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(publish)
    slides = publish.document(
        {
            "kind": "slides",
            "title": "摄影",
            "body": "## Luma Studio\nSelected works\n---\n## 第二页",
        }
    ).decode()
    assert "data:image/jpeg;base64," in slides
    assert 'href="#page2"' in slides
    assert "第二页" in slides
    site = publish.document(
        {
            "kind": "site",
            "title": "<title>",
            "body": "# 个人主页\n<script>test</script>",
        }
    ).decode()
    assert "<h1>个人主页</h1>" in site
    assert "<script>" not in site


def test_import_makes_generated_image_filterable(store):
    key = store.request("import", title="成果.png", data=b"abc", generated=True)
    data = store.request("read", id=key)
    assert data["kind"] == "image" and data["source"] == "created"


def test_no_remote_view():
    """独立工作区禁止页面请求外部应用或跳到远端。"""
    html = (ROOT / "web/index.html").read_text()
    assert "default-src 'none'" in html and "frame-src 'none'" in html
    for folder in ("web", "ui", "tools"):
        for file in (ROOT / folder).glob("*"):
            if file.suffix in {".py", ".html", ".js", ".css"}:
                value = file.read_text()
                assert all(
                    expr not in value
                    for expr in (
                        "chatgpt.com",
                        "WKWebView",
                        ".setUrl(",
                        "QDesktopServices",
                    )
                )


def assistant_module():
    spec = importlib.util.spec_from_file_location(
        "spaces_assistant", ROOT / "ui" / "assistant.py"
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_discussion_local_and_persistent(store):
    from threading import Event
    from types import SimpleNamespace

    module = assistant_module()
    book = module.Notebook(store)
    key = new(store, body="发版时检查测试")
    other = new(store, body="另一个页面")

    class Session:
        def turn(self, *, messages, tools, timeout):
            assert not tools and "发版时检查测试" in str(messages)
            assert "另一个页面" not in str(messages)
            return SimpleNamespace(text="先跑单元测试")

    result = book.ask(Session(), key, "如何检查？", "检查测试", Event())
    assert result == module.Notebook(store).state(key)
    assert result["turns"][0]["reply"] == "先跑单元测试"
    assert not book.state(other)["turns"]
    assert store.request("read", id=key)["rev"] == 1
    book.clear(key)
    assert not book.state(key)["turns"]


def test_schedule_concurrency_and_revisions(store):
    mod = assistant_module()
    key = new(store, body="之前")
    book = mod.Notebook(store)
    book.set_plan(key, "day", "09:00", "整理本页")
    with store.connect() as db:
        db.execute("UPDATE routines SET due=0")
    with ThreadPoolExecutor(2) as pool:
        plans = list(pool.map(lambda _: book.claim(), range(2)))
    assert plans.count(None) == 1
    plan = next(p for p in plans if p)
    assert book.finish(plan, body="定时更新")
    assert not book.finish(plan, body="重复更新")
    assert store.request("read", id=key)["body"] == "定时更新"
    assert store.request("version", id=key, version=1)["body"] == "之前"
    plan = book.claim(key)
    store.request("edit", id=key, rev=2, body="手动更新")
    assert not book.finish(plan, body="迟到的结果")
    assert store.request("read", id=key)["body"] == "手动更新"
    assert "未覆盖" in book.state(key)["plan"]["status"]


def test_schedule_cancel_or_delete(store):
    mod = assistant_module()
    key = new(store, body="未修改")
    book = mod.Notebook(store)
    book.set_plan(key, "hour", "10:30", "整理")
    plan = book.claim(key)
    book.set_plan(key, "", "", "")
    assert not book.finish(plan, body="不能保存")
    book.set_plan(key, "day", "14:00", "整理")
    plan = book.claim(key)
    store.request("trash", id=key)
    assert not book.finish(plan, body="不能保存")
    assert not book.claim(key)
    store.request("restore", id=key)
    assert book.state(key)["plan"] is None
    assert not book.finish(plan, body="不能保存")
    store.request("trash", id=key)
    store.request("purge", id=key)
    with store.connect() as db:
        assert db.execute("SELECT COUNT(*) FROM routines").fetchone()[0] == 0


def test_schedule_clock():
    from datetime import datetime

    mod = assistant_module()
    friday = datetime(2026, 1, 2, 18, 0)

    def next_time(period, at):
        return datetime.fromtimestamp(
            mod.next_due(period, at, friday.timestamp() * 1000) / 1000
        )

    for value in ("16:98", "25:01", "oops", "14:00:24"):
        with pytest.raises(ValueError, match="24 小时"):
            next_time("day", value)
    assert next_time("weekdays", "09:00") == datetime(2026, 1, 5, 9, 0)
    assert next_time("4", "17:00") == datetime(2026, 1, 9, 17, 0)
    assert next_time("hour", "09:30") == datetime(2026, 1, 2, 18, 30)


def test_failed_model_leaves_document_untouched(store):
    from threading import Event
    from types import SimpleNamespace

    mod = assistant_module()
    key = new(store, body="保留")
    book = mod.Notebook(store)
    book.set_plan(key, "hour", "09:00", "更新")
    plan = book.claim(key)
    with pytest.raises(ValueError):
        book.execute(
            SimpleNamespace(turn=lambda **kw: SimpleNamespace(error="模型不可用")),
            plan,
            Event(),
        )
    assert store.request("read", id=key)["body"] == "保留"
    assert "有效内容" in book.state(key)["plan"]["status"]
