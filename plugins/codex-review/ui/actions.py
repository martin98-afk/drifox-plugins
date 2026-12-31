"""公开写入只能由明确的界面操作触发。提交审查前重新核对服务器版本。"""

import hashlib
from urllib.parse import quote

from . import management
from .pulls import line_at, verify


def required(value):
    text = str(value or "").strip()
    if not text:
        raise ValueError("请输入评论。")
    return text


def position(file_map, draft):
    if draft["path"] not in file_map:
        raise ValueError("请先在差异页加载草稿对应的文件。")
    line = line_at(file_map[draft["path"]], draft["index"])
    if (line["new"] or line["old"]) != draft.get("line") or draft.get("side", bool(line["new"])) != bool(
        line["new"]
    ):
        raise ValueError("差异行号与草稿不一致，请重新选择。")
    if draft.get("startIndex") is not None:
        file = file_map[draft["path"]]
        start = line_at(file, draft["startIndex"])
        section = file["patch"].split("\n")[draft["startIndex"] : draft["index"] + 1]
        if (
            not section
            or any(s.startswith("@@") for s in section)
            or bool(start["new"]) != bool(line["new"])
            or (start["new"] or start["old"]) != draft.get("startLine")
            or (start["new"] or start["old"]) >= draft["line"]
        ):
            raise ValueError("请选择同一差异块、同一侧的连续行。")
        line["start"] = start
    return {**line, "body": required(draft["text"])}


def github_note(line):
    note = {
        "body": line["body"],
        "path": line["path"],
        "line": line["new"] or line["old"],
        "side": "RIGHT" if line["new"] else "LEFT",
    }
    if start := line.get("start"):
        note.update(start_line=start["new"] or start["old"], start_side=note["side"])
    return note


def range_point(line):
    digest = hashlib.sha1(line["path"].encode(), usedforsecurity=False).hexdigest()
    value = {"line_code": f"{digest}_{line['oldCursor']}_{line['newCursor']}"}
    for side in ("old", "new"):
        if line[side]:
            value[side + "_line"] = line[side]
        else:
            value["type"] = "old" if side == "new" else "new"
    return value


def gitlab_note(line, item):
    if not all(item.get(field) for field in ("base", "head", "start")):
        raise ValueError("GitLab 暂未提供完整差异版本，请刷新后重试。")
    pos = {
        "position_type": "text",
        "old_path": line["before"],
        "new_path": line["path"],
        "base_sha": item["base"],
        "start_sha": item["start"],
        "head_sha": item["head"],
    }
    if line["old"]:
        pos["old_line"] = line["old"]
    if line["new"]:
        pos["new_line"] = line["new"]
    if start := line.get("start"):
        pos["line_range"] = {"start": range_point(start), "end": range_point(line)}
    return {"body": line["body"], "position": pos}


def submit(client, ref, item, files, args):
    notes = [position(files, x) for x in args["drafts"]]
    action = args["decision"]
    text = args.get("text", "").strip()
    if action not in ("APPROVE", "COMMENT", "REQUEST_CHANGES"):
        raise ValueError("请选择审查决定。")
    if action == "REQUEST_CHANGES" or (not notes and action == "COMMENT"):
        required(text)
    if action != "COMMENT" and item["author"]["name"] == client.user["name"]:
        raise ValueError("不能批准或要求修改自己发起的请求。")
    verify(client, ref, item)
    if ref.github:
        payload = {"commit_id": item["head"], "event": action, "comments": [github_note(n) for n in notes]}
        if text:
            payload["body"] = text
        client.call(ref.path + "/reviews", "POST", payload)
    else:
        # GitLab 讨论、总结和批准是独立请求，部分成功时只移除已经发表的草稿。
        sent = 0
        summary_sent = False
        try:
            for note in notes:
                client.call(ref.path + "/discussions", "POST", gitlab_note(note, item))
                sent += 1
            if text:
                client.call(ref.path + "/notes", "POST", {"body": text})
                summary_sent = True
            if action == "REQUEST_CHANGES":
                verify(client, ref, item)
                result = client.call(
                    "/graphql",
                    "POST",
                    {
                        "query": """mutation($input:MergeRequestRequestChangesInput!){
                        mergeRequestRequestChanges(input:$input){errors mergeRequest{iid}}
                    }""",
                        "variables": {"input": {"projectPath": ref.repo, "iid": str(ref.number)}},
                    },
                )
                value = (result.get("data") or {}).get("mergeRequestRequestChanges") or {}
                if result.get("errors") or value.get("errors") or not value.get("mergeRequest"):
                    raise ValueError("未能请求更改，请检查 GitLab 版本及审批权限。")
            if action == "APPROVE":
                client.call(ref.path + "/approve", "POST", {"sha": item["head"]})
        except Exception as exc:
            return {
                "partial": True,
                "sent": sent,
                "summarySent": summary_sent,
                "warning": f"已发布 {sent} 条行评论。{exc} 请先核对活动，再提交剩余内容。",
            }
    return {"sent": len(notes)}


