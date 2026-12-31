"""对话助手与资料空间共享相同的读写和版本检查。"""

import importlib.util
import json
from pathlib import Path
from drifox_zero.sdk import ToolResult, caps_for

_spec = importlib.util.spec_from_file_location(
    "spaces_library", Path(__file__).resolve().parents[1] / "library.py"
)
library = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(library)


def capability(ctx, key):
    return ((ctx or {}).get("capabilities") or {}).get(key) or caps_for(
        key, plugin="spaces", surface="tool"
    )


def handler(writable):
    def call(tool_ctx, action, **params):
        try:
            if action not in (WRITE if writable else READ):
                raise ValueError("未知操作。")
            if action == "open":
                url = params.get("url")
                if url and (
                    not library.space_url(url)
                    or params.get("query")
                    or params.get("id")
                ):
                    raise ValueError(
                        "请单独提供 https://chatgpt.com/space 下的官方链接。"
                    )
                show = capability(tool_ctx, "ui.card.show")
                sent = show and show(
                    "spaces:home",
                    reveal=True,
                    payload={
                        "id": params.get("id", ""),
                        "url": url or "",
                        "query": params.get("query", ""),
                    },
                )
                if not (sent.get("submitted") if isinstance(sent, dict) else sent):
                    raise ValueError("请先启用资料空间界面。")
                return ToolResult(True, content="已请求在当前窗口打开资料空间。")
            root = capability(tool_ctx, "storage.data_dir")
            store = library.Library(root() if callable(root) else root)
            if action == "search":
                rows = store.request("search", query=params.get("query", ""))
                results = [
                    r
                    for r in rows
                    if not r["deleted"]
                    and all(
                        r[k] == params[k] for k in ("kind", "parent") if k in params
                    )
                ]
                start = max(0, int(params.get("offset", 0)))
                data = dict(total=len(results), items=results[start : start + 40])
            else:
                args = {k: v for k, v in params.items() if k in FIELDS}
                if action == "edit" and "find" in args:
                    current = store.request("read", id=args["id"])
                    if not args["find"] or current["body"].count(args["find"]) != 1:
                        raise ValueError("要替换的原文必须在正文中恰好出现一次。")
                    args["body"] = current["body"].replace(args["find"], args["body"])
                data = store.request(action, author="DriFox", **args)
                if isinstance(data, dict) and "body" in data:
                    start = max(0, int(params.get("offset", 0)))
                    data["length"] = len(data["body"])
                    data["body"] = data["body"][start : start + 24000]
            return ToolResult(
                True, content=json.dumps(data, ensure_ascii=False), data=data
            )
        except (ValueError, TypeError, KeyError, PermissionError) as exc:
            return ToolResult(False, error=str(exc))
        except (OSError, library.sqlite3.Error):
            return ToolResult(False, error="无法访问本机资料空间。")

    return call


READ = ["search", "open", "read", "history", "version", "comments"]
WRITE = [
    "create",
    "edit",
    "move",
    "duplicate",
    "pin",
    "favorite",
    "comment",
    "resolve",
    "trash",
    "restore",
    "revert",
]
FIELDS = {
    "id": {
        "type": "string",
        "description": "本机项目 ID，来自本机搜索结果或本机链接。",
    },
    "url": {
        "type": "string",
        "description": "仅供 open 使用的官方 ChatGPT Space 分享链接。与本机 id 和 query 互斥。",
    },
    "query": {
        "type": "string",
        "description": "搜索标题或正文，多个关键词以空格分隔。",
    },
    "parent": {"type": "string", "description": "父级 ID，个人根目录用空字符串。"},
    "kind": {"type": "string", "enum": sorted(library.KINDS)},
    "offset": {
        "type": "integer",
        "minimum": 0,
        "description": "搜索每次 40 条，正文每次 24000 字符。",
    },
    "version": {"type": "integer", "description": "从历史记录获取的版本号。"},
    "rev": {
        "type": "integer",
        "description": "修改、恢复版本前先读取当前 rev，冲突时重新读取。",
    },
    "title": {"type": "string"},
    "symbol": {"type": "string", "description": "图标表情"},
    "body": {
        "type": "string",
        "description": "页面用 Markdown，幻灯片用单独一行 --- 分隔，表格和仪表板用 TSV。",
    },
    "find": {
        "type": "string",
        "description": "edit 时用 body 替换这段唯一原文。省略时 body 是完整新正文。",
    },
    "value": {"type": "boolean", "description": "是否置顶、收藏或解决评论。"},
    "thread": {"type": "string", "description": "回复或解决的主评论 ID。"},
    "quote": {"type": "string", "description": "评论引用原文。"},
    "text": {"type": "string", "description": "评论或回复。"},
}


def register(registry):
    for write, actions, title, desc in [
        (
            False,
            READ,
            "打开官方空间或查找本机资料",
            "open 无参数打开官方 ChatGPT Space，url 可指定官方分享链接。其余读取、搜索、历史和 id、query 只针对本机资料，无法读取官方账户。二进制附件只返回元数据。",
        ),
        (
            True,
            WRITE,
            "编辑本机资料",
            "在本机资料空间创建、编辑、移动页面和子页面，评论、置顶、恢复版本或移入回收站。仅按用户要求修改。新建空间 kind=space，附件由用户在界面上传。",
        ),
    ]:
        name = "spaces_write" if write else "spaces_read"
        fields = (
            FIELDS.copy()
            if write
            else {
                k: FIELDS[k]
                for k in ("id", "query", "kind", "parent", "version", "offset", "url")
            }
        )
        if write:
            fields.pop("url")
            fields["kind"] = {
                "type": "string",
                "enum": sorted(library.EDITABLE | {"folder"}),
            }
        fields["action"] = {"type": "string", "enum": actions}
        schema = {
            "type": "function",
            "function": {
                "name": name,
                "description": desc,
                "parameters": {
                    "type": "object",
                    "properties": fields,
                    "required": ["action"],
                    "additionalProperties": False,
                },
            },
        }
        registry.register(
            name,
            schema,
            impl=handler(write),
            danger="dangerous" if write else "safe",
            group="资料空间",
            cn_name=title,
            description=desc,
        )
