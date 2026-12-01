"""Right-click / drag-and-drop file backend regression tests."""
from pathlib import Path
from types import SimpleNamespace
import pytest
from auth_helpers import auth_headers, pair_server

from colab_control.file_ops import (FileConflict, manage_file, delete_local,
                                    create_folder, entry_name)
from colab_control import workspace


@pytest.fixture
def projects(monkeypatch, tmp_path):
    root = tmp_path / 'projects'
    root.mkdir()
    monkeypatch.setattr(workspace, 'project_root', lambda: root)
    (root / 'alpha').mkdir()
    (root / 'beta').mkdir()
    return root


class FakeBackend:
    def __init__(self):
        self.remote = {'/content': {'file.py': False}, '/content/project': {}}
        self.calls = []
        self.status_value = 'IDLE'

    def ls(self, session, directory):
        return [SimpleNamespace(name=n, is_dir=d) for n, d in self.remote.get(directory, {}).items()]

    def upload(self, session, local, remote):
        self.calls.append(('upload', session, local, remote))
        self.remote.setdefault(str(Path(remote).parent), {})[Path(remote).name] = False
        return 'ok'

    def remote_file_size(self, session, remote):
        return 6

    def remote_file_sha256(self, session, remote):
        import hashlib
        return hashlib.sha256(b'remote').hexdigest()

    def download(self, session, remote, local):
        self.calls.append(('download', session, remote, local))
        Path(local).write_text('remote')

    def remove(self, session, remote):
        self.calls.append(('remove', session, remote))

    def status(self, session):
        return SimpleNamespace(status=self.status_value)

    def exec_code(self, session, code, timeout):
        self.calls.append(('remote_exec', session, code))
        return 'COLAB_FILE_OPERATION_OK'


def test_copy_cut_and_collision(projects):
    a, b = projects/'alpha'/'train.py', projects/'beta'/'train.py'
    a.write_text('training')
    backend=FakeBackend()
    assert manage_file(backend, None, source='local',source_dir=str(a.parent),name=a.name,
                 destination='local',destination_dir=str(b.parent)) == '复制完成'
    assert a.exists() and b.read_text()=='training'
    with pytest.raises(FileConflict):
        manage_file(backend, None, source='local',source_dir=str(a.parent),name=a.name,
                 destination='local',destination_dir=str(b.parent))
    assert manage_file(backend, None, source='local',source_dir=str(a.parent),name=a.name,
                 destination='local',destination_dir=str(b.parent), move=True, overwrite=True) == '移动完成'
    assert not a.exists() and b.read_text()=='training'


def test_renaming_local_file(projects):
    src=projects/'alpha'/'old.txt'; src.write_text('abc')
    manage_file(FakeBackend(),None,source='local',source_dir=str(src.parent),name=src.name,
                destination='local',destination_dir=str(src.parent),dest_name='new.txt',move=True)
    assert not src.exists() and (src.parent/'new.txt').read_text()=='abc'


def test_upload_drag_is_copy_and_never_silent_overwrite(projects):
    src=projects/'alpha'/'train.py'; src.write_text('hello')
    fake=FakeBackend()
    manage_file(fake,'training',source='local',source_dir=str(src.parent),name=src.name,
               destination='remote',destination_dir='/content')
    assert src.read_text()=='hello'
    assert fake.calls[0][0]=='upload'
    fake.remote['/content']['train.py']=False
    with pytest.raises(FileConflict):
        manage_file(fake,'training',source='local',source_dir=str(src.parent),name=src.name,
                    destination='remote',destination_dir='/content')


def test_remote_to_local_copy(projects):
    backend=FakeBackend()
    manage_file(backend,'training',source='remote',source_dir='/content',name='file.py',
                destination='local',destination_dir=str(projects/'alpha'))
    assert (projects/'alpha'/'file.py').read_text()=='remote'
    assert not any(call[0]=='remove' for call in backend.calls)


def test_remote_to_remote_reject_busy_and_avoid_wsl_relay():
    backend=FakeBackend()
    backend.status_value='BUSY (train.py)'
    with pytest.raises(Exception, match='训练结束'):
        manage_file(backend,'training',source='remote',source_dir='/content',name='file.py',
                    destination='remote',destination_dir='/content/project')
    backend.status_value='IDLE'
    manage_file(backend,'training',source='remote',source_dir='/content',name='file.py',
                destination='remote',destination_dir='/content/project')
    assert [x[0] for x in backend.calls]==['remote_exec']
    assert 'shutil.copy2' in backend.calls[-1][2]


def test_folder_ops_delete_and_path_guards(projects):
    fake=FakeBackend()
    create_folder(fake,None,'local',str(projects/'alpha'),'new-folder')
    assert (projects/'alpha'/'new-folder').is_dir()
    delete_local('new-folder',str(projects/'alpha'))
    assert not (projects/'alpha'/'new-folder').exists()
    with pytest.raises(ValueError): entry_name('../token')
    with pytest.raises(ValueError): entry_name('.secret')
    (projects/'alpha'/'folder').mkdir()
    (projects/'alpha'/'folder'/'file').write_text('no')
    with pytest.raises(OSError): delete_local('folder',str(projects/'alpha'))
    outside=projects.parent/'outside'; outside.write_text('secret')
    (projects/'alpha'/'linked').symlink_to(outside)
    with pytest.raises(ValueError): delete_local('linked',str(projects/'alpha'))


def test_file_explorer_ui_exports():
    root = Path(__file__).resolve().parents[1]/'src/colab_control/web'
    js=(root/'app.js').read_text()
    css=(root/'app.css').read_text()
    for marker in ['fileContextMenu(', 'fileManage(', 'pasteFile(', 'dragstart', "getData('application/x-colab-control-entry')", 'function defaultTrainingPath(']:
        assert marker in js
    for old in ['进入 Colab 终端', '训练脚本启动前还会校验两次采样', 'class="transfer-bar surface"']:
        assert old not in js
    assert 'file-context-menu' in css


def test_file_manage_http_copy_and_conflict(projects):
    import json, threading, urllib.error, urllib.request
    from http.server import ThreadingHTTPServer
    from colab_control.backend import DemoBackend
    from colab_control.server import build_handler
    (projects/'alpha'/'dataset.csv').write_text('x,y\n1,2\n')
    server=ThreadingHTTPServer(('127.0.0.1',0),build_handler(DemoBackend(),'csrf-token',demo=False))
    th=threading.Thread(target=server.serve_forever,daemon=True);th.start()
    try:
        root=f'http://127.0.0.1:{server.server_port}'
        pair_server(root,'csrf-token')
        url=root+'/api/files/manage'
        body=json.dumps(dict(source='local',source_dir=str(projects/'alpha'),name='dataset.csv',
                             destination='local',destination_dir=str(projects/'beta'),move=False)).encode()
        req=lambda: urllib.request.Request(url,data=body,method='POST',headers=auth_headers(
            root,{'Content-Type':'application/json'}))
        with urllib.request.urlopen(req(),timeout=4) as response:
            data=json.loads(response.read())
            assert response.status==200 and data['ok']
        assert (projects/'beta'/'dataset.csv').read_text()=='x,y\n1,2\n'
        assert (projects/'alpha'/'dataset.csv').exists()
        with pytest.raises(urllib.error.HTTPError) as info:
            urllib.request.urlopen(req(),timeout=4)
        assert info.value.code==409
        assert (projects/'alpha'/'dataset.csv').exists()
    finally:
        server.shutdown();th.join(timeout=3);server.server_close()
