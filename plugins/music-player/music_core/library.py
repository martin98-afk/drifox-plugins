# -*- coding: utf-8 -*-
"""music-player 曲库：多歌单 / 收藏 / 最近播放，落 plugin_data。

歌单结构（对标 hana 的 player-lists）：
  lists = [{id, name}]，固定三张：fav（我的喜欢）/ recent（最近播放）/ local（本地）
  tracks[list_id] = [track, ...]
"""

from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

from . import player_bridge as bridge

PLUGIN_NAME = "music-player"
_lock = threading.RLock()

DEFAULT_LISTS = [
    {"id": "fav", "name": "我的喜欢"},
    {"id": "recent", "name": "最近播放"},
    {"id": "local", "name": "本地"},
]
FIXED_IDS = {x["id"] for x in DEFAULT_LISTS}


def _fallback_app_data() -> Optional[Path]:
    env = os.environ.get("DRIFOX_APP_DATA_DIR", "").strip()
    if env:
        return Path(env).resolve()
    try:
        home = Path.home() / ".drifox"
        return home if home.is_dir() else None
    except Exception:
        return None


def data_root() -> Optional[Path]:
    base: Optional[Path] = None
    try:
        from app.plugins.sdk import caps_for

        root = caps_for("storage.data_dir")
        base = Path(str(root)).resolve() if root else None
    except Exception:
        base = None
    if base is None:
        base = _fallback_app_data()
    if not base:
        return None
    out = base / "plugin_data" / PLUGIN_NAME
    try:
        out.mkdir(parents=True, exist_ok=True)
    except Exception:
        return None
    return out



_reads = threading.local()


def _catalog():
    root = data_root()
    if not root:
        raise ValueError("无法打开插件数据目录")
    ep = bridge.active(root)
    folder = root / ep.get("id", bridge.IDS["simple"])
    bridge.migrate(root, folder)
    return ep, folder


def _load(name: str, default: Any) -> Any:
    ep, folder = _catalog()
    if name == "lists":
        data = bridge.read(folder/"settings.json", {}).get("player-lists", default)
        _reads.lists = data
        return data
    rows = bridge.read(folder/"playlist.json", [])
    _reads.tracks = rows
    groups = {}
    for row in rows:
        groups.setdefault(row.get("list") or "local", []).append(bridge.unpack(row))
    return groups


def _save(name: str, data: Any) -> bool:
    ep, folder = _catalog()
    base = "/api/apps/" + folder.name + "/routes"
    if name == "lists":
        if ep:
            payload = {"lists": data}
            before = getattr(_reads, "lists", None)
            if before:
                payload["baseLists"] = before
            bridge.request(ep, base + "/api/lists", payload)
        else:
            settings = bridge.read(folder/"settings.json", {})
            settings["player-lists"] = data
            bridge.write(folder/"settings.json", settings)
        return True
    entries = []
    for group, tracks in data.items():
        for track in tracks:
            item = bridge.stored(track, group, folder)
            if item is None:
                raise ValueError("找不到本地音频：" + track.get("title", ""))
            entries.append(item)
    if ep:
        bridge.request(ep, base + "/widget/api/playlist",
                       {"tracks": entries, "baseTracks": getattr(_reads, "tracks", [])})
    else:
        bridge.write(folder/"playlist.json", entries)
    return True


def track_key(track: Dict[str, Any]) -> str:
    tid = str(track.get("id") or "").strip()
    src = str(track.get("source") or "")
    if tid:
        return f"{src}:{tid}"
    return f"{track.get('title', '')}|{track.get('artist', '')}"


def _clean_track(track: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "_stored": track.get("_stored", {}),
        "id": str(track.get("id") or ""),
        "title": str(track.get("title") or ""),
        "artist": str(track.get("artist") or ""),
        "album": str(track.get("album") or ""),
        "pic": str(track.get("pic") or ""),
        "url": str(track.get("url") or ""),
        "lrc": str(track.get("lrc") or ""),
        "dur": float(track.get("dur") or 0),
        "source": str(track.get("source") or ""),
        "cid": int(track.get("cid") or 0),
    }


# ── 歌单 ────────────────────────────────────────────────

def load_lists() -> List[Dict[str, str]]:
    data = _load("lists", [])
    lists: List[Dict[str, str]] = []
    seen = set()
    if isinstance(data, list):
        for x in data:
            if not isinstance(x, dict):
                continue
            lid = str(x.get("id") or "").strip()
            name = str(x.get("name") or "").strip()
            if not lid or not name or lid in seen:
                continue
            seen.add(lid)
            lists.append({"id": lid, "name": name})
    # 补齐固定三张（按 DEFAULT_LISTS 顺序插到最前，不能逐个 insert(0) 否则顺序反转）
    missing = [dict(d) for d in DEFAULT_LISTS if d["id"] not in seen]
    if missing:
        lists = missing + lists
    return lists


