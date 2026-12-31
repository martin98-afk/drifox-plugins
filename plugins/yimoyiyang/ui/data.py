# -*- coding: utf-8 -*-
"""亿模亿样数据层：目录（题库 / 作品）与榜单的归一化、检索。

纯 Python，不依赖 PyQt / 宿主模块，方便单测。数据来源：
- 目录：https://api.arenaofbias.icu/api/catalog
- 榜单：https://api.arenaofbias.icu/api/leaderboard
"""

from __future__ import annotations

import gzip
import json
import os
import re
from collections import Counter
from pathlib import Path
from typing import Any
from urllib.parse import quote

API_BASE = "https://api.arenaofbias.icu/api/"
API_CATALOG_URL = API_BASE + "catalog"
API_BOARD_URL = API_BASE + "leaderboard"
API_ACTIVITY_URL = API_BASE + "activity"
API_HOST = "https://api.arenaofbias.icu/"
MEDIA_HOST = "https://media.arenaofbias.icu/"
SITE_BASE = "https://gallery.arenaofbias.icu/"

_PROTECTED_MEDIA = ("media/references/", "media/pack-references/")
_DATE_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})")
CACHE_FILENAME = "catalog.json.gz"
FAVORITES_FILENAME = "favorites.json"


def _s(value: Any) -> str:
    return "" if value is None else str(value).strip()


def media_url(value: Any) -> str:
    """相对 media 路径 → 可直连地址（公共媒体走 CDN，参考资料留在 API 主机）。"""
    path = _s(value)
    if not path:
        return ""
    if path.startswith(("http://", "https://")):
        return path
    path = path.lstrip("/")
    if path.startswith(_PROTECTED_MEDIA):
        return API_HOST + path
    return MEDIA_HOST + path


def _date_only(value: Any) -> str:
    m = _DATE_RE.match(_s(value))
    return m.group(1) if m else _s(value)[:10]


def _variants(question: dict) -> list[dict]:
    out: list[dict] = []
    seen: set[str] = set()
    for item in question.get("promptVariants") or []:
        if not isinstance(item, dict):
            continue
        prompt = _s(item.get("prompt"))
        vid = _s(item.get("id"))
        if not prompt or not vid or vid in seen:
            continue
        seen.add(vid)
        out.append({"id": vid, "label": _s(item.get("label")) or vid, "prompt": prompt})
    return out


def _references(question: dict) -> list[dict]:
    out: list[dict] = []
    for item in question.get("references") or []:
        if not isinstance(item, dict):
            continue
        src = media_url(item.get("src"))
        if not src:
            continue
        out.append({
            "name": _s(item.get("name")),
            "src": src,
            "caption": _s(item.get("caption")),
            "width": item.get("width") or 0,
            "height": item.get("height") or 0,
        })
    return out


