"""按窗口和会话保存近期活动。草稿和交互始终按来源路由。"""

import time
from collections import OrderedDict, deque
from dataclasses import dataclass, field

from PyQt5.QtCore import QObject, pyqtSignal

PLUGIN = "chat-companion"
# 通知在托盘里的存活时间：失败 1 小时、待输入 1 天、待检查 7 天；运行中不过期。
NOTIFICATION_TTL = {"failed": 3600, "waiting": 86400, "review": 604800}
STATUS_PRIORITY = {"waiting": 0, "failed": 1, "running": 2, "review": 3}
STATE_LABELS = {"waiting": "需要输入", "review": "检查中", "running": "运行中", "failed": "失败"}
PENDING_LABELS = {"question": "待回答", "permission": "待审批"}


def capability(name):
    try:
        from app.plugins.sdk import caps_for

        return caps_for(name, plugin=PLUGIN, surface="ui")
    except (ImportError, RuntimeError, KeyError):
        return None


@dataclass
class Conversation:
    title: str
    state: str = "idle"
    entries: deque = field(default_factory=lambda: deque(maxlen=24))
    tools: set = field(default_factory=set)
    pending: dict = field(default_factory=dict)
    closed: bool = False
    outcome: str = ""

    @property
    def status(self):
        if self.closed:
            return "可恢复"
        if self.state == "idle":
            return self.outcome or "空闲"
        return STATE_LABELS[self.state]

    @property
    def marker(self):
        """状态徽标的（色调, 文案）。色调供样式区分，文案为空表示不显示徽标。"""
        if self.closed:
            return "closed", "可恢复"
        if self.pending:
            kind = next(iter(self.pending.values()))
            return kind, PENDING_LABELS.get(kind, "待处理")
        if self.state in STATE_LABELS:
            return self.state, STATE_LABELS[self.state]
        if self.outcome == "已完成":
            return "done", "已完成"
        if self.outcome:
            return "closed", self.outcome
        return "", ""


class Activity(QObject):
    changed = pyqtSignal()
    incoming = pyqtSignal(dict)
    session_created = pyqtSignal(tuple)

    def __init__(self, parent):
        super().__init__(parent)
        self.connected = False
        self.feed = None
        self.sessions = OrderedDict()
        self.cards = OrderedDict()
        self.stamps = {}
        self.muted = set()
        self.limit = 50
        self.seen = deque(maxlen=256)
        self.incoming.connect(self.receive)

    @property
    def state(self):
        states = {row.state for row in self.sessions.values() if not row.closed}
        return next((s for s in ("waiting", "failed", "running", "review") if s in states), "idle")

    def connect_host(self):
        if self.connected:
            return
        self.feed = capability("conversation.activity")
        if not self.feed or not self.feed["subscribe"](self.enqueue):
            return
        self.connected = True
        for event in self.feed["snapshot"](200):
            self.receive(event, replay=True)
        self.sync_sessions(notify_active=True)
        self.changed.emit()

    def enqueue(self, payload):
        self.incoming.emit(payload)

    def sync_sessions(self, notify_active=False):
        if not self.feed:
            return
        live = set()
        for item in self.feed["sessions"]():
            key = item["window_id"], item["session_id"]
            live.add(key)
            row = self.sessions.setdefault(key, Conversation(item["title"]))
            row.closed = False
            row.title = item["title"] or key[1]
            row.pending = {value: kind for kind, value in (
                ("question", item.get("question_id")), ("permission", item.get("permission_id"))) if value}
            if row.pending or item["state"] == "question":
                row.state = "waiting"
            elif item["state"] in ("streaming", "thinking"):
                row.state = "review" if row.tools else "running"
            elif item["state"] == "error":
                row.state = "failed"
            elif row.state != "failed":
                row.state = "idle"
            if notify_active and key not in self.muted and (
                row.pending or item["state"] in ("question", "streaming", "thinking")
            ):
                self.cards[key] = row.entries[-1] if row.entries else ""
                self.stamps[key] = time.time()
        for key, row in self.sessions.items():
            if key not in live:
                row.closed = True
                row.pending.clear()
                self.cards.pop(key, None)
        self.trim()

    def receive(self, event, replay=False):
        eid = event.get("event_id")
        key = event.get("window_id"), event.get("session_id")
        if not all(key) or not eid or eid in self.seen:
            return
        self.seen.append(eid)
        kind = event["event_type"]
        row = self.sessions.setdefault(key, Conversation(event.get("title") or key[1]))
        self.sessions.move_to_end(key)
        row.title = event.get("title") or row.title
        call = event.get("call_id")
        summary = str(event.get("summary") or "")[:2000]
        if kind in ("created", "changed"):
            for other, previous in self.sessions.items():
                if other[0] == key[0] and other != key:
                    previous.closed = True
                    previous.pending.clear()
                    self.cards.pop(other, None)
            row.closed = False
            row.tools.clear()
            row.state = "idle"
            row.outcome = ""
        elif kind == "closed":
            row.closed = True
            row.pending.clear()
            self.cards.pop(key, None)
        elif kind in ("finished", "stopped", "failed", "started"):
            row.tools.clear()
            row.pending.clear()
            row.outcome = {"finished": "已完成", "stopped": "已停止"}.get(kind, "")
            row.state = {"failed": "failed", "started": "running"}.get(kind, "idle")
        else:
            if kind in ("permission", "question") and call:
                row.pending[call] = kind
            elif call:
                row.pending.pop(call, None)
                if kind == "tool_started":
                    row.tools.add(call)
                elif kind == "tool_finished":
                    row.tools.discard(call)
            elif kind == "question_closed":
                row.pending = {i: k for i, k in row.pending.items() if k != "question"}
            row.state = "waiting" if row.pending else "review" if row.tools else "running"
        if summary:
            row.entries.append(summary)
        # 启动回放只还原历史；建页、换页和关闭标签也只更新会话列表。
        if (not replay and not row.closed and key not in self.muted
                and kind in {"started", "finished", "failed", "stopped", "tool_started",
                             "tool_finished", "permission", "question"}):
            self.cards[key] = summary
            self.cards.move_to_end(key)
            self.stamps[key] = time.time()
        self.trim()
        if not replay:
            self.changed.emit()
            if kind == "created":
                self.session_created.emit(key)

    def ordered_cards(self):
        """按状态优先级排卡片，同级保持最新在前。"""
        newest_first = list(reversed(self.cards))
        return sorted(newest_first, key=lambda key: STATUS_PRIORITY.get(
            self.sessions[key].state if key in self.sessions else "idle", 4))

    def expire_cards(self, now=None):
        """清掉超过存活时间的通知，返回是否有变化。"""
        now = time.time() if now is None else now
        stale = []
        for key in self.cards:
            row = self.sessions.get(key)
            ttl = NOTIFICATION_TTL.get(row.state if row else "")
            if ttl and now - self.stamps.get(key, now) > ttl:
                stale.append(key)
        for key in stale:
            self.cards.pop(key, None)
            self.stamps.pop(key, None)
        return bool(stale)

    def trim(self):
        while len(self.cards) > self.limit:
            key, _ = self.cards.popitem(last=False)
            self.stamps.pop(key, None)
        while len(self.sessions) > max(200, self.limit):
            key, _ = self.sessions.popitem(last=False)
            self.cards.pop(key, None)
            self.stamps.pop(key, None)

    def dismiss(self, key):
        self.cards.pop(key, None)
        self.stamps.pop(key, None)
        self.changed.emit()

    def active_key(self):
        current = capability("window.current")
        info = (current() if current else {}) or {}
        return info.get("window_id"), info.get("session_id")
