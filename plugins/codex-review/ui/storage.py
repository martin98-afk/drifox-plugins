"""偏好和本地待提交评论按平台账号分区，版本变化后不会套用旧行号。"""

import hashlib
import json
import os
import tempfile
from pathlib import Path


class Store:
    def __init__(self, base):
        self.base = Path(base) / "plugin_data" / "codex-review"
        self.base.mkdir(mode=0o700, parents=True, exist_ok=True)

    def github_source(self):
        try:
            return (self.base / "github-source").read_text(encoding="utf-8").strip()
        except FileNotFoundError:
            return "auto"

    def set_github_source(self, source):
        if source not in ("auto", "drifox", "oauth", "cli", "guest"):
            raise ValueError("未知的 GitHub 登录方式。")
        with tempfile.NamedTemporaryFile(mode="w", dir=self.base, delete=False, encoding="utf-8") as stream:
            stream.write(source)
        os.replace(stream.name, self.base / "github-source")

    def path(self, accounts, data=None):
        if data:
            provider = "github" if data["url"].startswith("https://github.com/") else "gitlab"
            scope = [accounts.get(provider, {}).get("id"), data["url"], data["head"], data["base"]]
        else:
            scope = [(key, value.get("id")) for key, value in sorted(accounts.items())]
        key = hashlib.sha256(json.dumps(scope).encode()).hexdigest()
        return self.base / (("draft-" if data else "view-") + key + ".json")

    def read(self, accounts, data=None):
        try:
            values = json.loads(self.path(accounts, data).read_text(encoding="utf-8"))
            fields = ("drafts", "review", "viewed", "read") if data else ("pinned", "recent", "prefs")
            return {key: values[key] for key in fields if key in values}
        except (OSError, ValueError, TypeError):
            return {}

    def write(self, accounts, values, draft=False):
        target = self.path(accounts, values if draft else None)
        if draft and not (values["drafts"] or values["review"] or values.get("viewed") or values.get("read")):
            target.unlink(missing_ok=True)
            return
        fields = ("drafts", "review", "viewed", "read") if draft else ("pinned", "recent", "prefs")
        with tempfile.NamedTemporaryFile(mode="w", dir=self.base, delete=False, encoding="utf-8") as stream:
            json.dump({key: values[key] for key in fields if key in values}, stream, ensure_ascii=False)
        os.replace(stream.name, target)
