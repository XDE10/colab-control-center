"""Reproductions of the external independent review's P0/P1 defects."""
import json
import os
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest
from auth_helpers import auth_headers, pair_server
from colab_control.backend import CliError
from colab_control import file_ops
from colab_control.file_ops import _remote_code, manage_file, MAX_LOCAL_RELAY_BYTES
from colab_control.models import Session, Usage
from colab_control.server import build_handler
from colab_control import workspace
from colab_control.transfer_jobs import TransferManager, StageError
from colab_control import transfer_jobs


def test_remote_overwrite_emits_real_overwrite_and_atomic_replace():
    copy_code = _remote_code('copy','/content/model.bin','/content/next.bin',True)
    assert 'if not True or _dst.is_dir()' in copy_code
    assert 'os.replace(_tmp, _dst)' in copy_code
    assert 'shutil.copy2(_src, _tmp)' in copy_code
    assert 'COLAB_FILE_OPERATION_OK' in copy_code
    compile(copy_code, '<remote-copy>', 'exec')
    move_code = _remote_code('move','/content/a.bin','/content/b.bin',True)
    assert 'os.replace(_src, _dst)' in move_code
    compile(move_code, '<remote-move>', 'exec')
    # No directory overwrite even with explicit overwrite permission.
    assert '_dst.is_dir()' in copy_code
    code_no = _remote_code('copy','/content/a','/content/b',False)
    assert 'if not False' in code_no


class RemoteBackend:
    def __init__(self, size=5, digest=None):
        self.size, self.digest = size, digest
        self.download_calls, self.remove_calls, self.upload_calls = [], [], []
    def ls(self, session, directory):
        return [SimpleNamespace(name='existing.pt',is_dir=False)] if directory=='/content' else []
    def remote_file_size(self, session, path):
        return self.size
    def remote_file_sha256(self, session, path):
        return self.digest
    def download(self, session, path, local):
        self.download_calls.append(path)
        Path(local).write_bytes(b'hello')
    def remove(self, session, path):
        self.remove_calls.append(path)
    def upload(self, session, local, path):
        self.upload_calls.append(path)


@pytest.fixture
def projects(monkeypatch,tmp_path):
    root=tmp_path/'projects';root.mkdir();(root/'alpha').mkdir()
    monkeypatch.setattr(workspace,'project_root',lambda:root)
    return root


def test_remote_oversize_fails_before_transfer(projects):
    backend=RemoteBackend(MAX_LOCAL_RELAY_BYTES + 1)
    with pytest.raises(CliError,match='128 MB'):
        manage_file(backend,'s',source='remote',source_dir='/content',name='existing.pt',
                    destination='local',destination_dir=str(projects/'alpha'))
    assert backend.download_calls == []
    assert list((projects/'alpha').iterdir()) == []



def test_remote_download_changed_after_precheck_fails_closed(projects):
    backend=RemoteBackend(size=6)  # actual transferred payload is five bytes
    with pytest.raises(CliError,match='预检结果不一致'):
        manage_file(backend,'s',source='remote',source_dir='/content',name='existing.pt',
                    destination='local',destination_dir=str(projects/'alpha'))
    assert backend.download_calls == ['/content/existing.pt']
    assert list((projects/'alpha').iterdir()) == []  # temp file removed

def test_cross_environment_cut_keeps_original_when_digest_differs(projects):
    source=projects/'alpha'/'file.bin'; source.write_bytes(b'hello')
    bad=RemoteBackend(digest='0'*64)
    with pytest.raises(CliError,match='SHA-256'):
        manage_file(bad,'s',source='local',source_dir=str(source.parent),name=source.name,
                    destination='remote',destination_dir='/content',move=True)
    assert source.read_bytes()==b'hello'
    assert bad.upload_calls == ['/content/file.bin']


def test_cross_environment_cut_validates_digest_before_removal(projects):
    import hashlib
    backend=RemoteBackend(size=5,digest=hashlib.sha256(b'hello').hexdigest())
    manage_file(backend,'s',source='remote',source_dir='/content',name='existing.pt',
                destination='local',destination_dir=str(projects/'alpha'),move=True)
    assert (projects/'alpha'/'existing.pt').read_bytes()==b'hello'
    assert backend.remove_calls == ['/content/existing.pt']