def save_lists(lists: List[Dict[str, str]]) -> bool:
    clean = []
    seen = set()
    for x in lists:
        lid = str(x.get("id") or "").strip()
        name = str(x.get("name") or "").strip()
        if not lid or not name or lid in seen:
            continue
        seen.add(lid)
        clean.append({"id": lid, "name": name})
    for d in DEFAULT_LISTS:
        if d["id"] not in seen:
            clean.append(dict(d))
    return _save("lists", clean)


def create_list(name: str) -> Dict[str, str]:
    nm = (name or "").strip()
    if not nm:
        raise ValueError("歌单名不能为空")
    lists = load_lists()
    for x in lists:
        if x["name"] == nm:
            return x  # 同名复用
    lid = f"l{int(time.time() * 1000) % 10_000_000}"
    item = {"id": lid, "name": nm}
    lists.append(item)
    save_lists(lists)
    return item


def rename_list(list_id: str, name: str) -> Dict[str, str]:
    """重命名自建歌单并返回最新记录。"""
    lid = str(list_id or "").strip()
    nm = str(name or "").strip()
    if not lid or not nm:
        raise ValueError("歌单 id 和名称不能为空")
    if lid in FIXED_IDS:
        raise ValueError("固定歌单不能重命名")
    lists = load_lists()
    target = next((x for x in lists if x["id"] == lid), None)
    if target is None:
        raise ValueError("歌单不存在")
    if any(x["id"] != lid and x["name"] == nm for x in lists):
        raise ValueError("歌单名已存在")
    target["name"] = nm
    save_lists(lists)
    return target


def delete_list(list_id: str) -> bool:
    if list_id in FIXED_IDS:
        raise ValueError("固定歌单不能删除")
    lists = [x for x in load_lists() if x["id"] != list_id]
    save_lists(lists)
    tracks = load_all_tracks()
    tracks.pop(list_id, None)
    return _save("tracks", tracks)


# ── 曲目 ────────────────────────────────────────────────

def load_all_tracks() -> Dict[str, List[Dict[str, Any]]]:
    data = _load("tracks", {})
    if not isinstance(data, dict):
        return {}
    out: Dict[str, List[Dict[str, Any]]] = {}
    for lid, items in data.items():
        if not isinstance(items, list):
            continue
        clean = []
        for x in items:
            if isinstance(x, dict) and x.get("title"):
                clean.append(_clean_track(x))
        out[str(lid)] = clean
    return out


def list_tracks(list_id: str) -> List[Dict[str, Any]]:
    return load_all_tracks().get(list_id, [])


def set_list_tracks(list_id: str, tracks: List[Dict[str, Any]]) -> bool:
    """整体替换某歌单曲目（hana 的 create_list 语义：同名覆盖）。"""
    all_tracks = load_all_tracks()
    clean = []
    seen = set()
    for t in tracks:
        if not isinstance(t, dict) or not t.get("title"):
            continue
        k = track_key(t)
        if k in seen:
            continue
        seen.add(k)
        clean.append(_clean_track(t))
    all_tracks[list_id] = clean
    return _save("tracks", all_tracks)


def add_track(list_id: str, track: Dict[str, Any], limit: int = 0) -> bool:
    all_tracks = load_all_tracks()
    items = all_tracks.get(list_id, [])
    k = track_key(track)
    items = [x for x in items if track_key(x) != k]
    items.insert(0, _clean_track(track))
    if limit and len(items) > limit:
        items = items[:limit]
    all_tracks[list_id] = items
    return _save("tracks", all_tracks)


def remove_track(list_id: str, track: Dict[str, Any]) -> bool:
    all_tracks = load_all_tracks()
    k = track_key(track)
    items = [x for x in all_tracks.get(list_id, []) if track_key(x) != k]
    all_tracks[list_id] = items
    return _save("tracks", all_tracks)


def move_track(list_id: str, from_idx: int, to_idx: int) -> bool:
    all_tracks = load_all_tracks()
    items = all_tracks.get(list_id, [])
    if not (0 <= from_idx < len(items)):
        return False
    item = items.pop(from_idx)
    to_idx = max(0, min(to_idx, len(items)))
    items.insert(to_idx, item)
    all_tracks[list_id] = items
    return _save("tracks", all_tracks)


# ── 收藏 / 最近 ─────────────────────────────────────────

def is_favorite(track: Dict[str, Any]) -> bool:
    k = track_key(track)
    return any(track_key(x) == k for x in list_tracks("fav"))


def toggle_favorite(track: Dict[str, Any]) -> bool:
    """切换收藏，返回切换后状态。"""
    if is_favorite(track):
        remove_track("fav", track)
        return False
    add_track("fav", track)
    return True


def push_recent(track: Dict[str, Any], limit: int = 100) -> None:
    add_track("recent", track, limit)


def add_local(track: Dict[str, Any]) -> bool:
    return add_track("local", track)
