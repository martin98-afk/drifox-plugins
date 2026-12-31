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
from urllib.parse import urlencode, urlparse

from loguru import logger
from PyQt5.QtCore import pyqtSignal
from PyQt5.QtWidgets import QApplication

from . import data
from .references import download_references
from .webui import WebUIPage

PLUGIN_NAME = "yimoyiyang"

# 同一次进程内跨页面实例共享的目录（热重载会重建模块，届时走磁盘缓存）
_SHARED: dict = {"index": None, "digest": "", "activity": None}

_BOARD_FIELDS = ("task", "category", "domain", "by", "provider")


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
        self._ui_state: dict = {}
        self._activity: dict | None = None
        self._activity_loading = False
        self._reference_pending: tuple[str, str, dict] | None = None
        super().__init__(parent)
        self._fetched.connect(self._on_fetched)

    # ── 能力 / 网络 ───────────────────────────────────────

    def _ui_context(self) -> dict:
        provider = self.context.get("context_provider")
        return provider() if callable(provider) else self.context

    def _cap(self, name: str, context: dict | None = None):
        context = self.context if context is None else context
        caps = context.get("capabilities")
        if caps is not None:
            return caps.get(name)
        if callable(self.context.get("context_provider")):
            return None  # 工作台没有当前宿主时，不回退到其他聊天窗口
        try:
            from drifox_zero.sdk import caps_for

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

    def hideEvent(self, event):  # noqa: N802 - Qt 回调
        # WebView 的可见性不一定映射为 document.hidden，保留期内先落到页面实例。
        self.emit("workbench", False)
        super().hideEvent(event)

    def showEvent(self, event):  # noqa: N802 - Qt 回调
        super().showEvent(event)
        self.emit("workbench", True)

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

    @staticmethod
    def _board_params(category: str = "", domain: str = "", task: str = "",
                      by: str = "config", provider: str = "") -> dict:
        return {
            "task": str(task or "").strip(),
            "category": str(category or "").strip(),
            "domain": str(domain or "").strip(),
            "by": "model" if str(by or "").strip() == "model" else "config",
            "provider": str(provider or "").strip(),
        }

    @classmethod
    def _board_key(cls, params: dict) -> str:
        return "&".join(f"{k}={params[k]}" for k in _BOARD_FIELDS if params.get(k)) or "by=config"

    @staticmethod
    def _board_url(params: dict) -> str:
        query = {k: params[k] for k in _BOARD_FIELDS if params.get(k)}
        query.setdefault("by", "config")
        return data.API_BOARD_URL + "?" + urlencode(query)

    def _start_board_fetch(self, params: dict) -> None:
        key = self._board_key(params)
        self._board_loading.add(key)
        threading.Thread(
            target=self._fetch_board_worker, args=(key, dict(params)), daemon=True,
            name="ymyy-board",
        ).start()

    def _fetch_board_worker(self, key: str, params: dict) -> None:
        label = params.get("task") or params.get("domain") or params.get("category") or "总榜"
        try:
            raw = self._http_json(self._board_url(params))
            board = data.normalize_board(raw, params.get("category") or "")
            self._fetched.emit("board", {"ok": True, "key": key, "params": params, "board": board})
        except Exception as e:  # noqa: BLE001
            logger.warning(f"[{PLUGIN_NAME}] 榜单抓取失败（{label}）: {e}")
            self._fetched.emit("board", {
                "ok": False, "key": key, "params": params, "error": str(e) or "榜单抓取失败",
            })

    def _start_activity_fetch(self) -> None:
        self._activity_loading = True
        threading.Thread(
            target=self._fetch_activity_worker, daemon=True, name="ymyy-activity",
        ).start()

    def _fetch_activity_worker(self) -> None:
        try:
            raw = self._http_json(data.API_ACTIVITY_URL)
            self._fetched.emit("activity", {"ok": True, **data.normalize_activity(raw)})
        except Exception as e:  # noqa: BLE001
            logger.warning(f"[{PLUGIN_NAME}] 盲评/代表作统计抓取失败: {e}")
            self._fetched.emit("activity", {"ok": False, "error": str(e) or "统计抓取失败"})

    def _on_fetched(self, kind: str, payload: dict) -> None:
        """工作线程完成信号（队列到主线程执行）。"""
        if kind == "references":
            self._finish_reference_write(payload)
            return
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
            params = payload.get("params") if isinstance(payload.get("params"), dict) else {}
            key = str(payload.get("key") or self._board_key(params))
            self._board_loading.discard(key)
            if payload.get("ok"):
                self._boards[key] = payload["board"]
            else:
                self._boards[key] = {"error": str(payload.get("error") or "榜单抓取失败")}
            self.emit("board", {"key": key, "params": params, **self._boards[key]})
            return
        if kind == "activity":
            self._activity_loading = False
            if payload.get("ok"):
                self._activity = {
                    "arena": payload.get("arena") or {},
                    "featured": payload.get("featured") or {},
                }
                _SHARED["activity"] = self._activity
                self.emit("activity", {"ok": True, **self._activity})
            else:
                self.emit("activity", {"ok": False, "error": str(payload.get("error") or "统计抓取失败")})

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
            "ui": dict(self._ui_state),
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

    def rpc_ui_state(self, state: dict | None = None) -> dict:
        """读取/保存界面位置（页签、题面、搜索词、筛选、分页、滚动锚点）。

        view 隐藏 8 秒后被销毁重建，boot 时靠这份存档回到离开前的界面。
        """
        if isinstance(state, dict):
            self._ui_state = dict(state)
        return {"ui": dict(self._ui_state)}

    def rpc_reload(self) -> dict:
        if not self._fetching:
            self._boards = {}
            self._board_loading.clear()
            self._activity = None
            self._activity_loading = False
            _SHARED["activity"] = None
            self._start_catalog_fetch()
        return self._state_payload()

    def rpc_questions(self, query: str = "", category: str = "", domain: str = "",
                      favorites_only: bool = False) -> dict:
        rows = self._need_index().questions(query=query, category=category, domain=domain)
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

    def rpc_board(self, category: str = "", domain: str = "", task: str = "",
                  by: str = "config", provider: str = "") -> dict:
        params = self._board_params(category=category, domain=domain, task=task, by=by, provider=provider)
        key = self._board_key(params)
        board = self._boards.get(key)
        if board is not None:
            return {"key": key, "params": params, **board}
        if key in self._board_loading:
            return {"key": key, "params": params, "pending": True}
        self._start_board_fetch(params)
        return {"key": key, "params": params, "pending": True}

    def rpc_activity(self) -> dict:
        """盲评池规模与代表作统计（只读）；未缓存时后台抓一次，完了推 activity 事件。"""
        if self._activity is None and _SHARED["activity"] is not None:
            self._activity = _SHARED["activity"]
        if self._activity is not None:
            return {"ok": True, **self._activity}
        if not self._activity_loading:
            self._start_activity_fetch()
        return {"pending": True}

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
        writer = self._cap("input.write", self._ui_context())
        if writer is None:
            raise RuntimeError("无法写入输入框（input.write 能力不可用）")
        try:
            writer(prompt)
        except Exception as e:  # noqa: BLE001
            raise RuntimeError(f"写入输入框失败: {e}") from e
        return {"ok": True, "chars": len(prompt)}

    def _draft_snapshot(self, context: dict) -> dict:
        read = self._cap("input.read", context)
        scope = read(with_scope=True) if callable(read) else None
        if not scope or not scope.get("available") or not scope.get("window_id"):
            raise RuntimeError("当前会话草稿不可用")
        return scope

    def rpc_use_prompt_with_references(self, task: str = "", variant: str = "", request: str = "") -> dict:
        if self._reference_pending is not None:
            raise RuntimeError("正在准备另一组参考图，请稍候")
        prompt = self._prompt_text(task, variant)
        if not prompt.strip():
            raise RuntimeError("这道题没有提示词")
        question = self._need_index().question(task)
        urls = [ref["src"] for ref in question["references"]]
        if not urls:
            return self.rpc_use_prompt(task, variant)
        context = self._ui_context()
        if not callable(self._cap("input.attach", context)):
            raise RuntimeError("当前宿主不支持草稿附件，请更新 DriFox 或仅写入提示词")
        scope = self._draft_snapshot(context)
        http = self._cap("net.http", context)
        cache_dir = self._cache_dir()
        if not callable(http) or cache_dir is None:
            raise RuntimeError("参考图下载或缓存能力不可用")

        def worker():
            try:
                paths = download_references(http, urls, cache_dir / "references")
                result = {"paths": paths}
            except Exception as exc:  # noqa: BLE001 - 回传 UI，不写入不完整的题面
                result = {"error": str(exc) or "参考图准备失败"}
            try:
                self._fetched.emit("references", result)
            except RuntimeError:
                pass  # 页面已被宿主卸载

        self._reference_pending = (request, prompt, scope)
        try:
            threading.Thread(target=worker, daemon=True, name="ymyy-references").start()
        except Exception:
            self._reference_pending = None
            raise
        return {"pending": True}

    def _finish_reference_write(self, payload: dict) -> None:
        pending, self._reference_pending = self._reference_pending, None
        if pending is None:
            return
        request, prompt, original = pending
        result = {"request": request}
        try:
            if payload.get("error"):
                raise RuntimeError(payload["error"])
            context = self._ui_context()
            if self._draft_snapshot(context) != original:
                raise RuntimeError("会话或草稿已变化，未写入提示词和参考图")
            attach = self._cap("input.attach", context)
            write = self._cap("input.write", context)
            if not callable(attach) or not callable(write):
                raise RuntimeError("草稿写入能力不可用")
            paths = payload["paths"]
            added = attach(paths, expected_session_id=original["session_id"] or "")
            try:
                write(prompt, preserve_mentions=True)
            except Exception as exc:  # noqa: BLE001 - 附件与文本是两个宿主操作
                raise RuntimeError(f"参考图已在草稿中，但提示词写入失败: {exc}") from exc
            result.update(ok=True, chars=len(prompt), references=len(paths), added=len(added))
        except Exception as exc:  # noqa: BLE001 - 结果只在发起页提示
            result["error"] = str(exc) or "写入失败"
        self.emit("reference-write", result)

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
        opener = self._cap("browser.open", self._ui_context())
        if callable(opener):
            try:
                if opener(target):
                    return {"ok": True}
            except Exception as e:  # noqa: BLE001 - 能力不可用时保留系统回退
                logger.warning(f"[{PLUGIN_NAME}] 网页打开能力调用失败: {e}")
        try:
            opened = webbrowser.open(target)
        except Exception as e:  # noqa: BLE001
            raise RuntimeError(f"打开浏览器失败: {e}") from e
        if not opened:
            raise RuntimeError("系统浏览器未能打开链接")
        return {"ok": True}
