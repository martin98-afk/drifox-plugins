# -*- coding: utf-8 -*-
"""值班数据落盘：判重表（seen.tsv）、日报（out/）、月度归档（digest/）。

契约（与值班章程对齐）：
- 日报每段以 `### <BV号>` 开头，配额按判重表与日报的唯一精选 BV 号合并计数
- 判重表一行一条：ts \t bvid \t title \t up \t status \t rpid \t root
  （status ∈ 挑了/跳过/评论；rpid/root 发评论后回填，供宿主复核）
"""
from __future__ import annotations

import datetime as _dt
import re
from pathlib import Path

from .paths import plugin_data_root

_TODAY = lambda: _dt.date.today().isoformat()  # noqa: E731


def _require_root(root: Path | None) -> Path:
    base = root or plugin_data_root()
    if not base:
        raise RuntimeError("数据目录不可用（storage.data_dir 能力未就绪）")
    return Path(base)


class DutyStore:
    def __init__(self, root: Path | None = None):
        self.root = _require_root(root)
        self.out_dir = self.root / "out"
        self.digest_dir = self.root / "digest"
        self.seen_path = self.root / "seen.tsv"
        self.out_dir.mkdir(parents=True, exist_ok=True)
        self.digest_dir.mkdir(parents=True, exist_ok=True)

    # ---------------- 日报 ----------------

    def report_path(self, day: str | None = None) -> Path:
        return self.out_dir / f"{day or _TODAY()}.md"

    def report_append(self, text: str) -> str:
        """追加日报并返回路径。值班轮契约：保底至少一行，绝不留空文件。"""
        path = self.report_path()
        with open(path, "a", encoding="utf-8") as f:
            f.write(text.rstrip() + "\n")
        return str(path)

    def count_picked_today(self) -> int:
        """精选数按今日唯一 BV 号计，兼容老日报并支持 none 档。"""
        today = _TODAY()
        picked = set()
        if self.seen_path.is_file():
            with open(self.seen_path, encoding="utf-8") as f:
                for line in f:
                    parts = line.rstrip("\n").split("\t")
                    if len(parts) >= 5 and parts[0] == today and parts[4] in {"挑了", "评论"} and parts[1]:
                        picked.add(parts[1])
        path = self.report_path(today)
        if path.is_file():
            with open(path, encoding="utf-8") as f:
                for line in f:
                    match = re.match(r"^###\s+(BV[0-9A-Za-z]+)(?=\s|$|[：:·—])", line)
                    if match:
                        picked.add(match.group(1))
        return len(picked)

    # ---------------- 判重表 ----------------

    def seen_append(self, bvid: str, title: str, up: str, status: str,
                    rpid: str = "", root: str = "", note: str = "") -> None:
        row = [_TODAY(), bvid, title.replace("\t", " "), up.replace("\t", " "),
               status, str(rpid), str(root), note.replace("\t", " ")]
        with open(self.seen_path, "a", encoding="utf-8") as f:
            f.write("\t".join(row) + "\n")

    def seen_seen(self, bvid: str) -> bool:
        return any(r.get("bvid") == bvid for r in self.seen_recent(limit=100000))

    def seen_recent(self, limit: int = 40, bvid: str = "") -> list[dict]:
        """最近 limit 条（新→旧）；给 bvid 则只查该条。"""
        if not self.seen_path.is_file():
            return []
        rows: list[dict] = []
        with open(self.seen_path, encoding="utf-8") as f:
            for line in f:
                parts = line.rstrip("\n").split("\t")
                if len(parts) < 5:
                    continue
                row = {
                    "date": parts[0], "bvid": parts[1], "title": parts[2],
                    "up": parts[3], "status": parts[4],
                    "rpid": parts[5] if len(parts) > 5 else "",
                    "root": parts[6] if len(parts) > 6 else "",
                    "note": parts[7] if len(parts) > 7 else "",
                }
                if bvid and row["bvid"] != bvid:
                    continue
                rows.append(row)
        rows.reverse()
        return rows[:limit] if limit else rows

    def my_recent_comments(self, days: int = 7) -> list[dict]:
        """最近 N 天自己发过评论的记录（回复评论前先查，别漏人）。"""
        cutoff = (_dt.date.today() - _dt.timedelta(days=days)).isoformat()
        return [r for r in self.seen_recent(limit=100000)
                if r["status"] == "评论" and r["rpid"] and r["date"] >= cutoff]

    # ---------------- 归档 ----------------

    def digest_sync_today(self, day: str | None = None) -> str:
        """把某天判重记录写入对应的月度分节；多轮值班更新同一分节。

        归档职责自 0.5.3 起从模型侧工具（bili_digest_append）收口到代码：
        模型只管 seen_append 记录，翻旧账用的归档由这里从判重表自动产出。
        """
        day = day or _TODAY()
        rows = [r for r in self.seen_recent(limit=100000) if r["date"] == day]
        heading = f"## {day}"
        path = self.digest_path(day)
        existing = path.read_text(encoding="utf-8") if path.is_file() else ""
        if not rows:
            return ""
        lines = [heading, ""]
        for r in reversed(rows):
            tail = f" · {r['note']}" if r.get("note") else ""
            lines.append(f"- {r['status']} | {r['bvid']} | {r['title']} | {r['up']}{tail}")
        # Replace exactly the day's heading section, not other days or top-level text.
        section = "\n".join(lines) + "\n\n"
        pattern = rf"^## {re.escape(day)}[ \t]*$\n.*?(?=^## |\Z)"
        if re.search(pattern, existing, flags=re.MULTILINE | re.DOTALL):
            updated = re.sub(pattern, lambda _: section, existing,
                             count=1, flags=re.MULTILINE | re.DOTALL)
        else:
            updated = (existing.rstrip() + "\n\n" if existing.strip() else "") + section
        if updated != existing:
            tmp = path.with_suffix(".tmp")
            tmp.write_text(updated, encoding="utf-8")
            tmp.replace(path)
        return str(path)

    def digest_path(self, day: str | None = None) -> Path:
        month = _dt.date.fromisoformat(day).strftime("%Y-%m") if day else _dt.date.today().strftime("%Y-%m")
        return self.digest_dir / f"{month}.md"

    def digest_append(self, text: str) -> str:
        path = self.digest_path()
        with open(path, "a", encoding="utf-8") as f:
            f.write(text.rstrip() + "\n")
        return str(path)
