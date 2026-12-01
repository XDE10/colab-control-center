"""Long-term CU pagination, aggregation, backup, and endpoint regression tests."""
from datetime import datetime, timedelta, timezone
from http.server import ThreadingHTTPServer
import json
import sqlite3
import threading
import time
from urllib.request import Request, urlopen

import pytest

from colab_control.models import Session, Usage
from colab_control.usage_history import DailyUsageHistory
from colab_control.history_backup import HistoryBackup, REMOTE_ROOT
from colab_control.server import build_handler
from auth_helpers import auth_headers, pair_server
from colab_control.preferences import save


def _session(name='gpu', endpoint='stable'):
    return Session(name,endpoint,'G4','Standard','GPU','IDLE')


def _when(d):
    return datetime.fromisoformat(d+'T12:00:00+00:00').timestamp()


def _populate(store):
    # Single VM remains the same for multiple days, unique count must remain 1.
    for day, amount in [('2024-12-31',100),('2025-01-01',99),('2025-12-31',98),
                        ('2026-01-01',97),('2026-11-05',96)]:
        t = _when(day)
        store.record(sampled_at=t,usage=Usage(amount),sessions=[_session()])
        store.record(sampled_at=t+120,usage=Usage(amount-.5),sessions=[_session()])


def _get(url, timeout=2):
    return urlopen(Request(url, headers=auth_headers(url)), timeout=timeout)


def test_month_and_year_aggregation_deduplicates_vm(tmp_path,monkeypatch):
    monkeypatch.setenv('TZ','UTC'); time.tzset()
    store=DailyUsageHistory(tmp_path/'history.sqlite3');_populate(store)
    monthly=store.summary(period='month')
    assert monthly['total']==5
    assert len(monthly['rows'])==5
    assert all(row['session_count']==1 and row['cu_used']==.5 for row in monthly['rows'])
    yearly=store.summary(period='year')
    assert yearly['total']==3
    assert [row['date'] for row in yearly['rows']]==['2026','2025','2024']
    assert [row['cu_used'] for row in yearly['rows']]==[1.0,1.0,.5]
    assert yearly['rows'][0]['session_count']==1
    assert 'rate' not in json.dumps(yearly)


def test_history_filters_and_pagination(tmp_path,monkeypatch):
    monkeypatch.setenv('TZ','UTC');time.tzset()
    store=DailyUsageHistory(tmp_path/'history.sqlite3');_populate(store)
    first=store.summary(period='day',page=0,page_size=2)
    second=store.summary(period='day',page=1,page_size=2)
    third=store.summary(period='day',page=2,page_size=2)
    assert first['pages']==3 and first['total']==5
    assert len(first['rows'])==len(second['rows'])==2
    assert len(third['rows'])==1
    assert not ({x['date'] for x in first['rows']} & {x['date'] for x in second['rows']})
    assert store.summary(period='day',month='2025-12')['rows'][0]['date']=='2025-12-31'
    assert store.summary(period='month',year='2026')['total']==2
    assert store.summary(period='year',page=99)['rows']==[]
    assert store.summary(period='day')['recording_since']=='2024-12-31'

@pytest.mark.parametrize('kw',[{'period':'bad'},{'page':-1},{'page_size':61},{'month':'../no'},
                             {'period':'month','month':'2026-11'},{'period':'year','year':'2026'},
                             {'period':'month','year':'2026-11'}])
def test_history_rejects_bad_queries(tmp_path,kw):
    store=DailyUsageHistory(tmp_path/'db')
    with pytest.raises(ValueError):store.summary(**kw)


def test_history_api_new_and_old_contract(tmp_path,monkeypatch):
    monkeypatch.setenv('TZ','UTC');time.tzset()
    store=DailyUsageHistory(tmp_path/'db');_populate(store)
    class NoLiveCLI:
        def usage(self):raise AssertionError('must not fetch live balance')
        def sessions(self):raise AssertionError('must not fetch live sessions')
    srv=ThreadingHTTPServer(('127.0.0.1',0),build_handler(NoLiveCLI(),'csrf',history=store))
    t=threading.Thread(target=srv.serve_forever,daemon=True);t.start()
    try:
        root=f'http://127.0.0.1:{srv.server_port}'
        pair_server(root,'csrf')
        u=root+'/api/history'
        with _get(u+'?period=month&year=2026&size=2') as r:x=json.load(r)
        assert x['period']=='month' and x['total']==2
        with _get(u+'?days=3') as r:x=json.load(r)
        assert len(x['days'])==3
    finally:
        srv.shutdown();srv.server_close();t.join(2)


