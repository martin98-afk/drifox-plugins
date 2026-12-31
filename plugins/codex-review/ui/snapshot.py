"""大 PR 的本机补充路径。只读与远程请求匹配的已提交对象，不检出、不拉取。"""

import os
import re
import subprocess
import shutil


def git_executable():
    for path in (
        "git",
        "/opt/homebrew/bin/git",
        "/usr/local/bin/git",
        "/usr/bin/git",
        "C:/Program Files/Git/cmd/git.exe",
    ):
        if executable := shutil.which(path):
            return executable
    raise FileNotFoundError("未找到本机 Git。")


def git(root, *args):
    return subprocess.check_output(
        [git_executable(), "--no-optional-locks", "--literal-pathspecs", *args],
        cwd=root,
        stdin=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        timeout=20,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        env=dict(os.environ, GIT_NO_LAZY_FETCH="1"),
    )


def index(root, item):
    if not all(re.fullmatch(r"[a-f0-9]{40,64}", item[k] or "") for k in ("base", "head")):
        return None
    try:
        base = git(root, "merge-base", item["base"], item["head"]).strip().decode()
        args = ["diff", "--no-ext-diff", "--no-textconv", "--no-color", "--find-renames", base, item["head"]]
        values = git(root, *args, "--numstat", "-z", "--")
    except (OSError, subprocess.SubprocessError):
        return None
    rows = []
    records = iter(values.split(b"\0"))
    for value in records:
        if value:
            plus, minus, name = value.split(b"\t", 2)
            before, after = (name, name) if name else (next(records), next(records))
            rows.append(
                {
                    "name": os.fsdecode(after),
                    "before": os.fsdecode(before),
                    "plus": int(plus) if plus.isdigit() else 0,
                    "minus": int(minus) if minus.isdigit() else 0,
                }
            )
    if len(rows) != item["files"] or any(sum(row[k] for row in rows) != item[k] for k in ("plus", "minus")):
        return None
    return root, args, rows


def read_files(snapshot, page):
    root, args, rows = snapshot
    result = []
    for file in rows[(page - 1) * 30 : page * 30]:
        patch = ""
        if file["plus"] + file["minus"] < 16000:
            raw = git(root, *args, "--", file["before"], file["name"])
            offset = raw.find(b"\n@@ ")
            if offset >= 0 and len(raw) < 800000:
                patch = raw[offset + 1 :].decode("utf8", "replace")
        result.append({**file, "patch": patch})
    return {"files": result, "more": page * 30 < len(rows), "local": True}


def all_files(local):
    """一次读取整份差异，按索引重新关联文件名，便于分批时继续定位路径。"""
    root, args, rows = local
    patch = git(root, *args, "--").decode("utf-8", "replace")
    chunks = re.split(r"(?m)^diff --git ", patch)[1:]
    if len(chunks) != len(rows):
        raise ValueError("差异与文件索引不一致，请刷新或选择部分文件审查。")
    return [
        dict(name=row["name"], patch=chunk[chunk.index("\n@@ ") + 1 :])
        for row, chunk in zip(rows, chunks)
        if "\n@@ " in chunk
    ]


def timeline(local, item):
    """发起请求前的提交折叠为一组，之后的提交保留独立事件。"""
    from datetime import datetime

    try:
        log = git(local[0], "log", "--format=%H%x09%cI%x09%s", item["base"] + ".." + item["head"], "--")
        rows = []
        previous = []
        for record in log.decode("utf8", "replace").split("\n"):
            if not record:
                continue
            sha, stamp, title = record.split("\t", 2)
            if datetime.fromisoformat(stamp) < datetime.fromisoformat(item["created"].replace("Z", "+00:00")):
                previous.append(stamp)
            else:
                rows.append({"kind": "commit", "time": stamp, "sha": sha, "text": title})
        if previous:
            rows.append({"kind": "commit", "time": previous[0], "text": f"{len(previous)} 次提交"})
        return rows
    except (OSError, ValueError, subprocess.SubprocessError):
        return []
