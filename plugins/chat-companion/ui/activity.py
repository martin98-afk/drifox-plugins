"""按窗口和会话保存近期活动。草稿和交互始终按来源路由。

单窗口多会话下 conversation.activity.sessions() 只列当前会话；其他打开和后台
输出的会话由活动表投影 states()/subscribe_states() 与 session.list() 补齐。
"""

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
        from drifox_zero.sdk import caps_for

        return caps_for(name, plugin=PLUGIN, surface="ui")
    except (ImportError, RuntimeError, KeyError):
        return None


def runtime_hint(session_id):
    """仅在用户展开该会话时读取，不把运行状态写进消息和通知历史。"""
    if session_id:
        try:
            read = capability("service.fox-runtime:summary")
            data = read(session_id) if callable(read) else None
            if data:
                return (
                    f"最近一次 Fox 运行 · {int(data['steps'])} 步 · {int(data['verified'])} 条核验回执"
                    f" · {int(data.get('missing', 0))} 类待核验 · {int(data['denied'])} 次拒绝"
                )
        except Exception:
            pass
    return ""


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
    state_incoming = pyqtSignal(dict)
    session_created = pyqtSignal(tuple)

    def __init__(self, parent):
        super().__init__(parent)
        self.connected = False
        self.feed = None
        self.table = False
        self.window_id = ""
        self.open_ids = None
        self.titles = {}
        self.states = {}
        self.sessions = OrderedDict()
        self.cards = OrderedDict()
        self.stamps = {}
        self.muted = set()
        self.limit = 50
        self.seen = deque(maxlen=256)
        self.incoming.connect(self.receive)
        self.state_incoming.connect(self.receive_state)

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
        self.window_id = ""
        self.table = callable(self.feed.get("states")) and callable(self.feed.get("subscribe_states"))
        if self.table:
            try:
                self.table = bool(self.feed["subscribe_states"](self.enqueue_state))
            except Exception:
                self.table = False
        for event in self.feed["snapshot"](200):
            self.receive(event, replay=True)
        self.sync_sessions(notify_active=True)
        self.changed.emit()

    def enqueue(self, payload):
        self.incoming.emit(payload)

    def enqueue_state(self, payload):
        self.state_incoming.emit(payload)

    def current_window_id(self):
        if self.window_id:
            return self.window_id
        current = capability("window.current")
        info = (current() if callable(current) else None) or {}
        self.window_id = str(info.get("window_id") or "")
        return self.window_id

    def key_for(self, session_id):
        sid = str(session_id or "")
        if not sid:
            return None
        for key in self.sessions:
            if key[1] == sid:
                return key
        wid = self.current_window_id()
        return (wid, sid) if wid else None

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
        self.sync_titles()
        self.sync_states(notify_active=notify_active, live=live)
        if self.table:
            # 单窗口多会话：sessions() 只列当前会话，其余会话按 session.list 判断是否仍打开。
            if self.open_ids is not None:
                for key, row in self.sessions.items():
                    if key in live or key[1] in self.states or key[1] in self.open_ids:
                        continue
                    row.closed = True
                    row.pending.clear()
                    self.cards.pop(key, None)
        else:
            for key, row in self.sessions.items():
                if key not in live:
                    row.closed = True
                    row.pending.clear()
                    self.cards.pop(key, None)
        self.trim()

    def sync_titles(self):
        """用 session.list 补全窗口内所有打开会话的标题，并记下仍打开的会话。"""
        lister = capability("session.list")
        if not callable(lister):
            return
        try:
            rows = lister() or []
        except Exception:
            return
        ids = set()
        for item in rows:
            if not isinstance(item, dict):
                continue
            sid = str(item.get("session_id") or "")
            if not sid:
                continue
            ids.add(sid)
            title = str(item.get("title") or "")
            if not title:
                continue
            self.titles[sid] = title
            key = self.key_for(sid)
            if key and key in self.sessions:
                self.sessions[key].title = title
        self.open_ids = ids

    def sync_states(self, notify_active=False, live=()):
        """活动表投影：覆盖当前会话之外仍在后台输出的会话。"""
        states = self.feed.get("states") if self.feed else None
        if not callable(states):
            return
        try:
            current = states() or {}
        except Exception:
            return
        self.states = {str(sid): str(state or "") for sid, state in current.items() if sid}
        for sid, state in self.states.items():
            self.apply_state(sid, state, notify=notify_active)
        for key, row in self.sessions.items():
            if key in live or key[1] in self.states or row.closed or row.pending:
                continue
            if row.state in ("running", "review", "waiting"):
                self.apply_state(key[1], "")

    def apply_state(self, session_id, state, notify=False):
        """把活动表状态（streaming/question/error/空）落到会话行并更新通知。"""
        key = self.key_for(session_id)
        if key is None:
            return False
        row = self.sessions.get(key)
        if row is None:
            if not state:
                return False
            row = self.sessions[key] = Conversation(self.titles.get(key[1]) or key[1][:8])
        previous = row.state
        if state == "streaming":
            row.state = "review" if row.tools else "running"
        elif state == "question":
            row.state = "waiting"
        elif state == "error":
            row.state = "failed"
        elif row.state != "failed":
            if previous in ("running", "review"):
                row.outcome = "已完成"
            row.state = "idle"
        changed = row.state != previous
        if row.state == "idle" and changed and previous in ("running", "review") and key == self.active_key():
            self.clear_card(key)
        elif key not in self.muted and not row.closed and (changed or notify):
            if row.state in ("running", "review"):
                self.cards[key] = row.entries[-1] if row.entries else "正在回复"
                self.cards.move_to_end(key)
                self.stamps[key] = time.time()
            elif row.state == "waiting":
                self.cards[key] = row.entries[-1] if row.entries else "等待回答"
                self.cards.move_to_end(key)
                self.stamps[key] = time.time()
            elif row.state == "failed":
                self.cards[key] = row.entries[-1] if row.entries else "会话出错"
                self.cards.move_to_end(key)
                self.stamps[key] = time.time()
            elif row.state == "idle" and changed and previous in ("running", "review"):
                self.cards[key] = "回复已完成"
                self.cards.move_to_end(key)
                self.stamps[key] = time.time()
        return changed

    def receive_state(self, payload):
        if not isinstance(payload, dict):
            return
        sid = str(payload.get("session_id") or "")
        state = str(payload.get("state") or "")
        if not sid:
            return
        if state:
            self.states[sid] = state
            if not any(key[1] == sid for key in self.sessions):
                self.sync_titles()
        else:
            self.states.pop(sid, None)
        if self.apply_state(sid, state):
            self.trim()
            self.changed.emit()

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
        if event.get("title"):
            self.titles[key[1]] = row.title
        call = event.get("call_id")
        summary = str(event.get("summary") or "")[:2000]
        if kind in ("created", "changed"):
            if not self.table:
                # 旧宿主同窗口一次只承载一个会话：切换即关闭旧会话。
                for other, previous in self.sessions.items():
                    if other[0] == key[0] and other != key:
                        previous.closed = True
                        previous.pending.clear()
                        self.cards.pop(other, None)
            row.closed = False
            if not replay and kind == "changed" and self.is_completed(row):
                self.clear_card(key)
            if not self.table or kind == "created":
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
        if not replay and kind == "finished" and key == self.active_key():
            self.clear_card(key)
        elif (not replay and not row.closed and key not in self.muted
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

    @staticmethod
    def is_completed(row):
        return row is not None and row.state == "idle" and row.outcome == "已完成"

    def clear_card(self, key):
        self.cards.pop(key, None)
        self.stamps.pop(key, None)

    def dismiss(self, key):
        self.clear_card(key)
        self.changed.emit()

    def active_key(self):
        current = capability("window.current")
        info = (current() if current else {}) or {}
        return info.get("window_id"), info.get("session_id")
