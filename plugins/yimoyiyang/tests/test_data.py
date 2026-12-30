# -*- coding: utf-8 -*-
"""亿模亿样数据层单测（纯 Python，不依赖宿主）。"""

import importlib.util
import sys
from pathlib import Path

_PLUGIN = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("ymyy_data", _PLUGIN / "ui" / "data.py")
data = importlib.util.module_from_spec(_spec)
sys.modules["ymyy_data"] = data
_spec.loader.exec_module(data)


def _catalog():
    return {
        "domains": ["建筑", "文学艺术", "产品与品牌"],
        "domainGroups": [
            {"title": "空间与产品", "domains": ["建筑", "产品与品牌"]},
            {"title": "人文与社会", "domains": ["文学艺术"]},
        ],
        "questions": [
            {
                "id": "q-arch",
                "title": "体素中国古典建筑群",
                "summary": "用 Three.js 做体素古建",
                "prompt": "请用 Three.js 创建体素中国古典建筑群",
                "promptVariants": [
                    {"id": "long", "label": "长提示词", "prompt": "长提示词全文 Three.js"},
                    {"id": "short", "label": "短提示词", "prompt": "短提示词全文"},
                ],
                "category": "建模",
                "domains": ["建筑"],
                "tags": ["Three.js", "体素"],
                "date": "2026-09-25",
                "acceptsUploads": True,
                "references": [
                    {"name": "a.jpg", "src": "media/pack-references/arch/a.jpg", "caption": "正面"},
                ],
            },
            {
                "id": "q-story",
                "title": "小红帽 · 全新故事",
                "summary": "以经典童话人物为基础",
                "prompt": "写一个全新的小红帽故事",
                "category": "文学",
                "domains": ["文学艺术"],
                "tags": ["故事"],
                "date": "2026-09-30",
            },
        ],
        "works": [
            {
                "task": "q-arch", "id": "w1", "title": "中式建筑群", "summary": "山门与主殿",
                "model": "grok-4.6", "modelName": "Grok 4.6", "vendor": "xAI", "effort": "High",
                "tool": "Codex", "provider": "official", "status": "verified",
                "addedAt": "2026-10-02T08:00:00Z", "promptVariant": "long",
                "captures": {"first": "media/w1/first.jpg", "mobile": "media/w1/mobile.jpg"},
                "previewCapture": "media/w1/preview.jpg", "cover": None,
                "scene": "https://w.arenaofbias.icu/v/tok1/",
                "previewModel": "media/w1/preview.sbox",
                "author": {"role": "user", "name": "张三"},
            },
            {
                "task": "q-arch", "id": "w2", "title": "体素古寺", "summary": "",
                "model": "opus-5.5", "modelName": "Claude Opus 5.5", "vendor": "Anthropic",
                "effort": "High", "tool": "Claude Code", "provider": "unofficial",
                "status": "verified", "addedAt": "2026-10-01T08:00:00Z",
                "captures": {"first": "media/w2/first.jpg"},
                "scene": "https://w.arenaofbias.icu/v/tok2/",
            },
            {
                "task": "q-story", "id": "w3", "title": "新的小红帽", "summary": "",
                "model": "qwen4", "modelName": "Qwen4 Max", "vendor": "Alibaba",
                "effort": "Max", "tool": "", "provider": "official", "status": "verified",
                "addedAt": "2026-09-30T08:00:00Z",
                "captures": {},
            },
        ],
    }


def test_media_url():
    assert data.media_url("media/w1/first.jpg") == "https://media.arenaofbias.icu/media/w1/first.jpg"
    assert data.media_url("/media/x.jpg") == "https://media.arenaofbias.icu/media/x.jpg"
    assert data.media_url("media/pack-references/a.jpg") == "https://api.arenaofbias.icu/media/pack-references/a.jpg"
    assert data.media_url("https://x/y.jpg") == "https://x/y.jpg"
    assert data.media_url("") == ""


def test_summary_and_categories():
    idx = data.CatalogIndex(_catalog())
    summary = idx.summary()
    assert summary["stats"] == {"questions": 2, "works": 3, "models": 3}
    assert summary["categories"] == [
        {"name": "建模", "count": 1},
        {"name": "文学", "count": 1},
    ]
    assert summary["domains"] == [
        {"name": "建筑", "count": 1},
        {"name": "文学艺术", "count": 1},
        {"name": "产品与品牌", "count": 0},
    ]
    assert summary["domainGroups"][0] == {"title": "空间与产品", "domains": ["建筑", "产品与品牌"]}


