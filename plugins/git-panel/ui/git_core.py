# -*- coding: utf-8 -*-
"""git-panel Git 操作封装层 — GitRepo / GitResult

统一封装所有 git 命令调用，卡片代码只面向 GitRepo 编程，
不再散落 subprocess 调用。

设计约束（闭包）：
- 仅依赖 stdlib（subprocess / re / dataclasses / logging），不导入 cards.py
- 单向依赖：cards.py → git_core.py
- 执行类方法返回 GitResult（ok/stdout/stderr/code）
- 查询类方法返回解析后的结构化数据（list / dict / str）
"""

import logging
import os
import re
import subprocess
from dataclasses import dataclass
from typing import List, Optional, Tuple

_log = logging.getLogger("git-panel")

GIT_TIMEOUT = 15      # 本地操作超时（秒）
NETWORK_TIMEOUT = 60  # 网络操作（push/pull/fetch）超时（秒）

# Windows 下隐藏 git 子进程控制台窗口，避免闪黑窗；
# POSIX 上该常量不存在，getattr 兜底 0（macOS/Linux 传 0 等价于不设置）
_HIDE_WINDOW_FLAG = getattr(subprocess, "CREATE_NO_WINDOW", 0)


# ========================================================================
# git 命令执行（唯一 subprocess 入口）
# ========================================================================


def _run_git(cwd: str, *args: str, strip: bool = True, timeout: int = GIT_TIMEOUT, input_text: Optional[str] = None) -> Tuple[str, str, int]:
    """执行 git 命令，返回 (stdout, stderr, returncode)

    strip=True 时去除输出首尾空白（默认，适合绝大多数命令）；
    porcelain 等需要保留前导空格的场景传 strip=False。
    """
    try:
        r = subprocess.run(
            ["git", "-C", cwd, "-c", "core.quotepath=false", *args],
            input=input_text.encode("utf-8") if input_text is not None else None,
            capture_output=True,
            timeout=timeout,
            creationflags=_HIDE_WINDOW_FLAG,
        )
        out = r.stdout.decode("utf-8", errors="replace")
        err = r.stderr.decode("utf-8", errors="replace")
        if strip:
            out, err = out.strip(), err.strip()
        return out, err, r.returncode
    except subprocess.TimeoutExpired:
        return "", f"timeout ({timeout}s)", -1
    except FileNotFoundError:
        return "", "git not found", -1
    except Exception as e:
        return "", str(e), -1


# ========================================================================
# 查询辅助（GitRepo 各方法复用）
# ========================================================================


def _is_git_repo(cwd: str) -> bool:
    if not cwd:
        return False
    _, _, code = _run_git(cwd, "rev-parse", "--is-inside-work-tree")
    return code == 0


def _get_branch(cwd: str) -> str:
    stdout, _, code = _run_git(cwd, "branch", "--show-current")
    if code == 0 and stdout:
        return stdout
    stdout, _, _ = _run_git(cwd, "rev-parse", "--short", "HEAD")
    if stdout:
        return f"(detached @ {stdout})"
    return ""


def _get_ahead_behind(cwd: str) -> Tuple[int, int]:
    stdout, _, _ = _run_git(cwd, "rev-list", "--left-right", "--count", "HEAD...@{u}")
    if stdout:
        parts = stdout.split()
        if len(parts) == 2:
            try:
                return int(parts[0]), int(parts[1])
            except ValueError:
                pass
    return 0, 0


def _get_diff(cwd: str, path: str, staged: bool = False, original: str = "") -> str:
    """获取单个文件的 diff"""
    args = ["diff", "--no-color", "--no-ext-diff", "--no-textconv", "--src-prefix=a/", "--dst-prefix=b/"]
    if staged:
        args.append("--cached")
    paths = [original, path] if original else [path]
    stdout, _, _ = _run_git(cwd, "--literal-pathspecs", *args, "--", *paths, strip=False)
    return stdout


