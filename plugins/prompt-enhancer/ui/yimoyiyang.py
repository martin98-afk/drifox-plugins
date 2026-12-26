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
from typing import Any, Callable, Dict, List, Optional

from PyQt5.QtCore import QObject, pyqtSignal

CATALOG_API = "https://api.arenaofbias.icu/api/catalog"
SITE_BASE = "https://gallery.arenaofbias.icu/"
CACHE_FILE_NAME = "yimoyiyang_catalog_cache.json"
CACHE_TTL_SECONDS = 24 * 3600


def site_question_url(qid: str) -> str:
    qid = str(qid or "").strip().lstrip("#/")
    return f"{SITE_BASE}#/{qid}" if qid else SITE_BASE


def _app_data_dirs() -> List[str]:
    out: List[str] = []
    env = os.environ.get("DRIFOX_APP_DATA_DIR") or os.environ.get("DRIFOX_DATA_DIR")
    if env:
        out.append(env)
    try:
        from app.utils.app_paths import get_app_data_dir

        p = get_app_data_dir()
        out.append(str(p))
    except Exception:
        pass
    home = os.path.expanduser("~")
    out.append(os.path.join(home, ".drifox"))
    out.append(os.path.join(home, "Library", "Application Support", "Drifox", ".drifox"))
    if os.name == "nt" and os.environ.get("APPDATA"):
        out.append(os.path.join(os.environ["APPDATA"], "Drifox", ".drifox"))
    seen = set()
    uniq = []
    for x in out:
        fx = os.path.normpath(x)
        if fx not in seen:
            seen.add(fx)
            uniq.append(fx)
    return uniq


def detect_local_gzip_caches() -> List[str]:
    candidates: List[str] = []
    for root in _app_data_dirs():
        candidates.append(os.path.join(root, "plugin_data", "yimoyiyang", "catalog.json.gz"))
        candidates.append(os.path.join(root, "cache", "yimoyiyang", "catalog.json.gz"))
    return candidates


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
        self.hook_open_url: Optional[Callable[[str], None]] = None

    @staticmethod
    def _default_data_dir() -> str:
        try:
            from app.utils.app_paths import get_app_data_dir

            p = os.path.join(str(get_app_data_dir()), "plugin_data", "prompt-enhancer")
            os.makedirs(p, exist_ok=True)
            return p
        except Exception:
            p = os.path.join(os.path.expanduser("~"), ".drifox", "plugin_data", "prompt-enhancer")
            try:
                os.makedirs(p, exist_ok=True)
            except Exception:
                pass
            return p

    def cache_path(self) -> str:
        return os.path.join(self._data_dir, CACHE_FILE_NAME)

    def open_url(self, url: str) -> None:
        if self.hook_open_url is not None:
            try:
                self.hook_open_url(url)
                return
            except Exception:
                pass
        try:
            from PyQt5.QtGui import QDesktopServices
            from PyQt5.QtCore import QUrl

            QDesktopServices.openUrl(QUrl(url))
        except Exception:
            pass

    def _read_json_cache(self) -> Optional[Dict[str, Any]]:
        p = self.cache_path()
        if not os.path.isfile(p):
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

    def ensure_loaded(self, force_refresh: bool = False) -> None:
        """供 UI 调用（立即返回，不卡线程）。

        逻辑：
        - 内存里有且未强制刷新 → 直接命中回调；
        - 本地缓存新鲜（<24h）且未强制刷新 → 立即载入缓存返回，并标记免联网；
        - 强制刷新或无缓存 → 如果本地有 yimoyiyang 的目录缓存，优先秒载入减少白屏，同时后台走 net.http 拉最新覆盖。
        """
        if self._norm is not None and not force_refresh:
            self.result_ready.emit(True, f"本地内存 {self._norm['question_count']} 题")
            return
        cached = self._read_json_cache()
        now = time.time()
        fresh = cached is not None and (now - float(cached.get("fetched_at") or 0)) < CACHE_TTL_SECONDS
        if cached is not None and not force_refresh and fresh:
            self._norm = cached
            self.result_ready.emit(True, f"命中本插件缓存（{self._norm['question_count']} 题）")
            return

        # 保底立即用任何可用的本地缓存秒读（包括相邻插件 yimoyiyang 的已下载 gz）
        fallback = cached
        fallback_is_gz = False
        if fallback is None or force_refresh:
            for gz_path in detect_local_gzip_caches():
                if os.path.isfile(gz_path):
                    g = self._read_gz_cache(gz_path)
                    if g and (fallback is None or len(g["questions"]) > int(fallback.get("question_count") or 0)):
                        fallback = g
                        fallback_is_gz = True
        if fallback is not None and not force_refresh:
            self._norm = fallback
            source_line = "本地相邻插件缓存" if fallback_is_gz else "本插件旧缓存"
            self.result_ready.emit(True, f"已读{source_line}（{self._norm['question_count']} 题），正在刷新…")

        if self._fetching:
            return
        self._fetching = True
        self._start_fetch(force_refresh)

    def _start_fetch(self, force_refresh: bool) -> None:
        import threading

        thread = threading.Thread(target=self._do_fetch, args=(force_refresh,), daemon=True, name="pe-ymyy-fetch")
        thread.start()

    def _do_fetch(self, force_refresh: bool) -> None:
        msg = ""
        ok = False
        try:
            raw_text = self._http_get(CATALOG_API)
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
        import httpx

        fn = None
        if callable(self._caps):
            getter = self._caps
            fn = getter("net.http")
        elif self._caps is not None:
            try:
                fn = self._caps["net.http"]
            except Exception:
                fn = getattr(self._caps, "net_http", None)

        # 支持缓存路径：若通过 caps 调用 pymem 会返回明文字段
        if callable(fn):
            res = fn(url, method="GET", timeout=45.0)
            if isinstance(res, dict) and res.get("ok") and res.get("text"):
                return str(res["text"])
        # 降级：仅在能力池不可用且非事件主线程（此方法由后台线程调用）时直接用 httpx
        with httpx.Client(timeout=httpx.Timeout(45.0), follow_redirects=True) as client:
            resp = client.get(url)
            resp.raise_for_status()
            return resp.text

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
                hay = " ".join([it.get("title", ""), it.get("category", ""), " ".join(it.get("domains") or []), " ".join(it.get("tags") or []), it.get("prompt", "")[:800]]).lower()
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
