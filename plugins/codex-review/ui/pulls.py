"""将 GitHub PR 和 GitLab MR 的详情、讨论和补丁转换为相同的显示格式。"""

import re

from .api import person, summary


def detail(client, ref):
    data = client.call(ref.path)
    result = summary(data, ref.url)
    refs = data.get("diff_refs") or {}
    if ref.github:
        result.update(
            node=data.get("node_id"),
            auto=bool(data.get("auto_merge")),
            conflicts=data.get("mergeable_state") == "dirty",
            sourceRepo=(data["head"].get("repo") or {}).get("full_name"),
            head=data["head"]["sha"],
            base=data["base"]["sha"],
            source=data["head"]["ref"],
            target=data["base"]["ref"],
            plus=data["additions"],
            minus=data["deletions"],
            files=data["changed_files"],
            count=data["comments"] + data["review_comments"],
            commits=data["commits"],
            reviewers=[person(x) for x in data.get("requested_reviewers", [])],
            teams=[team["slug"] for team in data.get("requested_teams", [])],
            description=data["body"] or "",
            labels=[lbl["name"] for lbl in data["labels"]],
            mergedBy=person(data.get("merged_by")),
            checks=[],
        )
    else:
        pipeline = data.get("head_pipeline") or data.get("pipeline")
        result.update(
            auto=bool(data.get("merge_when_pipeline_succeeds")),
            conflicts=bool(data.get("has_conflicts")),
            sourceRepo=data.get("source_project_id"),
            head=data["sha"],
            base=refs.get("base_sha"),
            start=refs.get("start_sha"),
            source=data["source_branch"],
            target=data["target_branch"],
            files=data.get("changes_count") or "?",
            count=data.get("user_notes_count", 0),
            reviewers=[person(x) for x in data.get("reviewers", [])],
            teams=[],
            description=data["description"] or "",
            labels=data["labels"],
            mergedBy=person(data.get("merge_user")),
            checks=[{"name": "Pipeline #" + str(pipeline["id"]), "state": pipeline["status"]}]
            if pipeline
            else [],
        )
    return result


def verify(client, ref, expected):
    latest = detail(client, ref)
    if not latest["head"] or latest["head"] != expected["head"] or latest["base"] != expected["base"]:
        raise ValueError("已有新提交推送。请审查最新更改后重试。草稿已保留。")
    return latest


def checks(client, ref, item):
    if not ref.github:
        return item["checks"]
    path = ref.project + "/commits/" + item["head"]
    values = client.call(path + "/check-runs", per_page=100)["check_runs"]
    rows = [{"name": x["name"], "state": x.get("conclusion") or x["status"]} for x in values]
    for status in client.call(path + "/status", per_page=100).get("statuses", []):
        rows.append({"name": status["context"], "state": status["state"]})
    return rows


def event(data, kind, **additional):
    return {
        "id": str(data.get("id", "")),
        "kind": kind,
        "author": person(data.get("user") or data.get("author")),
        "text": data.get("body") or "",
        "time": data.get("submitted_at") or data.get("created_at"),
        **additional,
    }


def activity(client, ref, page=1):
    rows = []
    more = False
    if ref.github:
        for path, kind in [
            (ref.issue + "/comments", "comment"),
            (ref.path + "/comments", "line"),
            (ref.path + "/reviews", "review"),
        ]:
            records = client.call(path, per_page=100, page=page)
            more |= len(records) == 100
            for record in records:
                if kind == "line":
                    rows.append(
                        event(
                            record,
                            kind,
                            path=record["path"],
                            line=record.get("line"),
                            old=record.get("side") == "LEFT",
                            reply=record.get("in_reply_to_id"),
                            original=record.get("original_line"),
                            start=record.get("start_line"),
                            commit=record.get("commit_id"),
                        )
                    )
                elif kind == "review":
                    if record["state"] != "PENDING" and (record["body"] or record["state"] != "COMMENTED"):
                        rows.append(event(record, kind, decision=record["state"]))
                else:
                    rows.append(event(record, kind))
        if client.user:
            from .management import threads

            try:
                threads(client, ref, rows)
            except (KeyError, TypeError, RuntimeError, ValueError):
                return {"rows": rows, "more": more, "warning": "未能获取 GitHub 讨论的解决状态。"}
    else:
        records = client.call(ref.path + "/discussions", per_page=100, page=page)
        more = len(records) == 100
        for thread in records:
            if not thread.get("notes"):
                continue
            first = thread["notes"][0].get("position") or {}
            for note in thread["notes"]:
                pos = note.get("position") or first
                kind = "event" if note.get("system") else "line" if pos else "comment"
                rows.append(
                    event(
                        note,
                        kind,
                        thread=thread["id"],
                        path=pos.get("new_path") or pos.get("old_path"),
                        old=not pos.get("new_line"),
                        line=pos.get("new_line") or pos.get("old_line"),
                        suggestions=note.get("suggestions") or [],
                        resolved=note.get("resolved"),
                        resolvable=note.get("resolvable"),
                    )
                )
    return {"rows": rows, "more": more}


def commits(client, ref, page=1):
    entries = client.call(ref.path + "/commits", per_page=100, page=page)
    rows = []
    for entry in entries:
        commit = entry.get("commit") or entry
        rows.append(
            {
                "kind": "commit",
                "time": (commit.get("author") or {}).get("date") or commit.get("committed_date"),
                "text": commit["message"].split("\n")[0],
                "sha": entry.get("sha") or entry.get("id"),
            }
        )
    return {"rows": rows, "more": len(rows) == 100}


def files(client, ref, item, page):
    path = ref.path + ("/files" if ref.github else "/diffs")
    values = client.call(path, per_page=30, page=page)
    output = []
    for entry in values:
        patch = entry.get("patch") or entry.get("diff") or ""
        name = entry.get("filename") or entry["new_path"]
        lines = patch.split("\n")
        output.append(
            {
                "name": name,
                "before": entry.get("previous_filename") or entry.get("old_path") or name,
                "patch": patch,
                "plus": entry.get("additions", sum(s.startswith("+") for s in lines)),
                "minus": entry.get("deletions", sum(s.startswith("-") for s in lines)),
                "status": entry.get("status")
                or (
                    "deleted"
                    if entry.get("deleted_file")
                    else "added"
                    if entry.get("new_file")
                    else "renamed"
                    if entry.get("renamed_file")
                    else "modified"
                ),
            }
        )
    verify(client, ref, item)
    total = str(item["files"])
    more = len(output) == 30 and (not total.isdigit() or page * 30 < int(total))
    if ref.github and page >= 100:
        more = False
    return {"files": output, "more": more}


def line_at(file, index):
    old = new = None
    for pos, row in enumerate(file["patch"].split("\n")):
        if match := re.match(r"^@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@", row):
            old, new = map(int, match.groups())
        elif old is not None and row and row[0] in "+- ":
            if pos == index:
                return {
                    "path": file["name"],
                    "before": file["before"],
                    "old": old if row[0] != "+" else None,
                    "new": new if row[0] != "-" else None,
                    "oldCursor": old,
                    "newCursor": new,
                }
            old += row[0] != "+"
            new += row[0] != "-"
    raise ValueError("请重新选择差异中的代码行。")
