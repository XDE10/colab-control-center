"""Explicit, path-constrained file operations for the two-pane explorer.

The browser sends file *names* and parent directories rather than arbitrary
shell commands. Cross-environment operations default to copy, never move.
"""
from __future__ import annotations

from contextlib import ExitStack
import json
import hashlib
import os
from pathlib import Path
import re
import shutil
import stat
import tempfile
import uuid

from .backend import CliError
from .models import normalize_remote_path
from .workspace import LocalDirectory, LocalFile, local_path, open_local_directory

MAX_LOCAL_RELAY_BYTES = 128 * 1024 * 1024
# These names cross filesystem, CLI, and HTTP boundaries; reject controls and
# header-parameter delimiters instead of trying to reinterpret them later.
SAFE_ENTRY = re.compile(r'^[^/\\\x00-\x1f\x7f-\x9f";]+$')


class FileConflict(Exception):
    pass


def entry_name(value: object) -> str:
    if not isinstance(value, str) or not SAFE_ENTRY.fullmatch(value) or value in {'.', '..'} or value.startswith('.'):
        raise ValueError('文件名无效或不允许操作隐藏文件')
    return value


def directory_path(side: str, raw: str) -> str:
    if side == 'local':
        p = local_path(raw)
        if not p.is_dir():
            raise ValueError('WSL 目标不是文件夹')
        return str(p)
    if side == 'remote':
        return '/' + normalize_remote_path(raw)
    raise ValueError('文件来源必须是 WSL 或 Colab')


def _remote_item(backend, session: str, directory: str, name: str):
    return next((f for f in backend.ls(session, directory) if f.name == name), None)


def _remote_code(action: str, src: str | None, target: str, overwrite: bool = False) -> str:
    """Operate inside the VM; never stage remote-to-remote models in WSL."""
    return '''import pathlib, shutil, os, hashlib
_root = pathlib.Path('/content').resolve()
def _safe(p):
    q = pathlib.Path(p)
    if q.is_symlink() or any(part in ('.', '..') for part in q.parts):
        raise ValueError('unsafe path')
    q = q.resolve()
    if q == _root or _root not in q.parents:
        raise ValueError('outside /content')
    return q
_src = _safe(''' + json.dumps(src or '/content/no-source') + ''')
_dst = _safe(''' + json.dumps(target) + ''')
if ''' + repr(action) + ''' == 'mkdir':
    _dst.mkdir(exist_ok=False)
else:
    if str(_dst).startswith('/content/mydrive/') and not os.path.ismount('/content/mydrive'):
        raise ValueError('Custom Drive is not mounted')
    if str(_dst).startswith('/content/drive/MyDrive/') and not os.path.ismount('/content/drive'):
        raise ValueError('Official Drive is not mounted')
    if not (_src.is_file() or _src.is_dir()) or not _dst.parent.is_dir():
        raise ValueError('source missing or destination directory unavailable')
    if _dst.exists() or _dst.is_symlink():
        if not ''' + repr(overwrite) + ''' or _dst.is_dir() or _dst.is_symlink() or not _src.is_file():
            raise ValueError('destination exists; file overwrite not permitted')
    for base,dirs,files in os.walk(_src) if _src.is_dir() else []:
        for part in dirs+files:
            if (pathlib.Path(base)/part).is_symlink(): raise ValueError('symlink in folder')
    if ''' + repr(action) + ''' == 'copy':
        if _src.is_dir(): shutil.copytree(_src, _dst, symlinks=False)
        else:
            _tmp = _dst.with_name('.ccc-copy-' + os.urandom(8).hex() + '.tmp')
            try:
                shutil.copy2(_src, _tmp)
                os.replace(_tmp, _dst)
            finally:
                _tmp.unlink(missing_ok=True)
    elif ''' + repr(action) + ''' == 'move':
        if _src.is_file():
            if _src.stat().st_dev == _dst.parent.stat().st_dev:
                os.replace(_src, _dst)
            else:
                # A cross-filesystem cut: verify before deleting the source.
                _tmp = _dst.with_name('.ccc-move-' + os.urandom(8).hex() + '.tmp')
                try:
                    shutil.copy2(_src, _tmp)
                    def sha256(path):
                        h=hashlib.sha256()
                        with path.open('rb') as f:
                            for chunk in iter(lambda: f.read(1048576), b''): h.update(chunk)
                        return h.digest()
                    if sha256(_src) != sha256(_tmp):
                        raise ValueError('copy digest mismatch; source retained')
                    os.replace(_tmp, _dst)
                    _src.unlink()
                finally:
                    _tmp.unlink(missing_ok=True)
        else:
            if _src.stat().st_dev != _dst.parent.stat().st_dev:
                raise ValueError('cross-filesystem folder move not supported; please copy')
            shutil.move(str(_src), str(_dst))
print('COLAB_FILE_OPERATION_OK')
'''


