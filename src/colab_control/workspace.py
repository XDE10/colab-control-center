"""Restrictive local workspace and snapshot helpers.

All browser-visible local paths must remain inside ~/projects.  OAuth and CLI
configuration are intentionally never accessible from the UI.
"""
from __future__ import annotations

from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import shutil
import shlex


def project_root() -> Path:
    root = (Path.home() / 'projects').resolve()
    root.mkdir(parents=True, exist_ok=True)
    return root


def local_path(raw: str | None, *, must_exist: bool = True) -> Path:
    """Return a display path after a best-effort confinement check.

    Code that reads or mutates the path after this function returns must use
    ``open_local_directory`` or ``open_local_file`` so an ancestor rename
    cannot invalidate the check.
    """
    root = project_root()
    p = Path(raw or str(root)).expanduser().resolve(strict=False)
    if p != root and root not in p.parents:
        raise ValueError('只能访问 WSL ~/projects 下的文件')
    if any(part.startswith('.') for part in p.relative_to(root).parts):
        raise ValueError('为保护配置和凭据，不允许从网页访问隐藏路径')
    if must_exist and not p.exists():
        raise ValueError('本地路径不存在')
    return p


_DIRECTORY_OPEN_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC | os.O_NOFOLLOW
_FILE_OPEN_FLAGS = os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW


def _anchored_parts(raw: str | os.PathLike[str] | None) -> tuple[Path, Path, tuple[str, ...]]:
    """Normalize lexically; descriptor traversal below enforces the boundary."""
    root = project_root()
    requested = Path(raw or root).expanduser()
    if not requested.is_absolute():
        requested = Path.cwd() / requested
    requested = Path(os.path.abspath(requested))
    try:
        relative = requested.relative_to(root)
    except ValueError as exc:
        raise ValueError('只能访问 WSL ~/projects 下的文件') from exc
    if any(part.startswith('.') for part in relative.parts):
        raise ValueError('为保护配置和凭据，不允许从网页访问隐藏路径')
    return root, requested, relative.parts


@dataclass
class LocalDirectory:
    """An opened project directory whose ancestry can no longer be redirected."""

    path: Path
    fd: int

    def close(self) -> None:
        if self.fd >= 0:
            os.close(self.fd)
            self.fd = -1

    def __enter__(self) -> LocalDirectory:
        return self

    def __exit__(self, exc_type, exc, traceback) -> None:
        self.close()

    def stat(self, name: str) -> os.stat_result | None:
        try:
            return os.stat(name, dir_fd=self.fd, follow_symlinks=False)
        except FileNotFoundError:
            return None

    def open_file(self, name: str) -> LocalFile:
        _safe_component(name)
        try:
            fd = os.open(name, _FILE_OPEN_FLAGS, dir_fd=self.fd)
        except (FileNotFoundError, NotADirectoryError, OSError) as exc:
            raise ValueError('本地文件不存在或路径包含符号链接') from exc
        details = os.fstat(fd)
        if not stat.S_ISREG(details.st_mode):
            os.close(fd)
            raise ValueError('请选择普通文件')
        return LocalFile(self.path / name, fd, details)

    def open_entry(self, name: str) -> tuple[int, os.stat_result]:
        """Open a regular file or directory without following the final entry."""
        _safe_component(name)
        try:
            fd = os.open(name, _FILE_OPEN_FLAGS, dir_fd=self.fd)
        except (FileNotFoundError, NotADirectoryError, OSError) as exc:
            raise ValueError('本地路径不存在或包含符号链接') from exc
        details = os.fstat(fd)
        if not (stat.S_ISREG(details.st_mode) or stat.S_ISDIR(details.st_mode)):
            os.close(fd)
            raise ValueError('只允许普通文件或文件夹')
        return fd, details


@dataclass
class LocalFile:
    """A stable reference to one opened regular file."""

    path: Path
    fd: int
    stat: os.stat_result

    @property
    def descriptor_path(self) -> str:
        return f'/proc/self/fd/{self.fd}'

    def close(self) -> None:
        if self.fd >= 0:
            os.close(self.fd)
            self.fd = -1

    def __enter__(self) -> LocalFile:
        return self

    def __exit__(self, exc_type, exc, traceback) -> None:
        self.close()


