"""Offline regression for official context-stats and git-dashboard source.
No network, no account, database writes limited to the pytest tmp_path fixture.
"""
import datetime
import importlib.util
import os
import sqlite3
import sys
import time
from pathlib import Path
import pytest


ROOT=Path(__file__).resolve().parents[1]

def load_source(name,path):
    spec=importlib.util.spec_from_file_location(name,ROOT/path)
    module=importlib.util.module_from_spec(spec);sys.modules[name]=module
    spec.loader.exec_module(module);return module

@pytest.fixture
def usage_data(monkeypatch,tmp_path):
    module=load_source("qa_context_stats_data","plugins/context-stats/ui/data.py")
    path=tmp_path/"sessions.db"
    db=sqlite3.connect(path)
    db.execute("CREATE TABLE sessions (session_id TEXT, project TEXT, compaction_state TEXT, created_at TEXT, message_count INT, context_usage INT, messages TEXT)")
    day=datetime.date.today().isoformat()
    db.executemany("INSERT INTO sessions VALUES (?,?,?,?,?,?,?)",[("qa1","fixture","{}",day+" 10:00",2,123,"[]"),("qa2","fixture",'{"active":true}',day+" 11:00",3,321,"[]")])
    db.commit();db.close()
    monkeypatch.setattr(module,"_DEV_DB_PATH",path)
    module._found_db_path=None
    return module,path

def test_ro_stats_and_fixture_results(usage_data):
    module,path=usage_data
    result=module.get_stats()
    assert result["total_tokens"]==444 and result["total_messages"]==5
    assert result["total_sessions"]==2 and result["total_compacted"]==1
    conn=module._get_db_connection()
    with pytest.raises(sqlite3.OperationalError,match="readonly"):
        conn.execute("CREATE TABLE qa_readonly_fixture_only (n INTEGER)")
    conn.close()
    # Existing read connection cannot create another profile DB if file disappeared.
    path.unlink()
    assert module._get_db_connection() is None and not path.exists()

def test_retry_error_unchanged_db_and_midnight_refresh(usage_data,monkeypatch):
    module,_=usage_data
    calls=[]
    def get():
        calls.append(True)
        return module._empty_stats("temporary failure" if len(calls)==1 else None)
    monkeypatch.setattr(module,"_fetch_stats",get)
    assert module.get_stats()["error"]
    assert module.get_stats()["error"] and len(calls)==1
    module._cache["ts"]-=6
    assert not module.get_stats()["error"] and len(calls)==2
    key=module._cache["key"]
    module._cache["key"]=(key[0],"1900-01-01")
    assert not module.get_stats()["error"] and len(calls)==3