def parse_show_output(text: str) -> dict:
    """解析 git show --format=fuller --stat 输出

    返回 {"hash", "author", "date", "message", "diff"}
    """
    result = {
        "hash": "",
        "author": "",
        "date": "",
        "message": "",
        "diff": "",
    }
    lines = text.splitlines()
    msg_lines: List[str] = []
    diff_start = None

    for i, line in enumerate(lines):
        if line.startswith("commit ") and not result["hash"]:
            result["hash"] = line.split()[1].strip()
        elif line.startswith("Author:"):
            result["author"] = line.split(":", 1)[1].strip()
        elif line.startswith(("CommitDate:", "AuthorDate:", "Date:")) and not result["date"]:
            result["date"] = line.split(":", 1)[1].strip()
        elif line.startswith("diff --git"):
            diff_start = i
            break
        elif line.startswith("    ") and not diff_start:
            # 缩进的 message 正文
            stripped = line[4:]
            if stripped:
                msg_lines.append(stripped)

    result["message"] = "\n".join(msg_lines)
    if diff_start is not None:
        result["diff"] = "\n".join(lines[diff_start:])
    return result

def file_hunks(diff: str) -> list[tuple[str, str]]:
    """保留原始行尾，从普通文本文件补丁中提取可独立应用的改动块。"""
    if "\ufffd" in diff or not diff.startswith("diff --git "):
        return []
    boundaries = list(re.finditer(r"^@@ -\d+(?:,\d+)? \+\d+(?:,\d+)? @@[^\n]*", diff, re.M))
    if not boundaries:
        return []
    header = diff[:boundaries[0].start()]
    if not re.fullmatch(r"diff --git [^\n]+\nindex [^\n]+\n--- [^\n]+\n\+\+\+ [^\n]+\n", header):
        return []
    hunks = []
    for i, match in enumerate(boundaries):
        end = boundaries[i + 1].start() if i + 1 < len(boundaries) else len(diff)
        hunks.append((match.group().strip(), header + diff[match.start():end]))
    return hunks


def _get_stashes(cwd: str) -> List[dict]:
    """获取 stash 列表 [{"ref", "message", "index"}]"""
    stdout, _, code = _run_git(cwd, "stash", "list")
    if code != 0 or not stdout:
        return []
    result = []
    for line in stdout.splitlines():
        parts = line.split(": ", 1)
        ref = parts[0] if len(parts) > 0 else ""
        msg = parts[1] if len(parts) > 1 else ""
        idx = 0
        m = re.search(r"stash@\{(\d+)\}", ref)
        if m:
            idx = int(m.group(1))
        result.append({"ref": ref, "message": msg, "index": idx})
    return result


def _get_branches(cwd: str) -> List[dict]:
    """获取分支列表 [{"name", "current", "checked_out_elsewhere"}]"""
    # strip=False：非当前分支行以两个空格开头，整体 strip 会吞掉首行
    # 前导空格，导致 line[2:] 错误截断分支名（如 master → ster）
    # `+` 前缀：该分支在链接 worktree 中检出（git branch 文档约定）。
    # 必须剥离，否则 `+` 被当成分支名 → 显示错误 + 切换执行
    # `git checkout "+ name"` 必然失败。
    stdout, _, code = _run_git(cwd, "branch", strip=False)
    if code != 0 or not stdout:
        return []
    result = []
    for line in stdout.splitlines():
        line = line.strip()
        if not line:
            continue
        if line.startswith("*"):
            name, is_current, checked_out_elsewhere = line[1:].strip(), True, False
        elif line.startswith("+"):
            name, is_current, checked_out_elsewhere = line[1:].strip(), False, True
        else:
            name, is_current, checked_out_elsewhere = line, False, False
        result.append({
            "name": name,
            "current": is_current,
            "checked_out_elsewhere": checked_out_elsewhere,
        })
    return result


# ========================================================================
# GitResult / GitRepo
# ========================================================================


