# -*- coding: utf-8 -*-
"""music-player 本地音乐：扫描文件夹、读本地 lrc、生成曲目记录。

只用标准库。支持的扩展名按常见音频格式，不解析 ID3 标签
（需要时用文件名推断「歌手 - 歌名」）。
"""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any, Dict, List, Optional

AUDIO_EXTS = {".mp3", ".m4a", ".flac", ".wav", ".ogg", ".opus", ".aac", ".wma", ".webm"}
LOCAL_SOURCE = "local"

# 「歌手 - 歌名」的常见分隔符
_SPLIT_RE = re.compile(r"\s*[-–—]\s*")


def _track_from_path(p: Path) -> Dict[str, Any]:
    stem = p.stem
    parts = _SPLIT_RE.split(stem, maxsplit=1)
    if len(parts) == 2 and parts[0].strip() and parts[1].strip():
        artist, title = parts[0].strip(), parts[1].strip()
    else:
        artist, title = "", stem
    return {
        "id": str(p.resolve()),
        "title": title,
        "artist": artist,
        "album": "",
        "pic": "",
        "url": str(p.resolve()),
        "lrc": _find_lrc(p),
        "dur": 0,
        "source": LOCAL_SOURCE,
        "cid": 0,
    }


def _find_lrc(audio: Path) -> str:
    """找同名 .lrc，返回文件路径（不是内容）。"""
    try:
        cand = audio.with_suffix(".lrc")
        if cand.exists():
            return str(cand.resolve())
    except Exception:
        pass
    return ""


def scan_folder(folder: str, recursive: bool = True,
                limit: int = 500) -> List[Dict[str, Any]]:
    """扫描文件夹下的音频文件。"""
    root = Path(str(folder or "")).expanduser()
    if not root.is_dir():
        raise ValueError(f"不是有效目录：{folder}")
    out: List[Dict[str, Any]] = []
    try:
        it = root.rglob("*") if recursive else root.glob("*")
        for p in it:
            if len(out) >= limit:
                break
            try:
                if not p.is_file():
                    continue
                if p.suffix.lower() not in AUDIO_EXTS:
                    continue
            except Exception:
                continue
            out.append(_track_from_path(p))
    except Exception as e:  # noqa: BLE001
        raise ValueError(f"扫描失败：{e}") from e
    out.sort(key=lambda x: (x.get("artist") or "", x.get("title") or ""))
    return out


def import_files(paths: List[str]) -> List[Dict[str, Any]]:
    """导入一批文件路径（过滤非音频）。"""
    out: List[Dict[str, Any]] = []
    for raw in paths or []:
        try:
            p = Path(str(raw)).expanduser()
            if not p.is_file():
                continue
            if p.suffix.lower() not in AUDIO_EXTS:
                continue
            out.append(_track_from_path(p))
        except Exception:
            continue
    return out


def read_lrc(lrc_path: str) -> str:
    """读本地 lrc 文件内容（自动识别 utf-8 / gbk）。"""
    p = Path(str(lrc_path or "")).expanduser()
    if not p.is_file():
        return ""
    try:
        raw = p.read_bytes()
    except Exception:
        return ""
    for enc in ("utf-8-sig", "utf-8", "gbk", "latin-1"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def is_local(track: Dict[str, Any]) -> bool:
    return str(track.get("source") or "") == LOCAL_SOURCE


def resolve_local_url(track: Dict[str, Any]) -> str:
    """本地曲目直接用文件路径做 QUrl。"""
    p = Path(str(track.get("url") or track.get("id") or "")).expanduser()
    if p.is_file():
        return str(p.resolve())
    return ""


def guess_cover(track: Dict[str, Any]) -> str:
    """找同目录同名图片做封面。"""
    try:
        p = Path(str(track.get("url") or "")).expanduser()
        if not p.is_file():
            return ""
        for ext in (".jpg", ".jpeg", ".png", ".webp"):
            cand = p.with_suffix(ext)
            if cand.exists():
                return str(cand.resolve())
    except Exception:
        pass
    return ""
