"""Small, persistent daily CU and session activity ledger.

All spending figures are observed *decreases in account balance*, not a Google
billing ledger. Only short, continuous sampling windows are attributed; long
outages are marked as gaps rather than reconstructed. No historical rate is kept.
"""
from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timedelta
import hashlib
import json
import math
import os
from pathlib import Path
import sqlite3
import stat
import threading
import time
from typing import Iterable

from .models import Session, Usage

SAMPLE_SECONDS = 120
MAX_INTERVAL_SECONDS = 360


def default_path() -> Path:
    return Path.home() / '.local' / 'share' / 'colab-cli-control-center' / 'usage-history.sqlite3'


def _prepare_private_database(path: Path) -> None:
    """Create or repair a private regular file before SQLite can open it."""
    directory = path.parent
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    directory.chmod(0o700)

    try:
        existing = path.lstat()
    except FileNotFoundError:
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, 'O_NOFOLLOW', 0)
        descriptor = os.open(path, flags, 0o600)
    else:
        if not stat.S_ISREG(existing.st_mode):
            raise ValueError('usage history database must be a regular file')
        descriptor = os.open(path, os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0))

    try:
        if not stat.S_ISREG(os.fstat(descriptor).st_mode):
            raise ValueError('usage history database must be a regular file')
        os.fchmod(descriptor, 0o600)
    finally:
        os.close(descriptor)


def _day_parts(start: float, end: float):
    """Split observed UTC seconds at local calendar midnight, including DST."""
    cursor = start
    while cursor < end:
        here = datetime.fromtimestamp(cursor).astimezone()
        # Calendar arithmetic via mktime handles DST transitions correctly.
        nxt = here.date() + timedelta(days=1)
        next_ts = time.mktime((nxt.year,nxt.month,nxt.day,0,0,0,0,0,-1))
        if next_ts <= cursor:
            next_ts = cursor + 86400
        stop = min(end, next_ts)
        yield here.date().isoformat(), cursor, stop
        cursor = stop


def _safe_sessions(sessions: Iterable[Session] | None) -> dict[str, dict] | None:
    if sessions is None:
        return None
    out: dict[str, dict] = {}
    for s in sessions:
        if not s.manageable or not s.endpoint:
            continue
        identity = hashlib.sha256((s.name + '\0' + s.endpoint).encode()).hexdigest()[:24]
        out[identity] = {'name': s.name[:64], 'hardware': str(s.hardware)[:64], 'shape': str(s.shape)[:32]}
    return out


