"""单独呈现平台已有的未提交审查。提交或放弃前重新确认版本和已显示的内容。"""

from .pulls import verify


def read(client, ref, item):
    if not client.user:
        raise ValueError("请先连接账号。")
    notes = []
    review_id = None
    summary = ""
    if ref.github:
        page = 1
        while True:
            reviews = client.call(ref.path + "/reviews", per_page=100, page=page)
            for review in reviews:
                if review["state"] != "PENDING" or (review.get("user") or {}).get("id") != client.user["id"]:
                    continue
                if review.get("commit_id") != item["head"]:
                    raise ValueError("GitHub 的待提交审查基于旧版本，请在原平台核对。")
                review_id = review["id"]
                summary = review.get("body") or ""
            if review_id is not None or len(reviews) < 100:
                break
            page += 1
        if review_id is None:
            return {}
        path = ref.path + f"/reviews/{review_id}/comments"
    else:
        path = ref.path + "/draft_notes"
    page = 1
    while True:
        rows = client.call(path, per_page=100, page=page)
        for row in rows:
            pos = row.get("position") or {}
            head = pos.get("head_sha") or row.get("commit_id")
            if head and head != item["head"]:
                raise ValueError("存在基于旧版本的草稿，请先在原平台核对。")
            notes.append(
                {
                    "id": row["id"],
                    "body": row.get("body") or row.get("note") or "",
                    "path": row.get("path") or pos.get("new_path") or pos.get("old_path") or "",
                    "line": row.get("line") or pos.get("new_line") or pos.get("old_line"),
                }
            )
        if len(rows) < 100:
            break
        page += 1
    if not notes and review_id is None:
        return {}
    return {"notes": notes, "review": review_id, "summary": summary}


def submit(client, ref, item, args):
    verify(client, ref, item)
    pending = read(client, ref, item)
    if not pending or pending != args.get("expected"):
        raise ValueError("平台上的待处理评论已变化，请重新加载。")
    discard = args["action"] == "dropRemote"
    if ref.github:
        path = ref.path + f"/reviews/{int(pending['review'])}"
        if discard:
            client.call(path, "DELETE")
        else:
            decision = args["decision"]
            text = args["text"].strip()
            if decision not in ("APPROVE", "COMMENT", "REQUEST_CHANGES"):
                raise ValueError("请选择审查决定。")
            if decision != "COMMENT" and item["author"]["name"] == client.user["name"]:
                raise ValueError("不能批准或要求修改自己发起的请求。")
            if decision == "REQUEST_CHANGES" and not text:
                raise ValueError("请填写总体意见。")
            client.call(path + "/events", "POST", {"event": decision, "body": text})
    else:
        # 逐条发布已展示的草稿，避免误发其他设备同时新增的内容。
        for i, note in enumerate(pending["notes"]):
            path = ref.path + "/draft_notes/" + str(int(note["id"]))
            try:
                if discard:
                    client.call(path, "DELETE")
                else:
                    client.call(path + "/publish", "PUT")
            except Exception as exc:
                raise ValueError(f"已处理 {i} 条，请刷新平台草稿并核对。{exc}") from exc
    return {}
