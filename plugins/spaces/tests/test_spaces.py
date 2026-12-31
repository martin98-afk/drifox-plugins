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


def test_official_link_scope():
    for url in (
        lib.HOME,
        lib.HOME + "/",
        lib.HOME + "/example#part",
        lib.HOME + "?template=example",
    ):
        assert lib.space_url(url) == url
    for value in (
        None,
        "",
        "http://chatgpt.com/space",
        "https://example.org/space",
        "https://chatgpt.com/auth/login",
        "https://chatgpt.com/space-other",
        lib.HOME + "/%2e%2e/auth/login",
        lib.HOME + "/../chat",
        "file:///tmp/page",
    ):
        assert not lib.space_url(value)