def _safe_component(name: object) -> str:
    if (not isinstance(name, str) or not name or '/' in name or '\\' in name
            or '\x00' in name or name in {'.', '..'} or name.startswith('.')):
        raise ValueError('文件名无效或不允许操作隐藏文件')
    return name


def open_local_directory(raw: str | os.PathLike[str] | None) -> LocalDirectory:
    """Open every component beneath the project root without following links."""
    root, requested, parts = _anchored_parts(raw)
    try:
        current = os.open(root, _DIRECTORY_OPEN_FLAGS)
    except OSError as exc:
        raise ValueError('WSL 项目根目录不可用或包含符号链接') from exc
    try:
        for part in parts:
            next_fd = os.open(part, _DIRECTORY_OPEN_FLAGS, dir_fd=current)
            os.close(current)
            current = next_fd
    except OSError as exc:
        os.close(current)
        raise ValueError('本地目录不存在或路径包含符号链接') from exc
    return LocalDirectory(requested, current)


def open_local_file(raw: str | os.PathLike[str]) -> tuple[LocalDirectory, LocalFile]:
    """Open a project file and retain both its parent and file descriptors."""
    _, requested, parts = _anchored_parts(raw)
    if not parts:
        raise ValueError('请选择普通文件')
    directory = open_local_directory(requested.parent)
    try:
        file = directory.open_file(parts[-1])
    except Exception:
        directory.close()
        raise
    return directory, file


def list_local(raw: str | None = None) -> dict:
    with open_local_directory(raw) as directory:
        entries = []
        for name in os.listdir(directory.fd):
            if name.startswith('.'):
                continue
            try:
                details = os.stat(name, dir_fd=directory.fd, follow_symlinks=False)
            except FileNotFoundError:
                continue
            if not (stat.S_ISREG(details.st_mode) or stat.S_ISDIR(details.st_mode)):
                continue
            entries.append((name, details))
        entries.sort(key=lambda item: (not stat.S_ISDIR(item[1].st_mode), item[0].lower()))
        records = [
            {'name': name, 'is_dir': stat.S_ISDIR(details.st_mode),
             'size': details.st_size if stat.S_ISREG(details.st_mode) else None}
            for name, details in entries[:500]
        ]
        return {'root': str(project_root()), 'path': str(directory.path), 'files': records}


def snapshot_dir(session_name: str) -> Path:
    if not re.fullmatch(r'[A-Za-z0-9_.-]{1,64}', session_name):
        raise ValueError('会话名不合法')
    root = (Path(os.environ.get('XDG_DATA_HOME', str(Path.home() / '.local/share')))
            / 'colab-cli-control-center' / 'snapshots' / session_name)
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    return root


# Project names are independent of ephemeral Colab session names.
_PROJECT_ID = re.compile(r'^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$')


def validate_project_name(value: str) -> str:
    if not isinstance(value, str) or not _PROJECT_ID.fullmatch(value) or value in {'.', '..'}:
        raise ValueError('项目名称只能由字母、数字、下划线、点和短横线组成')
    return value


def local_project_snapshot(project: str, *, create: bool = False) -> Path:
    """Standard project-root requirements; no application-owned persistent copies."""
    project = validate_project_name(project)
    path = local_path(str(project_root() / project / 'requirements.txt'), must_exist=False)
    if create:
        path.parent.mkdir(parents=True, exist_ok=True)
    return path


def project_requirement_candidates(project: str) -> list[Path]:
    """Read legacy and commonly misspelled filenames; write only requirements.txt."""
    project = validate_project_name(project)
    root = project_root() / project
    return [local_path(str(root / rel), must_exist=False) for rel in (
        'requirements.txt', 'requirement.txt', 'env/requirements.lock')]


def existing_project_requirements(project: str) -> Path | None:
    return next((p for p in project_requirement_candidates(project) if p.is_file()), None)


def extract_freeze(output: str) -> dict:
    """Parse pip freeze, discarding editable, VCS and URL dependencies."""
    start, end = '___CCC_FREEZE_BEGIN___', '___CCC_FREEZE_END___'
    if start not in output or end not in output:
        raise ValueError('无法解析远程环境快照，请检查内核状态')
    content = output.split(start, 1)[1].split(end, 1)[0]
    lines = [line.strip() for line in content.splitlines() if line.strip()]
    pins = [line for line in lines if _FREEZE_LINE.fullmatch(line)]
    if not pins or len(pins) > 2000:
        raise ValueError('未获得可用的固定版本依赖')
    return {'content': '\n'.join(pins) + '\n', 'count': len(pins), 'excluded': len(lines) - len(pins)}


