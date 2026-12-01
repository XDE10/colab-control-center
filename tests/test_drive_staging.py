"""Drive staging avoids local duplicate copies and defends transfer boundaries."""
from __future__ import annotations
from pathlib import Path
from types import SimpleNamespace
import io
import pytest
from auth_helpers import auth_headers, pair_server

from colab_control import workspace, transfer_jobs as tj


@pytest.fixture
def local_projects(tmp_path, monkeypatch):
    root = tmp_path/'projects'; root.mkdir(); p=root/'training'; p.mkdir()
    monkeypatch.setattr(workspace,'project_root',lambda:root)
    return p


def test_folder_and_multi_file_manifest(local_projects):
    (local_projects/'train.py').write_bytes(b'abcd')
    folder=local_projects/'models'; folder.mkdir()
    (folder/'weights.bin').write_bytes(b'abc')
    (folder/'config.json').write_bytes(b'hi')
    items=tj.transfer_manifest(str(local_projects),['models','train.py'])
    assert [(i[1],i[2],i[3]) for i in items] == [('models',True,5),('train.py',False,4)]


def test_folders_with_symlinks_are_rejected(local_projects):
    (local_projects/'data').mkdir()
    (local_projects/'data'/'leak').symlink_to('/etc/passwd')
    with pytest.raises(ValueError,match='符号链接'):
        tj.transfer_manifest(str(local_projects),['data'])


def test_hidden_and_outside_paths_rejected(local_projects):
    (local_projects/'.private').mkdir()
    with pytest.raises(ValueError): tj.transfer_manifest(str(local_projects),['.private'])
    with pytest.raises(ValueError): tj.transfer_manifest(str(local_projects),['../other'])
    with pytest.raises(ValueError): tj.transfer_manifest('/etc',['passwd'])


def test_destination_cannot_escape_staging_prefix():
    job='1'*32
    assert tj.stage_destination(job,'dataset/train.bin') == 'ColabControl/transfers/'+job+'/dataset/train.bin'
    for x in ['../secret','a/../secret','a//secret','.private','a/\\win','/absolute']:
        with pytest.raises(ValueError):tj.stage_destination(job,x)
    with pytest.raises(ValueError):tj.stage_destination('bad','model')


def test_cloud_copy_never_deletes_source_and_checks_path():
    code=tj.cloud_copy_script('/content/mydrive/ColabControl/transfers/a/model','/content/model',is_dir=True)
    assert 'shutil.copytree' in code
    assert 'shutil.move(' not in code
    assert 'dst.exists()' in code
    with pytest.raises(ValueError):tj.cloud_copy_script('/home/secret','/content/model',is_dir=False)


def test_size_threshold_and_relative_staging(local_projects):
    (local_projects/'large.bin').write_bytes(b'01')
    assert tj.transfer_manifest(str(local_projects),['large.bin'])[0][3] == 2
    with pytest.raises(ValueError):tj.stream_to_drive(io.BytesIO(b''),0,'a','0'*32,binary='rclone',config=Path('/tmp/cfg'))


class FakeProcess:
    def __init__(self, args, stdout=None, stderr=None, text=None, bufsize=None, stdin=None, **kwargs):
        self.args=args
        self.stderr=io.StringIO('Transferred: 1 MiB / 1 MiB, 100%, 0 B/s\n') if text else io.BytesIO()
        self.stdin=io.BytesIO() if stdin is not None else None
        self.killed=False
    def poll(self): return 0
    def wait(self,timeout=None):return 0
    def kill(self):self.killed=True


def test_job_upload_to_drive_without_local_temp(local_projects,monkeypatch,tmp_path):
    (local_projects/'demo.txt').write_text('content')
    observed=[]
    def fake_popen(args,**kwargs):
        observed.append((args, kwargs))
        return FakeProcess(args,**kwargs)
    monkeypatch.setattr(tj.subprocess,'Popen',fake_popen)
    mgr=tj.TransferManager(SimpleNamespace(),rclone=('rclone',Path('/mock/config'),'mydrive:'),state_dir=tmp_path/'state')
    manifest=tj.transfer_manifest(str(local_projects),['demo.txt'], retain=True)
    jid='f'*32
    mgr.jobs[jid]=tj.Job(jid,total_bytes=7,count=1,created_at=1)
    mgr.specs[jid]={'directory':str(local_projects),'names':['demo.txt'],'mode':'drive','session':'','endpoint':'','dest_dir':'/content'}
    try:
        mgr._run(jid,manifest,'rclone',Path('/mock/config'),'mydrive:','drive','','','/content')
    finally:
        for item in manifest:
            item.close()
    job=mgr.snapshot(jid)
    assert job['state']=='done' and job['percent']==100
    command, options = observed[0]
    assert command[3]=='copyto'
    assert command[4].startswith('/proc/self/fd/')
    assert command[5]=='mydrive:ColabControl/transfers/'+jid+'/demo.txt'
    assert options['pass_fds']
    assert '--copy-links=false' in command
    assert all('--delete' not in a for a in command)
    restored=tj.TransferManager(SimpleNamespace(),rclone=('rclone',Path('/mock/config'),'mydrive:'),state_dir=tmp_path/'state')
    assert restored.snapshot(jid)['state']=='done'