def test_ancestor_swaps_stay_confined_for_local_mutations(projects, tmp_path, monkeypatch):
    source = projects/'alpha'
    (source/'copy.txt').write_text('copy')
    (source/'move.txt').write_text('move')
    operation_dirs = {}
    outside = tmp_path/'outside'; outside.mkdir()
    for name in ('copy-dest', 'move-dest', 'delete-dir', 'mkdir-dir', 'download-dest'):
        original = projects/name; original.mkdir()
        external = outside/name; external.mkdir()
        operation_dirs[name] = (original, projects/(name+'-held'), external)
    (operation_dirs['copy-dest'][2]/'copy.txt').write_text('outside-copy')
    (operation_dirs['move-dest'][2]/'move.txt').write_text('outside-move')
    (operation_dirs['delete-dir'][0]/'victim.txt').write_text('inside-delete')
    (operation_dirs['delete-dir'][2]/'victim.txt').write_text('outside-delete')
    (operation_dirs['download-dest'][2]/'existing.pt').write_text('outside-download')

    real_open = file_ops.open_local_directory
    def swap_after_open(raw):
        anchored = real_open(raw)
        path = Path(raw)
        selected = operation_dirs.get(path.name)
        if selected and path.exists() and not path.is_symlink():
            original, held, external = selected
            original.rename(held)
            original.symlink_to(external, target_is_directory=True)
        return anchored
    monkeypatch.setattr(file_ops, 'open_local_directory', swap_after_open)

    backend = RemoteBackend(size=5)
    manage_file(backend, None, source='local', source_dir=str(source), name='copy.txt',
                destination='local', destination_dir=str(operation_dirs['copy-dest'][0]))
    manage_file(backend, None, source='local', source_dir=str(source), name='move.txt',
                destination='local', destination_dir=str(operation_dirs['move-dest'][0]), move=True)
    file_ops.delete_local('victim.txt', str(operation_dirs['delete-dir'][0]))
    file_ops.create_folder(backend, None, 'local', str(operation_dirs['mkdir-dir'][0]), 'created')
    manage_file(backend, 's', source='remote', source_dir='/content', name='existing.pt',
                destination='local', destination_dir=str(operation_dirs['download-dest'][0]))

    assert (operation_dirs['copy-dest'][1]/'copy.txt').read_text() == 'copy'
    assert (operation_dirs['copy-dest'][2]/'copy.txt').read_text() == 'outside-copy'
    assert (operation_dirs['move-dest'][1]/'move.txt').read_text() == 'move'
    assert (operation_dirs['move-dest'][2]/'move.txt').read_text() == 'outside-move'
    assert not (source/'move.txt').exists()
    assert not (operation_dirs['delete-dir'][1]/'victim.txt').exists()
    assert (operation_dirs['delete-dir'][2]/'victim.txt').read_text() == 'outside-delete'
    assert (operation_dirs['mkdir-dir'][1]/'created').is_dir()
    assert not (operation_dirs['mkdir-dir'][2]/'created').exists()
    assert (operation_dirs['download-dest'][1]/'existing.pt').read_bytes() == b'hello'
    assert (operation_dirs['download-dest'][2]/'existing.pt').read_text() == 'outside-download'


def test_background_manifest_retains_original_inode_after_ancestor_swap(projects, tmp_path):
    selected = projects/'staging'; selected.mkdir()
    original = selected/'model.bin'; original.write_bytes(b'approved-model')
    manifest = transfer_jobs.transfer_manifest(str(selected), ['model.bin'], retain=True)
    held = projects/'staging-held'
    outside = tmp_path/'outside-staging'; outside.mkdir()
    (outside/'model.bin').write_bytes(b'private-data')
    selected.rename(held)
    selected.symlink_to(outside, target_is_directory=True)
    try:
        item = manifest[0]
        assert item.fd is not None
        assert item.source_path == f'/proc/self/fd/{item.fd}'
        assert os.pread(item.fd, 100, 0) == b'approved-model'
    finally:
        for item in manifest:
            item.close()


