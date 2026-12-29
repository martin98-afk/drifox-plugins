# -*- coding: utf-8 -*-
"""sag_tools —— 把随包的 SAG 检索运行时暴露成 4 个工具。

## 为什么是 tools 而不是 mcp
插件自带 `deps/<platform>/sag(.exe)`，直接子进程调用即可，不需要另起 MCP
服务进程。tools 的 `register(registry)` 由宿主在 ToolRegistry 首次消费时调用，
零额外生命周期管理。

## 一个必踩的坑：stdin 必须给 DEVNULL
`sag` 首次运行会走交互式配置引导（隐藏输入 JEV key）。在管道/无 TTY 环境下
它不报错也不返回，直接卡死——`sag add` / `sag list` 全部命中。
所有调用统一 `stdin=subprocess.DEVNULL`，CLI 立刻走非交互分支。

## 输出编码
`sag --json` 输出 UTF-8。Windows 上必须显式 `encoding="utf-8"`，否则按
locale(GBK) 解码会在中文内容上抛 UnicodeDecodeError。

## deep 模式的真实约束
`--mode deep` 需要 JEV 决策模型（TypeSafe AI 的托管 API，无本地权重）。
未配置时 CLI 返回明确提示，这里把它原样转给用户，并提示改用 fast。
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from drifox_zero.sdk import ToolResult

#: 插件根目录（本文件在 <plugin>/tools/ 下）
PLUGIN_ROOT = Path(__file__).resolve().parent.parent
#: 与 build_plugin_tarballs.py 的平台目录口径一致
_PLATFORM = {"win32": "win32", "darwin": "darwin"}.get(sys.platform, "linux")
#: 随包 CLI 路径
BIN = PLUGIN_ROOT / "deps" / _PLATFORM / ("sag.exe" if _PLATFORM == "win32" else "sag")

_MISSING = (
    f"内置 SAG 运行时缺失：{BIN}\n"
    "插件安装不完整（当前平台的 deps 产物未生成）。重装插件，或联系插件作者确认该平台已构建。"
)


def _run(args: list[str], timeout: int, cwd: str | None = None) -> tuple[dict | list | None, str]:
    """跑一次 sag，返回 (解析后的 JSON, 错误文本)。"""
    if not BIN.is_file():
        return None, _MISSING
    try:
        proc = subprocess.run(
            [str(BIN), *args],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=timeout,
            cwd=cwd or None,
        )
    except subprocess.TimeoutExpired:
        return None, f"sag 超时（{timeout}s）：{' '.join(args)}"
    except OSError as exc:
        return None, f"启动 sag 失败：{exc}"

    out = (proc.stdout or b"").decode("utf-8", errors="replace").strip()
    err = (proc.stderr or b"").decode("utf-8", errors="replace").strip()
    if proc.returncode != 0:
        return None, (err or out or f"sag 退出码 {proc.returncode}")
    if not out:
        return None, err or "sag 无输出"
    try:
        return json.loads(out), ""
    except json.JSONDecodeError:
        # 少数分支（如 deep 未配置）走纯文本，原样回传
        return None, out


def _all_roots(cwd=None) -> list[str]:
    """取知识库里所有已索引目录。

    `sag` 的默认 scope 是**当前工作目录**：在不在索引里的目录下调用 search，
    会静默返回空结果。所以不传 paths 时必须显式把全部根目录喂给 --path。
    """
    payload, err = _run(["list", "--json"], timeout=60, cwd=cwd)
    if not isinstance(payload, list):
        raise ValueError(err or "无法读取知识库列表，请先运行 sag_list")
    return [item["path"] for item in payload if isinstance(item, dict) and item.get("path")]


def _fmt_search(payload: dict) -> str:
    results = payload.get("results") or []
    if not results:
        return "没有命中。可换关键词，或确认目标目录已加入知识库（sag_list 可查）。"
    lines = []
    for item in results:
        path = item.get("path") or item.get("absolute_path") or "?"
        heading = item.get("heading") or ""
        start = item.get("start_line")
        end = item.get("end_line")
        where = f"{path}"
        if heading:
            where += f" · {heading}"
        if start is not None:
            where += f" · L{start}" + (f"-{end}" if end and end != start else "")
        content = (item.get("content") or "").strip()
        lines.append(f"[{where}]\n{content}")
    tail = "\n（结果已截断，可提高 limit 或收窄 paths）" if payload.get("truncated") else ""
    return "\n\n".join(lines) + tail


def _fmt_grep(payload: dict) -> str:
    results = payload.get("results") or []
    if not results:
        return "没有匹配。"
    lines = []
    for item in results:
        path = item.get("path") or "?"
        start = item.get("start_line")
        end = item.get("end_line")
        where = f"{path} · L{start}" + (f"-{end}" if end and end != start else "")
        content = (item.get("content") or "").strip()
        lines.append(f"[{where}]\n{content}" if content else f"[{where}]")
    return "\n\n".join(lines)


def _fmt_list(payload: list) -> str:
    if not payload:
        return "知识库为空。先用 sag_add 加入一个目录。"
    lines = []
    for item in payload:
        name = item.get("name") or "?"
        path = item.get("path") or "?"
        status = item.get("status") or "?"
        count = item.get("count")
        err = item.get("error")
        row = f"{name} · {status} · {count} 个文件 · {path}"
        if err:
            row += f" · 错误：{err}"
        lines.append(row)
    return "\n".join(lines)


def _cwd(tool_ctx):
    return tool_ctx.get("workdir") if isinstance(tool_ctx, dict) else getattr(tool_ctx, "workdir", None)


def _search_scope(tool_ctx, kwargs, default_limit):
    raw_limit = kwargs.get("limit", default_limit)
    args = []
    if raw_limit is not None:
        try:
            limit = int(raw_limit)
            if limit < 1:
                raise ValueError
        except (ValueError, TypeError, OverflowError):
            raise ValueError("limit 必须是正整数") from None
        args += ["-m", str(limit)]
    paths = kwargs.get("paths") or _all_roots(_cwd(tool_ctx))
    if isinstance(paths, str):
        paths = [paths]
    if not isinstance(paths, (tuple, list)):
        raise ValueError("paths 请传目录路径或目录列表")
    paths = dict.fromkeys(str(path).strip() for path in paths if path and str(path).strip())
    if not paths:
        raise ValueError("知识库为空。先用 sag_add 把一个目录加入知识库。")
    for path in paths:
        args += ["--path", path]
    return args


def _sag_search(tool_ctx, **kwargs):
    query = (kwargs.get("query") or "").strip()
    if not query:
        return ToolResult(False, content="query 不能为空")
    mode = kwargs.get("mode") or "fast"
    if mode not in ("fast", "deep"):
        return ToolResult(False, content="mode 只能是 fast 或 deep")
    try:
        args = [query, "--mode", mode, "--json"] + _search_scope(tool_ctx, kwargs, 10)
    except ValueError as exc:
        return ToolResult(False, error=str(exc))
    payload, err = _run(args, timeout=120, cwd=_cwd(tool_ctx))
    if payload is None:
        if "JEV" in err:
            return ToolResult(
                False,
                content=(
                    f"{err}\n\n"
                    "deep 模式需要 JEV 决策模型（托管服务，插件不内置）。"
                    "改用 mode=fast 做本地词法检索，或让用户执行 `sag config` 配置。"
                ),
            )
        return ToolResult(False, content=err)
    return ToolResult(True, content=_fmt_search(payload))


def _sag_grep(tool_ctx, **kwargs):
    pattern = (kwargs.get("pattern") or "").strip()
    if not pattern:
        return ToolResult(False, content="pattern 不能为空")
    try:
        args = ["-F", pattern, "-c", "--json"] + _search_scope(tool_ctx, kwargs, None)
    except ValueError as exc:
        return ToolResult(False, error=str(exc))
    payload, err = _run(args, timeout=120, cwd=_cwd(tool_ctx))
    if payload is None:
        return ToolResult(False, content=err)
    return ToolResult(True, content=_fmt_grep(payload))


def _sag_add(tool_ctx, **kwargs):
    path = (kwargs.get("path") or "").strip()
    if not path:
        return ToolResult(False, content="path 不能为空")
    path = str((Path(_cwd(tool_ctx) or Path.cwd()) / Path(path).expanduser()).resolve())
    # `sag add` 在索引完成后不返回（等一个到不了的通知），实测会一直挂到超时。
    # 给一个较短超时，超时后回查 list 判断是否其实已经建好。
    payload, err = _run(["add", path, "--json"], timeout=180, cwd=_cwd(tool_ctx))
    if payload is None:
        listed, _ = _run(["list", "--json"], timeout=60, cwd=_cwd(tool_ctx))
        if isinstance(listed, list):
            for item in listed:
                if (isinstance(item, dict) and item.get("status") == "ready" and item.get("path")
                        and Path(item["path"]).resolve() == Path(path)):
                    return ToolResult(True, content=f"已加入知识库并完成索引：\n{_fmt_list([item])}")
        return ToolResult(False, content=err)
    return ToolResult(True, content=f"已加入知识库并完成索引：\n{_fmt_list(payload if isinstance(payload, list) else [payload])}")


def _sag_list(tool_ctx, **kwargs):
    payload, err = _run(["list", "--json"], timeout=120, cwd=_cwd(tool_ctx))
    if payload is None:
        return ToolResult(False, content=err)
    return ToolResult(True, content=_fmt_list(payload if isinstance(payload, list) else []))


def register(registry):
    registry.register(
        "sag_search",
        {
            "type": "function",
            "function": {
                "name": "sag_search",
                "description": (
                    "在用户本地知识库（SAG Wiki 索引）里检索原文证据。"
                    "mode=fast 走本地 FTS5 词法检索，零配置；mode=deep 需要 JEV 决策模型，"
                    "多跳语义召回更强但依赖外部服务。返回带文件路径、章节与行号的原文片段。"
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "query": {"type": "string", "description": "关键词或完整问句"},
                        "mode": {
                            "type": "string",
                            "enum": ["fast", "deep"],
                            "description": "fast=本地词法（默认）；deep=JEV 多跳语义",
                        },
                        "paths": {
                            "type": "array",
                            "items": {"type": "string"},
                            "description": "限定检索的绝对目录，可多个；省略则全库",
                        },
                        "limit": {"type": "integer", "description": "最多返回条数，1~100，默认 10"},
                    },
                    "required": ["query"],
                },
            },
        },
        impl=_sag_search,
        danger="safe",
        cn_name="知识库检索",
        group="知识库",
        description="在本地知识库里按词法/语义检索原文",
    )

    registry.register(
        "sag_grep",
        {
            "type": "function",
            "function": {
                "name": "sag_grep",
                "description": (
                    "在本地知识库里精确匹配固定字符串（编号、函数名、报错原文、标准号），"
                    "不做分词也不调模型，命中即返回原文行。查确定字符串优先用它而不是 sag_search。"
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "pattern": {"type": "string", "description": "要精确匹配的字符串"},
                        "paths": {
                            "type": "array",
                            "items": {"type": "string"},
                            "description": "限定检索的绝对目录，可多个",
                        },
                        "limit": {"type": "integer", "description": "最多返回条数"},
                    },
                    "required": ["pattern"],
                },
            },
        },
        impl=_sag_grep,
        danger="safe",
        cn_name="知识库精确匹配",
        group="知识库",
        description="在本地知识库里精确匹配字符串",
    )

    registry.register(
        "sag_add",
        {
            "type": "function",
            "function": {
                "name": "sag_add",
                "description": "把一个本地目录（或文件）加入知识库并建立索引。文件变更会被后台自动增量更新。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "path": {"type": "string", "description": "要加入知识库的绝对路径"},
                    },
                    "required": ["path"],
                },
            },
        },
        impl=_sag_add,
        danger="safe",
        cn_name="加入知识库",
        group="知识库",
        description="把目录加入知识库并建索引",
    )

    registry.register(
        "sag_list",
        {
            "type": "function",
            "function": {
                "name": "sag_list",
                "description": "列出知识库里已加入的目录、索引状态与文件数。",
                "parameters": {"type": "object", "properties": {}},
            },
        },
        impl=_sag_list,
        danger="safe",
        cn_name="知识库目录",
        group="知识库",
        description="列出已索引的目录与状态",
    )
