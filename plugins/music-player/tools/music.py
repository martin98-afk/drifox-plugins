# -*- coding: utf-8 -*-
"""music-player 工具：搜歌 / 播放 / 歌单 / 收藏 / 本地音乐。

设计口径：
- 搜索结果同时进队列，模型可以接着 play 或 create_list
- 所有改曲库的动作（建单、收藏、导入本地）立即落盘
- 播放动作改 state，真正出声由工作台页的 网页媒体引擎 负责
"""

from __future__ import annotations

import sys
from pathlib import Path

_PLUGIN_ROOT = Path(__file__).resolve().parent.parent
if str(_PLUGIN_ROOT) not in sys.path:
    sys.path.insert(0, str(_PLUGIN_ROOT))

from loguru import logger  # noqa: E402

from app.plugins.sdk import ToolResult  # noqa: E402

GROUP = "音乐"


def _src():
    from music_core import sources

    return sources


def _st():
    from music_core import state

    return state


def _lib():
    from music_core import library

    return library


def _local():
    from music_core import local

    return local


def _fmt(tracks, limit=15):
    lines = []
    for i, t in enumerate(tracks[:limit], 1):
        artist = t.get("artist") or "未知歌手"
        src = t.get("source") or ""
        tag = f"（{_src().SERVER_LABEL.get(src, src)}）" if src else ""
        lines.append(f"{i}. {t.get('title')} — {artist}{tag}")
    return "\n".join(lines)


# ── 搜歌 ────────────────────────────────────────────────

def _search_impl(tool_ctx, **kwargs):
    kw = str(kwargs.get("keyword") or "").strip()
    srv = str(kwargs.get("source") or "bilibili").strip().lower()
    try:
        limit = int(kwargs.get("limit") or 15)
    except Exception:
        limit = 15
    if not kw:
        return ToolResult(False, error="keyword 不能为空")
    try:
        tracks = _src().search(kw, srv, limit)
    except Exception as e:  # noqa: BLE001
        return ToolResult(False, error=f"搜索失败：{e}")
    if not tracks:
        return ToolResult(
            False,
            error=f"没搜到「{kw}」，换个关键词或换源（bilibili/netease/tencent/kugou）",
        )
    _st().set_queue(tracks, 0, f"search:{kw}")
    from app.plugins.sdk import caps_for
    from music_core import player_bridge
    prefs = caps_for("plugin.config.read", plugin="music-player", surface="tool")
    if prefs and prefs("auto_play", True) and player_bridge.active(_lib().data_root()):
        _play_queue(tracks, 0, "recent")
    return ToolResult(
        True,
        content=(
            f"搜到 {len(tracks)} 首（{_src().SERVER_LABEL.get(srv, srv)}）：\n{_fmt(tracks)}\n\n"
            "用 play_music 指定第几首播放，或 music_list action=create 存成歌单。"
        ),
    )


# ── 播放 ────────────────────────────────────────────────

def _play_impl(tool_ctx, **kwargs):
    kw = str(kwargs.get("keyword") or "").strip()
    srv = str(kwargs.get("source") or "bilibili").strip().lower()
    idx_raw = kwargs.get("index")

    if kw:
        tracks = _src().search(kw, srv, 15)
        if not tracks:
            return ToolResult(False, error=f"没搜到「{kw}」")
        _st().set_queue(tracks, 0, "recent")
    snap = _st().snapshot()
    index = int(idx_raw) - 1 if idx_raw not in (None, "") else snap["index"]
    return _play_queue(snap["queue"], index, snap["list_id"])


def _player(action, **args):
    from music_core import player_bridge as bridge
    root = _lib().data_root()
    if not root:
        raise ValueError("无法打开播放器数据目录")
    return bridge.request(bridge.active(root), "/host/control", {"action": action, **args})


def _play_queue(tracks, index, list_id):
    from music_core import player_bridge as bridge
    if not tracks or not 0 <= index < len(tracks):
        return ToolResult(False, error="队列为空或曲目序号超出范围")
    ep, folder = _lib()._catalog()
    if not ep:
        return ToolResult(False, error="请先在工作区打开音乐播放器")
    entries = [bridge.stored(t, list_id, folder) for t in tracks]
    if any(t is None for t in entries):
        return ToolResult(False, error="队列中的本地文件已移动")
    _player("play", tracks=entries, index=index, list=list_id)
    _st().set_queue(tracks, index, list_id)
    return ToolResult(True, content="已请求播放：" + tracks[index]["title"])


def _current_track():
    from music_core import player_bridge as bridge
    _, folder = _lib()._catalog()
    if bridge.active(folder.parent):
        track = _player("status").get("track")
    else:
        track = bridge.read(folder/"playback.json", {}).get("currentTrack")
    return bridge.unpack(track) if track else _st().current()