@dataclass
class GitResult:
    """git 命令执行结果"""

    ok: bool
    stdout: str = ""
    stderr: str = ""
    code: int = -1

    @staticmethod
    def from_run(stdout: str, stderr: str, code: int) -> "GitResult":
        return GitResult(ok=code == 0, stdout=stdout, stderr=stderr, code=code)

    @property
    def error_message(self) -> str:
        """适合展示给用户的错误摘要（固定回退，不回退 stdout）"""
        return self.stderr or "未知错误（stderr 为空）"


class GitRepo:
    """面向一个仓库目录的 git 命令封装"""

    def __init__(self, cwd: str):
        self.cwd = cwd

    # ── 底层 ──

    def _run(self, *args: str, strip: bool = True, timeout: int = GIT_TIMEOUT) -> GitResult:
        stdout, stderr, code = _run_git(self.cwd, *args, strip=strip, timeout=timeout)
        return GitResult.from_run(stdout, stderr, code)

    # ── 状态 ──

    def worktree_root(self) -> GitResult:
        return self._run("rev-parse", "--show-toplevel")

    def init(self) -> GitResult:
        return self._run("init")

    def is_git_repo(self) -> bool:
        return _is_git_repo(self.cwd)

    def branch(self) -> str:
        """当前分支名（detached 时返回短 hash）"""
        return _get_branch(self.cwd)

    def ahead_behind(self) -> Tuple[int, int]:
        """与 upstream 的 (ahead, behind)"""
        return _get_ahead_behind(self.cwd)

    def status(self) -> List[Tuple[str, str]]:
        """文件变更列表 [(path, xy_code)]，xy 为 porcelain 两位状态码"""
        # strip=False：porcelain 输出以空格表示工作区列，必须保留前导空格；
        # --no-optional-locks：只读刷新不写 index，避免与暂存等写操作并发抢锁
        res = self._run("--no-optional-locks", "status", "--porcelain", "-u", strip=False)
        if not res.ok or not res.stdout:
            return []
        result = []
        for line in res.stdout.splitlines():
            if not line.strip():
                continue
            x, y = line[0], line[1]
            path = line[3:].strip()
            result.append((path, f"{x}{y}"))
        return result

    def status_v2(self) -> dict:
        """git status --porcelain=v2 --branch：一次子进程拿齐

        分支名 / ahead / behind / 文件变更列表，
        将 branch + ahead_behind + status 三次子进程合并为一次（刷新提速）。
        返回 {"branch", "ahead", "behind", "items"}，items 结构与 status_items 一致。
        """
        out = {"branch": "", "ahead": 0, "behind": 0, "items": [], "error": ""}
        # strip=False：变更行 path 前后空白有语义，不能 strip
        res = self._run("--no-optional-locks", "status", "--porcelain=v2", "--branch",
                        "--untracked-files=all", "-z", strip=False)
        if not res.ok:
            out["error"] = res.error_message
            return out
        oid = ""
        branch_head = ""
        records = iter(res.stdout.split("\0"))
        for line in records:
            if line.startswith("# branch.oid "):
                oid = line[len("# branch.oid "):].strip()
            elif line.startswith("# branch.head "):
                branch_head = line[len("# branch.head "):].strip()
            elif line.startswith("# branch.upstream "):
                out["upstream"] = line[len("# branch.upstream "):]
            elif line.startswith("# branch.ab "):
                parts = line.split()  # ['#', 'branch.ab', '+1', '-0']
                if len(parts) == 4:
                    try:
                        out["ahead"] = int(parts[2].lstrip("+"))
                        out["behind"] = int(parts[3].lstrip("-"))
                    except ValueError:
                        pass
            elif line.startswith("1 "):
                # 1 <XY> <sub> <mH> <mI> <mW> <hH> <hI> <path>
                f = line[2:].split(" ", 7)
                if len(f) == 8:
                    self._append_v2_item(out["items"], f[0], f[7])
            elif line.startswith("2 "):
                # -z 将原路径放在下一条记录，当前记录含额外的相似度字段。
                f = line[2:].split(" ", 8)
                original = next(records, "")
                if len(f) == 9:
                    self._append_v2_item(out["items"], f[0], f[8], original)
            elif line.startswith("u "):
                # u <XY> <sub> <m1> <m2> <m3> <mW> <h1> <h2> <h3> <path>
                f = line[2:].split(" ", 9)
                if len(f) == 10:
                    out["items"].append(
                        {"path": f[9], "status": f[0], "staged": False}
                    )
            elif line.startswith("? "):
                out["items"].append({"path": line[2:], "status": "??", "staged": False})
        if branch_head and branch_head != "(detached)":
            out["branch"] = branch_head
        elif branch_head == "(detached)":
            out["branch"] = f"(detached @ {oid[:7]})" if oid else "(detached)"
        return out

    @staticmethod
    def _append_v2_item(items: List[dict], xy: str, path: str, original: str = ""):
        """porcelain v2 的 XY 码 → 与 v1 status_items 同构的条目（. 表示无变更）"""
        x, y = (xy[0], xy[1]) if len(xy) >= 2 else (".", ".")
        if x != ".":
            item = {"path": path, "status": x, "staged": True}
            if original and x in {"R", "C"}:
                item["original_path"] = original
            items.append(item)
        if y != ".":
            items.append({"path": path, "status": y, "staged": False})

    def status_items(self) -> List[dict]:
        """文件变更列表 [{"path", "status", "staged"}]（UI 渲染用）

        冲突文件（XY 为 UU/AA/DD/DU/UD/AU/UA）合并为单个条目，
        status 为两位组合码，便于 UI 识别冲突状态。
        """
        CONFLICT_CODES = {"UU", "AA", "DD", "DU", "UD", "AU", "UA"}
        items: List[dict] = []
        for path, xy in self.status():
            x, y = xy[0], xy[1]
            # 未跟踪文件（??）优先处理，避免重复
            if x == "?" and y == "?":
                items.append({"path": path, "status": "??", "staged": False})
                continue
            # 冲突状态：合并为单个条目（两位组合码）
            if xy in CONFLICT_CODES:
                items.append({"path": path, "status": xy, "staged": False})
                continue
            # 暂存区变更（X != ' '）
            if x != " ":
                items.append({"path": path, "status": x, "staged": True})
            # 工作区变更（Y != ' '）
            if y != " ":
                items.append({"path": path, "status": y, "staged": False})
        return items

    # ── 暂存 / 放弃 ──

    def _index_paths(self, command, paths):
        if not paths:
            return GitResult(False, stderr="未选择文件")
        if sum(len(path) + 3 for path in paths) < 12000:
            return self._run("--literal-pathspecs", *command, "--", *paths)
        result = _run_git(self.cwd, "--literal-pathspecs", *command,
                          "--pathspec-from-file=-", "--pathspec-file-nul",
                          input_text="\0".join(paths) + "\0")
        return GitResult.from_run(*result)

    def add_all(self) -> GitResult:
        return self._run("add", "-A")

    def add(self, paths: List[str]) -> GitResult:
        """兼容旧调用方使用 ["-A"] 暂存全部的写法。"""
        return self.add_all() if paths == ["-A"] else self.stage_paths(paths)

    def stage_paths(self, paths: List[str]) -> GitResult:
        """按文件名原样暂存选中的路径。"""
        return self._index_paths(["add"], paths)

    def restore_staged(self, paths: List[str]) -> GitResult:
        """取消暂存（paths 可为 ["."] 表示全部）

        路径形式的 reset 只更新暂存区，也适用于首次提交之前的空仓库。
        """
        if not paths:
            return GitResult(False, "", "未选择要取消暂存的路径")
        return self._index_paths(["reset", "-q"], paths)

    def checkout_discard(self, paths: List[str]) -> GitResult:
        """放弃已跟踪文件的工作区修改"""
        return self._index_paths(["checkout"], paths)

    def clean_untracked(self, paths: List[str]) -> GitResult:
        """删除未跟踪文件"""
        # clean 不支持 --pathspec-from-file；限制每条命令的参数长度。
        pending = []
        length = 0
        for path in paths:
            if pending and length + len(path) > 12000:
                result = self._run("--literal-pathspecs", "clean", "-f", "--", *pending)
                if not result.ok:
                    return result
                pending.clear()
                length = 0
            pending.append(path)
            length += len(path) + 3
        if not pending:
            return GitResult(False, stderr="未选择文件")
        return self._run("--literal-pathspecs", "clean", "-f", "--", *pending)

    def discard_entries(self, entries) -> GitResult:
        """只处理确认过的工作区条目，避免状态刷新前误删新出现的文件。"""
        snapshot = self.status_v2()
        if snapshot["error"]:
            return GitResult(False, stderr=snapshot["error"])
        current = {(i["path"], i["status"]) for i in snapshot["items"] if not i["staged"]}
        if not entries or any((i["path"], i["status"]) not in current for i in entries):
            return GitResult(False, stderr="目录中的更改已变化，请刷新后重试。")
        tracked = [i["path"] for i in entries if i["status"] != "??"]
        untracked = [i["path"] for i in entries if i["status"] == "??"]
        if tracked:
            result = self.checkout_discard(tracked)
            if not result.ok:
                return result
        return self.clean_untracked(untracked) if untracked else GitResult(ok=True)

    def discard_unstaged_all(self) -> GitResult:
        """放弃所有未暂存修改：已跟踪文件工作区修改恢复 + 未跟踪文件删除。

        - 已暂存内容（index）不受影响
        - 已跟踪文件：git checkout -- . 恢复工作区（仅当存在已跟踪未暂存修改时执行）
        - 未跟踪文件/目录：git checkout 不处理，需 git clean -fd 删除
        """
        items = self.status_items()
        unstaged = [i for i in items if not i["staged"]]
        untracked = [i["path"] for i in unstaged if i["status"] == "??"]
        tracked_unstaged = [i for i in unstaged if i["status"] != "??"]
        if tracked_unstaged:
            res = self.checkout_discard(["."])
            if not res.ok:
                return res
        if untracked:
            # 全量删除未跟踪文件与目录（不含 .gitignore 忽略项），
            # 与 status -u 报告的 ?? 集合一致，-d 保证空目录也被清理
            return self._run("clean", "-fd")
        return GitResult(ok=True)

    # ── 提交 ──

    def commit(self, message: str = "", amend: bool = False) -> GitResult:
        """提交；amend=True 且 message 为空时使用 --no-edit"""
        if amend:
            if message:
                return self._run("commit", "--amend", "-m", message)
            return self._run("commit", "--amend", "--no-edit")
        return self._run("commit", "-m", message)

    # ── Stash ──

    def stash_push(self, msg: str = "WIP") -> GitResult:
        return self._run("stash", "push", "-m", msg)

    def stash_list(self) -> List[dict]:
        """[{"ref", "message", "index"}]"""
        return _get_stashes(self.cwd)

    def stash_apply(self, idx: int = 0) -> GitResult:
        return self._run("stash", "apply", f"stash@{{{idx}}}")

    def stash_pop(self, idx: int = 0) -> GitResult:
        return self._run("stash", "pop", f"stash@{{{idx}}}")

    def stash_drop(self, idx: int = 0) -> GitResult:
        return self._run("stash", "drop", f"stash@{{{idx}}}")

    def stash_show(self, idx: int = 0) -> GitResult:
        """查看 stash 的完整 diff（git stash show -p）"""
        return self._run("stash", "show", "--no-color", "--no-ext-diff", "--no-textconv", "-p", f"stash@{{{idx}}}", strip=False)

    # ── 分支 ──

    def branch_list(self) -> List[dict]:
        """[{"name", "current"}]"""
        return _get_branches(self.cwd)

    def branch_checkout(self, name: str) -> GitResult:
        return self._run("checkout", name)

    def branch_create(self, name: str) -> GitResult:
        """创建并切换到新分支"""
        return self._run("checkout", "-b", name)

    def branch_delete(self, name: str) -> GitResult:
        return self._run("branch", "-d", name)

    # ── 提交操作（提交历史右键） ──

    def checkout_commit(self, hash_: str) -> GitResult:
        """检出指定提交（detached HEAD）"""
        return self._run("checkout", hash_)

    def revert_commit(self, hash_: str) -> GitResult:
        """还原指定提交（生成一条逆向提交，不经编辑器）"""
        return self._run("revert", "--no-edit", hash_)

    def reset_commit(self, hash_: str, mode: str = "mixed") -> GitResult:
        """重置当前分支到指定提交（mode: soft / mixed / hard）"""
        return self._run("reset", f"--{mode}", hash_)

    # ── 同步（push / pull / fetch，网络超时 60s） ──

    def push(self) -> GitResult:
        """推送；仅当无 upstream 时自动重试 git push --set-upstream origin HEAD"""
        res = self._run("push", timeout=NETWORK_TIMEOUT)
        if res.ok:
            return res
        err = res.stderr.lower()
        if any(k in err for k in ("no upstream", "set-upstream",
                                  "has no upstream", "current branch")):
            retry = self._run("push", "--set-upstream", "origin", "HEAD",
                              timeout=NETWORK_TIMEOUT)
            if retry.ok:
                return retry
        return res

    def pull_rebase(self) -> GitResult:
        """pull --rebase --autostash。

        - rebase 冲突：返回原错误（不静默回退），提示用户 git rebase --continue
        - 其他失败（网络/认证等）：回退普通 git pull
        """
        res = self._run("pull", "--rebase", "--autostash", timeout=NETWORK_TIMEOUT)
        if res.ok:
            return res
        err = res.stderr.lower()
        if any(k in err for k in ("conflict", "could not apply", "rebase in progress")):
            return res
        _log.warning("[git-panel] pull --rebase 失败（%s），回退普通 pull", res.error_message)
        fallback = self._run("pull", timeout=NETWORK_TIMEOUT)
        if fallback.ok:
            return fallback
        _log.warning("[git-panel] 普通 pull 也失败（%s）", fallback.error_message)
        return fallback

    def fetch(self) -> GitResult:
        return self._run("fetch", "--all", "--prune", timeout=NETWORK_TIMEOUT)

    # ── 日志 ──

    def outgoing(self, limit: int) -> set[str]:
        """只标本分支相对跟踪上游的提交。"""
        result = self._run("log", "--format=%h", "--topo-order", f"-n{limit}", "@{u}..HEAD", "--")
        return set(result.stdout.splitlines()) if result.ok else set()

    def log(self, n: int = 30, graph: bool = False, skip: int = 0, *, stats=True) -> List[dict]:
        """提交历史，含每 commit 文件统计（--numstat）；skip 用于「加载更多」翻页

        --topo-order 必须：提交图的 lanes 算法假定「父提交在子提交之后出现」。
        git log --all 默认是反向时间序，rebase/cherry-pick 或跨分支时间交错时
        会出现子提交早于父提交，lanes 记账直接错乱。
        """
        fmt = "--format=%h%x1f%an%x1f%ai%x1f%s%x1f%D%x1f%p"
        args = ["log", f"-n{n}", fmt, "--topo-order", "--all"]
        if stats:
            args.insert(3, "--numstat")
        if graph:
            args.insert(1, "--graph")
        if skip > 0:
            args.insert(2, f"--skip={skip}")
        res = self._run(*args)
        if not res.ok or not res.stdout:
            return []
        result: List[dict] = []
        for line in res.stdout.splitlines():
            if "\x1f" in line:
                item = self._parse_log_line(line, graph)
                if item:
                    result.append(item)
            elif "\t" in line and result:
                self._append_numstat(result[-1], line)
        return result

    @staticmethod
    def _append_numstat(item: dict, line: str) -> None:
        """把 --numstat 行归入当前 commit（add/del，二进制计 0）"""
        parts = line.split("\t")
        if len(parts) < 3:
            return
        try:
            add = int(parts[0])
        except ValueError:
            add = 0
        try:
            dele = int(parts[1])
        except ValueError:
            dele = 0
        item["stat_files"].append(
            {"path": "\t".join(parts[2:]), "add": add, "del": dele}
        )
        item["stat_add"] += add
        item["stat_del"] += dele

    @staticmethod
    def _parse_log_line(line: str, graph: bool) -> Optional[dict]:
        graph_prefix = ""
        rest = line
        if graph:
            # 剥离行首图形前缀（* | / \ 及空格），如 "* "、"| * "
            m = re.match(r"^([|*/\\\s]*?)(?=[0-9a-f]{4,40}\x1f)", line)
            if m:
                graph_prefix = m.group(0).rstrip()
                rest = line[len(m.group(0)):]
        parts = rest.split("\x1f")
        if len(parts) < 4:
            return None
        hash_, author, date_raw, subject = parts[0], parts[1], parts[2], parts[3]
        refs = parts[4] if len(parts) > 4 else ""
        parents = parts[5].split() if len(parts) > 5 else []
        date = date_raw[:10] if date_raw and len(date_raw) >= 10 else date_raw
        return {
            "hash": hash_,
            "author": author,
            "date": date,
            "date_iso": date_raw or "",
            "subject": subject,
            "refs": refs,
            "parents": parents,
            "graph": graph_prefix,
            "stat_files": [],
            "stat_add": 0,
            "stat_del": 0,
        }

    # ── Diff ──

    def diff(self, path: str, staged: bool = False, original: str = "") -> str:
        return _get_diff(self.cwd, path, staged, original)

    def review_patch(self, path, staged, status, original="") -> GitResult:
        """由 Git 生成标准补丁，未跟踪文件同样保留空文件、二进制和符号链接语义。"""
        flags = ("--no-color", "--no-ext-diff", "--no-textconv", "--src-prefix=a/", "--dst-prefix=b/")
        if status == "??":
            result = self._run("diff", *flags, "--no-index", "--", "/dev/null", path, strip=False)
            if result.code == 1 and result.stdout:
                result.ok = True
            return result
        paths = [original, path] if original else [path]
        return self._run("--literal-pathspecs", "diff", *flags, *(["--cached"] if staged else []),
                         "--", *paths, strip=False)

    def update_hunk(self, path: str, staged: bool, patch: str) -> GitResult:
        """刷新校验选中的补丁，只更新索引。过期的改动块交由用户重新选择。"""
        if not any(part == patch for _, part in file_hunks(self.diff(path, staged))):
            return GitResult(False, stderr="文件差异已变化，请重新打开差异并选择改动块。")
        args = ["apply", "--cached", "--whitespace=nowarn"]
        if staged:
            args.append("--reverse")
        return GitResult.from_run(*_run_git(self.cwd, *args, "-", input_text=patch))

    def diff_staged(self) -> str:
        """获取暂存区全量 diff（AI 生成提交描述用）"""
        stdout, _, _ = _run_git(self.cwd, "diff", "--cached")
        return stdout

    def staged_file_diffs(self, per_file_limit: int = 20000) -> List[dict]:
        """暂存区逐文件 diff 与改动行数统计（AI 生成提交描述用）

        相比 diff_staged 的整体字符截断，按文件边界切分：单文件超限才截断并
        打显式标记，按改动量降序返回，保证影响大的文件优先进入 token 预算。

        返回 [{"path", "status", "add", "del", "diff", "truncated"}]。
        用 --numstat 一次拿统计（二进制文件 add/del 为 '-' → 记 0）。
        """
        numstat, _, _ = _run_git(self.cwd, "diff", "--cached", "--numstat")
        stats: dict = {}
        order: List[str] = []
        for line in (numstat or "").splitlines():
            parts = line.split("\t")
            if len(parts) < 3:
                continue
            add_raw, del_raw, path = parts[0], parts[1], parts[2]
            add = int(add_raw) if add_raw.isdigit() else 0
            dele = int(del_raw) if del_raw.isdigit() else 0
            stats[path] = (add, dele)
            order.append(path)
        name_status, _, _ = _run_git(self.cwd, "diff", "--cached", "--name-status")
        status_map: dict = {}
        for line in (name_status or "").splitlines():
            parts = line.split("\t")
            if len(parts) >= 2:
                # 重命名：R100\told\tnew，取新路径
                status_map[parts[-1]] = parts[0][:1]
        result: List[dict] = []
        for path in order:
            diff_out, _, _ = _run_git(self.cwd, "diff", "--cached", "--", path)
            truncated = len(diff_out) > per_file_limit
            if truncated:
                diff_out = (
                    diff_out[:per_file_limit]
                    + f"\n... [此文件 diff 已截断，原始 {len(diff_out)} 字符]\n"
                )
            add, dele = stats.get(path, (0, 0))
            result.append({
                "path": path,
                "status": status_map.get(path, "M"),
                "add": add,
                "del": dele,
                "diff": diff_out,
                "truncated": truncated,
            })
        # 改动量降序：大改动优先占用预算，避免路径字母序偏差
        result.sort(key=lambda f: (f["add"] + f["del"]), reverse=True)
        return result

    def recent_subjects(self, n: int = 5, author: str = "") -> List[str]:
        """最近 n 条提交的首行标题（AI 生成提交描述时作风格样例）

        author 非空时只取该作者的提交（学「我的」写法）。
        """
        args = ["log", f"-n{n}", "--pretty=%s"]
        if author:
            args.append(f"--author={author}")
        stdout, _, _ = _run_git(self.cwd, *args)
        return [ln.strip() for ln in (stdout or "").splitlines() if ln.strip()]

    def user_name(self) -> str:
        """本地配置的提交者名字（取不到返回空串）"""
        stdout, _, _ = _run_git(self.cwd, "config", "user.name")
        return (stdout or "").strip()

    def file_content(self, path: str) -> str:
        """读取工作区文件内容（未跟踪文件预览用）。

        失败返回空字符串（如文件不存在 / 二进制乱码由 errors=replace 兜底）。
        """
        try:
            full = os.path.join(self.cwd, path)
            with open(full, "r", encoding="utf-8", errors="replace") as f:
                return f.read()
        except OSError:
            return ""

    def show_commit(self, hash_: str) -> GitResult:
        """查看单个 commit 的完整信息与 diff（git show --format=fuller）"""
        return self._run("show", "--no-color", "--no-ext-diff", "--no-textconv", "--diff-merges=first-parent", "--format=fuller", hash_, "--", strip=False)

    def show_commit_file(self, hash_: str, path: str) -> GitResult:
        """查看单个 commit 中单个文件的 diff（fuller 格式：含作者/日期/描述元信息）"""
        return self._run("--literal-pathspecs", "show", "--no-color", "--no-ext-diff", "--no-textconv",
                         "--diff-merges=first-parent", "--format=fuller", hash_, "--", path, strip=False)

    # ── 冲突解决 ──

    def checkout_ours(self, path: str) -> GitResult:
        """冲突解决：采用当前分支（ours）版本"""
        return self._run("checkout", "--ours", "--", path)

    def checkout_theirs(self, path: str) -> GitResult:
        """冲突解决：采用合并来源（theirs）版本"""
        return self._run("checkout", "--theirs", "--", path)
