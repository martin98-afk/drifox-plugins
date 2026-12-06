"""工作区播放器与工具共用的曲库格式、播放指令和旧数据迁移。"""
import hashlib
import json
import os
import re
import shutil
import tempfile
from pathlib import Path
from urllib.parse import quote
from urllib.request import ProxyHandler, Request, build_opener

IDS = {"simple": "hanako-simple-player", "classic": "hanako-audio-player"}
http = build_opener(ProxyHandler({}))


def read(path, fallback=None):
    if not path.is_file():
        return fallback
    return json.loads(path.read_text(encoding="utf-8-sig"))


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as stream:
        json.dump(value, stream, ensure_ascii=False)
    try:
        os.replace(stream.name, path)
    finally:
        Path(stream.name).unlink(missing_ok=True)


def active(root):
    ep = read(root / "session.json", {}) if root else {}
    port = ep.get("port")
    if isinstance(port, int) and 0 < port < 65536 and ep.get("id") in IDS.values():
        return ep
    return {}


def request(ep, route, data=None):
    if not ep:
        raise ValueError("请先在工作区打开音乐播放器")
    req = Request(f"http://127.0.0.1:{ep['port']}" + route,
                  data=json.dumps(data).encode() if data is not None else None,
                  headers={"Authorization": "Bearer " + ep["token"], "Content-Type": "application/json"})
    with http.open(req, timeout=8) as resp:
        result = json.load(resp)
    if isinstance(result, dict) and (result.get("error") or result.get("ok") is False):
        raise ValueError(result.get("error") or "播放器拒绝了操作")
    return result


def stored(track, group, folder):
    original = track.get("_stored") or {}
    ident = str(track.get("id", ""))
    source = track.get("source") or "netease"
    url = str(track.get("url") or "")
    prefix = "/api/apps/" + folder.name + "/routes/widget/"
    if source == "local" and os.path.isabs(url):
        from .local import AUDIO_EXTS, read_lrc
        src = Path(url)
        if not src.is_file() or src.suffix.lower() not in AUDIO_EXTS:
            return None
        ident = hashlib.sha256(str(src.resolve()).encode()).hexdigest()[:16] + "-" + src.name
        dest = folder / "media" / ident
        dest.parent.mkdir(parents=True, exist_ok=True)
        if not dest.exists():
            shutil.copyfile(src, dest)
        url = prefix + "media/" + quote(ident)
        lrc = src.with_suffix(".lrc")
        if lrc.is_file():
            safe = re.sub(r'[\\/:*?"<>|]', "_", track.get("title") or src.stem)
            lyric_file = folder / "lyrics" / (safe + ".lrc")
            lyric_file.parent.mkdir(parents=True, exist_ok=True)
            if not lyric_file.exists():
                lyric_file.write_text(read_lrc(str(lrc)), encoding="utf-8")
    elif source in ("bilibili", "netease", "tencent", "kugou"):
        if source == "bilibili" and track.get("cid") and "_" not in ident:
            ident += "_" + str(track["cid"])
        url = prefix + "api/music/go/" + quote(ident, safe="") + "?server=" + source
        ident = source + ":" + ident
    return {**original, "id": ident, "list": group, "name": track.get("title") or ident,
            "author": track.get("artist", ""), "pic": track.get("pic", ""), "url": url,
            "lrcUrl": original.get("lrcUrl") or (track.get("lrc", "") if source != "local" else ""),
            "mode": original.get("mode") or ("本地" if source == "local" else "在线"),
            "dur": track.get("dur", 0), "group": original.get("group", "")}


def unpack(item):
    ident = str(item.get("id") or item.get("url") or item.get("name", ""))
    source, sep, raw_id = ident.partition(":")
    if not sep or source not in ("bilibili", "netease", "tencent", "kugou"):
        source, raw_id = "local", ident
    return {"id": raw_id, "source": source, "title": item.get("name") or raw_id,
            "artist": item.get("author", ""), "pic": item.get("pic", ""), "url": item.get("url", ""),
            "lrc": item.get("lrcUrl", ""), "dur": item.get("dur", 0), "_stored": item}


def migrate(root, folder):
    if not (root / "tracks.json").exists() and not (root / "lists.json").exists():
        return
    if not (folder / "playlist.json").exists():
        tracks = [stored(t, group, folder) for group, items in read(root/"tracks.json", {}).items() for t in items]
        write(folder/"playlist.json", [t for t in tracks if t])
    if not (folder / "settings.json").exists():
        write(folder/"settings.json", {"player-lists": read(root/"lists.json", [])})

