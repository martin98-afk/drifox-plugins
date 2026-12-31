"""单窗口的数据服务。按平台和修订版本隔离缓存，不把访问凭据交给 WebView。"""

from __future__ import annotations

import threading
from collections import OrderedDict

from . import pending, actions, api, pulls, snapshot, suggestions, native


class Service:
    def __init__(self, http, folder, keys, binary=""):
        self.folder = folder
        self.binary = binary
        self.clients = {k: api.Client(http, k, keys.get(k), api.cli(k)) for k in api.SERVICES}
        self.accounts = {}
        self.cache = OrderedDict()
        self.pending = set()
        self.lock = threading.Lock()
        self.closed = threading.Event()
        self.stop = threading.Event()
        self.own = None

    def close(self):
        self.closed.set()
        self.stop.set()

    def connect(self):
        self.own = api.origin(self.folder)
        errors = []
        for provider, client in self.clients.items():
            if client.token or client.program:
                try:
                    self.accounts[provider] = client.login()
                except Exception as exc:
                    errors.append(str(exc))
                    if client.program:
                        client.program = None
        return {
            "accounts": self.accounts,
            "project": {"repo": self.own.repo, "provider": self.own.provider} if self.own else None,
            "errors": errors,
        }

    def inbox(self, data):
        groups, errors = {}, []
        query = data.get("query", "").strip()
        for name, client in self.clients.items():
            if data.get("provider") and data["provider"] != name:
                continue
            if query and not data.get("provider") and not client.user:
                if name != (self.own.provider if self.own else "github"):
                    continue
            try:
                result = api.inbox(client, self.own, query, data.get("page", 1))
                for label, rows in result.items():
                    groups.setdefault(label, []).extend(rows)
            except Exception as exc:
                errors.append(str(exc))
        return {"groups": groups, "errors": errors}

    def detail(self, client, ref):
        item = pulls.detail(client, ref)
        local = None
        if (
            ref.github
            and item["files"] > 3000
            and self.own
            and self.own.github
            and self.own.repo.casefold() == ref.repo.casefold()
        ):
            local = snapshot.index(self.folder, item)
        item["local"] = bool(local)
        if local:
            item["paths"] = [x["name"] for x in local[2]]
            item["timeline"] = snapshot.timeline(local, item)

        key = (ref.url, item["head"], item.get("base"))
        with self.lock:
            files = self.cache[key][1] if key in self.cache else {}
            self.cache[key] = (item, files, local, {})
            self.cache.move_to_end(key)
            while len(self.cache) > 5:
                self.cache.popitem(last=False)
        return item

    def perform(self, method, data, update):
        if self.closed.is_set():
            raise ValueError("已关闭审查页")
        if method == "connect":
            return self.connect()
        if method == "inbox":
            return self.inbox(data)
        ref = api.parse(data.get("url", ""))
        client = self.clients[ref.provider]
        if method == "detail":
            return self.detail(client, ref)
        key = (ref.url, data.get("head"), data.get("base"))
        with self.lock:
            revision = self.cache.get(key)
        if not revision:
            raise ValueError("此版本已失效，请刷新后重试。")
        item, files, local, known = revision
        page = max(1, int(data.get("page", 1)))
        if method == "checks":
            return pulls.checks(client, ref, item)
        if method == "activity":
            result = pulls.activity(client, ref, page)
            entries = {}
            for row in result["rows"]:
                row["changes"] = suggestions.collect(row, item)
                entries.update((s["key"], s) for s in row["changes"])
            with self.lock:
                if page == 1:
                    known.clear()
                known.update(entries)
            return result
        if method == "pending":
            return pending.read(client, ref, item)
        if method == "preview":
            return suggestions.process(client, ref, item, known.copy(), data)
        if method == "source":
            name = data["path"]
            if name not in files:
                raise ValueError("请先加载文件。")
            return suggestions.load_file(client, item, name, preview=True)
        if method == "commits":
            return pulls.commits(client, ref, page)
        if method == "labels":
            return [x["name"] for x in client.call(ref.project + "/labels", per_page=100)]
        if method == "files":
            result = snapshot.read_files(local, page) if local else pulls.files(client, ref, item, page)
            if local and self.closed.is_set():
                raise ValueError("已关闭审查页")
            with self.lock:
                for file in result["files"]:
                    files[file["name"]] = file
            return result
        if method == "publish":
            with self.lock:
                if ref.url in self.pending:
                    raise ValueError("请等待上次操作完成。")
                self.pending.add(ref.url)
            try:
                if data["action"] in ("sendRemote", "dropRemote"):
                    return pending.submit(client, ref, item, data)
                if data["action"] == "apply":
                    return suggestions.process(client, ref, item, known.copy(), data, True)
                for draft in [data] if data.get("action") == "line" else data.get("drafts", []):
                    if draft["path"] not in files:
                        self.perform("files", {**data, "page": draft.get("page", 1)}, update)
                return actions.publish(client, ref, item, files, data)
            finally:
                with self.lock:
                    self.pending.discard(ref.url)
        if method == "private":
            if data.get("all"):
                if local:
                    update("正在读取本地差异…")
                    patch = snapshot.git(local[0], *local[1], "--").decode("utf-8", "replace")
                    return snapshot.private_review(
                        item,
                        [{"name": "完整 Git 差异", "patch": patch}],
                        data["prompt"],
                        self.stop,
                        update,
                        self.binary,
                        full=True,
                    )
                selected = []
                while True:
                    if self.stop.is_set():
                        raise native.Cancelled
                    update(f"正在加载第 {page} 页差异…")
                    chunk = pulls.files(client, ref, item, page)
                    selected.extend(file for file in chunk["files"] if file["patch"])
                    if not chunk["more"]:
                        break
                    page += 1
                return snapshot.private_review(item, selected, data["prompt"], self.stop, update, self.binary)
            selected = [files[name] for name in data["paths"] if name in files]
            if len(selected) != len(data["paths"]):
                raise ValueError("部分补丁已过期，请重新加载差异。")
            return snapshot.private_review(item, selected, data["prompt"], self.stop, update, self.binary)
        raise ValueError("不支持此操作。")
