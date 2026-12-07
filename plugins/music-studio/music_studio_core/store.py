# -*- coding: utf-8 -*-
"""本地持久化：歌单、喜欢、播放状态、设置。

存储位置：宿主能力 storage.data_dir 返回的根目录下 plugin_data/music-studio/。
能力不可用时回退用户目录，保证功能不因宿主差异而失效。

写入策略：每次变更立即落盘（原子替换），因为数据量极小（几百 KB 上限），
不做防抖。这样进程被强杀也不丢用户刚建好的歌单。
"""

from __future__ import annotations

import json
import os
import tempfile
import time
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

PLUGIN_NAME = "music-studio"

#: 喜欢歌单的固定 id（与用户自建歌单区分）
FAVORITES_ID = "__favorites__"


def _data_root() -> Path:
    """插件数据目录。优先宿主能力，回退用户目录。"""
    try:
        from app.plugins.sdk import caps_for

        getter = caps_for("storage.data_dir")
        if getter is not None:
            base = getter() if callable(getter) else getter
            if base:
                return Path(str(base)) / "plugin_data" / PLUGIN_NAME
    except Exception:  # noqa: BLE001
        pass
    return Path.home() / ".drifox" / "plugin_data" / PLUGIN_NAME


class Store:
    """单文件 JSON 存储。

    结构：
    {
      "version": 1,
      "playlists": [{"id","name","created_at","tracks":[Track dict...]}],
      "favorites": [Track dict...],
      "state": {"volume","muted","mode","current_track","queue","queue_index"},
      "settings": {"provider": "netease"}
    }
    """

    def __init__(self, path: Optional[Path] = None) -> None:
        self._path = path or (_data_root() / "library.json")
        self._data: Dict[str, Any] = self._load()

    # ── 读写 ──────────────────────────────────────────────
    def _load(self) -> Dict[str, Any]:
        default = {
            "version": 1,
            "playlists": [],
            "favorites": [],
            "state": {},
            "settings": {},
        }
        try:
            if self._path.exists():
                raw = json.loads(self._path.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    # 补齐缺失键，兼容旧版本文件
                    for key, value in default.items():
                        raw.setdefault(key, value)
                    return raw
        except (OSError, json.JSONDecodeError):
            pass
        return default

    def _save(self) -> bool:
        """原子写：先写临时文件再 replace，避免半截文件。"""
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            fd, tmp = tempfile.mkstemp(dir=str(self._path.parent), suffix=".tmp")
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as f:
                    json.dump(self._data, f, ensure_ascii=False, indent=1)
                os.replace(tmp, self._path)
            except Exception:
                try:
                    os.unlink(tmp)
                except OSError:
                    pass
                raise
            return True
        except OSError:
            return False

    # ── 歌单 ──────────────────────────────────────────────
    def playlists(self) -> List[Dict[str, Any]]:
        """全部歌单，含「我喜欢的音乐」虚拟歌单（置顶）。"""
        favorites = list(self._data.get("favorites") or [])
        result = [
            {
                "id": FAVORITES_ID,
                "name": "我喜欢的音乐",
                "created_at": 0,
                "builtin": True,
                "tracks": favorites,
                "track_count": len(favorites),
                "cover": favorites[0].get("cover", "") if favorites else "",
            }
        ]
        for pl in self._data.get("playlists") or []:
            tracks = pl.get("tracks") or []
            result.append(
                {
                    "id": pl.get("id", ""),
                    "name": pl.get("name", ""),
                    "created_at": pl.get("created_at", 0),
                    "builtin": False,
                    "tracks": tracks,
                    "track_count": len(tracks),
                    "cover": tracks[0].get("cover", "") if tracks else "",
                }
            )
        return result

    def create_playlist(self, name: str) -> Dict[str, Any]:
        """新建歌单。同名时自动加序号，避免列表里出现多个「我的收藏」。

        不直接拒绝同名：用户可能确实想再建一个，但静默产生重名会让
        侧栏无法区分。加序号是折中——既能建，又能分辨。
        """
        base = (name or "").strip() or "新建歌单"
        existing = {str(pl.get("name", "")) for pl in self._data.get("playlists") or []}
        name = base
        if name in existing:
            index = 2
            while f"{base} {index}" in existing:
                index += 1
            name = f"{base} {index}"
        playlist = {
            "id": f"pl_{uuid.uuid4().hex[:12]}",
            "name": name,
            "created_at": int(time.time()),
            "tracks": [],
        }
        self._data.setdefault("playlists", []).append(playlist)
        self._save()
        return playlist

    def rename_playlist(self, playlist_id: str, name: str) -> bool:
        name = (name or "").strip()
        if not name or playlist_id == FAVORITES_ID:
            return False
        # 改名也要防重名：与「其他」歌单同名时加序号
        others = {
            str(pl.get("name", ""))
            for pl in self._data.get("playlists") or []
            if pl.get("id") != playlist_id
        }
        if name in others:
            base = name
            index = 2
            while f"{base} {index}" in others:
                index += 1
            name = f"{base} {index}"
        for pl in self._data.get("playlists") or []:
            if pl.get("id") == playlist_id:
                pl["name"] = name
                return self._save()
        return False

    def delete_playlist(self, playlist_id: str) -> bool:
        if playlist_id == FAVORITES_ID:
            return False
        before = len(self._data.get("playlists") or [])
        self._data["playlists"] = [
            pl for pl in self._data.get("playlists") or [] if pl.get("id") != playlist_id
        ]
        if len(self._data["playlists"]) == before:
            return False
        return self._save()

    # ── 歌单内曲目 ────────────────────────────────────────
    def _track_key(self, track: Dict[str, Any]) -> str:
        return f"{track.get('provider', '')}:{track.get('id', '')}"

    def add_track(self, playlist_id: str, track: Dict[str, Any]) -> Dict[str, Any]:
        """加曲目。返回 {ok, duplicate}，重复时 ok=True 但不重复插入。"""
        key = self._track_key(track)
        if playlist_id == FAVORITES_ID:
            favorites = self._data.setdefault("favorites", [])
            if any(self._track_key(t) == key for t in favorites):
                return {"ok": True, "duplicate": True}
            favorites.insert(0, track)
            self._save()
            return {"ok": True, "duplicate": False}
        for pl in self._data.get("playlists") or []:
            if pl.get("id") == playlist_id:
                tracks = pl.setdefault("tracks", [])
                if any(self._track_key(t) == key for t in tracks):
                    return {"ok": True, "duplicate": True}
                tracks.append(track)
                self._save()
                return {"ok": True, "duplicate": False}
        return {"ok": False, "duplicate": False}

    def remove_track(self, playlist_id: str, track: Dict[str, Any]) -> bool:
        key = self._track_key(track)
        if playlist_id == FAVORITES_ID:
            before = len(self._data.get("favorites") or [])
            self._data["favorites"] = [
                t for t in self._data.get("favorites") or [] if self._track_key(t) != key
            ]
            if len(self._data["favorites"]) == before:
                return False
            return self._save()
        for pl in self._data.get("playlists") or []:
            if pl.get("id") == playlist_id:
                before = len(pl.get("tracks") or [])
                pl["tracks"] = [t for t in pl.get("tracks") or [] if self._track_key(t) != key]
                if len(pl["tracks"]) == before:
                    return False
                return self._save()
        return False

    # ── 喜欢 ──────────────────────────────────────────────
    def is_favorite(self, track: Dict[str, Any]) -> bool:
        key = self._track_key(track)
        return any(self._track_key(t) == key for t in self._data.get("favorites") or [])

    def toggle_favorite(self, track: Dict[str, Any]) -> Dict[str, Any]:
        key = self._track_key(track)
        favorites = self._data.setdefault("favorites", [])
        for idx, t in enumerate(favorites):
            if self._track_key(t) == key:
                favorites.pop(idx)
                self._save()
                return {"ok": True, "favorite": False}
        favorites.insert(0, track)
        self._save()
        return {"ok": True, "favorite": True}

    def favorite_keys(self) -> List[str]:
        return [self._track_key(t) for t in self._data.get("favorites") or []]

    # ── 播放状态 ──────────────────────────────────────────
    def save_state(self, state: Dict[str, Any]) -> bool:
        """只保留白名单字段，避免前端把整个 store 塞进来。"""
        allowed = ("volume", "muted", "mode", "current_track", "queue", "queue_index", "position_ms")
        current = self._data.setdefault("state", {})
        for key in allowed:
            if key in state:
                current[key] = state[key]
        return self._save()

    def load_state(self) -> Dict[str, Any]:
        return dict(self._data.get("state") or {})

    # ── 设置 ──────────────────────────────────────────────
    def save_settings(self, settings: Dict[str, Any]) -> bool:
        current = self._data.setdefault("settings", {})
        current.update(settings)
        return self._save()

    def load_settings(self) -> Dict[str, Any]:
        return dict(self._data.get("settings") or {})
