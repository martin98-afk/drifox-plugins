# -*- coding: utf-8 -*-
"""project-dashboard 数据采集 + echarts option 生成

纯 stdlib（不依赖 PyQt / 主程序），可独立测试：
- collect_data(): git 统计 + 文件系统扫描
- build_options(): 兼容旧版 ECharts 消费方，欢迎页改用 render.py 直接生成 HTML
"""

import os
import subprocess
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional

# 跳过目录：噪音目录不统计
_SKIP_DIRS = {
    ".git", ".drifox", "node_modules", "__pycache__", ".venv", "venv",
    "dist", "build", ".idea", ".vscode", "target", "vendor",
}
# 扩展名 → 语言名（覆盖常见项目；未知扩展名归入原扩展名）
_EXT_LANG = {
    ".py": "Python", ".js": "JavaScript", ".ts": "TypeScript", ".tsx": "TypeScript",
    ".jsx": "JavaScript", ".java": "Java", ".go": "Go", ".rs": "Rust",
    ".c": "C", ".h": "C", ".cpp": "C++", ".cc": "C++", ".hpp": "C++",
    ".cs": "C#", ".rb": "Ruby", ".php": "PHP", ".swift": "Swift",
    ".kt": "Kotlin", ".scala": "Scala", ".md": "Markdown", ".rst": "Markdown",
    ".html": "HTML", ".css": "CSS", ".scss": "SCSS", ".json": "JSON",
    ".yaml": "YAML", ".yml": "YAML", ".toml": "TOML", ".xml": "XML",
    ".sql": "SQL", ".sh": "Shell", ".bat": "Batch", ".ps1": "PowerShell",
    ".dockerfile": "Dockerfile", ".txt": "Text",
}


def _run_git(cwd: str, *args: str, timeout: int = 8) -> str:
    """执行 git 命令，失败/超时返回空串（不抛异常）

    Windows 下加 CREATE_NO_WINDOW 隐藏子进程控制台窗口，避免闪黑窗。
    """
    try:
        kwargs = {}
        if os.name == "nt":
            kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW
        r = subprocess.run(
            ["git", *args], cwd=cwd, capture_output=True, text=True,
            timeout=timeout, encoding="utf-8", errors="replace", **kwargs,
        )
        return r.stdout.strip() if r.returncode == 0 else ""
    except Exception:
        return ""


def find_git_root(start: str) -> Optional[str]:
    """从 start 向上查找 git 根目录；非 git 仓库返回 None"""
    out = _run_git(start, "rev-parse", "--show-toplevel")
    return out or None


# 已知语言扩展名（_EXT_LANG 的 key）：仅这些才读内容统计行数
_TEXT_EXTS = frozenset(_EXT_LANG)


def _count_lines(path: Path) -> int:
    """单文件行数统计（大文件跳过；供线程池并行调用）"""
    try:
        if path.stat().st_size > 512 * 1024:  # 大文件跳过行数统计
            return 0
        with open(path, "rb") as f:
            return f.read().count(b"\n")
    except OSError:
        return 0


def _scan_files(project_root: str):
    """遍历项目文件（跳过噪音目录），返回 (ext_counter, lang_files, lang_lines)

    性能：二进制/未知扩展名只计数不读内容；已知文本文件的行数统计
    用线程池并行（文件 I/O 释放 GIL，可真实提速）。
    """
    ext_counter: Counter = Counter()
    lang_files: Counter = Counter()
    targets: list = []  # (Path, lang) 待统计行数的文本文件
    for dirpath, dirnames, filenames in os.walk(project_root):
        # 原地过滤跳过目录（os.walk 生效）
        dirnames[:] = [d for d in dirnames if d not in _SKIP_DIRS]
        for fn in filenames:
            ext = Path(fn).suffix.lower()
            if not ext:
                continue
            ext_counter[ext] += 1
            lang = _EXT_LANG.get(ext, ext.lstrip(".").capitalize())
            lang_files[lang] += 1
            if ext in _TEXT_EXTS:
                targets.append((Path(dirpath) / fn, lang))

    lang_lines: Counter = Counter()
    if targets:
        workers = min(8, os.cpu_count() or 4)
        with ThreadPoolExecutor(max_workers=workers) as ex:
            for (_, lang), n in zip(targets, ex.map(_count_lines, (p for p, _ in targets))):
                if n:
                    lang_lines[lang] += n
    return ext_counter, lang_files, lang_lines