def test_retry_failed_job_requires_safe_status(local_projects,tmp_path):
    mgr=tj.TransferManager(SimpleNamespace(),rclone=('rclone',Path('/mock/config'),'mydrive:'),state_dir=tmp_path/'state')
    with pytest.raises(ValueError):mgr.retry('no-such-job')
    jid='a'*32
    mgr.jobs[jid]=tj.Job(jid,state='done')
    with pytest.raises(ValueError):mgr.retry(jid)


def test_js_contains_multiselect_and_browser_stream():
    js=(Path(__file__).resolve().parents[1]/'src/colab_control/web/app.js').read_text()
    assert 'selectMultiEntry(' in js and 'event.shiftKey' in js
    assert 'stageFromWsl(' in js and '/api/transfers/start' in js
    assert 'directBrowserDrive(' in js and '/api/drive/stream' in js
    assert 'data-stage-mode' in js


def test_browser_stream_endpoint_is_not_staged_to_wsl(monkeypatch, tmp_path):
    import json
    import threading
    import urllib.request
    from http.server import ThreadingHTTPServer
    import colab_control.server as server_module
    from colab_control.backend import DemoBackend
    captured=[]
    monkeypatch.setattr(server_module,'rclone_binary_config',lambda:('rclone',tmp_path/'rclone.conf','mydrive:'))
    def fake_stream(reader,size,name,jid,**kw):
        captured.append((size,name,jid,reader.read(size)))
        return tj.stage_destination(jid,name)
    monkeypatch.setattr(server_module,'stream_to_drive',fake_stream)
    service=ThreadingHTTPServer(('127.0.0.1',0),server_module.build_handler(DemoBackend(),'csrf',demo=False))
    thread=threading.Thread(target=service.serve_forever,daemon=True);thread.start()
    try:
        root=f'http://127.0.0.1:{service.server_port}'
        pair_server(root,'csrf')
        uri=root+f'/api/drive/stream?drive_mode=custom&name=sample.bin&relative=folder%2Fsample.bin&job_id={"b"*32}'
        req=urllib.request.Request(uri,data=b'files123',method='POST',headers=auth_headers(root,{'Content-Type':'application/octet-stream'}))
        with urllib.request.urlopen(req,timeout=3) as response:
            data=json.loads(response.read())
        assert data['ok'] is True and data['resumable'] is False
        assert captured[0][0]==8 and captured[0][1]=='folder/sample.bin' and captured[0][3]==b'files123'
        assert data['path'].endswith('folder/sample.bin')
    finally:
        service.shutdown();thread.join(timeout=2);service.server_close()


def test_transfer_manager_restores_incomplete_job_without_auto_running(tmp_path):
    import json
    from dataclasses import asdict
    root=tmp_path/'jobs';root.mkdir()
    jid='c'*32
    spec={'directory':'/home/nonexistent/projects','names':['weights.bin'],'mode':'drive','session':'','endpoint':'','dest_dir':'/content'}
    (root/(jid+'.json')).write_text(json.dumps({'job':asdict(tj.Job(jid,state='running',percent=48)), 'spec':spec}))
    mgr=tj.TransferManager(SimpleNamespace(),state_dir=root,rclone=('rclone',Path('/tmp/conf'),'mydrive:'))
    assert mgr.snapshot(jid)['state']=='failed'
    assert '重启' in mgr.snapshot(jid)['message']
    assert mgr.specs[jid]==spec


def test_cloud_directory_can_copy_to_drive_without_touching_wsl(local_projects):
    from colab_control.file_ops import manage_file
    fake=SimpleNamespace()
    calls=[]
    fake.ls=lambda session,directory: ([SimpleNamespace(name='dataset',is_dir=True)] if directory=='/content' else [])
    fake.status=lambda session:SimpleNamespace(status='IDLE')
    fake.exec_long_code=lambda session,code,timeout: (calls.append((session,code,timeout)) or 'COLAB_FILE_OPERATION_OK')
    assert manage_file(fake,'gpu',source='remote',source_dir='/content',name='dataset',
        destination='remote',destination_dir='/content/mydrive') == '复制完成'
    assert len(calls)==1 and 'shutil.copytree' in calls[0][1] and calls[0][2]==1800
    assert '/content/mydrive/dataset' in calls[0][1]
    with pytest.raises(ValueError,match='不能直接复制'):
        manage_file(fake,'gpu',source='remote',source_dir='/content',name='dataset',
            destination='local',destination_dir=str(local_projects))
