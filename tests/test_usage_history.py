"""Daily-only CU and session accounting tests, including midnight and outages."""
from datetime import datetime, timezone
import json
import os
import stat
import time
from urllib.request import Request, urlopen
from http.server import ThreadingHTTPServer
from pathlib import Path
import threading

import pytest

from colab_control.models import Session, Usage
from colab_control.usage_history import DailyUsageHistory
from colab_control.server import build_handler
from auth_helpers import auth_headers, pair_server


def at(day, hour, minute, second=0):
    return datetime.fromisoformat(f'{day}T{hour:02d}:{minute:02d}:{second:02d}+00:00').timestamp()


def session(name='alpha', instance='VM-1', gpu='G4'):
    return Session(name,instance,gpu,'High-RAM','GPU','IDLE')


def test_history_storage_is_private_under_permissive_umask(tmp_path):
    directory=tmp_path/'state'
    previous=os.umask(0)
    try:
        store=DailyUsageHistory(directory/'history.sqlite3')
    finally:
        os.umask(previous)
    assert stat.S_IMODE(directory.stat().st_mode)==0o700
    assert stat.S_IMODE(store.path.stat().st_mode)==0o600
    assert store.record(sampled_at=at('2026-11-06',10,0),usage=Usage(10),sessions=[])
    assert store.report()['days'][0]['last_balance']==10


def test_history_repairs_existing_permissions(tmp_path):
    directory=tmp_path/'state';directory.mkdir();directory.chmod(0o755)
    database=directory/'history.sqlite3';database.touch();database.chmod(0o644)
    DailyUsageHistory(database)
    assert stat.S_IMODE(directory.stat().st_mode)==0o700
    assert stat.S_IMODE(database.stat().st_mode)==0o600


@pytest.mark.parametrize('kind',['symlink','directory'])
def test_history_rejects_non_regular_database_paths(tmp_path,kind):
    database=tmp_path/'history.sqlite3'
    if kind=='symlink':
        target=tmp_path/'other.sqlite3';target.touch();database.symlink_to(target)
    else:
        database.mkdir()
    with pytest.raises(ValueError,match='regular file'):
        DailyUsageHistory(database)


def test_daily_sessions_and_consumption_without_rates(tmp_path,monkeypatch):
    monkeypatch.setenv('TZ','UTC');time.tzset()
    path=tmp_path/'history.db'
    store=DailyUsageHistory(path)
    start=at('2026-11-06',10,0)
    store.record(sampled_at=start,usage=Usage(100,9,2),sessions=[session('a','1'),session('b','2')])
    store.record(sampled_at=start+120,usage=Usage(99.4,999,2),sessions=[session('a','1'),session('b','2')])
    report=store.report();d=report['days'][0]
    assert d['session_count']==2 and d['max_concurrent']==2
    assert d['active_seconds']==120 and d['session_seconds']==240
    assert d['cu_used']==pytest.approx(.6)
    assert sum(s['duration_seconds'] for s in d['sessions'])==240
    assert 'rate' not in json.dumps(report)
    assert store.report()['days'][0]==DailyUsageHistory(path).report()['days'][0]


def test_session_end_and_new_instance_same_name_are_distinct(tmp_path,monkeypatch):
    monkeypatch.setenv('TZ','UTC');time.tzset()
    store=DailyUsageHistory(tmp_path/'db')
    t=at('2026-11-06',12,0)
    store.record(sampled_at=t,usage=Usage(100),sessions=[session('a','vm1')])
    store.record(sampled_at=t+120,usage=Usage(99),sessions=[])
    store.record(sampled_at=t+240,usage=Usage(98),sessions=[session('a','vm2')])
    d=store.report()['days'][0]
    assert d['session_count']==2 and d['cu_used']==2
    assert d['active_seconds']==120  # 60 sec on each transition interval
    assert sorted(s['duration_seconds'] for s in d['sessions'])==[60,60]


def test_midnight_split_for_cu_and_elapsed(tmp_path,monkeypatch):
    monkeypatch.setenv('TZ','UTC');time.tzset()
    store=DailyUsageHistory(tmp_path/'db')
    t=at('2026-11-06',23,59)
    store.record(sampled_at=t,usage=Usage(100),sessions=[session()])
    store.record(sampled_at=t+120,usage=Usage(98),sessions=[session()])
    days={r['date']:r for r in store.report()['days']}
    assert len(days)==2
    for d in days.values():
        assert d['cu_used']==pytest.approx(1)
        assert d['active_seconds']==60 and d['session_seconds']==60
        assert d['session_count']==1


def test_gap_no_fake_history_and_topups_not_spend(tmp_path,monkeypatch):
    monkeypatch.setenv('TZ','UTC');time.tzset()
    store=DailyUsageHistory(tmp_path/'db');t=at('2026-11-06',12,0)
    store.record(sampled_at=t,usage=Usage(100),sessions=[session()])
    store.record(sampled_at=t+361,usage=Usage(20),sessions=[session()])
    store.record(sampled_at=t+481,usage=Usage(150),sessions=[session()])
    d=store.report()['days'][0]
    assert d['cu_used']==0 and d['cu_added']==130 and d['gaps']>=1
    assert d['active_seconds']==120
    assert d['session_seconds']==120
    assert store.record(sampled_at=t+20,usage=Usage(99),sessions=[] ) is False
    assert store.report()['days'][0]==d


def test_missing_cli_data_cannot_fabricate_spending_or_sessions(tmp_path,monkeypatch):
    monkeypatch.setenv('TZ','UTC');time.tzset()
    store=DailyUsageHistory(tmp_path/'db');t=at('2026-11-06',12,0)
    store.record(sampled_at=t,usage=Usage(100),sessions=[session()])
    store.record(sampled_at=t+120,usage=None,sessions=None)
    store.record(sampled_at=t+240,usage=Usage(90),sessions=[session()])
    d=store.report()['days'][0]
    assert d['cu_used']==0 and d['session_seconds']==0 and d['gaps']>0
    assert d['session_count']==1


def test_history_api_reads_without_new_live_cli_calls(tmp_path,monkeypatch):
    monkeypatch.setenv('TZ','UTC');time.tzset()
    store=DailyUsageHistory(tmp_path/'db');store.record(sampled_at=at('2026-11-06',12,0),usage=Usage(10),sessions=[])
    class ForbiddenBackend:
        def usage(self): raise AssertionError('history read must not call live usage')
        def sessions(self): raise AssertionError('history read must not call live sessions')
    srv=ThreadingHTTPServer(('127.0.0.1',0),build_handler(ForbiddenBackend(),'csrf',history=store))
    thread=threading.Thread(target=srv.serve_forever,daemon=True);thread.start()
    try:
        root=f'http://127.0.0.1:{srv.server_port}'
        pair_server(root,'csrf')
        request=Request(root+'/api/history?days=30',headers=auth_headers(root))
        with urlopen(request,timeout=2) as r:
            x=json.load(r)
        assert x['days'][0]['date']=='2026-11-06' and x['sample_interval_seconds']==120
    finally:
        srv.shutdown();srv.server_close();thread.join(2)