class CatalogIndex:
    """目录索引：题目行、作品行、按题目/关键词检索。"""

    def __init__(self, catalog: dict):
        raw_questions = [q for q in (catalog.get("questions") or []) if isinstance(q, dict) and q.get("id")]
        raw_works = [w for w in (catalog.get("works") or []) if isinstance(w, dict) and w.get("id")]
        self._questions_raw: dict[str, dict] = {str(q["id"]): q for q in raw_questions}
        self._domains = [str(d) for d in (catalog.get("domains") or []) if d]
        self._domain_groups = [
            {"title": _s(g.get("title")), "domains": [str(d) for d in (g.get("domains") or []) if d]}
            for g in (catalog.get("domainGroups") or [])
            if isinstance(g, dict)
        ]
        self._counts = Counter(_s(w.get("task")) for w in raw_works)
        self._q_prompt: dict[str, str] = {
            str(q["id"]): _s(q.get("prompt")) + "\n" + "\n".join(v["prompt"] for v in _variants(q))
            for q in raw_questions
        }

        self._q_rows: list[dict] = []
        self._q_row_by_id: dict[str, dict] = {}
        for q in raw_questions:
            row = self._question_row(q)
            self._q_rows.append(row)
            self._q_row_by_id[row["id"]] = row
        # 默认排序：作品最多的题排前面（探索价值高），同数量按日期
        self._q_rows.sort(key=lambda r: (-int(r.get("works") or 0), r.get("date") or ""))

        self._works_by_task: dict[str, list[dict]] = {}
        self._work_index: dict[tuple[str, str], dict] = {}
        for w in raw_works:
            task = _s(w.get("task"))
            wid = str(w["id"])
            self._works_by_task.setdefault(task, []).append(w)
            self._work_index[(task, wid)] = w

        self._all_rows: list[dict] = []
        for w in raw_works:
            self._all_rows.append(self._work_row(w))
        # 作品列表默认：新收录在前
        self._all_rows.sort(key=lambda r: r.get("date") or "", reverse=True)

    # ── 题目 ──────────────────────────────────────────────

    def _question_row(self, q: dict) -> dict:
        qid = str(q.get("id"))
        return {
            "id": qid,
            "title": _s(q.get("title")) or qid,
            "summary": _s(q.get("summary")),
            "category": _s(q.get("category")),
            "domains": [str(d) for d in (q.get("domains") or []) if d],
            "tags": [str(t) for t in (q.get("tags") or []) if t],
            "date": _date_only(q.get("date")),
            "works": int(self._counts.get(qid, 0)),
        }

    def summary(self) -> dict:
        categories = Counter(r["category"] for r in self._q_rows if r["category"])
        domains = Counter(d for r in self._q_rows for d in r["domains"])
        models = {r["modelName"] for r in self._all_rows if r["modelName"]}
        domain_rows = [{"name": name, "count": domains.get(name, 0)} for name in self._domains]
        if not domain_rows:
            domain_rows = [{"name": name, "count": count} for name, count in domains.most_common()]
        return {
            "stats": {
                "questions": len(self._q_rows),
                "works": len(self._all_rows),
                "models": len(models),
            },
            "categories": [{"name": name, "count": count} for name, count in categories.most_common()],
            "domains": domain_rows,
            "domainGroups": [dict(g) for g in self._domain_groups],
        }

    def _question_matches(self, row: dict, query: str) -> bool:
        hay = " ".join([
            row["title"], row["summary"], row["category"],
            " ".join(row["domains"]), " ".join(row["tags"]),
            self._q_prompt.get(row["id"], ""),
        ]).lower()
        return all(part in hay for part in query.split())

    def questions(self, query: str = "", category: str = "", domain: str = "") -> list[dict]:
        needle = _s(query).lower()
        cat = _s(category)
        dom = _s(domain)
        out: list[dict] = []
        for row in self._q_rows:
            if cat and row["category"] != cat:
                continue
            if dom and dom not in row["domains"]:
                continue
            if needle and not self._question_matches(row, needle):
                continue
            out.append(dict(row))
        return out

    def question(self, task: str) -> dict | None:
        qid = _s(task)
        raw = self._questions_raw.get(qid)
        if raw is None:
            return None
        row = self._q_row_by_id.get(qid) or self._question_row(raw)
        return {
            **row,
            "prompt": _s(raw.get("prompt")),
            "variants": _variants(raw),
            "references": _references(raw),
            "referenceCredit": _s(raw.get("referenceCredit")),
            "templates": list(raw.get("templates") or []),
            "acceptsUploads": raw.get("acceptsUploads") is True,
            "submitUrl": (
                f"{SITE_BASE}#/submit/{quote(qid, safe='')}" if raw.get("acceptsUploads") is True else ""
            ),
            "siteUrl": f"{SITE_BASE}#/{qid}",
        }

    # ── 作品 ──────────────────────────────────────────────

    def _work_row(self, w: dict, task_title: str | None = None) -> dict:
        task = _s(w.get("task"))
        if task_title is None:
            task_title = _s((self._questions_raw.get(task) or {}).get("title"))
        captures = w.get("captures") if isinstance(w.get("captures"), dict) else {}
        thumb = (
            captures.get("first") or captures.get("mobile")
            or w.get("previewPoster") or w.get("previewCapture") or w.get("cover") or ""
        )
        return {
            "id": str(w.get("id") or ""),
            "task": task,
            "taskTitle": task_title,
            "title": _s(w.get("title")),
            "summary": _s(w.get("summary")),
            "model": _s(w.get("model")),
            "modelName": _s(w.get("modelName")) or _s(w.get("model")),
            "vendor": _s(w.get("vendor")),
            "effort": _s(w.get("effort")),
            "tool": _s(w.get("tool")) or _s(w.get("harnessName")),
            "variant": _s(w.get("promptVariant")),
            "date": _date_only(w.get("addedAt")),
            "thumb": media_url(thumb),
            "status": _s(w.get("status")),
            "provider": _s(w.get("provider")),
        }

    def works_for(self, task: str) -> list[dict]:
        tid = _s(task)
        title = _s((self._questions_raw.get(tid) or {}).get("title"))
        return [self._work_row(w, title) for w in self._works_by_task.get(tid, [])]

    @staticmethod
    def _work_matches(row: dict, parts: list[str]) -> bool:
        hay = " ".join([
            row["modelName"], row["model"], row["vendor"], row["title"], row["summary"],
            row["taskTitle"], row["tool"], row["effort"],
        ]).lower()
        return all(p in hay for p in parts)

    def works(self, query: str = "", filter: str = "", offset: int = 0, limit: int = 60) -> dict:
        needle = _s(query).lower()
        flt = _s(filter)
        items = self._all_rows
        if flt == "official":
            items = [r for r in items if r["provider"] == "official"]
        elif flt == "unofficial":
            items = [r for r in items if r["provider"] != "official"]
        if needle:
            parts = needle.split()
            items = [r for r in items if self._work_matches(r, parts)]
        total = len(items)
        try:
            start = max(0, int(offset))
        except (TypeError, ValueError):
            start = 0
        try:
            size = max(1, min(int(limit), 200))
        except (TypeError, ValueError):
            size = 60
        page = items[start:start + size]
        return {"items": [dict(r) for r in page], "total": total, "offset": start, "limit": size}

    def work(self, task: str, work_id: str) -> dict | None:
        tid = _s(task)
        wid = _s(work_id)
        raw = self._work_index.get((tid, wid))
        if raw is None:
            return None
        base = self._work_row(raw)
        question = self.question(tid) or {}
        shots: list[dict] = []
        seen: set[str] = set()

        def add_shot(key: str, label: str, src: Any) -> None:
            url = media_url(src)
            if url and url not in seen:
                seen.add(url)
                shots.append({"key": key, "label": label, "src": url})

        captures = raw.get("captures") if isinstance(raw.get("captures"), dict) else {}
        add_shot("first", "首屏", captures.get("first"))
        add_shot("mobile", "移动端", captures.get("mobile"))
        add_shot("preview", "模型预览", raw.get("previewCapture"))
        add_shot("poster", "海报", raw.get("previewPoster"))
        add_shot("cover", "封面", raw.get("cover"))

        author = raw.get("author") if isinstance(raw.get("author"), dict) else {}
        return {
            **base,
            "shots": shots,
            "scene": _s(raw.get("scene")),
            "note": _s(raw.get("note")),
            "generationMode": _s(raw.get("generationMode")),
            "humanIntervention": _s(raw.get("humanIntervention")),
            "harnessName": _s(raw.get("harnessName")),
            "author": _s(author.get("name")),
            "has3d": bool(raw.get("previewModel")),
            "siteUrl": f"{SITE_BASE}#/{tid}/{wid}",
            "question": {
                "id": question.get("id") or tid,
                "title": question.get("title") or base.get("taskTitle") or "",
                "prompt": question.get("prompt") or "",
                "variants": question.get("variants") or [],
                "references": question.get("references") or [],
            },
        }