def test_questions_filter_and_search():
    idx = data.CatalogIndex(_catalog())
    rows = idx.questions()
    # 作品多的题排前面
    assert [r["id"] for r in rows] == ["q-arch", "q-story"]
    assert rows[0]["works"] == 2

    assert [r["id"] for r in idx.questions(category="文学")] == ["q-story"]
    assert [r["id"] for r in idx.questions(query="小红帽")] == ["q-story"]
    # 提示词正文也参与搜索
    assert [r["id"] for r in idx.questions(query="three.js")] == ["q-arch"]
    # 多词 AND
    assert idx.questions(query="体素 古建")[0]["id"] == "q-arch"
    assert idx.questions(query="不存在的词") == []
    # 领域过滤（可与分类叠加）
    assert [r["id"] for r in idx.questions(domain="建筑")] == ["q-arch"]
    assert [r["id"] for r in idx.questions(domain="文学艺术")] == ["q-story"]
    assert [r["id"] for r in idx.questions(category="建模", domain="建筑")] == ["q-arch"]
    assert idx.questions(category="文学", domain="建筑") == []
    assert idx.questions(domain="产品与品牌") == []


def test_question_detail():
    idx = data.CatalogIndex(_catalog())
    q = idx.question("q-arch")
    assert q["prompt"].startswith("请用 Three.js")
    assert [v["id"] for v in q["variants"]] == ["long", "short"]
    assert q["references"][0]["src"] == "https://api.arenaofbias.icu/media/pack-references/arch/a.jpg"
    assert q["siteUrl"] == "https://gallery.arenaofbias.icu/#/q-arch"
    assert idx.question("missing") is None


def test_submission_link_requires_explicit_permission():
    catalog = _catalog()
    idx = data.CatalogIndex(catalog)
    assert idx.question("q-arch")["submitUrl"] == "https://gallery.arenaofbias.icu/#/submit/q-arch"
    assert idx.question("q-story")["submitUrl"] == ""
    raw = catalog["questions"][0]
    for value in (False, "false", None):
        raw["acceptsUploads"] = value
        assert data.CatalogIndex(catalog).question("q-arch")["submitUrl"] == ""
    raw.update(id="q/a#b", acceptsUploads=True)
    assert data.CatalogIndex(catalog).question("q/a#b")["submitUrl"].endswith("#/submit/q%2Fa%23b")


def test_works_for_task_and_rows():
    idx = data.CatalogIndex(_catalog())
    works = idx.works_for("q-arch")
    assert [w["id"] for w in works] == ["w1", "w2"]
    assert works[0]["thumb"] == "https://media.arenaofbias.icu/media/w1/first.jpg"
    assert works[0]["variant"] == "long"
    assert works[0]["date"] == "2026-10-02"
    # 无截图时无 thumb
    assert idx.works_for("q-story")[0]["thumb"] == ""


def test_works_pagination_and_filters():
    idx = data.CatalogIndex(_catalog())
    res = idx.works()
    assert res["total"] == 3
    # 新收录在前
    assert [r["id"] for r in res["items"]] == ["w1", "w2", "w3"]

    page = idx.works(offset=1, limit=1)
    assert page["total"] == 3 and [r["id"] for r in page["items"]] == ["w2"]

    assert [r["id"] for r in idx.works(filter="official")["items"]] == ["w1", "w3"]
    assert [r["id"] for r in idx.works(filter="unofficial")["items"]] == ["w2"]
    assert [r["id"] for r in idx.works(query="claude")["items"]] == ["w2"]
    assert [r["id"] for r in idx.works(query="山门")["items"]] == ["w1"]
    # 题目标题也参与作品搜索（两道题目标题都含「体素」？否，这里按题目名匹配）
    assert [r["id"] for r in idx.works(query="中国古典")["items"]] == ["w1", "w2"]
    assert [r["id"] for r in idx.works(query="小红帽")["items"]] == ["w3"]