def publish(client, ref, item, files, args):
    if not client.user:
        raise ValueError("请先从左上方的设置连接对应平台的账号。")
    action = args["action"]
    text = str(args.get("text") or "").strip()
    if action == "review":
        return submit(client, ref, item, files, args)
    if action == "line":
        line = position(files, args)
        verify(client, ref, item)
        if ref.github:
            client.call(ref.path + "/comments", "POST", {**github_note(line), "commit_id": item["head"]})
        else:
            client.call(ref.path + "/discussions", "POST", gitlab_note(line, item))
    elif action == "comment":
        client.call(ref.issue + ("/comments" if ref.github else "/notes"), "POST", {"body": required(text)})
    elif action in ("reply", "resolve"):
        key = quote(required(args.get("id")), safe="")
        if ref.github and action == "resolve":
            method = "resolveReviewThread" if args["resolved"] else "unresolveReviewThread"
            management.mutate(client, method, {"threadId": args["id"]}, "thread{id isResolved}")
        elif ref.github:
            if not key.isdigit():
                raise ValueError("请选择要回复的行评论。")
            client.call(ref.path + f"/comments/{key}/replies", "POST", {"body": required(text)})
        elif action == "resolve":
            client.call(ref.path + "/discussions/" + key, "PUT", {"resolved": bool(args["resolved"])})
        else:
            client.call(ref.path + f"/discussions/{key}/notes", "POST", {"body": required(text)})
    elif action == "unreviewer":
        management.remove_reviewer(client, ref, item, args)
    elif action == "reviewer":
        name = required(text).lstrip("@")
        if ref.github:
            field = "team_reviewers" if "/" in name else "reviewers"
            client.call(ref.path + "/requested_reviewers", "POST", {field: [name.split("/")[-1]]})
        else:
            users = client.call("/users", username=name)
            if not users:
                raise ValueError("未找到用户")
            ids = [x["id"] for x in verify(client, ref, item)["reviewers"]]
            client.call(ref.path, "PUT", {"reviewer_ids": list(dict.fromkeys([*ids, users[0]["id"]]))})
    elif action in ("label", "unlabel"):
        label = required(text)
        if ref.github and action == "unlabel":
            client.call(ref.issue + "/labels/" + quote(label, safe=""), "DELETE")
        elif ref.github:
            client.call(ref.issue + "/labels", "POST", {"labels": [label]})
        else:
            client.call(ref.path, "PUT", {"add_labels" if action == "label" else "remove_labels": label})
    elif action in ("reaction", "emote"):
        options = {
            "+1": "thumbsup",
            "-1": "thumbsdown",
            "heart": "heart",
            "rocket": "rocket",
            "eyes": "eyes",
            "hooray": "tada",
            "laugh": "laughing",
            "confused": "confused",
        }
        if text not in options:
            raise ValueError("不支持此表情。")
        if action == "emote":
            management.update_comment(client, ref, {**args, "emoji": options[text]})
        elif ref.github:
            client.call(ref.issue + "/reactions", "POST", {"content": text})
        else:
            client.call(ref.path + "/award_emoji", "POST", {"name": options[text]})
    elif action in ("close", "reopen", "merge", "auto", "cancelAuto", "ready", "draft"):
        management.set_status(client, ref, item, args)
    elif action in ("editComment", "delete"):
        management.update_comment(client, ref, args)
    else:
        raise ValueError("未知操作。")
    return {}
