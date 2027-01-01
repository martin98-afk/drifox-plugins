"""单窗口的数据服务。按平台和修订版本隔离缓存，不把访问凭据交给 WebView。"""

from __future__ import annotations

import threading
from collections import OrderedDict

from . import actions, api, pending, pulls, snapshot, suggestions


class Service:
    def __init__(self, http, folder, keys, github_review=None, source="auto"):
        self.folder = folder
        self.review = None
        self.github_review = github_review
        self.identity = github_review() if github_review else None
        self.source = source
        self.local = None
        self.authorizing = None
        self.clients = {
            "github": self._github(http, keys.get("github")),
            "gitlab": api.Client(http, "gitlab", keys.get("gitlab"), api.cli("gitlab")),
        }
        self.accounts = {}
        self.cache = OrderedDict()
        self.pending = set()
        self.lock = threading.Lock()
        self.closed = threading.Event()
        self.own = None

    def _github(self, http, token):
        # 已保存的显式账号优先。选定来源后，失败或断开均不得静默切换身份。
        client = api.Client(http, "github")
        if self.source == "auto" and token:
            client.token = token
        elif self.source in ("auto", "drifox") and self.identity:
            client.oauth = self.github_review
            client.identity = self.identity
        elif self.source in ("auto", "cli"):
            client.program = api.cli("github")
        return client

    def begin_login(self):
        if not self.github_review:
            raise ValueError("请先更新 DriFox 并授权 GitHub 审查服务。")
        if self.authorizing:
            raise ValueError("正在等待 GitHub 授权。")
        self.authorizing = threading.Event()

    def cancel_login(self):
        if self.authorizing:
            self.authorizing.set()

    def github_status(self):
        client = self.clients["github"]
        method = "guest"
        if client.user:
            if client.oauth:
                method = "oauth" if self.source == "oauth" else "drifox"
            else:
                method = "cli" if client.program else "token"
        return {
            "method": method,
            "source": self.source,
            "saved": self.local["login"] if self.local else "",
            "supported": bool(self.github_review),
            "login": self.identity["login"] if self.identity else "",
            "cli": bool(api.cli("github")),
        }

    def close(self):
        self.closed.set()
        self.cancel_login()
        if self.review:
            self.review.stop.set()

    def connect(self):
        self.own = api.origin(self.folder)
        errors = []
        for provider, client in self.clients.items():
            if provider == "github" and self.source == "oauth":
                try:
                    self.local = self.github_review(action="saved") if self.github_review else None
                    if self.local:
                        client.oauth = self.github_review
                        client.identity = self.local
                    else:
                        errors.append("请在审查页的 GitHub 账号中重新登录。")
                except Exception as exc:
                    errors.append(str(exc))
            if provider == "github" and self.source == "drifox" and not self.identity:
                errors.append("请在 DriFox 的「个人信息」中登录 GitHub 后刷新列表。")
            if client.token or client.program or client.oauth:
                try:
                    self.accounts[provider] = client.login()
                except Exception as exc:
                    errors.append(str(exc))
                    if client.program:
                        client.program = None
        return {
            "accounts": self.accounts,
            "github": self.github_status(),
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

    def perform(self, method, data, update, review=None):
        if method != "private":
            return self._perform(method, data, update)
        # 线程可能比下一次发送更晚启动或退出，始终清理本次请求持有的对象。
        review = review or self.review
        if not review:
            raise ValueError("DriFox 模型服务尚未就绪。")
        try:
            review.check()
            return self._perform(method, data, update, review)
        finally:
            with self.lock:
                if self.review is review:
                    self.review = None

    def _perform(self, method, data, update, review=None):
        if self.closed.is_set():
            raise ValueError("已关闭审查页")
        if method == "connect":
            return self.connect()
        if method == "githubAccount":
            if self.github_review:
                try:
                    self.local = self.github_review(action="saved")
                except RuntimeError:
                    # 保存记录无效时仍允许重新授权。
                    self.local = None
            return self.github_status()
        if method == "githubLogin":
            cancel = self.authorizing
            if not cancel:
                raise ValueError("请重新发起 GitHub 登录。")
            try:
                self.local = self.github_review(action="login", cancel=cancel, progress=update)
                return self.local["login"]
            finally:
                self.authorizing = None
        if method == "githubLogout":
            if not self.local or not self.github_review:
                raise ValueError("未保存独立的 GitHub 登录。")
            self.github_review(action="logout", identity=self.local)
            self.local = None
            return True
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
            if data.get("all") and local:
                update("正在读取本地差异…")
                selected = snapshot.all_files(local)
            elif data.get("all"):
                selected = []
                while True:
                    review.check()
                    update(f"正在加载第 {page} 页差异…")
                    chunk = pulls.files(client, ref, item, page)
                    selected.extend(file for file in chunk["files"] if file["patch"])
                    if not chunk["more"]:
                        break
                    page += 1
            else:
                selected = [files[name] for name in data["paths"] if name in files]
                if len(selected) != len(data["paths"]):
                    raise ValueError("部分补丁已过期，请重新加载差异。")
            return review.run(selected, data, update)
        raise ValueError("不支持此操作。")
