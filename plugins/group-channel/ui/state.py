# -*- coding: utf-8 -*-
"""标题栏频道列表与全屏聊天页共享的选中态。

两个组件由宿主分别构造，生命周期也不一致；用模块级状态 + 弱引用订阅
同步「当前频道」，避免任何一方持有对方实例。
"""

from __future__ import annotations

import weakref
from typing import Callable, List

_current_channel_id = ""
_listeners: List[weakref.WeakMethod] = []
_refresh_listeners: List[weakref.WeakMethod] = []
_active_speaker = ""
_speaker_listeners: List[weakref.WeakMethod] = []


def active_speaker() -> str:
    return _active_speaker


def subscribe_speaker(listener: Callable[[str], None]) -> None:
    if callable(listener):
        _speaker_listeners.append(weakref.WeakMethod(listener))


def set_active_speaker(name: str) -> None:
    global _active_speaker
    name = name or ""
    if name == _active_speaker:
        return
    _active_speaker = name
    alive: List[weakref.WeakMethod] = []
    for ref in _speaker_listeners:
        fn = ref()
        if fn is None:
            continue
        alive.append(ref)
        try:
            fn(name)
        except Exception:  # noqa: BLE001
            pass
    _speaker_listeners[:] = alive


def current_channel_id() -> str:
    return _current_channel_id


def subscribe_refresh(listener: Callable[[], None]) -> None:
    if callable(listener):
        _refresh_listeners.append(weakref.WeakMethod(listener))


def notify_channels_changed() -> None:
    """频道增删改后广播，让标题栏列表与聊天页各自刷新。"""
    alive: List[weakref.WeakMethod] = []
    for ref in _refresh_listeners:
        fn = ref()
        if fn is None:
            continue
        alive.append(ref)
        try:
            fn()
        except Exception:  # noqa: BLE001
            pass
    _refresh_listeners[:] = alive


def subscribe(listener: Callable[[str], None]) -> None:
    if not callable(listener):
        return
    _listeners.append(weakref.WeakMethod(listener))


def set_current_channel(channel_id: str) -> None:
    global _current_channel_id
    channel_id = channel_id or ""
    if channel_id == _current_channel_id:
        return
    _current_channel_id = channel_id
    alive: List[weakref.WeakMethod] = []
    for ref in _listeners:
        fn = ref()
        if fn is None:
            continue
        alive.append(ref)
        try:
            fn(channel_id)
        except Exception:  # noqa: BLE001 - 单个监听器失败不影响其他
            pass
    _listeners[:] = alive