def collect_data(project_root: str) -> dict:
    """采集项目看板数据（git + 文件系统）

    Returns:
        dict: repo_name/branch/total_commits/daily_commits/contributors/
              languages/file_types/generated_at/head/error
    """
    result = {
        "repo_name": "", "branch": "", "total_commits": 0,
        "daily_commits": [], "contributors": [], "languages": [],
        "file_types": [], "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "head": "", "error": None,
    }
    git_root = find_git_root(project_root)
    if not git_root:
        result["error"] = "当前目录不是 git 仓库"
        return result
    result["repo_name"] = Path(git_root).name
    branch = _run_git(git_root, "symbolic-ref", "--short", "-q", "HEAD")
    head = _run_git(git_root, "rev-parse", "--short", "HEAD")
    result["branch"] = branch or (f"分离头 {head}" if head else "尚无提交")
    result["head"] = head
    today = datetime.now().date()
    first = today - timedelta(days=29)
    dates = _run_git(git_root, "log", f"--since={first} 00:00:00",
                     "--pretty=format:%cd", "--date=format-local:%Y-%m-%d")
    counts = Counter(dates.splitlines())
    daily = [((first + timedelta(days=i)).isoformat(), counts[(first + timedelta(days=i)).isoformat()])
             for i in range(30)]
    result["daily_commits"] = daily
    result["total_commits"] = sum(value for _, value in daily)
    result["active_days"] = sum(value > 0 for _, value in daily)

    # 贡献者 Top
    out = _run_git(git_root, "shortlog", "-sne", "--no-merges", "HEAD")
    for line in out.splitlines()[:8]:
        parts = line.strip().split("\t")
        if len(parts) == 2:
            try:
                # 取姓名（去掉 <email>），空名回退完整行
                name = parts[1].strip()
                if "<" in name:
                    name = name.split("<")[0].strip()
                result["contributors"].append((name or parts[1].strip(), int(parts[0])))
            except ValueError:
                pass

    # 文件统计
    ext_counter, lang_files, lang_lines = _scan_files(git_root)
    result["total_files"] = sum(ext_counter.values())
    result["total_lines"] = sum(lang_lines.values())
    result["file_types"] = ext_counter.most_common(10)
    result["languages"] = sorted(
        ((lang, lang_files[lang], lang_lines[lang]) for lang in lang_files),
        key=lambda x: -x[1],
    )[:10]
    return result


# ============================================================
# echarts option 生成（双 grid 合并，控制高度）
# ============================================================


def _palette(is_dark: bool) -> dict:
    """明暗色板（与主程序欢迎卡片风格对齐）"""
    if is_dark:
        return {
            "bg": "#1a1f2e", "card": "#232838", "text": "#e6e6e6",
            "muted": "#8a8a8a", "grid": "rgba(255,255,255,0.08)",
            "accent": "#62a0ea", "success": "#50e3c2", "warn": "#f5a623",
        }
    return {
        "bg": "#f7f8fa", "card": "#ffffff", "text": "#333333",
        "muted": "#999999", "grid": "rgba(0,0,0,0.06)",
        "accent": "#2878dc", "success": "#00a888", "warn": "#e08e0b",
    }


def _base_style(p: dict) -> dict:
    return {
        "backgroundColor": "transparent",
        "textStyle": {"color": p["text"]},
    }


def _grid_layout() -> list:
    """4 grid 2×2 正方形宫格（每格约 190px，适配 400px 容器）"""
    return [
        {"left": 8, "right": "54%", "top": 32, "bottom": "54%", "containLabel": True},
        {"left": "54%", "right": 8, "top": 32, "bottom": "54%", "containLabel": True},
        {"left": 8, "right": "54%", "top": "54%", "bottom": 8, "containLabel": True},
        {"left": "54%", "right": 8, "top": "54%", "bottom": 8, "containLabel": True},
    ]


def _commit_trend_option(daily: list, p: dict) -> dict:
    """左上 grid：近 30 天 commit 柱状图"""
    days = [d for d, _ in daily]
    vals = [c for _, c in daily]
    return {
        "type": "bar",
        "name": "Commits",
        "data": vals,
        "barMaxWidth": 14,
        "itemStyle": {"color": p["accent"], "borderRadius": [2, 2, 0, 0]},
        "xAxisIndex": 0,
        "yAxisIndex": 0,
    }, {
        "type": "category", "gridIndex": 0, "data": days,
        "axisLabel": {"color": p["muted"], "fontSize": 8, "interval": 4},
        "axisLine": {"lineStyle": {"color": p["grid"]}},
        "axisTick": {"show": False},
    }, {
        "type": "value", "gridIndex": 0, "minInterval": 1,
        "axisLabel": {"color": p["muted"], "fontSize": 8},
        "splitLine": {"lineStyle": {"color": p["grid"]}},
    }