_FREEZE_LINE = re.compile(r'^[A-Za-z0-9_.-]+==[^\s/:@]+$')


def save_snapshot(session_name: str, output: str) -> dict:
    start, end = '___CCC_FREEZE_BEGIN___', '___CCC_FREEZE_END___'
    if start not in output or end not in output:
        raise ValueError('无法解析远程环境快照，请检查内核状态')
    content = output.split(start, 1)[1].split(end, 1)[0]
    # URL, editable and credential-bearing dependencies are intentionally discarded.
    pins = [line.strip() for line in content.splitlines() if _FREEZE_LINE.fullmatch(line.strip())]
    if not pins:
        raise ValueError('未获得可用的 pinned Python 依赖')
    if len(pins) > 2000:
        raise ValueError('依赖数量异常，已取消保存')
    path = snapshot_dir(session_name) / 'requirements.txt'
    tmp = path.with_suffix('.tmp')
    tmp.write_text('\n'.join(pins) + '\n', encoding='utf-8')
    tmp.chmod(0o600)
    tmp.replace(path)
    path.chmod(0o600)
    return {'path': str(path), 'count': len(pins), 'excluded': len(content.splitlines()) - len(pins)}


def clean_snapshot_content(content: str) -> str:
    """Only allow fixed-version plain PyPI dependencies from an untrusted file."""
    lines = [line.strip() for line in content.splitlines() if line.strip()]
    if not lines or len(lines) > 2000 or any(not _FREEZE_LINE.fullmatch(line) for line in lines):
        raise ValueError('依赖快照包含不支持的条目，已拒绝安装；只允许 package==version')
    return '\n'.join(lines) + '\n'


def get_snapshot(session_name: str) -> dict:
    file = snapshot_dir(session_name) / 'requirements.txt'
    if not file.is_file():
        return {'exists': False, 'count': 0}
    return {'exists': True, 'count': sum(1 for l in file.read_text(encoding='utf-8').splitlines() if l.strip()),
            'path': str(file)}


def selected_distro() -> str:
    distro = os.environ.get('COLAB_MONITOR_WSL_DISTRO') or os.environ.get('WSL_DISTRO_NAME', 'Ubuntu')
    if not re.fullmatch(r'[A-Za-z0-9_.-]{1,80}', distro):
        raise ValueError('WSL 发行版名称不合法')
    return distro


def user_shell() -> str:
    shell = os.environ.get('SHELL', '/bin/bash')
    if not re.fullmatch(r'/(?:[A-Za-z0-9_.-]+/)*[A-Za-z0-9_.-]+', shell):
        return '/bin/bash'
    return shell if Path(shell).name in {'bash', 'zsh'} else '/bin/bash'


def terminal_launch_args(name: str, distro: str, *, binary: str = 'wt.exe') -> list[str]:
    if not re.fullmatch(r'[A-Za-z0-9_.-]{1,64}', name):
        raise ValueError('会话名不合法')
    if not re.fullmatch(r'[A-Za-z0-9_.-]{1,80}', distro):
        raise ValueError('WSL 发行版名称不合法')
    # Preserve the user's current zsh/bash setup, where pipx/colab may be on PATH.
    shell = user_shell()
    cmd = 'colab console -s ' + shlex.quote(name) + '; exec ' + shlex.quote(shell) + ' -l'
    return [binary, '-w', '0', 'new-tab', '--title', f'{distro} · Colab',
            '--suppressApplicationTitle', 'wsl.exe', '-d', distro,
            '--cd', '~', '--exec', shell, '-lic', cmd]