def _remote_write(backend, session: str, code: str) -> None:
    # File operations use a kernel execution only for remote->remote edits.
    # Running user training jobs must never be interrupted by those edits.
    status = backend.status(session)
    if status and status.status.upper().startswith('BUSY'):
        raise CliError('会话正在执行代码，不能在内核中进行云端文件移动；请等待训练结束')
    output = (backend.exec_long_code(session,code,timeout=1800) if hasattr(backend,'exec_long_code') else backend.exec_code(session,code,timeout=120))
    if 'COLAB_FILE_OPERATION_OK' not in output:
        raise CliError('云端没有确认文件操作完成')


def _check_remote_download_size(backend, session: str, remote: str) -> int:
    """Fail closed before writing a single remote byte to the space-limited WSL disk."""
    if not hasattr(backend, 'remote_file_size'):
        raise CliError('无法在下载前验证云端文件大小；已拒绝占用 WSL 空间')
    size = backend.remote_file_size(session, remote)
    if isinstance(size, bool) or not isinstance(size, int) or size < 0:
        raise CliError('云端文件大小无效，已取消下载')
    if size > MAX_LOCAL_RELAY_BYTES:
        raise CliError('云端文件超过 128 MB，请直接在 Drive 中转，不占用 WSL')
    return size


def _verify_remote_copy(backend, session: str, local: Path, remote: str) -> None:
    """A cross-VM cut must retain the source unless verified byte for byte."""
    if not hasattr(backend, 'remote_file_sha256'):
        raise CliError('远端没有哈希校验能力；源文件未删除，请手动确认复制结果')
    local_hash = hashlib.sha256()
    with local.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            local_hash.update(chunk)
    remote_hash = backend.remote_file_sha256(session, remote)
    if remote_hash != local_hash.hexdigest():
        raise CliError('源与目标 SHA-256 校验不一致；未删除原始文件')


def _destination_exists(directory: LocalDirectory, name: str) -> bool:
    details = directory.stat(name)
    if details is None:
        return False
    if stat.S_ISLNK(details.st_mode) or stat.S_ISDIR(details.st_mode):
        raise ValueError('不能覆盖符号链接或目录')
    if not stat.S_ISREG(details.st_mode):
        raise ValueError('目标不是普通文件')
    return True


def _write_all(fd: int, data: bytes) -> None:
    view = memoryview(data)
    while view:
        written = os.write(fd, view)
        if written <= 0:
            raise OSError('无法写入本地临时文件')
        view = view[written:]


def _copy_descriptor(source_fd: int, destination_fd: int) -> None:
    offset = 0
    while True:
        chunk = os.pread(source_fd, 1024 * 1024, offset)
        if not chunk:
            return
        _write_all(destination_fd, chunk)
        offset += len(chunk)


def _temporary_entry(directory: LocalDirectory, prefix: str) -> tuple[str, int]:
    name = prefix + uuid.uuid4().hex + '.tmp'
    fd = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_CLOEXEC | os.O_NOFOLLOW,
                 0o666, dir_fd=directory.fd)
    return name, fd


def _commit_temporary(directory: LocalDirectory, temporary: str, target: str,
                      *, overwrite: bool) -> None:
    exists = _destination_exists(directory, target)
    if exists and not overwrite:
        raise FileConflict('目标文件已存在，是否覆盖？')
    if overwrite:
        os.rename(temporary, target, src_dir_fd=directory.fd, dst_dir_fd=directory.fd)
        return
    try:
        os.link(temporary, target, src_dir_fd=directory.fd, dst_dir_fd=directory.fd,
                follow_symlinks=False)
    except FileExistsError as exc:
        raise FileConflict('目标文件已存在，是否覆盖？') from exc
    os.unlink(temporary, dir_fd=directory.fd)


def _copy_to_local(source: LocalFile, destination: LocalDirectory, name: str,
                   *, overwrite: bool) -> None:
    temporary, temporary_fd = _temporary_entry(destination, '.ccc-copy-')
    try:
        _copy_descriptor(source.fd, temporary_fd)
        os.fchmod(temporary_fd, stat.S_IMODE(source.stat.st_mode))
        os.utime(temporary_fd, ns=(source.stat.st_atime_ns, source.stat.st_mtime_ns))
        os.close(temporary_fd)
        temporary_fd = -1
        _commit_temporary(destination, temporary, name, overwrite=overwrite)
    finally:
        if temporary_fd >= 0:
            os.close(temporary_fd)
        try:
            os.unlink(temporary, dir_fd=destination.fd)
        except FileNotFoundError:
            pass


