"""在指定修订上预览建议并生成一次提交，不操作用户的工作树或暂存区。"""

import base64
import re
from collections import defaultdict
from urllib.parse import quote

from . import api, management, pulls


def load_file(client, item, name, preview=False):
    parts = name.split("/")
    if not name or any(part in ("", ".", "..") for part in parts) or "\0" in name:
        raise ValueError("无效的文件路径。")
    repo = item["sourceRepo"]
    if not repo:
        raise ValueError("源仓库不可用。")
    if client.provider == "github":
        if not api.valid_repo(repo):
            raise ValueError("无效的源仓库。")
        path = "/repos/" + repo + "/contents/" + quote(name, safe="/")
    else:
        path = f"/projects/{int(repo)}/repository/files/" + quote(name, safe="")
    data = client.call(path, ref=item["head"])
    if (
        data.get("encoding") != "base64"
        or data.get("type", "file") != "file"
        or data.get("size", 0) > 1000000
    ):
        raise ValueError("无法获取完整文件，请在原平台查看。")
    raw = base64.b64decode(data["content"])
    if preview and len(raw) == data.get("size"):
        for prefix, mime in [(b"\x89PNG\r\n\x1a\n", "png"), (b"\xff\xd8\xff", "jpeg"), (b"GIF8", "gif")]:
            if raw.startswith(prefix):
                return {"image": f"data:image/{mime};base64," + base64.b64encode(raw).decode("ascii")}
    if not raw or len(raw) != data.get("size") or b"\0" in raw:
        raise ValueError("暂不支持空文件、非文本或被截断的文件。")
    return raw.decode("utf-8")


def collect(row, item):
    if row["kind"] != "line" or not row.get("line") or row.get("old") or row.get("resolved"):
        return []
    if item["provider"] == "github":
        if row.get("commit") != item["head"]:
            return []
        contents = re.findall(
            r"^" + chr(96) * 3 + r"suggestion\r?\n(.*?)^" + chr(96) * 3 + r"[ \t]*\r?$",
            row["text"],
            flags=re.M | re.S,
        )
        return [
            {
                "key": row["id"] + "-" + str(index),
                "path": row["path"],
                "from": row.get("start") or row["line"],
                "to": row["line"],
                "text": text.replace("\r\n", "\n").removesuffix("\n"),
                "delete": not text,
            }
            for index, text in enumerate(contents)
        ]
    return [
        {
            "key": str(s["id"]),
            "path": row["path"],
            "from": s["from_line"],
            "to": s["to_line"],
            "text": s["to_content"].removesuffix("\n"),
            "delete": not s["to_content"],
        }
        for s in row.get("suggestions", [])
        if s["appliable"] and not s["applied"]
    ]


def replace(source, edits):
    lines = source.splitlines(keepends=True)
    boundary = len(lines) + 1
    result = []
    for edit in sorted(edits, key=lambda x: x["from"], reverse=True):
        first, last = edit["from"], edit["to"]
        if first < 1 or last < first or last >= boundary:
            raise ValueError("建议重叠或行号已失效，请重新选择。")
        boundary = first
        old = "".join(lines[first - 1 : last])
        ending = "\r\n" if "\r\n" in old else "\n"
        new = (
            ""
            if edit["delete"]
            else edit["text"].replace("\r\n", "\n").replace("\n", ending)
            + (ending if old.endswith("\n") else "")
        )
        lines[first - 1 : last] = [new]
        result.append({**edit, "original": old, "replacement": new})
    updated = "".join(lines)
    if updated == source:
        raise ValueError("所选建议未产生改动。")
    return updated, result


def process(client, ref, item, known, args, commit=False):
    if not client.user:
        raise ValueError("请先连接账号。")
    latest = pulls.verify(client, ref, item)
    if (
        latest["merged"]
        or latest["state"] == "closed"
        or item["sourceRepo"] != latest["sourceRepo"]
        or latest["source"] != item["source"]
    ):
        raise ValueError("请先刷新，检查源分支和请求状态。")
    buckets = defaultdict(list)
    for entry in args["batch"]:
        stored = known.get(entry["key"])
        if not stored:
            raise ValueError("建议已过期，请重新打开评论。")
        edit = dict(stored)
        if ref.github and "text" in entry and entry["text"] != edit["text"]:
            edit.update(text=entry["text"], delete=not entry["text"])
        buckets[edit["path"]].append(edit)
    if not buckets:
        raise ValueError("请选择建议。")
    additions = []
    preview = []
    for path, edits in buckets.items():
        updated, changes = replace(load_file(client, item, path), edits)
        additions.append({"path": path, "contents": base64.b64encode(updated.encode()).decode("ascii")})
        preview.extend(changes)
    if not commit:
        return preview
    message = args["message"].strip()
    if not message or "\n" in message:
        raise ValueError("请输入单行提交说明。")
    if ref.github:
        management.mutate(
            client,
            "createCommitOnBranch",
            {
                "branch": {"repositoryNameWithOwner": item["sourceRepo"], "branchName": item["source"]},
                "expectedHeadOid": item["head"],
                "message": {"headline": message},
                "fileChanges": {"additions": additions},
            },
            "commit{oid}",
        )
    else:
        client.call(
            "/suggestions/batch_apply",
            "PUT",
            {"ids": [int(e["key"]) for e in preview], "commit_message": message},
        )
    return {}
