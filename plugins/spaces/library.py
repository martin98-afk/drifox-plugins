"""界面和工具使用同一份事务数据库。所有外部文件均存为独立副本。"""

import io
import json
import re
import sqlite3
import time
import uuid
import zipfile
from contextlib import closing
from pathlib import Path

EDITABLE = {
    "space",
    "page",
    "meeting",
    "sheet",
    "slides",
    "canvas",
    "site",
    "dashboard",
}
KINDS = EDITABLE | {"folder", "file", "image"}
MAX_FILE = 128 * 1024 * 1024
MAX_TEXT = 2 * 1024 * 1024
SUMMARY = """id,parent,kind,title,symbol,source,created,updated,opened,views,rev,
             pinned,favorite,deleted,batch,size,substr(body,1,300) AS preview"""
SCHEMA = """
CREATE TABLE IF NOT EXISTS items(
 id TEXT PRIMARY KEY, parent TEXT NOT NULL, kind TEXT, title TEXT, symbol TEXT, source TEXT,
 created INTEGER, updated INTEGER, opened INTEGER DEFAULT 0, views INTEGER DEFAULT 0,
 rev INTEGER DEFAULT 1, pinned INTEGER DEFAULT 0, favorite INTEGER DEFAULT 0,
 deleted INTEGER DEFAULT 0, batch TEXT DEFAULT '', size INTEGER, body TEXT, raw BLOB);
CREATE INDEX IF NOT EXISTS children ON items(parent);
CREATE TABLE IF NOT EXISTS history(
 item TEXT REFERENCES items(id) ON DELETE CASCADE, rev INTEGER, title TEXT, body TEXT,
 symbol TEXT, updated INTEGER, author TEXT, PRIMARY KEY(item,rev));
CREATE TABLE IF NOT EXISTS notes(
 id TEXT PRIMARY KEY, item TEXT REFERENCES items(id) ON DELETE CASCADE, quote TEXT,
 text TEXT, author TEXT, created INTEGER, thread TEXT, resolved INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS counter(seq INTEGER);
INSERT INTO counter SELECT 0 WHERE NOT EXISTS (SELECT 1 FROM counter);
"""


def now():
    return time.time_ns() // 1_000_000


def title_of(value):
    return str(value or "").replace("\x00", "").strip()[:250] or "无标题"


def clean_text(value):
    if not isinstance(value, str) or len(value.encode()) > MAX_TEXT:
        raise ValueError("正文必须为文本，最大 2 MiB。")
    return value


def new_id():
    return uuid.uuid4().hex