def open_wsl_command(name: str, operation: str) -> dict:
    """Launch interactive first-party CLI flows in WSL, never capture OAuth prompts."""
    if not re.fullmatch(r'[A-Za-z0-9_.-]{1,64}', name):
        raise ValueError('会话名不合法')
    if operation not in {'console', 'drivemount'}:
        raise ValueError('不支持的终端操作')
    distro = selected_distro()
    cmd = ('colab console -s ' if operation == 'console' else
           'colab drivemount -s ') + shlex.quote(name)
    if operation == 'drivemount':
        cmd += ' /content/drive'
    fallback = cmd
    wt = shutil.which('wt.exe')
    if not wt:
        return {'opened': False, 'command': fallback, 'reason': '未找到 Windows Terminal，请在 WSL 中运行此命令'}
    try:
        args = terminal_launch_args(name, distro, binary=wt) if operation == 'console' else [
            wt, '-w', '0', 'new-tab', '--title', f'{distro} · Drive',
            '--suppressApplicationTitle', 'wsl.exe', '-d', distro,
            '--cd', '~', '--exec', user_shell(), '-lic',
            cmd + '; exec ' + shlex.quote(user_shell()) + ' -l']
        subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=True)
    except OSError:
        return {'opened': False, 'command': cmd, 'reason': '无法打开 Windows Terminal，请在 WSL 中运行此命令'}
    return {'opened': True, 'command': cmd, 'reason': '已请求打开指定 Ubuntu 发行版的终端；如未显示，请手动运行下列命令'}


def open_wsl_console(name: str) -> dict:
    return open_wsl_command(name, 'console')


def open_wsl_drive_mount(name: str) -> dict:
    return open_wsl_command(name, 'drivemount')


def open_wsl_shell() -> dict:
    """Open a new WSL terminal, not a fake browser terminal; no remote session required."""
    distro = selected_distro()
    cmd = 'wsl.exe -d ' + shlex.quote(distro)
    wt = shutil.which('wt.exe')
    if not wt:
        return {'opened':False,'command':cmd,'reason':'未找到 Windows Terminal，请在 Windows PowerShell 手动执行下列命令'}
    try:
        subprocess.Popen([wt,'-w','0','new-tab','--title',distro,'--suppressApplicationTitle',
                          'wsl.exe','-d',distro,'--cd','~'],
                         stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL,start_new_session=True)
    except OSError:
        return {'opened':False,'command':cmd,'reason':'启动 Windows Terminal 失败'}
    return {'opened':True,'command':cmd,'reason':'已请求打开 Ubuntu 终端；如页面没有切换，请从 Windows PowerShell 执行下列命令'}


def open_wsl_training(name: str, script: str, endpoint: str = "") -> dict:
    """Open an explicit, monitor-gated training command in the user's WSL distro."""
    from pathlib import Path
    import hashlib
    if not re.fullmatch(r'[A-Za-z0-9_.-]{1,64}', name):
        raise ValueError('会话名不合法')
    path = local_path(script)
    if not path.is_file() or path.suffix != '.py':
        raise ValueError('训练文件必须是 WSL 项目中的 .py 文件')
    distro = selected_distro()
    shell = user_shell()
    cmd = 'colab-monitor train -s ' + shlex.quote(name) + ' -f ' + shlex.quote(str(path))
    if endpoint:
        cmd += ' --expected-vm ' + hashlib.sha256(endpoint.encode('utf-8')).hexdigest()
    wt = shutil.which('wt.exe')
    if not wt:
        return {'opened': False, 'command': cmd, 'reason': '未找到 Windows Terminal，请在 Ubuntu 中复制执行命令'}
    try:
        subprocess.Popen([wt, '-w', '0', 'new-tab', '--title', distro + ' · Colab 训练',
                          '--suppressApplicationTitle', 'wsl.exe', '-d', distro,
                          '--cd', '~', '--exec', shell, '-lic', cmd + '; exec ' + shlex.quote(shell) + ' -l'],
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=True)
    except OSError:
        return {'opened': False, 'command': cmd, 'reason': '无法打开 Windows Terminal，请在 Ubuntu 中复制执行命令'}
    return {'opened': True, 'command': cmd, 'reason': '已请求打开 Ubuntu 训练终端；监控双采样在终端内完成，未通过不会执行训练'}


def active_wsl_project() -> str | None:
    """Current CLI working directory, if inside a non-hidden ~/projects project."""
    try:
        root = project_root()
        cwd = Path.cwd().resolve()
        rel = cwd.relative_to(root)
        if rel.parts and not rel.parts[0].startswith('.'):
            return str(root / rel.parts[0])
    except (ValueError, OSError):
        pass
    return None