class DailyUsageHistory:
    def __init__(self, path: Path | None = None):
        self.path = Path(path) if path is not None else default_path()
        _prepare_private_database(self.path)
        self._lock = threading.Lock()
        with self._connect() as db:
            db.executescript('''
                CREATE TABLE IF NOT EXISTS days (
                  day TEXT PRIMARY KEY,
                  cu_decrease REAL NOT NULL DEFAULT 0,
                  cu_increase REAL NOT NULL DEFAULT 0,
                  covered_seconds REAL NOT NULL DEFAULT 0,
                  active_wall_seconds REAL NOT NULL DEFAULT 0,
                  session_seconds REAL NOT NULL DEFAULT 0,
                  gaps INTEGER NOT NULL DEFAULT 0,
                  samples INTEGER NOT NULL DEFAULT 0,
                  max_concurrent INTEGER NOT NULL DEFAULT 0,
                  first_balance REAL,
                  last_balance REAL
                );
                CREATE TABLE IF NOT EXISTS daily_sessions (
                  day TEXT NOT NULL,
                  identity TEXT NOT NULL,
                  name TEXT NOT NULL,
                  hardware TEXT NOT NULL,
                  shape TEXT NOT NULL,
                  active_seconds REAL NOT NULL DEFAULT 0,
                  first_seen REAL,
                  last_seen REAL,
                  PRIMARY KEY(day, identity)
                );
                CREATE TABLE IF NOT EXISTS latest (
                  key INTEGER PRIMARY KEY CHECK(key=1),
                  sampled_at REAL NOT NULL,
                  balance REAL,
                  sessions_json TEXT
                );
            ''')

    @contextmanager
    def _connect(self):
        db = sqlite3.connect(self.path, timeout=8)
        try:
            db.execute('PRAGMA busy_timeout=8000')
            yield db
            db.commit()
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    @staticmethod
    def _day(db, date: str):
        db.execute('INSERT OR IGNORE INTO days(day) VALUES (?)', (date,))

    def record(self, *, sampled_at: float | None = None, usage: Usage | None = None,
               sessions: Iterable[Session] | None = None):
        timestamp = float(sampled_at if sampled_at is not None else time.time())
        if not math.isfinite(timestamp) or timestamp <= 0:
            raise ValueError('invalid timestamp')
        balance = (float(usage.balance) if usage is not None and usage.balance is not None and
                   math.isfinite(float(usage.balance)) and usage.balance >= 0 else None)
        observed = _safe_sessions(sessions)
        today = datetime.fromtimestamp(timestamp).astimezone().date().isoformat()
        with self._lock, self._connect() as db:
            db.execute('BEGIN IMMEDIATE')
            prior = db.execute('SELECT sampled_at, balance, sessions_json FROM latest WHERE key=1').fetchone()
            if prior and timestamp <= prior[0]:
                return False  # stale sample from parallel web server
            self._day(db, today)
            # The first and last balances are displayed for reference, but CU
            # totals are based on valid short intervals, never on daily deltas.
            db.execute('''UPDATE days SET samples=samples+1,
                first_balance=COALESCE(first_balance, ?),
                last_balance=COALESCE(?,last_balance),
                max_concurrent=MAX(max_concurrent, ?) WHERE day=?''',
                (balance, balance, len(observed or {}), today))
            if observed is not None:
                for ident, item in observed.items():
                    db.execute('''INSERT INTO daily_sessions
                      (day,identity,name,hardware,shape,first_seen,last_seen)
                      VALUES(?,?,?,?,?,?,?) ON CONFLICT(day,identity) DO UPDATE SET
                      last_seen=excluded.last_seen, hardware=excluded.hardware,
                      shape=excluded.shape''',
                      (today,ident,item['name'],item['hardware'],item['shape'],timestamp,timestamp))
            if prior:
                prev_ts, prev_balance, prev_raw = prior
                elapsed = timestamp - prev_ts
                if elapsed > MAX_INTERVAL_SECONDS:
                    db.execute('UPDATE days SET gaps=gaps+1 WHERE day=?',(today,))
                elif elapsed > 0:
                    prev_sessions = json.loads(prev_raw) if prev_raw is not None else None
                    old_keys = set(prev_sessions or ())
                    new_keys = set(observed or ())
                    if prev_sessions is not None and observed is not None:
                        union = old_keys | new_keys
                        # One-sided observations contribute half an interval:
                        # an explicit approximation for between-poll changes.
                        for day,a,b in _day_parts(prev_ts,timestamp):
                            fraction = (b-a) / elapsed
                            self._day(db, day)
                            for ident in union:
                                weight = 1.0 if ident in old_keys and ident in new_keys else 0.5
                                secs = (b-a) * weight
                                desc = (observed or {}).get(ident) or prev_sessions[ident]
                                db.execute('''INSERT INTO daily_sessions
                                  (day,identity,name,hardware,shape,active_seconds,first_seen,last_seen)
                                  VALUES(?,?,?,?,?,?,?,?)
                                  ON CONFLICT(day,identity) DO UPDATE SET
                                  active_seconds=active_seconds+excluded.active_seconds,
                                  first_seen=MIN(first_seen,excluded.first_seen),
                                  last_seen=MAX(last_seen,excluded.last_seen)''',
                                  (day,ident,desc['name'],desc['hardware'],desc['shape'],secs,a,b))
                            wall_weight = 1.0 if old_keys and new_keys else (0.5 if union else 0.0)
                            db.execute('''UPDATE days SET session_seconds=session_seconds+?,
                              active_wall_seconds=active_wall_seconds+? WHERE day=?''',
                              (sum((b-a)*(1.0 if i in old_keys and i in new_keys else 0.5) for i in union),
                               (b-a)*wall_weight,day))
                    if prev_balance is not None and balance is not None:
                        delta = prev_balance - balance
                        for day,a,b in _day_parts(prev_ts,timestamp):
                            self._day(db,day)
                            frac=(b-a)/elapsed
                            db.execute('''UPDATE days SET cu_decrease=cu_decrease+?,
                                 cu_increase=cu_increase+?, covered_seconds=covered_seconds+?
                                 WHERE day=?''',
                                 (max(0.0,delta)*frac,max(0.0,-delta)*frac,b-a,day))
                    else:
                        db.execute('UPDATE days SET gaps=gaps+1 WHERE day=?',(today,))
            db.execute('''INSERT INTO latest(key,sampled_at,balance,sessions_json)
                         VALUES (1,?,?,?) ON CONFLICT(key) DO UPDATE SET
                         sampled_at=excluded.sampled_at,balance=excluded.balance,
                         sessions_json=excluded.sessions_json''',
                         (timestamp,balance,json.dumps(observed,ensure_ascii=False) if observed is not None else None))
        return True

    def report(self, *, limit: int = 30) -> dict:
        limit = min(max(int(limit),1), 90)
        with self._lock, self._connect() as db:
            rows = db.execute('''SELECT day,cu_decrease,cu_increase,covered_seconds,
                         active_wall_seconds,session_seconds,gaps,samples,max_concurrent,
                         first_balance,last_balance FROM days ORDER BY day DESC LIMIT ?''',(limit,)).fetchall()
            earliest = db.execute('SELECT MIN(day) FROM days').fetchone()[0]
            results=[]
            for row in rows:
                day,spent,added,coverage,wall,session_time,gaps,samples,max_concurrent,first,last=row
                sessions=[]
                for ident,name,hardware,shape,secs,first_seen,last_seen in db.execute('''
                    SELECT identity,name,hardware,shape,active_seconds,first_seen,last_seen
                    FROM daily_sessions WHERE day=? ORDER BY active_seconds DESC,name''',(day,)):
                    sessions.append({'name':name,'hardware':hardware,'shape':shape,
                                     'duration_seconds':round(secs),
                                     'first_seen':first_seen,'last_seen':last_seen})
                results.append({'date':day,'cu_used':round(spent,4),'cu_added':round(added,4),
                                'covered_seconds':round(coverage),'active_seconds':round(wall),
                                'session_seconds':round(session_time),'session_count':len(sessions),
                                'max_concurrent':max_concurrent,'gaps':gaps,'samples':samples,
                                'first_balance':first,'last_balance':last,'sessions':sessions})
        return {'days':results,'recording_since':earliest,'sample_interval_seconds':SAMPLE_SECONDS,
                'method':'observed_balance_decrease','notes':'CU 为有效采样期间账号余额下降量；运行时长为采样估算；缺失区间不补算。'}


    def summary(self, *, period: str = 'day', page: int = 0, page_size: int = 30,
                month: str | None = None, year: str | None = None) -> dict:
        """Paginated daily records; aggregate unique VM identities per month/year."""
        import re
        if period not in {'day','month','year'}:
            raise ValueError('invalid history period')
        if type(page) is not int or not 0 <= page <= 100000:
            raise ValueError('invalid history page')
        if type(page_size) is not int or not 1 <= page_size <= 60:
            raise ValueError('invalid history page size')
        if month is not None and (period != 'day' or not re.fullmatch(r'\d{4}-(0[1-9]|1[0-2])',month)):
            raise ValueError('invalid month filter')
        if year is not None and (period != 'month' or not re.fullmatch(r'\d{4}',year)):
            raise ValueError('invalid year filter')
        expr = {'day':'day','month':'substr(day,1,7)','year':'substr(day,1,4)'}[period]
        pattern = month+'-%' if month is not None else year+'-%' if year is not None else None
        where = 'WHERE day LIKE ?' if pattern is not None else ''
        bindings = (pattern,) if pattern is not None else ()
        with self._lock, self._connect() as db:
            earliest = db.execute('SELECT MIN(day) FROM days').fetchone()[0]
            total = db.execute(f'SELECT COUNT(DISTINCT {expr}) FROM days {where}',bindings).fetchone()[0]
            pages = max(1,(total+page_size-1)//page_size)
            sql = f'''SELECT {expr} AS label, SUM(cu_decrease), SUM(cu_increase),
                 SUM(covered_seconds), SUM(active_wall_seconds), SUM(session_seconds),
                 SUM(gaps), SUM(samples), MAX(max_concurrent)
                 FROM days {where} GROUP BY label ORDER BY label DESC LIMIT ? OFFSET ?'''
            records = db.execute(sql,(*bindings,page_size,page*page_size)).fetchall()
            rows=[]
            for label,spent,added,coverage,wall,sesssecs,gaps,samples,peak in records:
                lo,hi = (label,label) if period=='day' else (label+'-01',label+'-31') if period=='month' else (label+'-01-01',label+'-12-31')
                count = db.execute('SELECT COUNT(DISTINCT identity) FROM daily_sessions WHERE day >= ? AND day <= ?',(lo,hi)).fetchone()[0]
                row={'date':label,'period':period,'cu_used':round(spent or 0,4),'cu_added':round(added or 0,4),
                     'covered_seconds':round(coverage or 0),'active_seconds':round(wall or 0),
                     'session_seconds':round(sesssecs or 0),'gaps':gaps or 0,'samples':samples or 0,
                     'max_concurrent':peak or 0,'session_count':count}
                if period=='day':
                    row['sessions']=[{'name':name,'hardware':hardware,'shape':shape,
                                      'duration_seconds':round(secs),'first_seen':first,'last_seen':last}
                                     for _,name,hardware,shape,secs,first,last in db.execute('''
                                       SELECT identity,name,hardware,shape,active_seconds,first_seen,last_seen
                                       FROM daily_sessions WHERE day=? ORDER BY active_seconds DESC,name''',(label,))]
                rows.append(row)
        return {'rows':rows,'total':total,'page':page,'page_size':page_size,'pages':pages,
                'period':period,'month':month,'year':year,'recording_since':earliest,
                'sample_interval_seconds':SAMPLE_SECONDS,'method':'observed_balance_decrease',
                'notes':'CU 为有效采样期间账号余额下降量；缺失区间不补算。'}



class HistorySampler:
    def __init__(self, store: DailyUsageHistory, backend, interval: int = SAMPLE_SECONDS, backup=None):
        self.store, self.backend, self.interval, self.backup = store, backend, interval, backup
        self._stop = threading.Event()
        self.thread = threading.Thread(target=self._loop, daemon=True, name='colab-cu-history')

    def start(self):
        self.thread.start()

    def stop(self):
        self._stop.set()
        self.thread.join(timeout=1)

    def _loop(self):
        from concurrent.futures import ThreadPoolExecutor
        while not self._stop.is_set():
            t=time.time()
            with ThreadPoolExecutor(max_workers=2) as executor:
                u=executor.submit(self.backend.usage)
                s=executor.submit(self.backend.sessions)
                try: usage=u.result(timeout=35)
                except Exception: usage=None
                try: sessions=s.result(timeout=35)
                except Exception: sessions=None
            try:
                self.store.record(sampled_at=t,usage=usage,sessions=sessions)
            except Exception:
                pass  # Never interrupt GPU management because history is unavailable.
            if self.backup is not None:
                try: self.backup.maybe_start()
                except Exception: pass  # Daily backup never stalls CU monitoring.
            self._stop.wait(self.interval)
