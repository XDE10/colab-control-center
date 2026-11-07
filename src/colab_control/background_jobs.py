"""Bounded in-process task tracking for long-running CLI operations.

A browser disconnect must not cancel a submitted server-side operation.  Jobs
are deliberately transient: server shutdown ends them; unlike upload staging,
this subsystem makes no promise of resume after server restart.
"""
from __future__ import annotations

from dataclasses import dataclass, asdict
import secrets
import threading
import time
from typing import Callable


class JobError(ValueError):
    pass


@dataclass
class Task:
    id: str
    operation: str
    state: str = 'queued'
    stage: str = '排队中'
    message: str = ''
    created_at: float = 0.0
    finished_at: float | None = None


class TaskCenter:
    def __init__(self, *, max_running: int = 3, max_history: int = 60):
        self._lock = threading.Lock()
        self._tasks: dict[str, Task] = {}
        self._max_running = max_running
        self._max_history = max_history

    def list(self) -> list[dict]:
        with self._lock:
            return [asdict(t) for t in sorted(self._tasks.values(), key=lambda x: x.created_at, reverse=True)]

    def get(self, task_id: str) -> dict:
        with self._lock:
            item = self._tasks.get(task_id)
            if not item:
                raise JobError('后台任务不存在或已过期')
            return asdict(item)

    def submit(self, operation: str, run: Callable[[], dict]) -> dict:
        with self._lock:
            if sum(t.state in ('queued', 'running') for t in self._tasks.values()) >= self._max_running:
                raise JobError('已有多个后台任务，请等待其中一个完成')
            # Prune completed entries without disturbing active work.
            old = sorted((t for t in self._tasks.values() if t.state in ('done','failed')), key=lambda x: x.created_at)
            for item in old[:max(0, len(self._tasks) - self._max_history + 1)]:
                self._tasks.pop(item.id, None)
            task = Task(id=secrets.token_hex(16), operation=operation, created_at=time.time())
            self._tasks[task.id] = task

        def worker():
            with self._lock:
                task.state, task.stage = 'running', '正在执行'
            try:
                result = run()
                with self._lock:
                    task.state, task.stage = 'done', '已完成'
                    task.message = str(result.get('message', '操作已完成'))[:240]
                    task.finished_at = time.time()
            except Exception as exc:
                with self._lock:
                    task.state, task.stage = 'failed', '执行失败'
                    task.message = str(exc)[:240] or type(exc).__name__
                    task.finished_at = time.time()
        threading.Thread(target=worker, name='ccc-task-'+task.id[:8], daemon=True).start()
        return self.get(task.id)