def _control_impl(tool_ctx, **kwargs):
    action = kwargs.pop("action", "status")
    if action == "volume":
        kwargs["value"] = max(0, min(100, int(kwargs.get("value", 70))))
    if action not in ("status", "pause", "resume", "next", "prev", "stop", "volume", "mute", "repeat", "shuffle"):
        return ToolResult(False, error="未知播放动作")
    data = _player(action, **kwargs)
    track = data.get("track") or {}
    if action == "status":
        return ToolResult(True, content=f"{'播放中' if data['playing'] else '已暂停'}：{track.get('name') or '队列为空'}"
                          f" · {data['position']:.0f}/{data['duration']:.0f} 秒 · 音量 {data['volume']}%")
    return ToolResult(True, content=f"播放器已收到 {action}，当前曲目：{track.get('name') or '无'}")


# ── 歌单 ────────────────────────────────────────────────

def _list_impl(tool_ctx, **kwargs):
    action = str(kwargs.get("action") or "show").strip().lower()
    lib = _lib()

    if action == "show":
        name = str(kwargs.get("name") or "").strip()
        lists = lib.load_lists()
        if not name:
            lines = ["歌单："]
            for x in lists:
                n = len(lib.list_tracks(x["id"]))
                lines.append(f"  {x['name']}（{n} 首）")
            return ToolResult(True, content="\n".join(lines))
        target = next((x for x in lists if x["name"] == name), None)
        if target is None:
            return ToolResult(False, error=f"没有叫「{name}」的歌单")
        tracks = lib.list_tracks(target["id"])
        if not tracks:
            return ToolResult(True, content=f"「{name}」是空的")
        return ToolResult(True, content=f"「{name}」{len(tracks)} 首：\n{_fmt(tracks, 30)}")

    if action == "create":
        name = str(kwargs.get("name") or "").strip()
        if not name:
            return ToolResult(False, error="歌单名不能为空")
        item = lib.create_list(name)
        given = kwargs.get("tracks")
        if isinstance(given, list) and given:
            lib.set_list_tracks(item["id"], given)
        else:
            q = _st().snapshot().get("queue") or []
            if q:
                lib.set_list_tracks(item["id"], q)
        n = len(lib.list_tracks(item["id"]))
        return ToolResult(True, content=f"歌单「{name}」已保存，{n} 首")

    if action == "play":
        name = str(kwargs.get("name") or "").strip()
        if not name:
            return ToolResult(False, error="要指定歌单名")
        lists = lib.load_lists()
        target = next((x for x in lists if x["name"] == name), None)
        if target is None:
            return ToolResult(False, error=f"没有叫「{name}」的歌单")
        tracks = lib.list_tracks(target["id"])
        if not tracks:
            return ToolResult(False, error=f"「{name}」是空的")
        return _play_queue(tracks, 0, target["id"])

    if action == "delete":
        name = str(kwargs.get("name") or "").strip()
        lists = lib.load_lists()
        target = next((x for x in lists if x["name"] == name), None)
        if target is None:
            return ToolResult(False, error=f"没有叫「{name}」的歌单")
        try:
            lib.delete_list(target["id"])
        except Exception as e:  # noqa: BLE001
            return ToolResult(False, error=str(e))
        return ToolResult(True, content=f"歌单「{name}」已删除")

    if action == "rename":
        old_name = str(kwargs.get("name") or "").strip()
        new_name = str(kwargs.get("new_name") or "").strip()
        target = next((x for x in lib.load_lists() if x["name"] == old_name), None)
        if target is None:
            return ToolResult(False, error=f"没有叫「{old_name}」的歌单")
        try:
            lib.rename_list(target["id"], new_name)
        except Exception as e:  # noqa: BLE001
            return ToolResult(False, error=str(e))
        return ToolResult(True, content=f"歌单已重命名为「{new_name}」")

    if action in {"add", "remove"}:
        name = str(kwargs.get("name") or "").strip()
        target = next((x for x in lib.load_lists() if x["name"] == name), None)
        if target is None:
            return ToolResult(False, error=f"没有叫「{name}」的歌单")
        track = kwargs.get("track")
        if not isinstance(track, dict) or not track.get("title"):
            track = _current_track()
        if not track:
            return ToolResult(False, error="请提供 track 或先播放一首歌")
        ok = lib.add_track(target["id"], track) if action == "add" else lib.remove_track(target["id"], track)
        return ToolResult(True, content=f"已{'加入' if action == 'add' else '移出'}歌单「{name}」") if ok else ToolResult(False, error="操作失败")

    return ToolResult(False, error=f"未知动作 {action}（show/create/play/delete/rename/add/remove）")


# ── 收藏 ────────────────────────────────────────────────

