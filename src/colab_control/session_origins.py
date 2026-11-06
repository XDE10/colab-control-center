"""Best-effort LOCAL creation provenance; never evidence of a remote account actor.

The official ``colab new`` CLI writes a ``session_created`` event with its VM
endpoint to ``~/.config/colab-cli/history/<session>.jsonl``. Matching this
*on this WSL filesystem* does not require intercepting/overriding the user's
``colab`` command, though a copied/edited local log is not forensic proof.
Unknown sessions must NEVER be labeled as created by someone else.
"""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import threading
import time
import uuid

SAFE_NAME = re.compile(r"^[A-Za-z0-9_.-]{1,64}$")
MAX_LOG_BYTES = 16 * 1024 * 1024  # read only first/last 8 MiB per session


def default_path() -> Path:
    return (Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) /
            "colab-cli-control-center" / "session-origins.json")


def default_history_dir() -> Path:
    return Path.home() / ".config" / "colab-cli" / "history"


def _parse_timestamp(raw: object) -> float | None:
    try:
        if not isinstance(raw, str) or len(raw) > 48:
            return None
        d = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        if d.tzinfo is None:
            return None
        timestamp = d.timestamp()
        if 0 < timestamp <= time.time() + 86400:
            return timestamp
    except (ValueError, TypeError, OverflowError):
        pass
    return None


class SessionOrigins:
    def __init__(self, path: Path | None = None, cli_history_dir: Path | None = None):
        self.path = Path(path) if path is not None else default_path()
        self.cli_history_dir = Path(cli_history_dir) if cli_history_dir is not None else default_history_dir()
        self.device_path = self.path.with_name("device-id")
        self._lock = threading.RLock()
        self._entries = self._load()
        self._log_cache: dict[tuple[str, str], tuple[int, int, float | None]] = {}

    def _load(self) -> dict:
        try:
            if not self.path.is_file() or self.path.stat().st_size > 2_000_000:
                return {}
            obj = json.loads(self.path.read_text(encoding="utf-8"))
            if not isinstance(obj, dict):
                return {}
            return {key: value for key, value in obj.items()
                    if isinstance(key, str) and len(key) == 40 and isinstance(value, dict)}
        except (ValueError, OSError, TypeError):
            return {}

    @staticmethod
    def _key(session) -> str | None:
        if not session.manageable or not session.name or not session.endpoint:
            return None
        return hashlib.sha256((session.name + "\0" + session.endpoint).encode()).hexdigest()[:40]

    def _local_id(self) -> str | None:
        """Random per-install device tag; no raw hardware, Windows, or OAuth IDs."""
        try:
            existing = self.device_path.read_text(encoding="ascii").strip()
            if re.fullmatch(r"[a-f0-9]{16}", existing):
                return existing
        except FileNotFoundError:
            pass
        except OSError:
            return None
        self.device_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        candidate = uuid.uuid4().hex[:16]
        try:
            fd = os.open(str(self.device_path), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            with os.fdopen(fd, "w", encoding="ascii") as file:
                file.write(candidate + "\n")
            return candidate
        except FileExistsError:
            try:
                existing = self.device_path.read_text(encoding="ascii").strip()
                return existing if re.fullmatch(r"[a-f0-9]{16}", existing) else None
            except OSError:
                return None
        except OSError:
            return None

    def _write(self):
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        if len(self._entries) > 3000:
            ordered = sorted(self._entries.items(), key=lambda pair: float(pair[1].get("first_seen", 0)))
            self._entries = dict(ordered[-3000:])
        temp = self.path.with_name(".session-origins-" + uuid.uuid4().hex + ".tmp")
        try:
            with temp.open("x", encoding="utf-8") as file:
                json.dump(self._entries, file, ensure_ascii=False, separators=(",", ":"))
            temp.chmod(0o600)
            temp.replace(self.path)
            self.path.chmod(0o600)
        finally:
            temp.unlink(missing_ok=True)

    def _cli_create_time(self, session) -> float | None:
        """Read official local history only. Match BOTH session name and endpoint.

        Cache based on file metadata to avoid rescanning logs each refresh. No
        remote process, authentication, or CLI invocation is performed here.
        """
        if not SAFE_NAME.fullmatch(session.name) or not session.endpoint:
            return None
        file = self.cli_history_dir / (session.name + ".jsonl")
        try:
            if file.is_symlink() or not file.is_file():
                return None
            stat = file.stat()
            cache_key = (session.name, session.endpoint)
            marker = (stat.st_mtime_ns, stat.st_size)
            cached = self._log_cache.get(cache_key)
            if cached and cached[:2] == marker:
                return cached[2]
            found: float | None = None
            # First and last 8 MiB permit old and newly appended sessions in a
            # lengthy log. A very large middle gap is intentionally unknown.
            chunks = []
            with file.open("rb") as stream:
                chunks.append(stream.read(min(stat.st_size, MAX_LOG_BYTES // 2)))
                if stat.st_size > MAX_LOG_BYTES // 2:
                    stream.seek(max(0, stat.st_size - MAX_LOG_BYTES // 2))
                    chunks.append(stream.read(MAX_LOG_BYTES // 2))
            for block in chunks:
                for line in block.splitlines():
                    if b'"session_created"' not in line or len(line) > 32_768:
                        continue
                    try:
                        entry = json.loads(line)
                    except (ValueError, UnicodeError):
                        continue
                    if (isinstance(entry, dict) and entry.get("event_type") == "session_created"
                            and entry.get("endpoint") == session.endpoint):
                        created = _parse_timestamp(entry.get("timestamp"))
                        if created is not None:
                            found = created if found is None else max(found, created)
            self._log_cache[cache_key] = (marker[0], marker[1], found)
            if len(self._log_cache) > 256:
                self._log_cache.clear()
            return found
        except (OSError, ValueError):
            return None

    def mark_created(self, session) -> None:
        """Called ONLY after this dashboard allocates and verifies an actual VM."""
        key = self._key(session)
        if key is None:
            return
        with self._lock:
            now = time.time()
            previous = self._entries.get(key, {})
            self._entries[key] = {"name": session.name, "source": "dashboard",
                                  "first_seen": previous.get("first_seen", now),
                                  "created_at": now, "device_id": self._local_id()}
            self._write()

    def annotate(self, sessions: list) -> list[dict]:
        from dataclasses import asdict
        with self._lock:
            changed = False
            now = time.time()
            result = []
            for session in sessions:
                key = self._key(session)
                existing = self._entries.get(key) if key else None
                if key and not existing:
                    existing = {"name": session.name, "source": "unknown", "first_seen": now}
                    self._entries[key] = existing
                    changed = True
                # The official CLI writes the same local event for terminal- and
                # dashboard-created sessions, so only promote UNKNOWN entries.
                if key and existing and existing.get("source") == "unknown":
                    created = self._cli_create_time(session)
                    if created is not None:
                        existing.update(source="wsl_cli", created_at=created, device_id=self._local_id())
                        changed = True
                item = {**asdict(session), "manageable": session.manageable}
                item["origin"] = existing.get("source") if existing else "unknown"
                item["first_seen"] = existing.get("first_seen") if existing else None
                item["created_at"] = existing.get("created_at") if existing else None
                item["device_id"] = existing.get("device_id") if existing else None
                result.append(item)
            if changed:
                self._write()
            return result