def test_backup_consistent_sqlite_snapshot_and_monthly(tmp_path, monkeypatch):
    monkeypatch.setenv('XDG_CONFIG_HOME',str(tmp_path/'settings'))
    save({'driveMode':'custom','historyBackup':True})
    db=tmp_path/'usage.sqlite3';store=DailyUsageHistory(db)
    store.record(sampled_at=_when('2026-11-06'),usage=Usage(80),sessions=[_session()])
    uploads=[]
    def fake_upload(snapshot, dest):
        with sqlite3.connect(snapshot) as conn:
            assert conn.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
            assert conn.execute('SELECT COUNT(*) FROM days').fetchone()[0]==1
        uploads.append(dest)
    backup=HistoryBackup(db,state_path=tmp_path/'backup-status.json',uploader=fake_upload)
    assert backup.maybe_start(now=_when('2026-11-06'))
    for _ in range(100):
        if not backup.status()['running']:break
        time.sleep(.02)
    assert not backup.status()['running']
    assert uploads==[REMOTE_ROOT+'/latest.sqlite3',REMOTE_ROOT+'/monthly/2026-11.sqlite3']
    assert not backup.maybe_start(now=_when('2026-11-06')+300)
    assert backup.status()['last_success']
    assert (tmp_path/'backup-status.json').stat().st_mode&0o777==0o600
    assert not any(n.name.endswith('.sqlite3') for n in tmp_path.iterdir() if n!=db)


def test_backup_mode_gating_and_user_disable(tmp_path,monkeypatch):
    monkeypatch.setenv('XDG_CONFIG_HOME',str(tmp_path/'settings'))
    db=tmp_path/'history.sqlite3';DailyUsageHistory(db)
    backup=HistoryBackup(db,uploader=lambda *args:(_ for _ in ()).throw(AssertionError('must not run')))
    save({'driveMode':'official','historyBackup':True})
    assert backup.maybe_start() is False
    assert backup.status()['supported'] is False
    save({'driveMode':'custom','historyBackup':False})
    assert backup.maybe_start() is False
    assert backup.status()['enabled'] is False


def test_backup_failure_does_not_mark_success_and_can_retry(tmp_path,monkeypatch):
    monkeypatch.setenv('XDG_CONFIG_HOME',str(tmp_path/'settings'))
    save({'driveMode':'custom','historyBackup':True})
    db=tmp_path/'history.sqlite3';DailyUsageHistory(db)
    attempts=[]
    def flaky(snapshot,dest):
        attempts.append(dest)
        if len(attempts)==1:raise RuntimeError('network offline')
    backup=HistoryBackup(db,state_path=tmp_path/'state.json',uploader=flaky)
    ts=_when('2026-11-06')
    assert backup.maybe_start(now=ts)
    for _ in range(100):
        if not backup.status()['running']:break
        time.sleep(.02)
    assert backup.status()['last_success'] is None
    assert 'network offline' in backup.status()['last_error']
    assert not backup.maybe_start(now=ts+60)
    assert backup.maybe_start(now=ts+1900)
    for _ in range(100):
        if not backup.status()['running']:break
        time.sleep(.02)
    assert backup.status()['last_success'] is not None
    assert backup.status()['last_error'] is None


def test_backup_thread_does_not_block_samples_and_api_status(tmp_path, monkeypatch):
    from threading import Event
    monkeypatch.setenv('XDG_CONFIG_HOME',str(tmp_path/'settings'))
    save({'driveMode':'custom','historyBackup':True})
    db=tmp_path/'db';store=DailyUsageHistory(db)
    entered, release=Event(),Event()
    def slow_upload(snapshot,dest):
        entered.set()
        release.wait(timeout=3)
    backup=HistoryBackup(db,state_path=tmp_path/'backup.json',uploader=slow_upload)
    srv=ThreadingHTTPServer(('127.0.0.1',0),build_handler(object(),'csrf',history=store,backup=backup))
    srvthread=threading.Thread(target=srv.serve_forever,daemon=True);srvthread.start()
    try:
        pair_server(f'http://127.0.0.1:{srv.server_port}','csrf')
        t0=time.monotonic()
        assert backup.maybe_start(now=_when('2026-11-06'))
        assert entered.wait(1)
        # The ongoing upload must not acquire the SQLite recording lock.
        assert store.record(sampled_at=_when('2026-11-06'),usage=Usage(100),sessions=[])
        assert time.monotonic()-t0<1.5
        with _get(f'http://127.0.0.1:{srv.server_port}/api/history/backup-status',timeout=1) as r:
            status=json.load(r)
        assert status['running'] is True and status['supported'] is True
    finally:
        release.set()
        srv.shutdown();srv.server_close();srvthread.join(2)