def _favorite_impl(tool_ctx, **kwargs):
    action = str(kwargs.get("action") or "toggle").strip().lower()
    lib = _lib()
    if action == "list":
        tracks = lib.list_tracks("fav")
        if not tracks:
            return ToolResult(True, content="还没有收藏的曲目")
        return ToolResult(True, content=f"收藏 {len(tracks)} 首：\n{_fmt(tracks, 30)}")

    cur = _current_track()
    if cur is None:
        return ToolResult(False, error="当前没有播放曲目")

    if action == "toggle":
        now = lib.toggle_favorite(cur)
        return ToolResult(
            True, content=f"《{cur.get('title')}》{'已收藏' if now else '已取消收藏'}"
        )
    if action == "add":
        lib.add_track("fav", cur)
        return ToolResult(True, content=f"《{cur.get('title')}》已收藏")
    if action == "remove":
        lib.remove_track("fav", cur)
        return ToolResult(True, content=f"《{cur.get('title')}》已取消收藏")
    return ToolResult(False, error=f"未知动作 {action}（toggle/add/remove/list）")


# ── 本地音乐 ────────────────────────────────────────────

def _local_impl(tool_ctx, **kwargs):
    action = str(kwargs.get("action") or "scan").strip().lower()
    loc = _local()
    lib = _lib()

    if action == "scan":
        folder = str(kwargs.get("folder") or "").strip()
        if not folder:
            folder = str(tool_ctx.get("workdir") or "")
        try:
            recursive = bool(kwargs.get("recursive", True))
            tracks = loc.scan_folder(folder, recursive)
        except Exception as e:  # noqa: BLE001
            return ToolResult(False, error=str(e))
        if not tracks:
            return ToolResult(False, error=f"「{folder}」下没找到音频文件")
        for t in tracks:
            lib.add_local(t)
        _st().set_queue(tracks, 0, "local")
        return ToolResult(
            True,
            content=f"扫到 {len(tracks)} 首并已加入「本地」歌单：\n{_fmt(tracks, 20)}",
        )

    if action == "import":
        paths = kwargs.get("paths")
        if not isinstance(paths, list):
            return ToolResult(False, error="paths 必须是文件路径数组")
        tracks = loc.import_files(paths)
        if not tracks:
            return ToolResult(False, error="没解析出可用的音频文件")
        for t in tracks:
            lib.add_local(t)
        return ToolResult(True, content=f"导入 {len(tracks)} 首：\n{_fmt(tracks, 20)}")

    if action == "show":
        tracks = lib.list_tracks("local")
        if not tracks:
            return ToolResult(True, content="「本地」歌单是空的，用 local_music action=scan 扫一个目录")
        return ToolResult(True, content=f"本地 {len(tracks)} 首：\n{_fmt(tracks, 30)}")

    return ToolResult(False, error=f"未知动作 {action}（scan/import/show）")


def _import_impl(tool_ctx, **kwargs):
    """导入在线单曲或歌单链接，并可选地建立自定义歌单。"""
    raw = str(kwargs.get("url") or "").strip()
    if not raw:
        return ToolResult(False, error="url 不能为空")
    try:
        tracks = _src().import_link(raw, str(kwargs.get("source") or ""))
    except Exception as e:  # noqa: BLE001
        return ToolResult(False, error=f"导入失败：{e}")
    if not tracks:
        return ToolResult(False, error="链接无法解析，支持单曲或歌单分享链接")

    list_name = str(kwargs.get("list_name") or "").strip()
    if list_name:
        item = _lib().create_list(list_name)
        _lib().set_list_tracks(item["id"], tracks)
    else:
        _st().set_queue(tracks, 0, "import")
    return ToolResult(
        True,
        content=(
            f"已导入 {len(tracks)} 首{f'到歌单「{list_name}」' if list_name else '到播放队列'}：\n"
            f"{_fmt(tracks, 30)}"
        ),
    )


def _checked(fn):
    def run(tool_ctx, **kwargs):
        try:
            return fn(tool_ctx, **kwargs)
        except (OSError, ValueError, TypeError) as exc:
            return ToolResult(False, error=str(exc))
    return run