def _stage_private_copy(source: LocalFile, directory: Path) -> Path:
    staged = directory / source.path.name
    fd = os.open(staged, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_CLOEXEC, 0o600)
    try:
        _copy_descriptor(source.fd, fd)
    finally:
        os.close(fd)
    return staged


def _unlink_unchanged(directory: LocalDirectory, name: str, expected: os.stat_result,
                      *, content_unchanged: bool = False) -> None:
    current = directory.stat(name)
    if (current is None or not stat.S_ISREG(current.st_mode)
            or (current.st_dev, current.st_ino) != (expected.st_dev, expected.st_ino)):
        raise CliError('传输期间源文件发生变化；远端副本已创建，WSL 源文件已保留')
    if content_unchanged and ((current.st_size, current.st_mtime_ns, current.st_ctime_ns)
                              != (expected.st_size, expected.st_mtime_ns, expected.st_ctime_ns)):
        raise CliError('传输期间源文件内容发生变化；远端副本已创建，WSL 源文件已保留')
    os.unlink(name, dir_fd=directory.fd)


def read_local_file(directory: str, name: str, *, maximum: int) -> bytes:
    """Read one bounded file through descriptors retained from validation to use."""
    name = entry_name(name)
    with open_local_directory(directory) as parent, parent.open_file(name) as source:
        if source.stat.st_size > maximum:
            raise ValueError('文件超过 128 MB；请通过文件管理器直接访问 WSL 文件')
        chunks = []
        offset = 0
        while offset <= maximum:
            chunk = os.pread(source.fd, min(1024 * 1024, maximum + 1 - offset), offset)
            if not chunk:
                return b''.join(chunks)
            chunks.append(chunk)
            offset += len(chunk)
        raise ValueError('文件超过 128 MB；请通过文件管理器直接访问 WSL 文件')


def save_local_stream(directory: str, name: str, stream, size: int, *, overwrite: bool) -> str:
    """Stream a browser upload to an anchored temporary entry, then commit it."""
    name = entry_name(name)
    with open_local_directory(directory) as destination:
        exists = _destination_exists(destination, name)
        if exists and not overwrite:
            raise FileConflict('WSL 文件已存在，未执行覆盖')
        temporary, fd = _temporary_entry(destination, '.colab-upload-')
        try:
            remaining = size
            while remaining:
                chunk = stream.read(min(65536, remaining))
                if not chunk:
                    raise CliError('上传文件不完整')
                _write_all(fd, chunk)
                remaining -= len(chunk)
            os.close(fd)
            fd = -1
            _commit_temporary(destination, temporary, name, overwrite=overwrite)
        finally:
            if fd >= 0:
                os.close(fd)
            try:
                os.unlink(temporary, dir_fd=destination.fd)
            except FileNotFoundError:
                pass
        return str(destination.path / name)


