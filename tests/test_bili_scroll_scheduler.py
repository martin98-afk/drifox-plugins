# -*- coding: utf-8 -*-
"""bili-scroll regression: scheduler/ledger only; no external endpoint or credentials."""
import datetime
import importlib
import sys
import types
from pathlib import Path
from unittest.mock import patch

import pytest
qtcore = pytest.importorskip("PyQt5.QtCore")
QCoreApplication, QEventLoop, QTimer = qtcore.QCoreApplication, qtcore.QEventLoop, qtcore.QTimer

ROOT = Path(__file__).resolve().parents[1] / "plugins" / "bili-scroll"


@pytest.fixture
def modules(monkeypatch, tmp_path):
    app = QCoreApplication.instance() or QCoreApplication([])
    monkeypatch.syspath_prepend(str(ROOT))
    # Stub only external model orchestration and data-dir capability. The exact
    # scheduler/store code and actual PyQt timers run normally.
    run = types.ModuleType("biliscroll_core.round_runner")
    run.load_settings = lambda: {"peak_night": True, "peak_noon": True, "daily_quota": 5}
    run.run_duty_round = lambda: {"status": "success"}
    paths = types.ModuleType("biliscroll_core.paths")
    paths.plugin_data_root = lambda: tmp_path
    monkeypatch.setitem(sys.modules, run.__name__, run)
    monkeypatch.setitem(sys.modules, paths.__name__, paths)
    for name in ("biliscroll_core.scheduler", "biliscroll_core.store"):
        monkeypatch.delitem(sys.modules, name, raising=False)
    scheduler = importlib.import_module("biliscroll_core.scheduler")
    store = importlib.import_module("biliscroll_core.store")
    yield app, scheduler, store


def test_same_night_once_and_next_noon_and_night(modules, monkeypatch):
    _, scheduler, store = modules
    now = datetime.datetime(2027, 1, 1, 22)
    class Clock(datetime.datetime):
        @classmethod
        def now(cls):
            return now
    clock = types.SimpleNamespace(datetime=Clock, timedelta=datetime.timedelta)
    monkeypatch.setattr(scheduler, "_dt", clock)
    count = []
    class Thread:
        def __init__(self, target, **kwargs):
            pass
        def is_alive(self):
            return False
        def start(self):
            count.append(now.isoformat())
    monkeypatch.setattr(scheduler, "threading", types.SimpleNamespace(Thread=Thread))
    monkeypatch.setattr(store.DutyStore, "count_picked_today", lambda self: 0)
    s = scheduler.DutyScheduler()
    s._tick_inner()
    now = datetime.datetime(2027, 1, 2, 1)
    # Recreate scheduler against persisted file: restart stays idempotent.
    s = scheduler.DutyScheduler()
    s._tick_inner()
    now = datetime.datetime(2027, 1, 2, 12)
    s._tick_inner()
    now = datetime.datetime(2027, 1, 2, 13)
    s._tick_inner()
    now = datetime.datetime(2027, 1, 2, 22)
    s._tick_inner()
    assert count == ["2027-01-01T22:00:00", "2027-01-02T12:00:00", "2027-01-02T22:00:00"]
    assert s._load_state()["window_days"] == {"night": "2027-01-02", "noon": "2027-01-02"}


def test_qt_startup_timer_is_cancelled(modules):
    _, scheduler, _ = modules
    s = scheduler.DutyScheduler()
    called = []
    s._tick_inner = lambda: called.append("tick")
    s._startup_timer.setInterval(5)
    s.start()
    s.start()
    s.stop()
    loop = QEventLoop()
    QTimer.singleShot(30, loop.quit)
    loop.exec_()
    assert not called and not s._startup_timer.isActive()
    s.start()
    QTimer.singleShot(30, loop.quit)
    loop.exec_()
    s.stop()
    assert called == ["tick"]


def test_quota_with_none_report_and_legacy_headings(modules, monkeypatch):
    _, _, module = modules
    monkeypatch.setattr(module, "_TODAY", lambda: "2027-01-02")
    s = module.DutyStore()
    s.seen_append("BV1234567890", "精选", "UP", "挑了")
    s.seen_append("BV1234567890", "精选", "UP", "评论")
    s.seen_append("BV1234567891", "跳过", "UP", "跳过")
    assert s.count_picked_today() == 1
    s.report_append("### 本轮无输出\n### BV1234567890 已精选\n### BV1234567892 老日报")
    assert s.count_picked_today() == 2


def test_digest_contains_all_rounds_and_other_day(modules, monkeypatch):
    _, _, module = modules
    day = "2027-01-01"
    monkeypatch.setattr(module, "_TODAY", lambda: day)
    s = module.DutyStore()
    s.seen_append("BV1234567890", "前一天", "UP", "挑了")
    s.digest_sync_today()
    day = "2027-01-02"
    s.seen_append("BV1234567891", "午间", "UP", "挑了")
    path = Path(s.digest_sync_today())
    s.seen_append("BV1234567892", "夜间", "UP", "挑了")
    s.digest_sync_today()
    body = path.read_text(encoding="utf-8")
    assert "前一天" in body and "午间" in body and "夜间" in body
    assert body.count("## 2027-01-02") == 1
    s.digest_sync_today()
    assert path.read_text(encoding="utf-8") == body


def test_failure_to_persist_skips_schedule(modules, monkeypatch):
    _, scheduler, store = modules
    now = datetime.datetime(2027, 1, 1, 22)
    class Clock(datetime.datetime):
        @classmethod
        def now(cls):
            return now
    monkeypatch.setattr(scheduler, "_dt", types.SimpleNamespace(datetime=Clock, timedelta=datetime.timedelta))
    monkeypatch.setattr(store.DutyStore, "count_picked_today", lambda self: 0)
    s = scheduler.DutyScheduler()
    s._save_state = lambda state: False
    s._tick_inner()
    assert s._round_thread is None