def register(registry):
    registry.register(
        "search_music",
        {
            "type": "function",
            "function": {
                "name": "search_music",
                "description": (
                    "在线搜歌，结果同时填进播放队列。默认 B站（免会员可播），"
                    "也可选 netease/tencent/kugou。"
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "keyword": {"type": "string", "description": "歌名、歌手或「歌手 歌名」"},
                        "source": {
                            "type": "string",
                            "enum": ["bilibili", "netease", "tencent", "kugou"],
                            "description": "音源，默认 bilibili",
                        },
                        "limit": {"type": "number", "description": "返回条数，默认 15"},
                    },
                    "required": ["keyword"],
                },
            },
        },
        impl=_checked(_search_impl),
        danger="safe",
        icon="search",
        cn_name="搜歌",
        group=GROUP,
        description="在线搜歌并填入队列",
    )

    registry.register(
        "play_music",
        {
            "type": "function",
            "function": {
                "name": "play_music",
                "description": "搜歌并播放。给 index 播搜索结果里第几首（从 1 起）。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "keyword": {"type": "string", "description": "歌名或「歌手 歌名」"},
                        "index": {"type": "number", "description": "搜结果里第几首，默认 1"},
                        "source": {
                            "type": "string",
                            "enum": ["bilibili", "netease", "tencent", "kugou"],
                            "description": "音源，默认 bilibili",
                        },
                    },
                    "required": [],
                },
            },
        },
        impl=_checked(_play_impl),
        danger="safe",
        icon="play",
        cn_name="播放",
        group=GROUP,
        description="搜歌并播放",
    )

    registry.register(
        "music_control",
        {
            "type": "function",
            "function": {
                "name": "music_control",
                "description": "播放控制：status / pause / resume / next / prev / stop / volume / mute / repeat / shuffle。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "action": {
                            "type": "string",
                            "enum": [
                                "status", "pause", "resume", "next", "prev", "stop", "volume", "mute", "repeat", "shuffle",
                            ],
                        },
                        "value": {"type": "number", "description": "音量 0~100"},
                        "mode": {"type": "string", "enum": ["off", "all", "one"]},
                        "enabled": {"type": "boolean", "description": "shuffle 时是否开启"},
                    },
                    "required": ["action"],
                },
            },
        },
        impl=_checked(_control_impl),
        danger="safe",
        icon="control",
        cn_name="播放控制",
        group=GROUP,
        description="暂停/继续/切歌/循环/随机/调音量",
    )

    registry.register(
        "music_list",
        {
            "type": "function",
            "function": {
                "name": "music_list",
                "description": (
                    "歌单管理：show 看歌单或某歌单曲目；create 建单"
                    "（不给 tracks 就存当前队列）；play 播整个歌单；delete/rename/add/remove 管理曲目。"
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "action": {"type": "string", "enum": ["show", "create", "play", "delete", "rename", "add", "remove"]},
                        "name": {"type": "string", "description": "歌单名"},
                        "new_name": {"type": "string", "description": "rename 时的新名称"},
                        "track": {"type": "object", "description": "add/remove 时的曲目，不给则使用当前曲目"},
                        "tracks": {
                            "type": "array",
                            "items": {"type": "object"},
                            "description": "可选，指定曲目；不给则用当前队列",
                        },
                    },
                    "required": ["action"],
                },
            },
        },
        impl=_checked(_list_impl),
        danger="safe",
        icon="list",
        cn_name="歌单",
        group=GROUP,
        description="建单/查看/播放/删除歌单",
    )

    registry.register(
        "music_favorite",
        {
            "type": "function",
            "function": {
                "name": "music_favorite",
                "description": "收藏管理：toggle 切换当前曲目收藏 / add / remove / list 看收藏。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "action": {"type": "string", "enum": ["toggle", "add", "remove", "list"]},
                    },
                    "required": ["action"],
                },
            },
        },
        impl=_checked(_favorite_impl),
        danger="safe",
        icon="heart",
        cn_name="收藏",
        group=GROUP,
        description="收藏当前曲目或查看收藏列表",
    )

    registry.register(
        "local_music",
        {
            "type": "function",
            "function": {
                "name": "local_music",
                "description": (
                    "本地音乐：scan 扫目录（不给 folder 用当前工作目录）"
                    "；import 导入指定文件；show 看本地歌单。"
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "action": {"type": "string", "enum": ["scan", "import", "show"]},
                        "folder": {"type": "string", "description": "要扫描的目录"},
                        "recursive": {"type": "boolean", "description": "是否递归，默认 true"},
                        "paths": {
                            "type": "array",
                            "items": {"type": "string"},
                            "description": "import 时的文件路径数组",
                        },
                    },
                    "required": ["action"],
                },
            },
        },
        impl=_checked(_local_impl),
        danger="safe",
        icon="folder",
        cn_name="本地音乐",
        group=GROUP,
        description="扫描/导入本地音频文件",
    )

    registry.register(
        "import_music",
        {
            "type": "function",
            "function": {
                "name": "import_music",
                "description": "从网易云、QQ、酷狗或 B 站分享链接导入单曲/歌单，可选保存到自建歌单。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "url": {"type": "string", "description": "单曲或歌单分享链接"},
                        "source": {"type": "string", "enum": ["netease", "tencent", "kugou", "bilibili"]},
                        "list_name": {"type": "string", "description": "可选，自建歌单名称"},
                    },
                    "required": ["url"],
                },
            },
        },
        impl=_checked(_import_impl),
        danger="safe",
        icon="link",
        cn_name="导入链接",
        group=GROUP,
        description="导入在线单曲或歌单",
    )

    logger.info("[music-player] 7 tools registered")
