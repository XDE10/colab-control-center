"""Opt-in-by-setting, daily SQLite snapshot upload to existing rclone Drive.

No credentials are saved by this module. Uses the user's existing custom rclone
configuration; official Colab drivemount cannot be used from WSL without a VM.
The sampler never waits on rclone. Failure is observable and safe to retry.
"""
from __future__ import annotations

from datetime import datetime
import json
from pathlib import Path
import sqlite3
import subprocess
import tempfile
import threading
import time
import uuid

from .preferences import load as load_preferences
from .transfer_jobs import rclone_binary_config

REMOTE_ROOT = 'ColabControl/backups/cu-history'
RETRY_INTERVAL_SECONDS = 30 * 60


class HistoryBackup:
    def __init__(self, database: Path, state_path: Path | None = None, uploader=None):
        self.database = Path(database)
        self.state_path = state_path or self.database.with_name('usage-history-backup.json')
        self.uploader = uploader or self._upload
        self._lock = threading.Lock()
        self._running = False
        self._retry_after = 0.0
        self._state = self._load_state()

    def _load_state(self):
        try:
            if self.state_path.stat().st_size > 8192 or self.state_path.is_symlink():
                return {}
            x = json.loads(self.state_path.read_text(encoding='utf-8'))
            return x if isinstance(x,dict) else {}
        except (OSError, ValueError, TypeError):
            return {}

    def _save_state(self):
        self.state_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        tmp = self.state_path.with_name('.history-backup-'+uuid.uuid4().hex+'.tmp')
        try:
            with tmp.open('x',encoding='utf-8') as f:
                json.dump(self._state,f,ensure_ascii=False)
                f.write('\n')
            tmp.chmod(0o600)
            tmp.replace(self.state_path)
            self.state_path.chmod(0o600)
        finally:
            tmp.unlink(missing_ok=True)

    def status(self):
        prefs = load_preferences()
        enabled = prefs.get('historyBackup',True) is True
        custom = prefs.get('driveMode') == 'custom'
        with self._lock:
            return {'enabled':enabled,'supported':custom,
                    'running':self._running,'last_success':self._state.get('last_success'),
                    'last_error':self._state.get('last_error'),
                    'remote_path':'mydrive:'+REMOTE_ROOT+'/' if custom else None,
                    'next_attempt':'控制台运行时每日尝试；失败 30 分钟后重试' if enabled and custom else None}

    def maybe_start(self, now: float | None = None) -> bool:
        prefs = load_preferences()
        if prefs.get('driveMode') != 'custom' or prefs.get('historyBackup',True) is not True:
            return False
        now = time.time() if now is None else float(now)
        today = datetime.fromtimestamp(now).astimezone().date().isoformat()
        with self._lock:
            if self._running or now < self._retry_after or self._state.get('last_day') == today:
                return False
            if not self.database.is_file():
                return False
            self._running = True
            self._retry_after = now + RETRY_INTERVAL_SECONDS
        threading.Thread(target=self._backup_once,args=(today,),daemon=True,name='colab-cu-drive-backup').start()
        return True

    def _backup_once(self, today: str):
        try:
            # Make a consistent SQLite snapshot; NEVER copy the live DB bytes.
            with tempfile.TemporaryDirectory(prefix='colab-cu-history-') as temp:
                snapshot = Path(temp)/'usage-history.sqlite3'
                with sqlite3.connect(self.database.resolve().as_uri()+'?mode=ro',uri=True,timeout=10) as src, sqlite3.connect(snapshot) as dst:
                    src.backup(dst)
                with sqlite3.connect(snapshot) as db:
                    if db.execute('PRAGMA quick_check').fetchone()[0] != 'ok':
                        raise RuntimeError('SQLite 快照完整性检查失败')
                month = today[:7]
                self.uploader(snapshot,f'{REMOTE_ROOT}/latest.sqlite3')
                self.uploader(snapshot,f'{REMOTE_ROOT}/monthly/{month}.sqlite3')
            with self._lock:
                self._state={'last_day':today,'last_success':datetime.now().astimezone().isoformat(timespec='seconds'),
                             'last_error':None}
                self._save_state()
        except Exception as error:
            with self._lock:
                self._state['last_error']=str(error)[:240]
                self._save_state()
        finally:
            with self._lock:
                self._running=False

    @staticmethod
    def _upload(snapshot: Path, remote_relative: str):
        binary, config, remote = rclone_binary_config()
        # Fixed, application-owned destination; no user-provided remote paths.
        result = subprocess.run([binary,'--config',str(config),'copyto',str(snapshot),remote+remote_relative,
                                 '--retries','2','--low-level-retries','2'],
                                capture_output=True,text=True,timeout=120,check=False)
        if result.returncode:
            raise RuntimeError('Drive 备份上传失败：'+(result.stderr.strip()[-160:] or 'rclone error'))