class Library:
    def __init__(self, base):
        if not base:
            raise PermissionError("未取得资料空间数据目录权限。")
        folder = Path(base) / "plugin_data" / "spaces"
        folder.mkdir(parents=True, exist_ok=True)
        self.path = folder / "library.sqlite3"
        with closing(self.connect()) as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript(SCHEMA)
            with db:
                db.execute(
                    "DELETE FROM items WHERE deleted>0 AND deleted<?",
                    (now() - 30 * 86400000,),
                )
                db.execute(
                    "UPDATE items SET parent='' WHERE parent<>'' AND parent NOT IN (SELECT id FROM items)"
                )

    def connect(self):
        db = sqlite3.connect(self.path, timeout=5)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        return db

    def request(self, action, author="我", **p):
        read = action in {
            "notifications",
            "index",
            "read",
            "search",
            "history",
            "binary",
            "version",
            "seq",
            "bundle",
            "comments",
        }
        with closing(self.connect()) as db, db:
            db.execute("BEGIN" if read else "BEGIN IMMEDIATE")
            result = self._run(db, action, author, p)
            if not read:
                db.execute("UPDATE counter SET seq=seq+1")
            return result

    @staticmethod
    def _item(db, key, trash=False):
        row = db.execute(
            f"SELECT {SUMMARY},body FROM items WHERE id=?", (key,)
        ).fetchone()
        if not row or (row["deleted"] and not trash):
            raise ValueError("该项目已被移走或删除，请刷新后重试。")
        return dict(row)

    @staticmethod
    def _tree(db, key):
        return [
            r[0]
            for r in db.execute(
                """
            WITH RECURSIVE tree(id) AS (SELECT ? UNION ALL
                SELECT i.id FROM items i JOIN tree t ON i.parent=t.id WHERE NOT i.deleted)
            SELECT id FROM tree""",
                (key,),
            )
        ]

    def _parent(self, db, parent, kind):
        if not parent:
            return
        if kind == "space" or self._item(db, parent)["kind"] in {"file", "image"}:
            raise ValueError("不能移到这个位置。")

    def _add(self, db, p, *, raw=None, source="created", key=None):
        kind = p.get("kind", "page")
        if kind not in KINDS or (kind in {"file", "image"}) != (raw is not None):
            raise ValueError("不支持的项目类型。")
        parent = p.get("parent") or ""
        self._parent(db, parent, kind)
        key = key or new_id()
        body = clean_text(p.get("body", ""))
        size = len(raw) if raw is not None else len(body.encode())
        if size > MAX_FILE:
            raise ValueError("单个文件不能超过 128 MiB。")
        stamp = now()
        db.execute(
            """INSERT INTO items
            (id,parent,kind,title,symbol,source,created,updated,size,body,raw)
            VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
            (
                key,
                parent,
                kind,
                title_of(p.get("title")),
                str(p.get("symbol", ""))[:12],
                source,
                stamp,
                stamp,
                size,
                body,
                raw,
            ),
        )
        return key

    def _edit(self, db, item, p, author):
        key = item["id"]
        if item["rev"] != p.get("rev"):
            raise ValueError("已有更新，当前草稿已保留。请另存为副本或重新加载。")
        if "body" in p and item["kind"] not in EDITABLE:
            raise ValueError("文件和文件夹不支持编辑正文。")
        body = clean_text(p.get("body", item["body"]))
        title = title_of(p.get("title", item["title"]))
        symbol = str(p.get("symbol", item["symbol"]))[:12]
        if (body, title, symbol) == (item["body"], item["title"], item["symbol"]):
            return item
        db.execute(
            "INSERT INTO history VALUES(?,?,?,?,?,?,?)",
            (
                key,
                item["rev"],
                item["title"],
                item["body"],
                item["symbol"],
                item["updated"],
                author,
            ),
        )
        db.execute(
            "DELETE FROM history WHERE item=? AND rev<=?", (key, item["rev"] - 100)
        )
        db.execute(
            """UPDATE items SET title=?,body=?,symbol=?,updated=?,rev=rev+1,
                   size=CASE WHEN raw IS NULL THEN ? ELSE size END WHERE id=?""",
            (title, body, symbol, now(), len(body.encode()), key),
        )
        return self._item(db, key)

    def _bulk(self, db, action, p):
        ids = list(dict.fromkeys(p.get("ids") or [p.get("id")]))
        rows = [self._item(db, k, True) for k in ids]
        if action in ("trash", "move"):
            # 父子同时勾选时保留原来的层级。
            nested = set()
            for k in ids:
                nested.update(self._tree(db, k)[1:])
            rows = [r for r in rows if r["id"] not in nested]
        for r in rows:
            key = r["id"]
            if action in {"restore", "purge"}:
                if not r["deleted"] or r["batch"] != key:
                    raise ValueError("请先选择回收站中的项目。")
                if action == "purge":
                    db.execute(
                        "UPDATE items SET parent='' WHERE parent IN (SELECT id FROM items WHERE batch=?) AND batch<>?",
                        (key, key),
                    )
                    db.execute("DELETE FROM items WHERE batch=?", (key,))
                else:
                    db.execute(
                        "UPDATE items SET parent='' WHERE id=? AND parent NOT IN (SELECT id FROM items WHERE deleted=0)",
                        (key,),
                    )
                    db.execute(
                        "UPDATE items SET deleted=0,batch='' WHERE batch=?", (key,)
                    )
            elif r["deleted"]:
                raise ValueError("项目已删除。")
            elif action == "trash":
                stamp = now()
                db.executemany(
                    "UPDATE items SET deleted=?,batch=? WHERE id=?",
                    [(stamp, key, k) for k in self._tree(db, key)],
                )
            elif action == "move":
                parent = p.get("parent") or ""
                self._parent(db, parent, r["kind"])
                if parent in self._tree(db, key):
                    raise ValueError("不能移到自身或自己的子项目中。")
                db.execute(
                    "UPDATE items SET parent=?,updated=? WHERE id=?",
                    (parent, now(), key),
                )
            elif action == "favorite":
                db.execute(
                    "UPDATE items SET favorite=? WHERE id=?",
                    (int(bool(p["value"])), key),
                )
            elif action == "pin":
                db.execute(
                    "UPDATE items SET pinned=CASE WHEN ? THEN (SELECT max(pinned)+1 FROM items) ELSE 0 END WHERE id=?",
                    (bool(p["value"]), key),
                )
        return len(rows)

    def _run(self, db, action, author, p):
        if action == "notifications":
            return list(
                map(
                    dict,
                    db.execute("""SELECT n.item,n.author,n.text,i.title FROM notes n
                JOIN items i ON i.id=n.item WHERE NOT i.deleted AND NOT n.resolved AND n.author!='我'
                ORDER BY n.created DESC LIMIT 50"""),
                )
            )
        if action in {"seq", "index"}:
            seq = db.execute("SELECT seq FROM counter").fetchone()[0]
            if action == "seq":
                return seq
            rows = db.execute(
                f"SELECT {SUMMARY} FROM items WHERE NOT deleted OR batch=id ORDER BY updated DESC,rowid DESC"
            )
            return dict(
                seq=seq,
                items=list(map(dict, rows)),
                prefs={
                    r[0]: json.loads(r[1]) for r in db.execute("SELECT * FROM settings")
                },
            )
        if action == "search":
            terms = str(p.get("query", "")).casefold().split()
            db.create_function(
                "matches", 1, lambda s: all(t in s.casefold() for t in terms)
            )
            rows = db.execute(f"""SELECT {SUMMARY} FROM items WHERE (NOT deleted OR batch=id)
                AND matches(title||' '||body) ORDER BY updated DESC""")
            return list(map(dict, rows))
        if action == "prefs":
            db.executemany(
                "INSERT OR REPLACE INTO settings VALUES(?,?)",
                [(k, json.dumps(v)) for k, v in p["values"].items()],
            )
            return True
        if action == "order":
            db.executemany(
                "UPDATE items SET pinned=? WHERE id=? AND pinned>0",
                enumerate(p["ids"], 1),
            )
            return True
        if action == "create":
            return self._item(db, self._add(db, p))
        if action == "import":
            return self._import(db, p)
        if action in {"trash", "restore", "move", "purge", "favorite", "pin"}:
            return self._bulk(db, action, p)
        key = p["id"]
        item = self._item(db, key)
        if action == "open":
            db.execute(
                "UPDATE items SET views=views+1,opened=? WHERE id=?", (now(), key)
            )
            item = self._item(db, key)
        if action in {"read", "open"}:
            item["comments"] = self._comments(db, key)
            item["children"] = [
                r[0]
                for r in db.execute(
                    "SELECT id FROM items WHERE parent=? AND NOT deleted", (key,)
                )
            ]
            return item
        if action == "binary":
            return db.execute("SELECT raw FROM items WHERE id=?", (key,)).fetchone()[0]
        if action == "edit":
            return self._edit(db, item, p, author)
        if action == "duplicate":
            return self._copy(db, key)
        if action == "history":
            return list(
                map(
                    dict,
                    db.execute(
                        "SELECT rev,title,updated,author FROM history WHERE item=? ORDER BY rev DESC",
                        (key,),
                    ),
                )
            )
        if action in {"version", "revert"}:
            row = db.execute(
                "SELECT * FROM history WHERE item=? AND rev=?", (key, p["version"])
            ).fetchone()
            if not row:
                raise ValueError("未找到此版本。")
            if action == "version":
                return dict(row)
            return self._edit(
                db,
                item,
                dict(dict(row), rev=p["rev"])
                if item["kind"] in EDITABLE
                else dict(title=row["title"], symbol=row["symbol"], rev=p["rev"]),
                author,
            )
        if action == "bundle":
            return self._bundle(db, key)
        if action == "comment":
            text = clean_text(p["text"]).strip()
            if not text:
                raise ValueError("请输入评论。")
            thread = p.get("thread", "")
            if (
                thread
                and not db.execute(
                    "SELECT id FROM notes WHERE item=? AND id=? AND thread=''",
                    (key, thread),
                ).fetchone()
            ):
                raise ValueError("未找到对应评论。")
            db.execute(
                "INSERT INTO notes VALUES(?,?,?,?,?,?,?,0)",
                (
                    new_id(),
                    key,
                    str(p.get("quote", ""))[:2000],
                    text,
                    author,
                    now(),
                    thread,
                ),
            )
        elif action == "resolve":
            db.execute(
                "UPDATE notes SET resolved=? WHERE item=? AND id=?",
                (bool(p["value"]), key, p["thread"]),
            )
        elif action == "remove_comment":
            db.execute(
                "DELETE FROM notes WHERE item=? AND (id=? OR thread=?)",
                (key, p["thread"], p["thread"]),
            )
        elif action != "comments":
            raise ValueError("不支持此操作。")
        return self._comments(db, key)

    @staticmethod
    def _comments(db, key):
        return list(
            map(
                dict,
                db.execute(
                    "SELECT * FROM notes WHERE item=? ORDER BY created,rowid", (key,)
                ),
            )
        )

    @staticmethod
    def _relink(body, ids):
        return re.sub(
            r"drifox-space:([0-9a-f]{32})",
            lambda m: "drifox-space:" + ids.get(m[1], m[1]),
            body,
        )

    def _copy(self, db, key):
        ids = {k: new_id() for k in self._tree(db, key)}
        for old, new in ids.items():
            r = self._item(db, old)
            if old == key:
                r["title"] += " 的副本"
            else:
                r["parent"] = ids[r["parent"]]
            r["body"] = self._relink(r["body"], ids)
            raw = db.execute("SELECT raw FROM items WHERE id=?", (old,)).fetchone()[0]
            self._add(db, r, raw=raw, key=new)
        return ids[key]

    def _bundle(self, db, key):
        """分享仅含可见项目和评论，不带历史版本或原始文件路径。"""
        output = io.BytesIO()
        rows = []
        with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as z:
            size = 0
            for k in self._tree(db, key):
                r = self._item(db, k)
                row = {
                    a: r[a] for a in ("id", "parent", "kind", "title", "body", "symbol")
                }
                row["notes"] = self._comments(db, k)
                size += r["size"]
                if size > MAX_FILE or len(rows) >= 2000:
                    raise ValueError("分享包超过 128 MiB 或 2000 个项目，请分开导出。")
                if r["kind"] in {"file", "image"}:
                    z.writestr(
                        k,
                        db.execute("SELECT raw FROM items WHERE id=?", (k,)).fetchone()[
                            0
                        ],
                    )
                rows.append(row)
            z.writestr("items.json", json.dumps(rows, ensure_ascii=False))
        return output.getvalue()

    def _import(self, db, p):
        raw = p["data"]
        title = p["title"]
        parent = p.get("parent", "")
        if len(raw) > MAX_FILE:
            raise ValueError("单个文件不能超过 128 MiB。")
        ext = Path(title).suffix.lower()
        if ext == ".dfspace":
            with zipfile.ZipFile(io.BytesIO(raw)) as z:
                if sum(i.file_size for i in z.infolist()) > MAX_FILE * 2:
                    raise ValueError("分享包过大。")
                rows = json.loads(z.read("items.json"))
                if not isinstance(rows, list) or not 1 <= len(rows) <= 2000:
                    raise ValueError("分享包内容无效。")
                ids = {r["id"]: new_id() for r in rows}
                if len(ids) != len(rows):
                    raise ValueError("分享包项目重复。")
                for i, r in enumerate(rows):
                    r["parent"] = (
                        ids[r["parent"]]
                        if i
                        else ("" if r["kind"] == "space" else parent)
                    )
                    r["body"] = self._relink(r["body"], ids)
                    data = z.read(r["id"]) if r["kind"] in {"file", "image"} else None
                    k = self._add(db, r, raw=data, key=ids[r["id"]], source="shared")
                    notes = r.get("notes", [])
                    threads = {n["id"]: new_id() for n in notes}
                    for n in notes:
                        db.execute(
                            "INSERT INTO notes VALUES(?,?,?,?,?,?,?,?)",
                            (
                                threads[n["id"]],
                                k,
                                str(n["quote"])[:2000],
                                clean_text(n["text"]),
                                "分享者",
                                int(n["created"]),
                                threads.get(n["thread"], ""),
                                bool(n["resolved"]),
                            ),
                        )
                return ids[rows[0]["id"]]
        kind = (
            "image"
            if ext in {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"}
            else "file"
        )
        body = ""
        if len(raw) <= MAX_TEXT and b"\x00" not in raw:
            try:
                body = raw.decode("utf-8-sig")
            except UnicodeDecodeError:
                pass
        return self._add(
            db,
            dict(parent=parent, kind=kind, title=title, body=body),
            raw=raw,
            source="created" if p.get("generated") else "uploaded",
        )


HOME = "https://chatgpt.com/space"


def space_url(value):
    """外部传入的链接只能定位到官方资料空间。"""
    from urllib.parse import unquote, urlsplit

    if not isinstance(value, str) or not value.startswith(HOME):
        return ""
    if any(ord(c) < 33 or c == "\\" for c in value):
        return ""
    parts = urlsplit(value)
    path = unquote(parts.path)
    if any(segment in (".", "..") for segment in path.split("/")) or chr(92) in path:
        return ""
    return value if parts.path == "/space" or parts.path.startswith("/space/") else ""