def normalize_board(data: dict, category: str = "") -> dict:
    """排行榜接口 → 前端用的精简行。"""
    rows: list[dict] = []
    for item in data.get("rows") or []:
        if not isinstance(item, dict):
            continue
        rows.append({
            "rank": item.get("rank"),
            "key": _s(item.get("key")),
            "model": _s(item.get("model")),
            "modelName": _s(item.get("modelName")) or _s(item.get("model")),
            "vendor": _s(item.get("vendor")),
            "effort": _s(item.get("effort")),
            "score": item.get("score"),
            "interval": item.get("interval"),
            "winRate": item.get("winRate"),
            "games": item.get("games") or 0,
            "wins": item.get("wins") or 0,
            "draws": item.get("draws") or 0,
            "losses": item.get("losses") or 0,
            "tasks": item.get("tasks") or 0,
            "works": item.get("works") or 0,
            "provisional": bool(item.get("provisional")),
        })
    unranked: list[dict] = []
    for item in data.get("unranked") or []:
        if not isinstance(item, dict):
            continue
        unranked.append({
            "model": _s(item.get("model")),
            "modelName": _s(item.get("modelName")) or _s(item.get("model")),
            "vendor": _s(item.get("vendor")),
            "effort": _s(item.get("effort")),
            "works": item.get("works") or 0,
        })
    totals = data.get("totals") if isinstance(data.get("totals"), dict) else {}
    filters = data.get("filters") if isinstance(data.get("filters"), dict) else None
    return {
        "category": _s(category),
        "domain": _s(data.get("domain")),
        "task": _s(data.get("task")),
        "by": _s(data.get("by")) or "config",
        "filters": filters,
        "rows": rows,
        "unranked": unranked,
        "totals": {
            "votes": totals.get("votes") or 0,
            "voters": totals.get("voters") or 0,
            "entries": totals.get("entries") or 0,
            "tasks": totals.get("tasks") or 0,
        },
        "updatedAt": _s(data.get("updatedAt")),
        "minimumGames": data.get("minimumGames") or 0,
    }


