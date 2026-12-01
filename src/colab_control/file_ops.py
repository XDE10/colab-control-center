"""Explicit, path-constrained file operations for the two-pane explorer.

The browser sends file *names* and parent directories rather than arbitrary
shell commands. Cross-environment operations default to copy, never move.
"""
from __future__ import annotations

import json
import hashlib
from pathlib import Path
import re
import shutil
import tempfile
import uuid

from .backend import CliError
from .models import normalize_remote_path
from .workspace import local_path, project_root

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
    if source == 'local':
        if (Path(src_dir) / name).is_symlink():
            raise ValueError('不允许操作符号链接')
        src = local_path(str(Path(src_dir) / name))
        if not src.is_file() or src.is_symlink():
            raise ValueError('目前仅支持文件传输；文件夹可进入浏览，不能直接跨端复制')
        if src.stat().st_size > MAX_LOCAL_RELAY_BYTES and destination == 'remote':
            raise ValueError('文件超过 128 MB；请使用官方 Colab CLI 或 rclone 传输大型模型')
    else:
        src = '/' + normalize_remote_path(src_dir.rstrip('/') + '/' + name)
        item = _remote_item(backend, session, src_dir, name)
        if item is None:
            raise ValueError('云端文件或目录不存在')
        if item.is_dir and destination != 'remote':
            raise ValueError('云端文件夹不能直接复制到空间受限的 WSL；请先复制到 Drive')
    if destination == 'local':
        if (Path(dest_dir) / target_name).is_symlink():
            raise ValueError('不允许覆盖符号链接')
        dst = local_path(str(Path(dest_dir) / target_name), must_exist=False)
        if dst.is_symlink() or dst.is_dir():
            raise ValueError('不能覆盖符号链接或目录')
        exists = dst.exists()
    else:
        dst = '/' + normalize_remote_path(dest_dir.rstrip('/') + '/' + target_name)
        item = _remote_item(backend, session, dest_dir, target_name)
        if item and item.is_dir:
            raise FileConflict('目标同名文件夹已存在，不能直接覆盖')
        exists = item is not None
    if source == destination and str(src) == str(dst):
        raise ValueError('来源和目标相同')
    if exists and not overwrite:
        raise FileConflict('目标文件已存在，是否覆盖？')

    if source == destination == 'local':
        if move:
            src.replace(dst)
        else:
            tmp = Path(dest_dir) / ('.ccc-copy-' + uuid.uuid4().hex + '.tmp')
            try:
                shutil.copy2(src, tmp)
                tmp.replace(dst)
            finally:
                tmp.unlink(missing_ok=True)
    elif source == destination == 'remote':
        _remote_write(backend, session, _remote_code('move' if move else 'copy', src, dst, overwrite=overwrite))
    elif source == 'local':
        backend.upload(session, str(src), dst)
        # Cross-environment CUT requires cryptographic verification before deletion.
        if move:
            _verify_remote_copy(backend, session, src, dst)
            src.unlink()
    else:
        expected_size = _check_remote_download_size(backend, session, src)
        if shutil.disk_usage(dest_dir).free < expected_size + 32 * 1024 * 1024:
            raise CliError('WSL 剩余可用空间不足，已拒绝下载；建议使用 Drive 中转')
        # Colab CLI download requires a destination path that doesn't exist.
        # Use a private temporary file next to the destination for atomicity.
        tmp = Path(dest_dir) / ('.colab-transfer-' + uuid.uuid4().hex + '.tmp')
        try:
            backend.download(session, src, str(tmp))
            if not tmp.is_file():
                raise CliError('Colab 未产生完整的下载文件')
            if tmp.stat().st_size != expected_size:
                raise CliError('下载的文件大小与预检结果不一致，已丢弃临时文件')
            if move:
                _verify_remote_copy(backend, session, tmp, src)
            tmp.replace(dst)
            if move:
                backend.remove(session, src)
        finally:
            tmp.unlink(missing_ok=True)
    return '移动完成' if move else '复制完成'


def delete_local(name: str, directory: str) -> None:
    raw = Path(directory_path('local', directory)) / entry_name(name)
    if raw.is_symlink():
        raise ValueError('不能删除符号链接')
    p = local_path(str(raw))
    if p == project_root() or p.is_symlink():
        raise ValueError('不能删除项目根目录或符号链接')
    if p.is_file():
        p.unlink()
    elif p.is_dir():
        p.rmdir()  # empty only; never recursively destroy a project
    else:
        raise ValueError('文件不存在')


def create_folder(backend, session: str | None, side: str, directory: str, name: str) -> str:
    dirpath = directory_path(side, directory)
    name = entry_name(name)
    if side == 'local':
        p = local_path(str(Path(dirpath) / name), must_exist=False)
        p.mkdir(exist_ok=False)
    else:
        if not session:
            raise ValueError('需要先选择 Colab 会话')
        dest = '/' + normalize_remote_path(dirpath.rstrip('/') + '/' + name)
        if _remote_item(backend, session, dirpath, name) is not None:
            raise FileConflict('文件夹已存在')
        _remote_write(backend, session, _remote_code('mkdir', None, dest))
    return '文件夹已创建'
