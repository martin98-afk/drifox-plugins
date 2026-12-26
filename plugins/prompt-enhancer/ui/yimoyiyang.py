# -*- coding: utf-8 -*-
"""亿模亿样（ArenaGalleri）题库接入。

数据拼接口径（与 plugins/yimoyiyang/ui/data.py 完全一致）：
- 公开 API：``https://api.arenaofbias.icu/api/catalog``（约 1.5MB gzip）；
- 作品官网直达：``https://gallery.arenaofbias.icu/#/{qid}``
  （注意官网路由是 ``#/{id}``，id 本身包含前缀 ``q-``，不能再拼一个 ``q-``——源码核对过 data.py: ``siteUrl = SITE_BASE + '#/' + qid``）。

读取策略：
1. 先看本插件数据目录缓存（24h 内新鲜则不联网；超过则用 net.http 后台拉并校验 catalogDigest）；
2. 本地如果已经装了 ``yimoyiyang`` 插件并已下载过 ``catalog.json.gz``，作为秒开兜底优先只读（永不修改它的文件）。
所有 IO 都在后台 Python 线程跑完再回主线程发信号，GUI 线程绝不阻塞网络。
"""
from __future__ import annotations

import gzip
import json
import os
import time
from typing import Any, Dict, List, Optional

from PyQt5.QtCore import QObject, pyqtSignal

CATALOG_API = "https://api.arenaofbias.icu/api/catalog"
SITE_BASE = "https://gallery.arenaofbias.icu/"
CACHE_FILE_NAME = "yimoyiyang_catalog_cache.json"
CACHE_TTL_SECONDS = 24 * 3600


def site_question_url(qid: str) -> str:
    qid = str(qid or "").strip().lstrip("#/")
    return f"{SITE_BASE}#/{qid}" if qid else SITE_BASE


def detect_local_gzip_caches() -> List[str]:
    """只在当前宿主授权的数据目录查找共享题库，避免跨用户配置读取。"""
    from . import capability

    root = capability("storage.data_dir")
    return [os.path.join(root, sub, "yimoyiyang", "catalog.json.gz") for sub in ("plugin_data", "cache")] if root else []


def normalize_catalog(raw: Dict[str, Any]) -> Dict[str, Any]:
    questions = []
    for q in (raw or {}).get("questions") or []:
        if not isinstance(q, dict):
            continue
        qid = str(q.get("id") or "").strip()
        title = str(q.get("title") or "").strip()
        prompt = str(q.get("prompt") or "").strip()
        if not qid or not prompt:
            continue
        variants = []
        for v in q.get("promptVariants") or []:
            if isinstance(v, dict) and v.get("prompt"):
                variants.append({"label": str(v.get("label") or v.get("id") or "变体"), "prompt": str(v["prompt"]).strip()})
        questions.append({
            "id": qid,
            "title": title or qid,
            "summaries": str(q.get("summary") or "").strip(),
            "category": str(q.get("category") or "").strip() or "其他",
            "domains": [str(d) for d in (q.get("domains") or []) if d][:4],
            "tags": [str(t) for t in (q.get("tags") or []) if t][:6],
            "prompt": prompt,
            "prompt_clean": prompt,
            "url": site_question_url(qid),
            "variants": variants,
            "date": str(q.get("date") or "")[:10],
        })
    return {
        "catalogDigest": str((raw or {}).get("catalogDigest") or ""),
        "fetched_at": time.time(),
        "question_count": len(questions),
        "questions": questions,
    }