def normalize_activity(data: dict) -> dict:
    """activity 接口 → 只用到的两块：盲评池规模与代表作（裁剪掉 reactions 大表）。"""
    arena: dict[str, dict] = {}
    for key, val in (data.get("arena") or {}).items():
        if isinstance(val, dict):
            arena[str(key)] = {
                "works": int(val.get("works") or 0),
                "entries": int(val.get("entries") or 0),
            }
    featured: dict[str, dict] = {}
    for key, val in (data.get("featured") or {}).items():
        if not isinstance(val, dict):
            continue
        models = {str(k): str(v) for k, v in (val.get("models") or {}).items() if k and v}
        featured[str(key)] = {"cover": _s(val.get("cover")), "models": models}
    return {"arena": arena, "featured": featured}


# ── 本地缓存（原始目录 JSON 的 gzip 存盘，下次打开秒开） ────────────


def read_catalog_cache(directory: str | Path | None) -> dict | None:
    """读本地目录缓存；不存在 / 损坏 / 为空都返回 None。"""
    if not directory:
        return None
    path = Path(directory) / CACHE_FILENAME
    try:
        if not path.is_file():
            return None
        raw = json.loads(gzip.decompress(path.read_bytes()).decode("utf-8"))
        if not isinstance(raw, dict) or not raw.get("questions"):
            return None
        return raw
    except Exception:  # noqa: BLE001 - 损坏的缓存直接当没有
        return None


def write_catalog_cache(directory: str | Path | None, text: str) -> bool:
    """把目录 JSON 文本压缩写入磁盘（先写临时文件再原子替换）。"""
    if not directory or not text:
        return False
    try:
        folder = Path(directory)
        folder.mkdir(parents=True, exist_ok=True)
        tmp = folder / (CACHE_FILENAME + ".tmp")
        tmp.write_bytes(gzip.compress(text.encode("utf-8"), compresslevel=5))
        os.replace(tmp, folder / CACHE_FILENAME)
        return True
    except Exception:  # noqa: BLE001 - 写缓存失败不影响主流程
        return False


# ── 收藏（题目 id 列表，持久化到 plugin_data/<name>/favorites.json） ──


def load_favorites(directory: str | Path | None) -> list[str]:
    """读收藏列表；不存在 / 损坏返回空列表。"""
    if not directory:
        return []
    path = Path(directory) / FAVORITES_FILENAME
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001 - 损坏的收藏文件按空处理
        return []
    if isinstance(raw, dict):
        raw = raw.get("items")
    if not isinstance(raw, list):
        return []
    out: list[str] = []
    for item in raw:
        tid = str(item or "").strip()
        if tid and tid not in out:
            out.append(tid)
    return out


def save_favorites(directory: str | Path | None, items: list[str]) -> bool:
    """写收藏列表（临时文件 + 原子替换）。"""
    if not directory:
        return False
    try:
        folder = Path(directory)
        folder.mkdir(parents=True, exist_ok=True)
        tmp = folder / (FAVORITES_FILENAME + ".tmp")
        payload = {"items": [str(x) for x in items]}
        tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, folder / FAVORITES_FILENAME)
        return True
    except Exception:  # noqa: BLE001
        return False
