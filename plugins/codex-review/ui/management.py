"""审查讨论、状态转换和合并。只对当前请求的服务端标识执行操作。"""

import re

from .pulls import verify


def graph(client, query, **variables):
    result = client.call("/graphql", "POST", {"query": query, "variables": variables})
    if result.get("errors") or not result.get("data"):
        raise ValueError("GitHub 未完成操作，请检查权限、仓库规则和分支版本。")
    return result["data"]


def mutate(client, method, values, fields):
    name = method[0].upper() + method[1:] + "Input"
    query = "mutation($input:" + name + "!){" + method + "(input:$input){" + fields + "}}"
    result = graph(client, query, input=values).get(method)
    if not result:
        raise ValueError("未收到 GitHub 操作结果，请刷新。")
    return result


def threads(client, ref, rows):
    """REST 的评论不带讨论状态，按根评论 ID 合并，保留无 GraphQL 权限时的阅读能力。"""
    owner, repo = ref.repo.split("/")
    notes = {str(r["reply"] or r["id"]) for r in rows if r["kind"] == "line"}
    cursor = None
    status = {}
    while notes:
        result = graph(
            client,
            """
            query($owner:String!,$repo:String!,$number:Int!,$cursor:String){
              repository(owner:$owner,name:$repo){pullRequest(number:$number){
                reviewThreads(first:100,after:$cursor){
                  pageInfo{endCursor hasNextPage}
                  nodes{id isResolved viewerCanResolve viewerCanUnresolve
                        comments(first:1){nodes{databaseId}}}
                }
              }}
            }""",
            owner=owner,
            repo=repo,
            number=ref.number,
            cursor=cursor,
        )
        page = result["repository"]["pullRequest"]["reviewThreads"]
        for node in page["nodes"]:
            comments = node["comments"]["nodes"]
            if not comments:
                continue
            root = str(comments[0]["databaseId"])
            notes.discard(root)
            status[root] = dict(
                thread=node["id"],
                resolved=node["isResolved"],
                resolvable=node["viewerCanUnresolve" if node["isResolved"] else "viewerCanResolve"],
            )
        info = page["pageInfo"]
        if not info["hasNextPage"] or not info["endCursor"] or info["endCursor"] == cursor:
            break
        cursor = info["endCursor"]
    for row in rows:
        if row["kind"] == "line":
            row.update(status.get(str(row["reply"] or row["id"]), {}))


def set_status(client, ref, item, args):
    action = args["action"]
    current = verify(client, ref, item)
    if current["merged"]:
        raise ValueError("此请求已经合并。")
    if action in ("close", "reopen"):
        if ref.github:
            client.call(ref.path, "PATCH", {"state": "closed" if action == "close" else "open"})
        else:
            client.call(ref.path, "PUT", {"state_event": action})
        return
    if action in ("draft", "ready"):
        if ref.github:
            method = "convertPullRequestToDraft" if action == "draft" else "markPullRequestReadyForReview"
            mutate(client, method, {"pullRequestId": current["node"]}, "pullRequest{isDraft}")
        else:
            title = re.sub(r"^(?:draft:|\[draft\]|\(draft\))\s*", "", current["title"], flags=re.I)
            client.call(ref.path, "PUT", {"title": ("Draft: " if action == "draft" else "") + title})
        return
    if action == "cancelAuto":
        if ref.github:
            mutate(
                client, "disablePullRequestAutoMerge", {"pullRequestId": current["node"]}, "pullRequest{id}"
            )
        else:
            client.call(ref.path + "/cancel_auto_merge", "POST")
        return
    method = args.get("mergeMethod", "merge")
    if method not in ("merge", "squash", "rebase") or (not ref.github and method == "rebase"):
        raise ValueError("请选择可用的合并方式。")
    if current["draft"] or current["state"] == "closed" or current.get("conflicts"):
        raise ValueError("当前请求处于草稿、关闭或冲突状态，暂无法合并。")
    if action == "auto" and ref.github:
        mutate(
            client,
            "enablePullRequestAutoMerge",
            {
                "pullRequestId": current["node"],
                "mergeMethod": method.upper(),
                "expectedHeadOid": item["head"],
            },
            "pullRequest{id}",
        )
        return
    payload = {"sha": item["head"]}
    if ref.github:
        payload["merge_method"] = method
    else:
        payload["squash"] = method == "squash"
        if action == "auto":
            payload["auto_merge"] = True
    result = client.call(ref.path + "/merge", "PUT", payload)
    if ref.github and not result.get("merged"):
        raise ValueError(result.get("message") or "未能合并。")


def update_comment(client, ref, args):
    key = str(args["id"])
    if not key.isdigit() or args["kind"] not in ("line", "comment"):
        raise ValueError("请选择有效的评论。")
    if ref.github:
        path = ref.project + ("/pulls" if args["kind"] == "line" else "/issues") + "/comments/" + key
    else:
        path = ref.path + "/notes/" + key
    if args["action"] == "emote":
        if not ref.github:
            path += "/award_emoji"
            client.call(path, "POST", {"name": args["emoji"]})
        else:
            client.call(path + "/reactions", "POST", {"content": args["text"]})
        return
    original = client.call(path)
    if (original.get("user") or original.get("author") or {}).get("id") != client.user["id"]:
        raise ValueError("只能编辑或删除自己的评论。")
    if original.get("body") != args.get("previous"):
        raise ValueError("该评论已有更新，请刷新后重试。")
    if args["action"] == "delete":
        client.call(path, "DELETE")
    elif args["text"].strip():
        client.call(path, "PATCH" if ref.github else "PUT", {"body": args["text"].strip()})
    else:
        raise ValueError("请输入评论。")


def remove_reviewer(client, ref, item, args):
    current = verify(client, ref, item)
    name = args["text"]
    if ref.github and args.get("team") and name in current["teams"]:
        client.call(ref.path + "/requested_reviewers", "DELETE", {"team_reviewers": [name]})
    elif name in [r["name"] for r in current["reviewers"]]:
        if ref.github:
            client.call(ref.path + "/requested_reviewers", "DELETE", {"reviewers": [name]})
        else:
            client.call(
                ref.path,
                "PUT",
                {"reviewer_ids": [r["id"] for r in current["reviewers"] if r["name"] != name]},
            )
    else:
        raise ValueError("审查人已变更，请刷新。")