class QuestionSource(QObject):
    """题库供给器（主线程安全；异步拉取走信号 e2 result_ready(bool)）。"""

    result_ready = pyqtSignal(bool, str)  # ok, message

    def __init__(self, data_dir: str = "", caps: Any = None, parent: Optional[QObject] = None):
        super().__init__(parent)
        self._caps = caps
        self._data_dir = data_dir or self._default_data_dir()
        self._norm: Optional[Dict[str, Any]] = None
        self._fetching = False

    @staticmethod
    def _default_data_dir() -> str:
        from . import data_dir

        return data_dir()

    def cache_path(self) -> str:
        return os.path.join(self._data_dir, CACHE_FILE_NAME)

    def open_url(self, url: str) -> bool:
        fn = self._caps("ui.url.open") if callable(self._caps) else (self._caps or {}).get("ui.url.open")
        if not callable(fn) or not fn(url):
            raise RuntimeError("未能打开网页，请检查链接及插件权限")
        return True

    def _read_json_cache(self) -> Optional[Dict[str, Any]]:
        p = self.cache_path()
        if not self._data_dir or not os.path.isfile(p):
            return None
        try:
            with open(p, "r", encoding="utf-8") as f:
                obj = json.load(f)
            if isinstance(obj, dict) and obj.get("questions"):
                return obj
        except Exception:
            pass
        return None

    def _write_json_cache(self, norm: Dict[str, Any]) -> None:
        if not self._data_dir:
            return
        try:
            os.makedirs(self._data_dir, exist_ok=True)
            tmp = self.cache_path() + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(norm, f, ensure_ascii=False)
            os.replace(tmp, self.cache_path())
        except Exception:
            pass

    def _read_gz_cache(self, path: str) -> Optional[Dict[str, Any]]:
        try:
            with gzip.open(path, "rt", encoding="utf-8") as f:
                raw = json.load(f)
            norm = normalize_catalog(raw)
            return norm if norm["question_count"] > 0 else None
        except Exception:
            return None

    @property
    def loading(self) -> bool:
        return self._fetching

    def ensure_loaded(self, force_refresh: bool = False) -> None:
        """只在用户打开题库时加载，包含磁盘读取的整个过程都放到后台。"""
        if self._fetching:
            return
        if not force_refresh and self._norm and self._fresh(self._norm):
            self.result_ready.emit(True, f"已加载 {self.count()} 道原题")
            return
        self._fetching = True
        submit = self._caps("task.background") if callable(self._caps) else (self._caps or {}).get("task.background")
        try:
            if not callable(submit):
                raise RuntimeError("未获得后台任务权限")
            submit(lambda task: self._load(force_refresh, task), name="加载工坊原题")
        except (RuntimeError, PermissionError) as exc:
            self._fetching = False
            self.result_ready.emit(False, str(exc))

    @staticmethod
    def _fresh(cache: Dict[str, Any]) -> bool:
        try:
            return time.time() - float(cache.get("fetched_at") or 0) < CACHE_TTL_SECONDS
        except (TypeError, ValueError):
            return False

    def _load(self, force_refresh: bool, task) -> None:
        if not force_refresh:
            cached = self._read_json_cache()
            if cached and self._fresh(cached):
                self._norm = cached
                self._fetching = False
                self.result_ready.emit(True, f"已加载 {self.count()} 道原题")
                return
            fallback = cached or self._norm
            if not fallback:
                for path in detect_local_gzip_caches():
                    if os.path.isfile(path):
                        fallback = self._read_gz_cache(path)
                        if fallback:
                            break
            if fallback:
                self._norm = fallback
                self.result_ready.emit(True, "已显示本地题库，正在刷新…")
        if task.cancelled():
            self._fetching = False
            return
        self._do_fetch(force_refresh, task)

    def _do_fetch(self, force_refresh: bool, task) -> None:
        msg = ""
        ok = False
        try:
            raw_text = self._http_get(CATALOG_API)
            if task.cancelled():
                return
            if not raw_text:
                msg = "题库服务器未返回数据（或网络不可达）"
            else:
                raw = json.loads(raw_text)
                cached = self._read_json_cache()
                pure_digest = str((raw or {}).get("catalogDigest") or "")
                if cached is not None and not force_refresh and pure_digest and cached.get("catalogDigest") == pure_digest:
                    cached["fetched_at"] = time.time()
                    self._write_json_cache(cached)
                    self._norm = cached
                    ok = True
                    msg = f"题库里内容已是最新（{cached['question_count']} 题）"
                else:
                    norm = normalize_catalog(raw)
                    if norm["question_count"] > 0:
                        self._write_json_cache(norm)
                        self._norm = norm
                        ok = True
                        msg = f"已从亿模亿样同步 {norm['question_count']} 道原题"
                    else:
                        msg = "题库为空或返回格式异常"
        except Exception as e:
            msg = f"题库拉取失败：{type(e).__name__}: {e}"
        finally:
            self._fetching = False
        # 跨线程 emit 交给 Qt AutoConnection 自动入队到主线程消费，不阻塞后台
        self.result_ready.emit(ok, msg)

    def _http_get(self, url: str) -> str:
        fn = self._caps("net.http") if callable(self._caps) else (self._caps or {}).get("net.http")
        if not callable(fn):
            raise RuntimeError("未获得题库联网权限")
        res = fn(url, method="GET", timeout=45.0)
        if not res.get("ok") or res.get("truncated") or res.get("status", 200) != 200:
            raise RuntimeError("题库暂不可用，请稍后刷新")
        return str(res.get("text") or "")

    def search(
        self,
        query: str = "",
        category: str = "",
        limit: int = 100,
        sort_by_hot_text_order: bool = True,
    ) -> List[Dict[str, Any]]:
        items = (self._norm or {}).get("questions") or []
        q = (query or "").strip().lower()
        q_tokens = [t for t in q.split() if t]
        out = []
        for it in items:
            if category and it.get("category") != category:
                continue
            if q_tokens:
                hay = " ".join([it.get("title", ""), it.get("category", ""), " ".join(it.get("domains") or []), " ".join(it.get("tags") or []), it.get("prompt", "")]).lower()
                if not all(tok in hay for tok in q_tokens):
                    continue
            out.append(it)
            if len(out) >= limit:
                break
        return out

    def count(self) -> int:
        return int((self._norm or {}).get("question_count") or 0)

    def categories(self) -> List[str]:
        seen: List[str] = []
        for it in (self._norm or {}).get("questions") or []:
            c = it.get("category") or ""
            if c and c not in seen:
                seen.append(c)
        return seen