def test_work_detail():
    idx = data.CatalogIndex(_catalog())
    w = idx.work("q-arch", "w1")
    assert w["modelName"] == "Grok 4.6"
    assert w["author"] == "张三"
    assert w["scene"].startswith("https://w.arenaofbias.icu/v/")
    assert w["siteUrl"] == "https://gallery.arenaofbias.icu/#/q-arch/w1"
    assert w["has3d"] is True
    keys = [s["key"] for s in w["shots"]]
    assert keys[:3] == ["first", "mobile", "preview"]
    assert w["question"]["id"] == "q-arch"
    assert w["question"]["variants"][0]["id"] == "long"
    # 无 captures 的作品不会崩
    w3 = idx.work("q-story", "w3")
    assert w3["shots"] == []
    assert idx.work("q-arch", "missing") is None


def test_normalize_board():
    raw = {
        "by": "model",
        "domain": "产品与品牌",
        "filters": {"provider": "official"},
        "totals": {"votes": 64423, "voters": 2374, "entries": 571, "tasks": 303},
        "updatedAt": "2026-12-23T12:44:05.125Z",
        "minimumGames": 21,
        "rows": [
            {"rank": 1, "key": "a|max", "model": "a", "modelName": "A", "vendor": "OpenAI", "effort": "Max",
             "score": 1523, "interval": 80, "winRate": 0.81, "games": 440, "tasks": 81, "provisional": False},
            "跳过非对象",
        ],
        "unranked": [
            {"model": "m1", "modelName": "M1", "effort": "Max", "works": 2},
            "跳过非对象",
        ],
    }
    board = data.normalize_board(raw, "建模")
    assert board["category"] == "建模"
    assert len(board["rows"]) == 1
    row = board["rows"][0]
    assert row["modelName"] == "A" and row["score"] == 1523
    assert row["interval"] == 80 and row["model"] == "a"
    assert board["by"] == "model" and board["domain"] == "产品与品牌"
    assert board["filters"] == {"provider": "official"}
    assert board["unranked"] == [{"model": "m1", "modelName": "M1", "vendor": "", "effort": "Max", "works": 2}]
    assert board["totals"]["votes"] == 64423
    assert board["minimumGames"] == 21
    assert data.normalize_board({}, "")["rows"] == []
    assert data.normalize_board({}, "")["by"] == "config"


def test_normalize_activity():
    activity = data.normalize_activity({
        "arena": {"t1": {"works": 3, "entries": 2}, "bad": "x"},
        "featured": {"t1": {"cover": "w1", "models": {"m": "w1"}}},
        "reactions": {"counts": {"x": {"yes": 1}}},
    })
    assert activity == {
        "arena": {"t1": {"works": 3, "entries": 2}},
        "featured": {"t1": {"cover": "w1", "models": {"m": "w1"}}},
    }


def test_catalog_cache_roundtrip(tmp_path):
    text = '{"catalogDigest":"abc","questions":[{"id":"q1"}],"works":[]}'
    assert data.write_catalog_cache(tmp_path, text) is True
    cached = data.read_catalog_cache(tmp_path)
    assert cached and cached["catalogDigest"] == "abc"
    assert cached["questions"][0]["id"] == "q1"


def test_catalog_cache_bad_inputs(tmp_path):
    assert data.read_catalog_cache(tmp_path) is None          # 不存在
    assert data.read_catalog_cache(None) is None              # 无目录
    (tmp_path / data.CACHE_FILENAME).write_bytes(b"not gzip")
    assert data.read_catalog_cache(tmp_path) is None          # 损坏
    assert data.write_catalog_cache(None, "x") is False
    assert data.write_catalog_cache(tmp_path, "") is False


def test_favorites_roundtrip(tmp_path):
    assert data.load_favorites(tmp_path) == []          # 不存在
    assert data.load_favorites(None) == []
    assert data.save_favorites(tmp_path, ["q-arch", "q-story", "q-arch"]) is True
    assert data.load_favorites(tmp_path) == ["q-arch", "q-story"]  # 去重

    # 兼容裸数组 / 文件损坏
    (tmp_path / data.FAVORITES_FILENAME).write_text('["q-1"]', encoding="utf-8")
    assert data.load_favorites(tmp_path) == ["q-1"]
    (tmp_path / data.FAVORITES_FILENAME).write_text("{bad", encoding="utf-8")
    assert data.load_favorites(tmp_path) == []
    assert data.save_favorites(None, ["x"]) is False
