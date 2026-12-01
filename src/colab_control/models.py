"""Typed, intentionally conservative parsers for Google's human-readable CLI output."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import PurePosixPath
import json
import re
from typing import Any


# Keep remote components aligned with the local filename boundary.
UNSAFE_PATH_COMPONENT = re.compile(r'[\x00-\x1f\x7f-\x9f";]')


@dataclass(frozen=True)
class Usage:
    balance: float | None = None
    rate_hourly: float | None = None
    allocations: int | None = None

    @property
    def runway_hours(self) -> float | None:
        if self.balance is None or self.rate_hourly is None or self.rate_hourly <= 0:
            return None
        return self.balance / self.rate_hourly


@dataclass(frozen=True)
class Session:
    name: str
    endpoint: str = ""
    hardware: str = "—"
    shape: str = "—"
    variant: str = "—"
    status: str = "—"

    @property
    def manageable(self) -> bool:
        # '?' is an assignment not mapped to a local CLI session.
        return self.name not in ("?", "", "—")


def runtime_identity(sessions: list[Session], selected: str | None) -> tuple[str, str] | None:
    """An allocation is identified by BOTH friendly name and server endpoint.

    A stopped VM may be replaced by another VM with the same local name;
    metrics and file results from the old endpoint are never reusable.
    """
    if selected is None:
        return None
    match = next((s for s in sessions if s.manageable and s.name == selected), None)
    return (match.name, match.endpoint) if match else None


@dataclass(frozen=True)
class RemoteFile:
    name: str
    is_dir: bool


@dataclass
class RemoteMetrics:
    gpu_name: str | None = None
    gpu_percent: float | None = None
    vram_used_mib: float | None = None
    vram_total_mib: float | None = None
    gpu_temp_c: float | None = None
    cpu_percent: float | None = None
    ram_used_gib: float | None = None
    ram_total_gib: float | None = None
    disk_used_gib: float | None = None
    disk_total_gib: float | None = None
    drive_mounted: bool | None = None
    python_version: str | None = None
    torch_version: str | None = None
    cuda_version: str | None = None
    probe_error: str | None = None


_RE_NUMBER = r"(-?\d+(?:\.\d+)?)"


def _float(pattern: str, value: str) -> float | None:
    match = re.search(pattern, value, re.IGNORECASE)
    return float(match.group(1)) if match else None


def parse_usage(output: str) -> Usage:
    """Do not infer balance from an error or an unrecognized format."""
    balance = _float(r"Current balance\s*:\s*" + _RE_NUMBER, output)
    rate = _float(r"Usage rate\s*:\s*" + _RE_NUMBER, output)
    count = _float(r"Active assignments\s*:\s*" + _RE_NUMBER, output)
    return Usage(balance, rate, int(count) if count is not None else None)


def parse_sessions(output: str) -> list[Session]:
    result: list[Session] = []
    for line in output.splitlines():
        match = re.match(r"^\[([^\]]+)\]\s+([^|]+)(?:\s*\|\s*(.*))?$", line.strip())
        if not match:
            continue
        name, endpoint, rest = match.groups()
        # Google's CLI also writes informational messages such as
        # "[colab] No active sessions found on server.". They share the
        # bracket prefix but are NOT session records. A genuine record
        # always includes its hardware, shape and variant metadata.
        # Do not filter by the literal name "colab": that is also a valid
        # user-chosen session name when the metadata is present.
        if not rest:
            continue
        fields: dict[str, str] = {}
        for part in (rest or "").split("|"):
            if ":" in part:
                key, val = part.split(":", 1)
                fields[key.strip().lower()] = val.strip()
        if not {"hardware", "shape", "variant"}.issubset(fields):
            continue
        result.append(Session(name=name, endpoint=endpoint.strip(),
                              hardware=fields.get("hardware", "—"),
                              shape=fields.get("shape", "—"),
                              variant=fields.get("variant", "—"),
                              status=fields.get("status", "—")))
    return result


def parse_files(output: str) -> list[RemoteFile]:
    entries: list[RemoteFile] = []
    for line in output.splitlines():
        name = line.strip()
        if not name or name.startswith("[colab]"):
            continue
        is_dir = name.endswith("/")
        name = name.rstrip("/")
        if name in (".", "..") or "/" in name or "\\" in name or "\x00" in name:
            continue
        entries.append(RemoteFile(name, is_dir))
    return sorted(entries, key=lambda item: (not item.is_dir, item.name.casefold()))


def normalize_remote_path(path: str) -> str:
    """CLI contents paths are relative to VM filesystem root, e.g. content/foo.

    Reject traversal and component characters that are unsafe when the path later
    crosses CLI or HTTP boundaries.
    """
    if UNSAFE_PATH_COMPONENT.search(path):
        raise ValueError("Path contains unsafe characters")
    p = path.strip()
    if not p:
        return "content"
    parts = p.lstrip("/").split("/")
    if any(part in ("..", ".") or "\\" in part or "\x00" in part for part in parts):
        raise ValueError("Path traversal is not permitted")
    norm = str(PurePosixPath("/" + "/".join(parts))).lstrip("/")
    if norm != "content" and not norm.startswith("content/"):
        raise ValueError("Only /content paths are supported")
    return norm


def join_remote(directory: str, name: str) -> str:
    if (name in ("", ".", "..") or "/" in name or "\\" in name
            or UNSAFE_PATH_COMPONENT.search(name)):
        raise ValueError("Invalid remote file name")
    return "/" + normalize_remote_path(directory).rstrip("/") + "/" + name


def parse_probe(output: str) -> RemoteMetrics:
    marker = "COLAB_MONITOR_JSON:"
    for line in reversed(output.splitlines()):
        if marker in line:
            try:
                obj = json.loads(line.split(marker, 1)[1])
                if not isinstance(obj, dict):
                    break
                return RemoteMetrics(**{key: val for key, val in obj.items()
                                        if key in RemoteMetrics.__dataclass_fields__})
            except (json.JSONDecodeError, TypeError, ValueError):
                break
    raise ValueError("No valid monitoring result returned by Colab")
