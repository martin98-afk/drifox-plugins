# -*- coding: utf-8 -*-
"""亿模亿样工作台页：WebUIPage 壳 + 目录抓取 + RPC。

加载策略（目录 ~1.5MB gzip，首次下载要数秒）：
- 进程内共享 `_SHARED`：同一模块存活期间只建一份目录索引；
- 磁盘缓存 `plugin_data/yimoyiyang/catalog.json.gz`：下次启动先读缓存秒开，
  再在后台联网校验 `catalogDigest`，变了才重建并推送；
- 无缓存时联网抓取完成后写缓存。
"""

from __future__ import annotations

import json
import threading
import webbrowser
from pathlib import Path
from urllib.parse import urlparse

from loguru import logger
from PyQt5.QtCore import pyqtSignal
from PyQt5.QtWidgets import QApplication

from . import data
from .webui import WebUIPage

PLUGIN_NAME = "yimoyiyang"

# 同一次进程内跨页面实例共享的目录（热重载会重建模块，届时走磁盘缓存）
_SHARED: dict = {"index": None, "digest": ""}


class YimoyiyangPage(WebUIPage):
    """右侧工作台页：题库 / 作品 / 榜单 + 提示词复用。"""

    _fetched = pyqtSignal(str, object)

    def __init__(self, parent=None, context=None):
        self.context = context or {}
        self._status = "loading"
        self._error = ""
        self._index: data.CatalogIndex | None = None
        self._digest = ""
        self._rev = 0
        self._fetching = False
        self._boards: dict[str, dict] = {}
        self._board_loading: set[str] = set()
        self._favorites: list[str] | None = None
        super().__init__(parent)
        self._fetched.connect(self._on_fetched)

    # ── 能力 / 网络 ───────────────────────────────────────

    def _cap(self, name: str):
        caps = self.context.get("capabilities") if isinstance(self.context, dict) else None
        fn = caps.get(name) if isinstance(caps, dict) else None
        if fn is not None:
            return fn
        try:
            from app.plugins.sdk import caps_for

            return caps_for(name, plugin=PLUGIN_NAME, surface="ui")
        except Exception:  # noqa: BLE001 - 能力不可用时由调用方给出提示
            return None

    def _http_text(self, url: str) -> str:
        http = self._cap("net.http")
        if http is None:
            raise RuntimeError("网络能力不可用（未声明 net.http）")
        res = http(url, timeout=45.0)
        if not isinstance(res, dict) or not res.get("ok"):
            raise RuntimeError(str((res or {}).get("error") or "网络请求失败"))
        if int(res.get("status") or 0) != 200:
            raise RuntimeError(f"接口返回 HTTP {res.get('status')}")
        return str(res.get("text") or "")

    def _http_json(self, url: str) -> dict:
        try:
            return json.loads(self._http_text(url))
        except ValueError as e:
            raise RuntimeError(f"接口数据不是有效 JSON: {e}") from e

    def _cache_dir(self) -> Path | None:
        """<app_data>/plugin_data/yimoyiyang/；能力不可用时为 None（不落盘）。"""
        root = self._cap("storage.data_dir")
        if not root:
            return None
        try:
            return Path(str(root)) / "plugin_data" / PLUGIN_NAME
        except Exception:  # noqa: BLE001
            return None

    # ── 生命周期 ──────────────────────────────────────────

    def build(self) -> None:
        """页面（重新）握手完成：同步当前状态，没数据则启动加载。"""
        if self._index is None and _SHARED["index"] is not None:
            self._index = _SHARED["index"]
            self._digest = str(_SHARED["digest"] or "")
            self._status = "ready"
            self._rev += 1
        self.emit("catalog", self._state_payload())
        if self._index is None and not self._fetching:
            self._start_catalog_fetch()

    def refresh_data(self) -> None:
        """工作台切页回调：没数据时补拉。"""
        if self._index is None and not self._fetching:
            self._start_catalog_fetch()

    # ── 目录抓取（后台线程） ──────────────────────────────

    def _start_catalog_fetch(self) -> None:
        self._fetching = True
        if self._index is None:
            self._status = "loading"
            self._error = ""
        threading.Thread(
            target=self._fetch_catalog_worker, daemon=True, name="ymyy-catalog"
        ).start()

    def _fetch_catalog_worker(self) -> None:
        digest_seen = self._digest
        # ① 本地缓存先秒开（页面还没有数据时）
        if self._index is None:
            cached = data.read_catalog_cache(self._cache_dir())
            if cached is not None:
                try:
                    index = data.CatalogIndex(cached)
                    digest_seen = str(cached.get("catalogDigest") or "")
                    self._fetched.emit("catalog", {
                        "ok": True, "index": index, "digest": digest_seen, "final": False,
                    })
                except Exception as e:  # noqa: BLE001 - 缓存内容损坏则走联网
                    logger.warning(f"[{PLUGIN_NAME}] 本地目录缓存不可用: {e}")
        # ② 联网刷新：digest 没变就不惊动前端
        try:
            text = self._http_text(data.API_CATALOG_URL)
            raw = json.loads(text)
            digest = str(raw.get("catalogDigest") or "")
            if digest and digest == digest_seen:
                self._fetched.emit("catalog", {"ok": True, "unchanged": True, "final": True})
                return
            index = data.CatalogIndex(raw)
            data.write_catalog_cache(self._cache_dir(), text)
            self._fetched.emit("catalog", {
                "ok": True, "index": index, "digest": digest, "final": True,
            })
        except Exception as e:  # noqa: BLE001 - 错误回传前端展示
            logger.warning(f"[{PLUGIN_NAME}] 目录抓取失败: {e}")
            if self._index is not None or digest_seen:
                # 已有缓存可用：静默保留旧数据
                self._fetched.emit("catalog", {
                    "ok": True, "unchanged": True, "error": str(e), "final": True,
                })
            else:
                self._fetched.emit("catalog", {
                    "ok": False, "error": str(e) or "目录抓取失败", "final": True,
                })

    def _start_board_fetch(self, category: str) -> None:
        self._board_loading.add(category)
        threading.Thread(
            target=self._fetch_board_worker, args=(category,), daemon=True,
            name="ymyy-board",
        ).start()

    def _fetch_board_worker(self, category: str) -> None:
        try:
            url = data.API_BOARD_URL
            if category:
                from urllib.parse import quote

                url += "?category=" + quote(category)
            raw = self._http_json(url)
            board = data.normalize_board(raw, category)
            self._fetched.emit("board", {"ok": True, "category": category, "board": board})
        except Exception as e:  # noqa: BLE001
            logger.warning(f"[{PLUGIN_NAME}] 榜单抓取失败（{category or '总榜'}）: {e}")
            self._fetched.emit("board", {
                "ok": False, "category": category, "error": str(e) or "榜单抓取失败",
            })

    def _on_fetched(self, kind: str, payload: dict) -> None:
        """工作线程完成信号（队列到主线程执行）。"""
        if kind == "catalog":
            if payload.get("index") is not None:
                self._index = payload["index"]
                self._digest = str(payload.get("digest") or "")
                self._status = "ready"
                self._error = ""
                self._rev += 1
                _SHARED["index"] = self._index
                _SHARED["digest"] = self._digest
            elif payload.get("unchanged"):
                if self._index is not None:
                    self._status = "ready"
            elif self._index is not None:
                self._status = "ready"  # 刷新失败但缓存可用：保持旧数据
            else:
                self._status = "error"
                self._error = str(payload.get("error") or "目录抓取失败")
            if payload.get("final"):
                self._fetching = False
            self.emit("catalog", self._state_payload())
            return
        if kind == "board":
            category = str(payload.get("category") or "")
            self._board_loading.discard(category)
            if payload.get("ok"):
                self._boards[category] = payload["board"]
            else:
                self._boards[category] = {"error": str(payload.get("error") or "榜单抓取失败")}
            self.emit("board", {"category": category, **self._boards[category]})

    # ── 状态 ──────────────────────────────────────────────

    def _fav_list(self) -> list[str]:
        if self._favorites is None:
            self._favorites = data.load_favorites(self._cache_dir())
        return self._favorites

    def _state_payload(self) -> dict:
        payload: dict = {
            "status": self._status,
            "error": self._error,
            "refreshing": self._fetching,
            "rev": self._rev,
            "favorites": list(self._fav_list()),
        }
        if self._index is not None:
            payload.update(self._index.summary())
        return payload

    def _need_index(self) -> data.CatalogIndex:
        if self._index is None:
            raise RuntimeError("题库尚未加载完成，请稍候或点刷新重试")
        return self._index

    # ── RPC：状态 / 目录 ─────────────────────────────────

    def rpc_state(self) -> dict:
        return self._state_payload()

    def rpc_reload(self) -> dict:
        if not self._fetching:
            self._boards = {}
            self._board_loading.clear()
            self._start_catalog_fetch()
        return self._state_payload()

    def rpc_questions(self, query: str = "", category: str = "", favorites_only: bool = False) -> dict:
        rows = self._need_index().questions(query=query, category=category)
        if favorites_only:
            fav = self._fav_list()
            rank = {tid: i for i, tid in enumerate(fav)}
            rows = [r for r in rows if r["id"] in rank]
            rows.sort(key=lambda r: rank.get(r["id"], 1 << 30))
        return {"items": rows, "total": len(rows)}

    def rpc_favorites(self) -> dict:
        return {"items": list(self._fav_list())}

    def rpc_toggle_favorite(self, task: str = "") -> dict:
        tid = str(task or "").strip()
        if not tid:
            raise RuntimeError("缺少题目 ID")
        favs = list(self._fav_list())
        if tid in favs:
            favs = [x for x in favs if x != tid]
            favorited = False
        else:
            favs = [tid] + favs
            favorited = True
        self._favorites = favs
        data.save_favorites(self._cache_dir(), favs)
        return {"task": tid, "favorited": favorited, "items": list(favs)}

    def rpc_question(self, task: str = "") -> dict:
        idx = self._need_index()
        question = idx.question(task)
        if question is None:
            raise RuntimeError("题目不存在")
        return {"question": question, "works": idx.works_for(task)}

    def rpc_works(self, query: str = "", filter: str = "", offset: int = 0, limit: int = 60) -> dict:
        return self._need_index().works(query=query, filter=filter, offset=offset, limit=limit)

    def rpc_work(self, task: str = "", id: str = "") -> dict:
        work = self._need_index().work(task, id)
        if work is None:
            raise RuntimeError("作品不存在")
        return work

    def rpc_board(self, category: str = "") -> dict:
        cat = str(category or "")
        board = self._boards.get(cat)
        if board is not None:
            return {"category": cat, **board}
        if cat in self._board_loading:
            return {"category": cat, "pending": True}
        self._start_board_fetch(cat)
        return {"category": cat, "pending": True}

    # ── RPC：提示词复用 ───────────────────────────────────

    def _prompt_text(self, task: str, variant: str = "") -> str:
        question = self._need_index().question(task)
        if question is None:
            raise RuntimeError("题目不存在")
        vid = str(variant or "")
        if vid:
            for item in question.get("variants") or []:
                if item.get("id") == vid and item.get("prompt"):
                    return str(item["prompt"])
        return str(question.get("prompt") or "")

    def rpc_use_prompt(self, task: str = "", variant: str = "") -> dict:
        prompt = self._prompt_text(task, variant)
        if not prompt.strip():
            raise RuntimeError("这道题没有提示词")
        writer = self._cap("input.write")
        if writer is None:
            raise RuntimeError("无法写入输入框（input.write 能力不可用）")
        try:
            writer(prompt)
        except Exception as e:  # noqa: BLE001
            raise RuntimeError(f"写入输入框失败: {e}") from e
        return {"ok": True, "chars": len(prompt)}

    def rpc_copy_prompt(self, task: str = "", variant: str = "") -> dict:
        prompt = self._prompt_text(task, variant)
        if not prompt.strip():
            raise RuntimeError("这道题没有提示词")
        clipboard = QApplication.clipboard()
        if clipboard is None:
            raise RuntimeError("剪贴板不可用")
        clipboard.setText(prompt)
        return {"ok": True, "chars": len(prompt)}

    # ── RPC：打开链接 ─────────────────────────────────────

    def rpc_open_url(self, url: str = "") -> dict:
        target = str(url or "").strip()
        parsed = urlparse(target)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            raise RuntimeError("只支持打开 http/https 链接")
        try:
            webbrowser.open(target)
        except Exception as e:  # noqa: BLE001
            raise RuntimeError(f"打开浏览器失败: {e}") from e
        return {"ok": True}
