# -*- coding: utf-8 -*-
"""downloader 工具：download_file / download_command / download_cancel / download_wait / download_list。

设计取舍：
- 不声明 dangerous：下载本身不改仓库内容，落盘位置由用户配置决定。
- 提交即返回 task_id，长任务不阻塞模型回合；查进度用 download_wait 或卡片。
"""

from __future__ import annotations

import sys
from pathlib import Path

_PLUGIN_ROOT = Path(__file__).resolve().parent.parent
if str(_PLUGIN_ROOT) not in sys.path:
    sys.path.insert(0, str(_PLUGIN_ROOT))

from loguru import logger  # noqa: E402

from app.plugins.sdk import ToolResult  # noqa: E402

GROUP = "下载"

_COMMON_PROPS = {
    "task_id": {"type": "string", "description": "任务 ID（download_file / download_command 返回）"},
}


def _engine():
    from downloader_core import engine

    return engine


def _fmt_task(rec: dict) -> str:
    eng = _engine()
    status = rec.get("status", "pending")
    label = {
        "pending": "排队中",
        "running": "下载中",
        "done": "已完成",
        "failed": "失败",
        "cancelled": "已取消",
    }.get(status, status)
    parts = [f"[{rec.get('id')}] {rec.get('title', '')}"]
    parts.append(f"状态 {label}")
    if rec.get("kind") == "url":
        done = eng.human_size(rec.get("bytes_done"))
        total = eng.human_size(rec.get("bytes_total")) if rec.get("bytes_total") else "未知"
        pct = rec.get("percent") or 0
        parts.append(f"进度 {pct:.1f}%（{done} / {total}）")
        if rec.get("speed"):
            parts.append(f"速度 {eng.human_size(rec['speed'])}/s")
    elif rec.get("kind") == "command":
        if rec.get("elapsed"):
            parts.append(f"已运行 {rec['elapsed']}s")
    if rec.get("path"):
        parts.append(f"落盘 {rec['path']}")
    if rec.get("error"):
        parts.append(f"错误 {rec['error']}")
    return " | ".join(parts)


def _download_file_impl(tool_ctx, **kwargs):
    url = str(kwargs.get("url") or "").strip()
    filename = str(kwargs.get("filename") or "").strip()
    out_dir = str(kwargs.get("out_dir") or "").strip() or None
    try:
        rec = _engine().submit_download(url, filename, out_dir)
    except Exception as e:  # noqa: BLE001
        return ToolResult(False, error=f"提交下载失败：{e}")
    return ToolResult(
        True,
        content=f"已提交下载任务\n{_fmt_task(rec)}\n\n用 download_wait 等待完成，或在下载器卡片里看进度。",
    )


def _download_command_impl(tool_ctx, **kwargs):
    command = str(kwargs.get("command") or "").strip()
    cwd = str(kwargs.get("cwd") or "").strip() or str(tool_ctx.get("workdir") or "") or None
    try:
        rec = _engine().submit_command(command, cwd)
    except Exception as e:  # noqa: BLE001
        return ToolResult(False, error=f"提交命令失败：{e}")
    return ToolResult(True, content=f"已提交命令任务\n{_fmt_task(rec)}")


def _download_cancel_impl(tool_ctx, **kwargs):
    task_id = str(kwargs.get("task_id") or "").strip()
    ok = _engine().cancel(task_id)
    if not ok:
        return ToolResult(False, error=f"任务 {task_id} 不存在或已结束")
    return ToolResult(True, content=f"已请求取消任务 {task_id}")


def _download_wait_impl(tool_ctx, **kwargs):
    task_id = str(kwargs.get("task_id") or "").strip()
    try:
        timeout = float(kwargs.get("timeout") or 60)
    except Exception:
        timeout = 60.0
    rec = _engine().wait(task_id, timeout)
    if not rec or rec.get("id") != task_id:
        return ToolResult(False, error=f"任务 {task_id} 不存在")
    ok = rec.get("status") == "done"
    return ToolResult(ok, content=_fmt_task(rec))


def _download_list_impl(tool_ctx, **kwargs):
    try:
        limit = int(kwargs.get("limit") or 20)
    except Exception:
        limit = 20
    data = _engine().summary(limit)
    counts = data["counts"]
    head = (
        f"运行中 {counts.get('running', 0)} · 排队 {counts.get('pending', 0)} · "
        f"完成 {counts.get('done', 0)} · 失败 {counts.get('failed', 0)}"
    )
    lines = [head, ""]
    for rec in data["items"]:
        lines.append(_fmt_task(rec))
    if not data["items"]:
        lines.append("（暂无任务）")
    return ToolResult(True, content="\n".join(lines))


def register(registry):
    registry.register(
        "download_file",
        {
            "type": "function",
            "function": {
                "name": "download_file",
                "description": "下载一个 http(s) 链接到本地。立即返回 task_id，不阻塞；用 download_wait 等待完成。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "url": {"type": "string", "description": "http(s) 链接"},
                        "filename": {"type": "string", "description": "保存文件名，留空按 URL 推断"},
                        "out_dir": {"type": "string", "description": "保存目录，留空用插件配置的默认下载目录"},
                    },
                    "required": ["url"],
                },
            },
        },
        impl=_download_file_impl,
        danger="safe",
        icon="download",
        cn_name="下载文件",
        group=GROUP,
        description="下载 http(s) 链接到本地",
    )

    registry.register(
        "download_command",
        {
            "type": "function",
            "function": {
                "name": "download_command",
                "description": "以命令方式下载或安装（git clone / winget install / pip install / npm install 等）。后台执行并记录输出尾部。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "command": {"type": "string", "description": "要执行的命令"},
                        "cwd": {"type": "string", "description": "工作目录，留空用当前工作目录"},
                    },
                    "required": ["command"],
                },
            },
        },
        impl=_download_command_impl,
        danger="dangerous",
        icon="terminal",
        cn_name="命令下载",
        group=GROUP,
        description="执行 git clone / 包管理器安装等命令型下载",
    )

    registry.register(
        "download_cancel",
        {
            "type": "function",
            "function": {
                "name": "download_cancel",
                "description": "取消一个进行中的下载或命令任务。",
                "parameters": {
                    "type": "object",
                    "properties": _COMMON_PROPS,
                    "required": ["task_id"],
                },
            },
        },
        impl=_download_cancel_impl,
        danger="safe",
        icon="cancel",
        cn_name="取消下载",
        group=GROUP,
        description="取消进行中的下载任务",
    )

    registry.register(
        "download_wait",
        {
            "type": "function",
            "function": {
                "name": "download_wait",
                "description": "等待某个下载任务结束（最多 timeout 秒），返回最终状态。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "task_id": {"type": "string", "description": "任务 ID"},
                        "timeout": {"type": "number", "description": "最长等待秒数，默认 60"},
                    },
                    "required": ["task_id"],
                },
            },
        },
        impl=_download_wait_impl,
        danger="safe",
        icon="clock",
        cn_name="等待下载",
        group=GROUP,
        description="等待下载任务完成",
    )

    registry.register(
        "download_list",
        {
            "type": "function",
            "function": {
                "name": "download_list",
                "description": "列出最近的下载任务与状态统计。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "limit": {"type": "number", "description": "最多返回条数，默认 20"},
                    },
                },
            },
        },
        impl=_download_list_impl,
        danger="safe",
        icon="list",
        cn_name="下载列表",
        group=GROUP,
        description="查看下载任务列表",
    )

    logger.info("[downloader] 5 tools registered")