def manage_file(backend, session: str | None, *, source: str, source_dir: str,
                name: str, destination: str, destination_dir: str,
                move: bool = False, overwrite: bool = False,
                dest_name: str | None = None) -> str:
    entry_name(name)
    target_name = entry_name(dest_name or name)
    src_dir = directory_path(source, source_dir)
    dest_dir = directory_path(destination, destination_dir)
    if source == 'remote' or destination == 'remote':
        if not session:
            raise ValueError('需要先选择 Colab 会话')
    with ExitStack() as stack:
        if source == 'local':
            source_parent = stack.enter_context(open_local_directory(src_dir))
            source_file = stack.enter_context(source_parent.open_file(name))
            src = source_file.path
            if source_file.stat.st_size > MAX_LOCAL_RELAY_BYTES and destination == 'remote':
                raise ValueError('文件超过 128 MB；请使用官方 Colab CLI 或 rclone 传输大型模型')
        else:
            src = '/' + normalize_remote_path(src_dir.rstrip('/') + '/' + name)
            item = _remote_item(backend, session, src_dir, name)
            if item is None:
                raise ValueError('云端文件或目录不存在')
            if item.is_dir and destination != 'remote':
                raise ValueError('云端文件夹不能直接复制到空间受限的 WSL；请先复制到 Drive')
        if destination == 'local':
            destination_parent = stack.enter_context(open_local_directory(dest_dir))
            exists = _destination_exists(destination_parent, target_name)
            dst = destination_parent.path / target_name
        else:
            dst = '/' + normalize_remote_path(dest_dir.rstrip('/') + '/' + target_name)
            item = _remote_item(backend, session, dest_dir, target_name)
            if item and item.is_dir:
                raise FileConflict('目标同名文件夹已存在，不能直接覆盖')
            exists = item is not None
        if source == destination == 'local':
            source_identity = os.fstat(source_parent.fd)
            destination_identity = os.fstat(destination_parent.fd)
            if ((source_identity.st_dev, source_identity.st_ino, name)
                    == (destination_identity.st_dev, destination_identity.st_ino, target_name)):
                raise ValueError('来源和目标相同')
        elif source == destination and str(src) == str(dst):
            raise ValueError('来源和目标相同')
        if exists and not overwrite:
            raise FileConflict('目标文件已存在，是否覆盖？')

        if source == destination == 'local':
            if move:
                if overwrite:
                    os.rename(name, target_name, src_dir_fd=source_parent.fd,
                              dst_dir_fd=destination_parent.fd)
                else:
                    try:
                        os.link(name, target_name, src_dir_fd=source_parent.fd,
                                dst_dir_fd=destination_parent.fd, follow_symlinks=False)
                    except FileExistsError as exc:
                        raise FileConflict('目标文件已存在，是否覆盖？') from exc
                    linked = destination_parent.stat(target_name)
                    if (linked is None or not stat.S_ISREG(linked.st_mode)
                            or (linked.st_dev, linked.st_ino)
                            != (source_file.stat.st_dev, source_file.stat.st_ino)):
                        os.unlink(target_name, dir_fd=destination_parent.fd)
                        raise ValueError('源文件在移动期间发生变化')
                    _unlink_unchanged(source_parent, name, source_file.stat)
            else:
                _copy_to_local(source_file, destination_parent, target_name, overwrite=overwrite)
        elif source == destination == 'remote':
            _remote_write(backend, session, _remote_code('move' if move else 'copy', src, dst, overwrite=overwrite))
        elif source == 'local':
            with tempfile.TemporaryDirectory(prefix='colab-local-upload-') as temporary_dir:
                staged = _stage_private_copy(source_file, Path(temporary_dir))
                backend.upload(session, str(staged), dst)
                # Cross-environment CUT requires cryptographic verification before deletion.
                if move:
                    _verify_remote_copy(backend, session, staged, dst)
                    _unlink_unchanged(source_parent, name, source_file.stat,
                                      content_unchanged=True)
        else:
            expected_size = _check_remote_download_size(backend, session, src)
            available = os.fstatvfs(destination_parent.fd).f_bavail * os.fstatvfs(destination_parent.fd).f_frsize
            if available < expected_size + 32 * 1024 * 1024:
                raise CliError('WSL 剩余可用空间不足，已拒绝下载；建议使用 Drive 中转')
            with tempfile.TemporaryDirectory(prefix='colab-remote-download-') as temporary_dir:
                staged = Path(temporary_dir) / target_name
                backend.download(session, src, str(staged))
                if not staged.is_file():
                    raise CliError('Colab 未产生完整的下载文件')
                if staged.stat().st_size != expected_size:
                    raise CliError('下载的文件大小与预检结果不一致，已丢弃临时文件')
                if move:
                    _verify_remote_copy(backend, session, staged, src)
                staged_fd = os.open(staged, os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW)
                try:
                    staged_file = LocalFile(staged, staged_fd, os.fstat(staged_fd))
                    _copy_to_local(staged_file, destination_parent, target_name, overwrite=overwrite)
                finally:
                    os.close(staged_fd)
                if move:
                    backend.remove(session, src)
    return '移动完成' if move else '复制完成'


def delete_local(name: str, directory: str) -> None:
    directory = directory_path('local', directory)
    name = entry_name(name)
    with open_local_directory(directory) as parent:
        details = parent.stat(name)
        if details is None:
            raise ValueError('文件不存在')
        if stat.S_ISLNK(details.st_mode):
            raise ValueError('不能删除符号链接')
        if stat.S_ISREG(details.st_mode):
            os.unlink(name, dir_fd=parent.fd)
        elif stat.S_ISDIR(details.st_mode):
            os.rmdir(name, dir_fd=parent.fd)  # empty only; never recursively destroy a project
        else:
            raise ValueError('文件不存在')


def create_folder(backend, session: str | None, side: str, directory: str, name: str) -> str:
    dirpath = directory_path(side, directory)
    name = entry_name(name)
    if side == 'local':
        with open_local_directory(dirpath) as parent:
            os.mkdir(name, dir_fd=parent.fd)
    else:
        if not session:
            raise ValueError('需要先选择 Colab 会话')
        dest = '/' + normalize_remote_path(dirpath.rstrip('/') + '/' + name)
        if _remote_item(backend, session, dirpath, name) is not None:
            raise FileConflict('文件夹已存在')
        _remote_write(backend, session, _remote_code('mkdir', None, dest))
    return '文件夹已创建'
