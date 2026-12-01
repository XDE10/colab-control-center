"""Localhost-only HTTP frontend. Uses first-party colab CLI, not a second auth path.

No CDN or network dependency. A one-time local pairing capability establishes an
HttpOnly browser session; mutations additionally require a per-process CSRF token.
Bind only loopback; do not expose to a LAN or tunnel.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager, nullcontext
from dataclasses import asdict, dataclass, field
from http.cookies import CookieError, SimpleCookie
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from html import escape
import json
import mimetypes
import os
from pathlib import Path
import re
import secrets
import shutil
import socket
import tempfile
import threading
from urllib.parse import urlparse, parse_qs, quote
import webbrowser

from . import __version__
from .backend import ColabBackend, CliError, DemoBackend, SubprocessRunner
from .hardware import GPU_OPTIONS
from .fonts import font_directory, available_font, valid_font_file, install_anthropic_sans
from .models import normalize_remote_path
from .workspace import list_local, local_path, project_root, get_snapshot, open_wsl_console, open_wsl_drive_mount, open_wsl_shell
from .drive import OFFICIAL, CUSTOM, validate_drive_mode, root_for_mode
from .file_ops import (manage_file, delete_local, create_folder, FileConflict, entry_name,
                       read_local_file, save_local_stream, _check_remote_download_size)
from .preferences import load as load_preferences, save as save_preferences
from .background_jobs import TaskCenter
from .usage_history import DailyUsageHistory, HistorySampler
from .history_backup import HistoryBackup
from .session_origins import SessionOrigins
from .monitor_gate import MonitorReadDeferred, MonitorReadGate
from .transfer_jobs import TransferManager, transfer_manifest, rclone_binary_config, stream_to_drive, MAX_STREAM_BYTES, stage_destination

WEB_DIR = Path(__file__).resolve().parent / "web"
MAX_JSON_BYTES = 80_000
MAX_UPLOAD_BYTES = 128 * 1024 * 1024
MAX_CONCURRENT_API_READS = 8
SESSION_PATTERN = re.compile(r"^[\w.\-]{1,64}$", re.ASCII)
SAFE_FILE = re.compile(r'^[^/\\\x00-\x1f\x7f-\x9f";]+$')
SAFE_DOWNLOAD_SUFFIX = re.compile(r"\.[A-Za-z0-9]{1,16}\Z")
AUTH_COOKIE = "colab-control-session"
CLIENT_HEADER = "X-Colab-Client"
CSRF_HEADER = "X-Colab-CSRF"


@dataclass
class LocalAuth:
    """One-time pairing state and independent browser-session credentials."""

    pairing_token: str = field(default_factory=lambda: secrets.token_urlsafe(32))
    session_token: str = field(default_factory=lambda: secrets.token_urlsafe(32))
    client_token: str = field(default_factory=lambda: secrets.token_urlsafe(32))
    csrf_token: str = field(default_factory=lambda: secrets.token_urlsafe(32))
    paired: bool = False
    _lock: threading.Lock = field(default_factory=threading.Lock, init=False, repr=False)

    def pair(self, candidate: object) -> bool:
        if not isinstance(candidate, str):
            return False
        with self._lock:
            if self.paired or not secrets.compare_digest(candidate, self.pairing_token):
                return False
            self.paired = True
            # The bootstrap capability cannot be replayed after a session exists.
            self.pairing_token = ""
            return True

    def accepts_session(self, session_candidate: str, client_candidate: str) -> bool:
        with self._lock:
            return (self.paired
                    and secrets.compare_digest(session_candidate, self.session_token)
                    and secrets.compare_digest(client_candidate, self.client_token))


def validate_session_name(name: object) -> str:
    if not isinstance(name, str) or not SESSION_PATTERN.fullmatch(name):
        raise ValueError("会话名只能包含字母、数字、下划线、点和短横线（最多 64 字符）")
    return name


def validate_remote_file(path: object) -> str:
    if not isinstance(path, str):
        raise ValueError("文件路径无效")
    norm = normalize_remote_path(path)
    if norm in {"content", "content/mydrive", "content/drive", "content/drive/MyDrive"}:
        raise ValueError("无法操作受保护的根目录")
    return "/" + norm


def _download_content_disposition(name: str) -> str:
    """Build one safe header line while retaining Unicode via RFC 5987."""
    suffix = Path(name).suffix
    fallback = "download" + suffix if SAFE_DOWNLOAD_SUFFIX.fullmatch(suffix) else "download"
    return f'attachment; filename="{fallback}"; filename*=UTF-8\'\'{quote(name, safe="")}'


def build_handler(backend: ColabBackend, auth: LocalAuth | str, demo: bool = False, history: DailyUsageHistory | None = None, backup: HistoryBackup | None = None, origins: SessionOrigins | None = None):
    auth = auth if isinstance(auth, LocalAuth) else LocalAuth(pairing_token=auth)
    # Protect only tiny monitor bookkeeping; never hold it during remote calls.
    mutex = threading.RLock()
    allocation_lock = threading.Lock()
    watcher_lock = threading.Lock()
    lock_index = threading.Lock()
    api_read_slots = threading.BoundedSemaphore(MAX_CONCURRENT_API_READS)
    session_locks: dict[str, threading.Lock] = {}

    @contextmanager
    def session_guard(name: object):
        name = validate_session_name(name)
        with lock_index:
            lock = session_locks.setdefault(name, threading.Lock())
        if not lock.acquire(blocking=False):
            raise CliError('该会话有操作正在执行，其他会话与 WSL 文件仍可正常使用')
        try:
            yield
        finally:
            lock.release()
    monitor_bootstrapped: set[tuple[str, str]] = set()
    monitor_starting: set[tuple[str, str]] = set()
    monitor_reads = MonitorReadGate()
    def check_transfer_identity(name: str, endpoint: str):
        active = next((s for s in backend.sessions() if s.name == name and s.manageable), None)
        if not active or not endpoint or active.endpoint != endpoint:
            raise CliError('目标 Colab 会话已变化；文件已保留在 Drive，拒绝复制到新 VM')
        return active
    transfers = TransferManager(backend, get_session=check_transfer_identity)
    tasks = TaskCenter()
    origins = origins if origins is not None else (None if demo else SessionOrigins())
    LONG_ACTIONS = frozenset({
        '/api/sessions/new', '/api/sessions/rebuild',
        '/api/environment/restore', '/api/environment/bootstrap',
    })

    def run_long_action(path: str, data: dict) -> dict:
        """Same validated implementation for synchronous API and detached jobs."""
        if path == '/api/sessions/new':
            name = validate_session_name(data.get('name'))
            accelerator = data.get('accelerator', 'CPU')
            high_ram = data.get('high_ram', False)
            if type(high_ram) is not bool:
                raise ValueError('high_ram 必须为布尔值')
            from .hardware import cli_accelerator_args
            cli_accelerator_args(accelerator, high_ram)
            # Allocation is account-global and should not race a rebuild.
            if not allocation_lock.acquire(blocking=False):
                raise CliError('有其他资源分配操作进行中，请稍后重试')
            try:
                if any(s.name == name for s in backend.sessions()):
                    raise ValueError('同名会话已经存在')
                backend.new(name, accelerator, high_ram)
                # A confirmed dashboard allocation only; never infer origin from a
                # matching name or a previously seen VM. Origin persistence failure
                # must not make a successful paid allocation look failed.
                if origins is not None:
                    try:
                        match = next((x for x in backend.sessions() if x.name == name and x.manageable and x.endpoint), None)
                        if match:
                            origins.mark_created(match)
                    except (OSError, CliError):
                        pass
            finally:
                allocation_lock.release()
            return {'ok': True, 'message': '会话已创建'}
        if path == '/api/sessions/rebuild':
            with session_guard(data.get('session')):
                s = next((s for s in backend.sessions()
                          if s.name == data.get('session') and s.manageable), None)
                if s is None or s.endpoint != data.get('endpoint'):
                    raise CliError('会话已变化，请刷新页面')
                if data.get('ack') != s.name or data.get('saved') is not True:
                    raise ValueError('请确认文件已保存，并正确输入会话名称')
                accelerator = data.get('accelerator')
                high_ram = data.get('high_ram', False)
                if type(high_ram) is not bool or not isinstance(accelerator, str):
                    raise ValueError('硬件或内存规格无效')
                from .hardware import cli_accelerator_args
                cli_accelerator_args(accelerator, high_ram)
                if not allocation_lock.acquire(blocking=False):
                    raise CliError('其他资源分配正在执行；旧会话没有停止')
                try:
                    backend.rebuild(s.name, accelerator, high_ram)
                    if origins is not None:
                        try:
                            match = next((x for x in backend.sessions()
                                          if x.name == s.name and x.manageable and x.endpoint and x.endpoint != s.endpoint), None)
                            if match:
                                origins.mark_created(match)
                        except (OSError, CliError):
                            pass
                finally:
                    allocation_lock.release()
            return {'ok': True, 'message': '运行环境已重新分配'}
        if path == '/api/environment/restore':
            with session_guard(data.get('session')):
                name = validate_session_name(data.get('session'))
                s = next((x for x in backend.sessions()
                          if x.name == name and x.manageable), None)
                if s is None or s.endpoint != data.get('endpoint'):
                    raise CliError('会话已变化，请刷新页面')
                details = backend.status(s.name)
                if details and details.status.upper().startswith('BUSY'):
                    raise CliError('运行中的会话不允许恢复依赖')
                backend.environment_restore(s.name, validate_drive_mode(data.get('drive_mode', OFFICIAL)),
                                            data.get('source','drive'), project=data.get('project'))
            return {'ok': True, 'message': '依赖恢复命令已完成'}
        if path == '/api/environment/bootstrap':
            with session_guard(data.get('session')):
                name = validate_session_name(data.get('session'))
                s = next((x for x in backend.sessions()
                          if x.name == name and x.manageable), None)
                if s is None or s.endpoint != data.get('endpoint'):
                    raise CliError('会话已变化，请刷新页面')
                script = data.get('script')
                if not isinstance(script, str):
                    raise ValueError('请选择项目中的 Python 脚本')
                backend.monitor_preflight(s.name, s.hardware)
                fresh = next((x for x in backend.sessions()
                              if x.name == name and x.manageable), None)
                if fresh is None or fresh.endpoint != s.endpoint:
                    raise CliError('监控检查期间会话变化，拒绝运行脚本')
                status = backend.status(s.name)
                if status and status.status.upper().startswith('BUSY'):
                    raise CliError('会话已进入忙碌状态，禁止重复运行脚本')
                backend.environment_bootstrap(s.name, script, source=data.get('source','wsl'),
                                              drive_mode=validate_drive_mode(data.get('drive_mode',OFFICIAL)),
                                              project=data.get('project'))
            return {'ok': True, 'message': '初始化脚本执行完成'}
        raise ValueError('不支持的后台操作')
    class Handler(BaseHTTPRequestHandler):
        server_version = "ColabMonitor/" + __version__
        sys_version = ""

        def log_message(self, fmt, *args):
            # Avoid logging URLs that might contain remote filenames or notebook URLs.
            return

        def _send(self, code: int, body: bytes, content_type: str, *, headers: dict | None = None):
            self.send_response(code)
            self.send_header("Content-Type", content_type)
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", "default-src 'self'; connect-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; font-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'")
            self.send_header("Referrer-Policy", "no-referrer")
            if headers:
                for k, v in headers.items():
                    self.send_header(k, v)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def json(self, data, code: int = 200, *, headers: dict | None = None):
            self._send(code, json.dumps(data, ensure_ascii=False, default=str).encode(),
                       "application/json; charset=utf-8", headers=headers)

        def _bad(self, exc: Exception):
            code = 409 if isinstance(exc, FileConflict) else (400 if isinstance(exc, (ValueError, CliError)) else 500)
            self.json({"error": str(exc)[:350]}, code)

        def _host_ok(self) -> bool:
            host = self.headers.get("Host", "")
            return host.split(":")[0].lower() in {"localhost", "127.0.0.1", "[::1]"}

        def _checked(self) -> bool:
            if not self._host_ok():
                self.json({"error": "仅允许从本机访问"}, 403)
                return False
            origin = self.headers.get("Origin")
            if origin:
                try:
                    ori = urlparse(origin)
                    if ori.hostname not in {"localhost", "127.0.0.1"} or ori.port != self.server.server_port:
                        self.json({"error": "Origin 未通过验证"}, 403)
                        return False
                except ValueError:
                    self.json({"error": "Origin 不合法"}, 403)
                    return False
            return True

        def _session_cookie(self) -> str:
            cookie = SimpleCookie()
            try:
                cookie.load(self.headers.get("Cookie", ""))
            except CookieError:
                return ""
            value = cookie.get(AUTH_COOKIE)
            return value.value if value is not None else ""

        def _authenticated(self) -> bool:
            if not auth.accepts_session(
                    self._session_cookie(), self.headers.get(CLIENT_HEADER, "")):
                self.json({"error": "本地客户端尚未配对，请使用终端中显示的一次性地址"}, 403)
                return False
            return True

        def _csrf_checked(self) -> bool:
            if not secrets.compare_digest(self.headers.get(CSRF_HEADER, ""), auth.csrf_token):
                self.json({"error": "请求令牌无效，请刷新页面"}, 403)
                return False
            return True

        def _query(self):
            return {key: val[0] for key, val in parse_qs(urlparse(self.path).query).items()}

        def _session(self, name: object, expected: object = None):
            name = validate_session_name(name)
            # Every remotely scoped operation must be tied to the VM identity
            # shown to the user. Omitting `endpoint` must NEVER bypass the
            # stale-VM check and act on a freshly allocated same-name runtime.
            if not isinstance(expected, str) or not expected.strip():
                raise CliError("缺少会话身份标识，请刷新页面后重试")
            sessions = backend.sessions()
            found = next((s for s in sessions if s.name == name and s.manageable), None)
            if found is None:
                raise CliError("此会话已不存在，请刷新页面")
            if expected != found.endpoint:
                raise CliError("会话已被重新创建，请刷新后重试")
            return found

        def _write_safe(self, data: dict):
            if demo:
                raise CliError("演示模式为只读模式。请不带 --demo 启动以操作真实会话")

        def _json_body(self):
            count = int(self.headers.get("Content-Length", "0"))
            if count <= 0 or count > MAX_JSON_BYTES:
                raise ValueError("请求数据大小不合法")
            obj = json.loads(self.rfile.read(count))
            if not isinstance(obj, dict):
                raise ValueError("请求格式应为 JSON 对象")
            return obj

        def do_GET(self):
            if not self._checked():
                return
            parsed = urlparse(self.path)
            path, params = parsed.path, self._query()
            api_read_acquired = False
            if path == "/api" or path.startswith("/api/"):
                if not self._authenticated():
                    return
                if not api_read_slots.acquire(blocking=False):
                    self.json({"error": "读取请求过多，请稍后重试"}, 429)
                    return
                api_read_acquired = True
            try:
                if path in {"/", "/index.html", "/app.css", "/app.js", "/i18n.js", "/appearance.js", "/favicon.svg", "/colab-logo.svg"}:
                    filename = (
                        "index.html" if path in {"/", "/index.html"}
                        else "colab-logo.svg" if path == "/favicon.svg"
                        else path[1:]
                    )
                    buf = (WEB_DIR / filename).read_bytes()
                    typ = {"index.html": "text/html", "app.css": "text/css", "app.js": "text/javascript", "i18n.js": "text/javascript", "appearance.js": "text/javascript", "colab-logo.svg": "image/svg+xml"}[filename]
                    self._send(200, buf, typ + "; charset=utf-8")
                    return
                if path.startswith("/fonts/"):
                    filename = path.removeprefix("/fonts/")
                    if filename not in {"anthropic-sans.woff2", "anthropic-sans.otf"}:
                        self.json({"error": "字体不存在"}, 404)
                        return
                    local = font_directory() / filename
                    if not valid_font_file(local):
                        self.json({"error": "字体尚未在本机安装"}, 404)
                        return
                    typ = "font/woff2" if filename.endswith(".woff2") else "font/otf"
                    self._send(200, local.read_bytes(), typ)
                    return
                if path == "/api/auth/session":
                    self.json({"ok": True})
                    return
                if path == '/api/jobs':
                    job_id = params.get('id')
                    self.json({'job': tasks.get(job_id)} if job_id else {'jobs': tasks.list()})
                    return
                if path == "/api/transfers":
                    self.json({"jobs": transfers.latest()})
                    return
                if path == "/api/history/backup-status":
                    self.json(backup.status() if backup else {"enabled": False,"supported":False,"running":False})
                    return
                if path == "/api/history":
                    self.json((history.summary(period=params.get('period','day'),
                         page=int(params.get('page','0')),page_size=int(params.get('size','30')),
                         month=params.get('month'),year=params.get('year'))
                         if 'period' in params else history.report(limit=int(params.get('days','30'))))
                         if history else {'rows': [], 'days': [], 'recording_since': None,
                                         'sample_interval_seconds': 120})
                    return
                if path == "/api/bootstrap":
                    avail = True if demo else SubprocessRunner().available
                    from .workspace import active_wsl_project
                    self.json({"demo": demo, "version": __version__, "cli_available": avail, "wsl_project": active_wsl_project(), "saved_settings":load_preferences(),
                               "hardware": [{"label": a, "value": b} for a,b in GPU_OPTIONS],
                               "drive_path": "/content/drive/MyDrive", "drive_modes": ["official", "custom"], "font_installed": bool(available_font())})
                    return
                if path == "/api/local/files":
                    self.json(list_local(params.get('path')))
                    return
                if path == "/api/snapshot":
                    s = self._session(params.get('session'), params.get('endpoint'))
                    from .workspace import local_project_snapshot, validate_project_name
                    project = validate_project_name(params.get('project') or s.name)
                    path = local_project_snapshot(project)
                    self.json({'exists': path.is_file(), 'path': str(path) if path.is_file() else None, 'project': project})
                    return
                if path == "/api/overview":
                    # Prefer partial results over erasing an otherwise-working view.
                    info = {"sessions": [], "usage": None, "errors": {}}
                    with ThreadPoolExecutor(max_workers=2) as pool:
                        jobs = {"sessions": pool.submit(backend.sessions), "usage": pool.submit(backend.usage)}
                        for key, f in jobs.items():
                            try:
                                result = f.result()
                                info[key] = (origins.annotate(result) if origins else
                                             [{**asdict(s), "manageable": s.manageable, "origin": "unknown",
                                               "first_seen": None, "created_at": None} for s in result]) if key == "sessions" else asdict(result)
                            except Exception as e:
                                info["errors"][key] = str(e)[:230]
                    self.json(info)
                    return
                if path == "/api/metrics":
                    s = self._session(params.get("session"), params.get("endpoint"))
                    if demo:
                        self.json({'metrics':asdict(backend.probe(s.name)),
                                   'session':s.name,'endpoint':s.endpoint,
                                   'sampled_at':__import__('time').time(),
                                   'source':'demo'})
                        return
                    key = (s.name, s.endpoint)
                    # Reading this file does NOT interrupt a busy notebook kernel.
                    # Bootstrap stays on POST /api/monitor/start so a cross-site GET
                    # cannot execute notebook code. The read gate still caps retries.
                    try:
                        with monitor_reads.attempt(key):
                            sample, timestamp = backend.monitor_read(s.name)
                        with mutex:
                            monitor_bootstrapped.add(key)
                        self._session(s.name, s.endpoint)
                        self.json({'metrics':asdict(sample), 'session':s.name,
                                   'endpoint':s.endpoint, 'sampled_at':timestamp,
                                   'source':'background'})
                        return
                    except MonitorReadDeferred as exc:
                        self.json({'skipped':True, 'reason':str(exc)})
                        return
                    except (CliError, OSError, ValueError, json.JSONDecodeError) as exc:
                        monitor_error = str(exc)[:160]
                        with mutex:
                            already_bootstrapped = key in monitor_bootstrapped
                        if already_bootstrapped:
                            self.json({'skipped':True, 'reason':'监控采样暂时无效：' + monitor_error})
                            return
                        self.json({'skipped':True,'needs_bootstrap':True,
                                   'reason':'监控尚未初始化或采样暂不可用'})
                    return
                if path == '/api/monitor/health':
                    s = self._session(params.get('session'), params.get('endpoint'))
                    if demo:
                        self.json({'ready': True, 'demo': True, 'samples': 2})
                        return
                    from .monitor_gate import validate_monitor_sample
                    try:
                        with monitor_reads.attempt((s.name, s.endpoint)):
                            metrics, stamp = backend.monitor_read(s.name)
                        validate_monitor_sample(metrics, stamp, s.hardware)
                        self._session(s.name, s.endpoint)
                        self.json({'ready': True, 'sampled_at': stamp, 'source': 'agent'})
                    except Exception as exc:
                        self.json({'ready': False, 'reason': str(exc)[:200]})
                    return
                if path == "/api/files":
                    s = self._session(params.get("session"), params.get("endpoint"))
                    raw = params.get("path", "/content")
                    p = "/" + normalize_remote_path(raw)
                    self.json({"path": p, "files": [asdict(f) for f in backend.ls(s.name, p)], "endpoint": s.endpoint})
                    return
                if path == "/api/log":
                    s = self._session(params.get("session"), params.get("endpoint"))
                    self.json({"text": backend.log(s.name, 80)})
                    return
                if path == "/api/drive/watch":
                    mode = validate_drive_mode(params.get('drive_mode', OFFICIAL))
                    if mode != CUSTOM:
                        raise ValueError('只有自定义网盘模式支持 colab-drive 自动挂载')
                    self.json({"text": backend.manage_drive_watcher("watch-status") if not demo else "watcher inactive (demo)", "demo": demo})
                    return
                if path == "/api/drive":
                    s = self._session(params.get("session"), params.get("endpoint"))
                    mode = validate_drive_mode(params.get('drive_mode', OFFICIAL))
                    if demo:
                        result = '[演示] 网盘挂载正常'
                    else:
                        details = backend.status(s.name)
                        if details and details.status.upper().startswith('BUSY'):
                            raise CliError('会话运行中，暂不干扰内核检查网盘')
                        result = backend.drive_status(s.name, mode)
                    self.json({'text': result, 'mode': mode, 'path': root_for_mode(mode)})
                    return
                if path == "/api/url":
                    s = self._session(params.get("session"), params.get("endpoint"))
                    u = backend.url(s.name) if not demo else "https://colab.research.google.com/"
                    if not u.startswith("https://colab.research.google.com/"):
                        raise CliError("Colab 返回了非预期的网址，已阻止打开")
                    self.json({"url": u})
                    return
                if path == "/api/local/download":
                    name = entry_name(params.get('name', ''))
                    content = read_local_file(params.get('directory'), name, maximum=MAX_UPLOAD_BYTES)
                    self._send(200, content, mimetypes.guess_type(name)[0] or 'application/octet-stream', headers={
                        'Content-Disposition': _download_content_disposition(name)})
                    return
                if path == "/api/files/download":
                    s = self._session(params.get("session"), params.get("endpoint"))
                    p = validate_remote_file(params.get("path", ""))
                    expected_size = _check_remote_download_size(backend, s.name, p)
                    if shutil.disk_usage(tempfile.gettempdir()).free < expected_size + 32 * 1024 * 1024:
                        raise CliError("WSL 可用空间不足，已拒绝下载；请使用 Drive 中转")
                    with tempfile.TemporaryDirectory(prefix="colab-monitor-") as td:
                        local = Path(td) / Path(p).name
                        backend.download(s.name, p, str(local))
                        if not local.exists():
                            raise CliError("远程下载没有生成文件")
                        if local.stat().st_size != expected_size:
                            raise CliError("下载文件大小与预检不一致，已拒绝发送不完整文件")
                        typ = mimetypes.guess_type(local.name)[0] or "application/octet-stream"
                        headers = {"Content-Disposition": _download_content_disposition(local.name)}
                        self._send(200, local.read_bytes(), typ, headers=headers)
                    return
                self.json({"error": "页面不存在"}, 404)
            except Exception as e:
                self._bad(e)
            finally:
                if api_read_acquired:
                    api_read_slots.release()

        def do_POST(self):
            if not self._checked():
                return
            path = urlparse(self.path).path
            if path == "/api/auth/pair":
                try:
                    data = self._json_body()
                    if not auth.pair(data.get("pairing_token")):
                        self.json({"error": "配对地址无效或已使用"}, 403)
                        return
                    self.json({"ok": True, "client_token": auth.client_token,
                               "csrf_token": auth.csrf_token}, headers={
                        "Set-Cookie": (f"{AUTH_COOKIE}={auth.session_token}; Path=/; "
                                       "HttpOnly; SameSite=Strict")
                    })
                except Exception as exc:
                    self._bad(exc)
                return
            if not self._authenticated() or not self._csrf_checked():
                return
            try:
                if path != "/api/font/install":
                    self._write_safe({})
                if path == '/api/drive/stream':
                    from .transfer_jobs import STAGE_ROOT
                    params = self._query()
                    if params.get('drive_mode') != 'custom':
                        raise ValueError('大文件流式传输目前需要自定义 rclone 模式')
                    filename = params.get('relative') or entry_name(params.get('name'))
                    raw_length = self.headers.get('Content-Length', '0')
                    if not raw_length.isdigit(): raise ValueError('Content-Length 无效')
                    size = int(raw_length)
                    if not 0 < size <= MAX_STREAM_BYTES: raise ValueError('单文件最大 50 GiB')
                    jid = params.get('job_id') or secrets.token_hex(16)
                    # No arbitrary Drive paths from the browser: only a private
                    # staging prefix under ColabControl/transfers/<uuid>.
                    stage_destination(jid, filename)
                    binary, config, remote = rclone_binary_config()
                    # Browser body is piped directly to rclone, not stored on WSL.
                    self.connection.settimeout(150)
                    staged = stream_to_drive(self.rfile, size, filename, jid,
                                            binary=binary, config=config, remote=remote)
                    self.json({'ok':True,'path':'/content/mydrive/'+staged,
                               'message':'已直接上传 Drive；无需在 WSL 暂存整个文件',
                               'resumable':False})
                    return
                if path == '/api/local/upload':
                    params = self._query()
                    name = params.get('name', '')
                    if not SAFE_FILE.fullmatch(name) or name in {'.', '..'} or name.startswith('.'):
                        raise ValueError('文件名无效或隐藏文件不允许上传')
                    n = int(self.headers.get('Content-Length','0'))
                    if n <= 0 or n > MAX_UPLOAD_BYTES:
                        raise ValueError('单文件需在 1 字节至 128 MB 之间')
                    try:
                        target = save_local_stream(params.get('directory'), name, self.rfile, n,
                                                   overwrite=params.get('overwrite') == 'yes')
                    except FileConflict:
                        self.json({'error':'WSL 文件已存在，未执行覆盖', 'needs_overwrite':True},409)
                        return
                    self.json({'ok':True,'message':'已保存到 WSL 项目目录','path':str(target)})
                    return
                if path == "/api/files/upload":
                    params = self._query()
                    s = self._session(params.get("session"), params.get("endpoint"))
                    name = params.get("name", "")
                    if not SAFE_FILE.fullmatch(name) or name in {".", ".."} or name.startswith('.'):
                        raise ValueError("文件名无效或隐藏文件不允许上传")
                    directory = "/" + normalize_remote_path(params.get("directory", "/content"))
                    target = validate_remote_file(directory.rstrip("/") + "/" + name)
                    # Explicit overwrite required to avoid silent data loss.
                    names = {f.name for f in backend.ls(s.name, directory)}
                    if name in names and params.get("overwrite") != "yes":
                        self.json({"error": "目标文件已存在，上传已取消", "needs_overwrite": True}, 409)
                        return
                    n = int(self.headers.get("Content-Length", "0"))
                    if n <= 0 or n > MAX_UPLOAD_BYTES:
                        raise ValueError("文件大小必须在 1 字节到 128 MB 之间")
                    with tempfile.TemporaryDirectory(prefix="colab-upload-") as td:
                        local = Path(td) / name
                        with open(local, "wb") as dst:
                            remaining = n
                            while remaining:
                                block = self.rfile.read(min(65536, remaining))
                                if not block:
                                    raise CliError("上传数据不完整")
                                dst.write(block)
                                remaining -= len(block)
                        with session_guard(s.name):
                            self._session(s.name, s.endpoint)
                            backend.upload(s.name, str(local), target)
                    self.json({"ok": True, "message": "上传成功"})
                    return
                data = self._json_body()
                if path == '/api/monitor/start':
                    s = self._session(data.get('session'), data.get('endpoint'))
                    key = (s.name, s.endpoint)
                    with mutex:
                        if key in monitor_bootstrapped:
                            self.json({'skipped':True,'reason':'监控已初始化，正在等待第一份采样'})
                            return
                    status = backend.status(s.name)
                    if status and status.status.upper().startswith('BUSY'):
                        self.json({'skipped':True,'reason':'训练任务运行中；需要在空闲时初始化 GPU 监控'})
                        return
                    with mutex:
                        if key in monitor_starting:
                            self.json({'skipped':True,'reason':'监控初始化中'})
                            return
                        monitor_starting.add(key)
                    try:
                        # A monitor bootstrap executes notebook code: never race
                        # an environment restore or training launch in that session.
                        with session_guard(s.name):
                            self._session(s.name, s.endpoint)
                            status = backend.status(s.name)
                            if status and status.status.upper().startswith('BUSY'):
                                raise CliError('会话已忙碌，监控初始化延后')
                            backend.monitor_start(s.name)
                        with mutex:
                            monitor_bootstrapped.add(key)
                        # First sample is asynchronous, no blocking wait.
                        self.json({'skipped':True,'reason':'监控已初始化，正在等待第一份采样'})
                    finally:
                        with mutex:
                            monitor_starting.discard(key)
                    return
                if path == '/api/jobs/start':
                    operation = data.get('operation')
                    if operation not in LONG_ACTIONS or not isinstance(data.get('payload'), dict):
                        raise ValueError('后台任务类型或参数无效')
                    # No browser-held socket is required once the task is submitted.
                    payload = dict(data['payload'])
                    task = tasks.submit(operation, lambda: run_long_action(operation, payload))
                    self.json({'ok': True, 'job': task}, 202)
                    return
                if path in LONG_ACTIONS:
                    self.json(run_long_action(path, data))
                    return
                if path == '/api/transfers/plan':
                    manifest = transfer_manifest(data.get('directory'), data.get('names'))
                    total = sum(item[3] for item in manifest)
                    self.json({'files':len(manifest),'bytes':total,'over_1gb':total > 1024**3,
                               'items':[{'name':item[1],'is_dir':item[2],'size':item[3]} for item in manifest],
                               'drive_route_available': bool(shutil.which('rclone')) and (Path.home()/'.config/colab-drive/mydrive.conf').is_file()})
                elif path == '/api/transfers/start':
                    if data.get('drive_mode') != 'custom':
                        raise ValueError('Drive 中转目前需要自定义 rclone 模式，请先在设置中选择')
                    name=data.get('session','')
                    endpoint=data.get('endpoint','')
                    destination=data.get('dest_dir', '/content')
                    if data.get('mode') == 'drive_and_colab':
                        current=self._session(name, endpoint)
                        destination='/' + normalize_remote_path(destination)
                    task=transfers.start(directory=data.get('directory'),names=data.get('names'),
                         mode=data.get('mode','drive'),session=name,endpoint=endpoint,dest_dir=destination)
                    self.json({'ok':True,'job':task,'message':'传输任务已启动'})
                elif path == '/api/transfers/retry':
                    task=transfers.retry(data.get('job_id'))
                    self.json({'ok':True,'job':task})
                elif path == "/api/preferences":
                    self.json({"ok": True, "settings": save_preferences(data.get("settings"))})
                elif path == "/api/files/manage":
                    src_side = data.get('source')
                    dst_side = data.get('destination')
                    s = None
                    if src_side == 'remote' or dst_side == 'remote':
                        s = self._session(data.get('session'), data.get('endpoint'))
                    with (session_guard(s.name) if s else nullcontext()):
                        message = manage_file(backend, s.name if s else None,
                            source=src_side, source_dir=data.get('source_dir'),
                            name=data.get('name'), destination=dst_side,
                            destination_dir=data.get('destination_dir'),
                            dest_name=data.get('dest_name'),
                            move=data.get('move') is True,
                            overwrite=data.get('overwrite') is True)
                    self.json({'ok':True,'message':message})
                elif path == '/api/local/delete':
                    delete_local(data.get('name'), data.get('directory'))
                    self.json({'ok':True,'message':'已删除'})
                elif path == '/api/files/folder':
                    side=data.get('side')
                    s = self._session(data.get('session'),data.get('endpoint')) if side == 'remote' else None
                    with (session_guard(s.name) if s else nullcontext()):
                        message=create_folder(backend, s.name if s else None, side, data.get('directory'), data.get('name'))
                    self.json({'ok':True,'message':message})
                elif path == "/api/font/install":
                    _, message = install_anthropic_sans()
                    self.json({"ok": True, "message": message, "font_installed": bool(available_font())})
                elif path == '/api/train/launch':
                    with session_guard(data.get('session')):
                        s = self._session(data.get('session'), data.get('endpoint'))
                        from .workspace import local_path, open_wsl_training
                        script = local_path(data.get('file'))
                        if not script.is_file() or script.suffix != '.py':
                            raise ValueError('请选择 WSL 项目目录中的 .py 训练脚本')
                        # The new terminal owns the ONLY final two-sample gate.
                        # A second gate here needlessly blocks the web UI and
                        # races the next gate after launching Windows Terminal.
                        # Bind the command to this VM by endpoint fingerprint.
                        status = backend.status(s.name)
                        if status and status.status.upper().startswith('BUSY'):
                            raise CliError('会话已进入忙碌状态，请先检查训练是否正在运行')
                        result = open_wsl_training(s.name, str(script), s.endpoint)
                    self.json({'ok':True, **result})
                elif path == '/api/terminal/local':
                    self.json(open_wsl_shell())
                elif path == '/api/terminal/open':
                    s = self._session(data.get('session'), data.get('endpoint'))
                    self.json(open_wsl_console(s.name))
                elif path == '/api/files/transfer':
                    with session_guard(data.get('session')):
                        s = self._session(data.get('session'), data.get('endpoint'))
                        mode = data.get('mode')
                        overwrite = data.get('overwrite') is True
                        if mode == 'to-remote':
                            src = Path(data.get('local', '')).expanduser()
                            directory = '/' + normalize_remote_path(data.get('remote_dir','/content'))
                            try:
                                manage_file(backend, s.name, source='local', source_dir=str(src.parent),
                                            name=src.name, destination='remote',
                                            destination_dir=directory, overwrite=overwrite)
                            except FileConflict:
                                self.json({'error':'远程文件已存在，未执行覆盖','needs_overwrite':True},409)
                                return
                        elif mode == 'to-local':
                            remote = validate_remote_file(data.get('remote'))
                            remote_dir, remote_name = remote.rsplit('/', 1)
                            try:
                                manage_file(backend, s.name, source='remote', source_dir=remote_dir,
                                            name=remote_name, destination='local',
                                            destination_dir=data.get('local_dir'), overwrite=overwrite)
                            except FileConflict:
                                self.json({'error':'本地文件已存在，未执行覆盖','needs_overwrite':True},409)
                                return
                        else:
                            raise ValueError('不支持的传输方向')
                    self.json({'ok':True,'message':'文件传输完成'})
                elif path == '/api/environment/snapshot':
                    with session_guard(data.get('session')):
                        s = self._session(data.get('session'), data.get('endpoint'))
                        details = backend.status(s.name)
                        if details and details.status.upper().startswith('BUSY'):
                            raise CliError('会话执行任务中，稍后再保存环境')
                        try:
                            result = backend.environment_snapshot(s.name, validate_drive_mode(data.get('drive_mode', OFFICIAL)), data.get('storage', 'drive'), project=data.get('project'), overwrite=data.get('overwrite') is True)
                        except CliError as exc:
                            if str(exc).startswith('REQUIREMENTS_EXISTS:'):
                                self.json({'error': str(exc).split(':',1)[1].strip(), 'needs_overwrite': True}, 409)
                                return
                            raise
                    target = '网盘' if result.get('storage') == 'drive' else 'WSL'
                    self.json({'ok':True,'message':f"已保存 {result['count']} 个依赖项至{target}",'result':result})
                elif path in {"/api/drive/watch-start", "/api/drive/watch-stop"}:
                    op = "watch-start" if path.endswith("watch-start") else "watch-stop"
                    if validate_drive_mode(data.get('drive_mode', OFFICIAL)) != CUSTOM: raise ValueError("请先选择自定义 rclone 网盘")
                    with watcher_lock:
                        result = backend.manage_drive_watcher(op)
                    self.json({"ok": True, "message": result[:300]})
                elif path in {"/api/sessions/stop", "/api/sessions/restart", "/api/drive/mount", "/api/exec", "/api/files/delete"}:
                    with session_guard(data.get('session')):
                        s = self._session(data.get("session"), data.get("endpoint"))
                        if path == "/api/sessions/stop":
                            backend.stop(s.name)
                            result = "会话已停止"
                        elif path == "/api/sessions/restart":
                            backend.restart_kernel(s.name)
                            result = "内核已重启"
                        elif path == "/api/drive/mount":
                            mode = validate_drive_mode(data.get('drive_mode', OFFICIAL))
                            if mode == OFFICIAL:
                                self.json({'ok': True, **open_wsl_drive_mount(s.name)})
                                return
                            result = backend.mount_personal_drive(s.name)
                        elif path == "/api/exec":
                            code = data.get("code", "")
                            if not isinstance(code, str) or len(code) > 30000 or not code.strip():
                                raise ValueError("请输入不超过 30000 字符的 Python 代码")
                            backend.monitor_preflight(s.name, s.hardware)
                            self._session(s.name, s.endpoint)
                            status = backend.status(s.name)
                            if status and status.status.upper().startswith('BUSY'):
                                raise CliError('会话已进入忙碌状态，拒绝执行脚本')
                            result = backend.exec_code(s.name, code)
                        else:
                            p = validate_remote_file(data.get("path", ""))
                            backend.remove(s.name, p)
                            result = "文件已删除"
                    self.json({"ok": True, "message": result})
                elif path == "/api/exit":
                    self.json({"ok": True})
                    threading.Thread(target=self.server.shutdown, daemon=True).start()
                else:
                    self.json({"error": "操作不存在"}, 404)
            except Exception as e:
                self._bad(e)

    return Handler


def serve(*, demo: bool = False, port: int = 0, open_browser: bool = True):
    backend = DemoBackend() if demo else ColabBackend()
    auth = LocalAuth()
    history = None if demo else DailyUsageHistory()
    backup = HistoryBackup(history.path) if history else None
    sampler = HistorySampler(history, backend, backup=backup) if history else None
    handler = build_handler(backend, auth, demo=demo, history=history, backup=backup)
    server = ThreadingHTTPServer(("127.0.0.1", port), handler)
    server.daemon_threads = True
    url = f"http://127.0.0.1:{server.server_port}/"
    pairing_url = url + "#pair=" + quote(auth.pairing_token, safe="")
    print("\n  Colab Control Center  v" + __version__)
    print("  一次性配对地址（请勿分享）：")
    print("  " + pairing_url)
    print("  仅监听本机。按 Ctrl+C 停止服务。\n")
    if sampler:
        sampler.start()
    launcher = None
    if open_browser:
        # Keep the capability out of a browser process command line. The file
        # and its parent directory are readable only by the launching OS user.
        launcher = tempfile.TemporaryDirectory(prefix="colab-control-pair-")
        launch_path = Path(launcher.name) / "open.html"
        launch_path.write_text(
            '<!doctype html><meta charset="utf-8"><meta http-equiv="refresh" '
            f'content="0;url={escape(pairing_url, quote=True)}">', encoding="utf-8")
        os.chmod(launch_path, 0o600)
        webbrowser.open(launch_path.as_uri())
    try:
        server.serve_forever(poll_interval=0.2)
    except KeyboardInterrupt:
        pass
    finally:
        if sampler:
            sampler.stop()
        server.server_close()
        if launcher:
            launcher.cleanup()