def test_drive_staging_early_conflict_before_rclone(tmp_path,projects):
    f=projects/'alpha'/'model.bin';f.write_bytes(b'1')
    remote=SimpleNamespace(ls=lambda session,path: [SimpleNamespace(name='model.bin',is_dir=False)])
    mgr=TransferManager(remote,rclone=('rclone',tmp_path/'conf','mydrive:'),state_dir=tmp_path/'tasks')
    with pytest.raises(StageError,match='Colab 目标已存在'):
        mgr.start(directory=str(f.parent),names=['model.bin'],mode='drive_and_colab',session='s',endpoint='e',dest_dir='/content')
    assert mgr.latest() == []


class SlowBackend:
    def __init__(self):
        self.entered=threading.Event()
        self.finish=threading.Event()
        self.stops=[]
    def sessions(self):
        return [Session('s1','endpoint-1','T4','Standard','GPU','IDLE'),Session('s2','endpoint-2','T4','Standard','GPU','IDLE')]
    def status(self,name):
        return next(x for x in self.sessions() if x.name==name)
    def environment_restore(self,*args,**kwargs):
        self.entered.set()
        assert self.finish.wait(8)
    def stop(self,name):
        self.stops.append(name)
    def usage(self):return Usage(100,2,2)
    def monitor_read(self, name):
        import time
        from colab_control.models import RemoteMetrics
        return RemoteMetrics(gpu_name='NVIDIA T4',gpu_percent=35,vram_total_mib=15360,
            vram_used_mib=4096,ram_total_gib=50,ram_used_gib=8,cpu_percent=10,
            disk_total_gib=100,disk_used_gib=12),time.time()


def test_restore_does_not_block_local_ops_or_another_session(projects):
    b=SlowBackend();server=ThreadingHTTPServer(('127.0.0.1',0),build_handler(b,'csrf',demo=False))
    threading.Thread(target=server.serve_forever,daemon=True).start()
    root=f'http://127.0.0.1:{server.server_port}'
    pair_server(root,'csrf')
    results=[]
    def post(endpoint,data,timeout=2):
        raw=json.dumps(data).encode()
        request=Request(root+endpoint,data=raw,headers=auth_headers(root,{'Content-Type':'application/json'}))
        with urlopen(request,timeout=timeout) as resp:return json.loads(resp.read())
    thread=threading.Thread(target=lambda: results.append(post('/api/environment/restore',{'session':'s1','endpoint':'endpoint-1','source':'wsl'},timeout=9)))
    thread.start()
    try:
        assert b.entered.wait(3)
        # Previously these two calls waited 15 minutes on a single mutex.
        assert post('/api/files/folder',{'side':'local','directory':str(projects/'alpha'),'name':'created'})['ok']
        assert (projects/'alpha'/'created').is_dir()
        assert post('/api/sessions/stop',{'session':'s2','endpoint':'endpoint-2'})['ok']
        assert b.stops == ['s2']
        metrics_request=Request(root+'/api/metrics?session=s1&endpoint=endpoint-1',headers=auth_headers(root))
        with urlopen(metrics_request,timeout=2) as response:
            metrics=json.loads(response.read())
        assert metrics['metrics']['gpu_percent'] == 35
        overview_request=Request(root+'/api/overview',headers=auth_headers(root))
        with urlopen(overview_request,timeout=2) as response:
            overview=json.loads(response.read())
        assert len(overview['sessions']) == 2
        # Same-session conflicting mutations must fail quickly, never queue.
        with pytest.raises(HTTPError) as error:
            post('/api/sessions/stop',{'session':'s1','endpoint':'endpoint-1'})
        assert error.value.code==400
    finally:
        b.finish.set();thread.join(timeout=5);server.shutdown();server.server_close()
    assert results and results[0]['ok']


def test_web_regression_fixes_are_present():
    path=Path(__file__).resolve().parents[1]/'src/colab_control/web'
    js=(path/'app.js').read_text()
    css=(path/'app.css').read_text()
    assert "const sessionFields=(item.side==='remote'||targetSide==='remote')?sessionData(state.selected):{}" in js
    assert "const sessionFields=side==='remote'?sessionData(state.selected):{}" in js
    assert "const side=state.activePane;" in js
    assert 'if(retryOverwrite && await confirmSheet' in js
    assert 'window.confirm(' not in js
    assert "config.version)$('.side-version').textContent='v'+config.version" in js
    assert 'overflow-y:auto; flex:1 1 auto' in css
    assert "'日志':'Logs'" in (path/'i18n.js').read_text()
