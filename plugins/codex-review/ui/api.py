"""只与指定的两个托管平台通信。外部链接先解析为仓库和编号，再构造 API 路径。"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote, urlencode, urlsplit

SERVICES = {"github": "https://api.github.com", "gitlab": "https://gitlab.com/api/v4"}


@dataclass(frozen=True)
class Request:
    provider: str
    repo: str
    number: int

    @property
    def github(self):
        return self.provider == "github"

    @property
    def url(self):
        route = "pull" if self.github else "-/merge_requests"
        return f"https://{self.provider}.com/{self.repo}/{route}/{self.number}"

    @property
    def project(self):
        return "/repos/" + self.repo if self.github else "/projects/" + quote(self.repo, safe="")

    @property
    def path(self):
        return self.project + ("/pulls/" if self.github else "/merge_requests/") + str(self.number)

    @property
    def issue(self):
        return self.project + "/issues/" + str(self.number) if self.github else self.path


def parse(url):
    parts = urlsplit(url.strip())
    if parts.scheme == "https" and parts.netloc.lower() in ("github.com", "gitlab.com"):
        provider = parts.netloc.lower()[:-4]
        pattern = r"/([^/]+/[^/]+)/pull/(\d+)" if provider == "github" else r"/(.+?)/-/merge_requests/(\d+)"
        match = re.fullmatch(pattern + r"(?:/.*)?", parts.path)
        if match and valid_repo(match[1]) and int(match[2]) > 0:
            return Request(provider, match[1], int(match[2]))
    raise ValueError("请粘贴 github.com 的 Pull Request 或 gitlab.com 的合并请求链接。")


def valid_repo(repo):
    return "/" in repo and all(
        re.fullmatch(r"[\w.-]+", part) and part not in (".", "..") for part in repo.split("/")
    )


def origin(folder):
    """未登录时只列出当前项目，忽略其他域名和本地路径。"""
    if not folder or not Path(folder).is_absolute():
        return None
    try:
        raw = subprocess.check_output(
            ["git", "remote", "get-url", "origin"],
            cwd=folder,
            timeout=4,
            stderr=subprocess.DEVNULL,
            text=True,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, UnicodeError, subprocess.SubprocessError):
        return None
    match = re.fullmatch(r"(?:https://|(?:ssh://)?git@)(github|gitlab)\.com[/:](.+)", raw.strip())
    if match:
        name = match[2].removesuffix(".git").lower()
        if valid_repo(name) and (match[1] == "gitlab" or name.count("/") == 1):
            return Request(match[1], name, 0)
    return None


def cli(provider):
    name = "gh" if provider == "github" else "glab"
    return (
        shutil.which(name)
        or shutil.which("/opt/homebrew/bin/" + name)
        or shutil.which("/usr/local/bin/" + name)
    )


class Client:
    def __init__(self, http, provider, token="", program=None):
        self.http = http
        self.provider = provider
        self.token = token
        self.program = program if not token else None
        self.user = None
        self.oauth = self.identity = None

    def call(self, endpoint, method="GET", body=None, **params):
        path = endpoint + ("?" + urlencode(params) if params else "")
        graphql = endpoint == "/graphql"
        if self.program:
            if graphql:
                path = "graphql"
            command = [self.program, "api", "--hostname", self.provider + ".com", "-X", method, path]
            if body is not None:
                command.extend(["-H", "Content-Type: application/json", "--input", "-"])
            response = subprocess.run(
                command,
                input=json.dumps(body).encode() if body is not None else b"",
                capture_output=True,
                timeout=45,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            if response.returncode:
                raise RuntimeError(f"{self.provider} CLI 请求失败，请检查登录、仓库权限及当前版本。")
            text = response.stdout
        else:
            if self.oauth:
                result = self.oauth(
                    endpoint,
                    method=method,
                    params=params,
                    body=body,
                    identity=self.identity,
                )
            else:
                accept = "application/vnd.github+json" if self.provider == "github" else "application/json"
                headers = {"Accept": accept}
                if self.token:
                    headers["Authorization"] = "Bearer " + self.token
                base = (
                    "https://gitlab.com/api"
                    if graphql and self.provider == "gitlab"
                    else SERVICES[self.provider]
                )
                result = self.http(
                    base + path,
                    method=method,
                    headers=headers,
                    json_body=body,
                    timeout=35,
                )
            status = result.get("status", 0)
            if not 200 <= status < 300:
                if self.oauth and status == 401:
                    if "local" in self.identity:
                        raise RuntimeError("GitHub 授权已失效，请从审查页的 GitHub 账号重新登录。")
                    raise RuntimeError("GitHub 授权已失效，请到 DriFox 设置的「个人信息」重新登录。")
                reason = {
                    401: "请重新连接账号",
                    403: "权限不足或 API 请求次数已达上限",
                    404: "找不到请求或无权访问",
                    409: "版本已变化，请刷新",
                    422: "操作无效，请检查审查内容和权限",
                    429: "请求过于频繁，请稍后重试",
                }.get(status, "请检查网络或在平台上确认操作状态")
                raise RuntimeError(f"{self.provider} 请求失败（{status}），{reason}。")
            if result.get("truncated"):
                raise RuntimeError("响应过大，请在原平台查看。")
            text = result.get("text")
        if not text:
            return {}
        try:
            return json.loads(text)
        except (ValueError, TypeError) as exc:
            raise RuntimeError("平台未返回有效数据。") from exc

    def login(self):
        self.user = person(self.call("/user"))
        return self.user


def person(user):
    user = user or {}
    login = user.get("login") or user.get("username") or ""
    avatar = user.get("avatar_url") or ""
    if urlsplit(avatar).netloc not in ("avatars.githubusercontent.com", "gitlab.com", "secure.gravatar.com"):
        avatar = ""
    return {"name": login or user.get("name") or "未知作者", "id": user.get("id"), "avatar": avatar}


def summary(data, url=None):
    url = url or data.get("html_url") or data["web_url"]
    ref = parse(url)
    return {
        "url": ref.url,
        "repo": ref.repo,
        "provider": ref.provider,
        "number": ("#" if ref.github else "!") + str(ref.number),
        "title": data["title"],
        "author": person(data.get("author") or data.get("user")),
        "updated": data.get("updated_at"),
        "created": data["created_at"],
        "merged": data.get("merged_at") or (data.get("pull_request") or {}).get("merged_at"),
        "draft": bool(data.get("draft")),
        "state": data.get("state"),
    }


def inbox(client, own, query="", page=1):
    github = client.provider == "github"
    groups = {}
    if query:
        if github:
            records = client.call(
                "/search/issues", q=f"is:pr {query}", per_page=30, page=page, sort="updated"
            )["items"]
        else:
            records = client.call("/merge_requests", scope="all", search=query, per_page=30, page=page)
        return {"search": [summary(x) for x in records]}
    if client.user:
        if github:

            def search(expr):
                data = client.call(
                    "/search/issues",
                    q="is:pr " + expr.replace("@me", client.user["name"]),
                    per_page=40,
                    sort="updated",
                )
                return [summary(x) for x in data["items"]]

            groups["created"] = search("is:open author:@me")
            groups["requested"] = search("is:open user-review-requested:@me")
            direct = {x["url"] for x in groups["requested"]}
            groups["team"] = [x for x in search("is:open review-requested:@me") if x["url"] not in direct]
            groups["merged"] = search("is:merged involves:@me")
        else:

            def find(**filters):
                return [
                    summary(x)
                    for x in client.call("/merge_requests", per_page=40, order_by="updated_at", **filters)
                ]

            groups["created"] = find(scope="created_by_me", state="opened")
            groups["requested"] = find(scope="all", state="opened", reviewer_id=client.user["id"])
            groups["merged"] = find(scope="created_by_me", state="merged")
    elif own and own.provider == client.provider:
        route = "/pulls" if github else "/merge_requests"
        order = {"sort": "updated", "direction": "desc"} if github else {"order_by": "updated_at"}
        records = client.call(own.project + route, state="all", per_page=40, **order)
        groups["project"] = [summary(x) for x in records]
    return groups