def _contributors_option(contributors: list, p: dict) -> dict:
    """右上 grid：贡献者 Top 横向条形图"""
    names = [n for n, _ in contributors][::-1]
    counts = [c for _, c in contributors][::-1]
    return {
        "type": "bar",
        "name": "Commits",
        "data": counts,
        "barMaxWidth": 10,
        "itemStyle": {"color": p["success"]},
        "xAxisIndex": 1,
        "yAxisIndex": 1,
    }, {
        "type": "value", "gridIndex": 1, "minInterval": 1,
        "axisLabel": {"color": p["muted"], "fontSize": 8},
        "splitLine": {"lineStyle": {"color": p["grid"]}},
    }, {
        "type": "category", "gridIndex": 1, "data": names,
        "axisLabel": {"color": p["text"], "fontSize": 8},
        "axisLine": {"lineStyle": {"color": p["grid"]}},
        "axisTick": {"show": False},
    }


def _languages_option(languages: list, p: dict) -> dict:
    """左下 grid：语言分布环形图（center 定位到左下象限）"""
    names = [n for n, _, _ in languages]
    files = [f for _, f, _ in languages]
    return {
        "type": "pie",
        "name": "语言分布",
        "radius": ["20%", "36%"],
        "center": ["26%", "76%"],
        "itemStyle": {"borderColor": p["card"], "borderWidth": 2},
        "label": {"color": p["text"], "fontSize": 8},
        "data": [{"name": n, "value": f} for n, f, _ in languages],
    }


def _file_types_option(file_types: list, p: dict) -> dict:
    """右下 grid：文件类型 Top 横向条形图"""
    exts = [e for e, _ in file_types][::-1]
    counts = [c for _, c in file_types][::-1]
    return {
        "type": "bar",
        "name": "文件数",
        "data": counts,
        "barMaxWidth": 10,
        "itemStyle": {"color": p["warn"]},
        "xAxisIndex": 2,
        "yAxisIndex": 2,
    }, {
        "type": "value", "gridIndex": 3, "minInterval": 1,
        "axisLabel": {"color": p["muted"], "fontSize": 8},
        "splitLine": {"lineStyle": {"color": p["grid"]}},
    }, {
        "type": "category", "gridIndex": 3, "data": exts,
        "axisLabel": {"color": p["text"], "fontSize": 8},
        "axisLine": {"lineStyle": {"color": p["grid"]}},
        "axisTick": {"show": False},
    }


def build_options(data: dict, is_dark: bool) -> list:
    """生成单个 echarts option：4 grid 2×2 四宫格（总高 400px 与 context-stats 一致）

    布局：
    ┌─────────────────┐
    │ Commit  │ 贡献者 │
    │ 语言    │ 文件类型│
    └─────────────────┘

    高度：主程序 echarts 容器固定 400px，2×2 每格约 190px，正方形接近最佳观感。
    返回列表（兼容 render 循环），无数据时返回空列表。
    """
    p = _palette(is_dark)
    series: list = []
    x_axes: list = []
    y_axes: list = []
    titles: list = []

    if data.get("daily_commits"):
        s, x, y = _commit_trend_option(data["daily_commits"], p)
        series.append(s)
        x_axes.append(x)
        y_axes.append(y)
        titles.append({"text": "近 30 天 Commit", "left": 8, "top": 8,
                       "textStyle": {"fontSize": 10, "color": p["text"]}})
    if data.get("contributors"):
        s, x, y = _contributors_option(data["contributors"], p)
        series.append(s)
        x_axes.append(x)
        y_axes.append(y)
        titles.append({"text": "贡献者 · 全历史", "left": "54%", "top": 8,
                       "textStyle": {"fontSize": 10, "color": p["text"]}})
    if data.get("languages"):
        series.append(_languages_option(data["languages"], p))
        titles.append({"text": "语言分布", "left": 8, "top": "48%",
                       "textStyle": {"fontSize": 10, "color": p["text"]}})
    if data.get("file_types"):
        s, x, y = _file_types_option(data["file_types"], p)
        series.append(s)
        x_axes.append(x)
        y_axes.append(y)
        titles.append({"text": "文件类型", "left": "54%", "top": "48%",
                       "textStyle": {"fontSize": 10, "color": p["text"]}})

    if not series:
        return []

    return [{
        **_base_style(p),
        "grid": _grid_layout(),
        "title": titles,
        "xAxis": x_axes,
        "yAxis": y_axes,
        "tooltip": {
            "trigger": "item",
            "backgroundColor": "rgba(26,31,46,0.92)",
            "borderColor": p["accent"],
            "textStyle": {"color": "#ffffff", "fontSize": 11},
        },
        "series": series,
    }]
