"""Drive choice is an actual backend operation, not just a visual toggle."""
import json
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

import pytest

from colab_control.backend import ColabBackend, CommandResult, DemoBackend
from colab_control.drive import (
    OFFICIAL, CUSTOM, OFFICIAL_ROOT, CUSTOM_ROOT, validate_drive_mode,
    root_for_mode, mount_point_for_mode,
)
from colab_control.server import build_handler
from auth_helpers import auth_headers, pair_server
from colab_control.workspace import terminal_launch_args, open_wsl_command


def test_drive_mode_paths():
    assert root_for_mode(OFFICIAL) == '/content/drive/MyDrive'
    assert mount_point_for_mode(OFFICIAL) == '/content/drive'
    assert root_for_mode(CUSTOM) == '/content/mydrive'
    assert mount_point_for_mode(CUSTOM) == '/content/mydrive'
    for value in ('', 'mydrive', 'evil', None, 0):
        with pytest.raises(ValueError):
            validate_drive_mode(value)


class FakeRunner:
    def __init__(self):
        self.calls=[]
    def run(self,args,*,stdin=None,timeout=25):
        self.calls.append((args,stdin,timeout))
        if args[0] == 'exec':
            if 'DRIVE_MOUNTED' in (stdin or ''):
                return CommandResult('DRIVE_MOUNTED\n')
            return CommandResult('CACHE_READY: done\n')
        return CommandResult('')


def test_official_drive_status_checks_mount_not_directory():
    runner=FakeRunner()
    backend=ColabBackend(runner)
    assert backend.drive_status('test','official')=='Google Drive 已挂载：/content/drive/MyDrive'
    args,source,timeout=runner.calls[0]
    assert args==['exec','-s','test']
    assert 'os.path.ismount' in source
    assert '/content/drive' in source
    assert '/content/mydrive' not in source


def test_model_cache_removed_but_drive_paths_still_available():
    runner=FakeRunner()
    backend=ColabBackend(runner)
    assert not hasattr(backend,'configure_model_cache')
    assert root_for_mode(OFFICIAL) == OFFICIAL_ROOT
    assert root_for_mode(CUSTOM) == CUSTOM_ROOT

def test_official_mount_is_interactive_wsl_command_not_credential_copy(monkeypatch):
    monkeypatch.setenv('WSL_DISTRO_NAME','Ubuntu')
    monkeypatch.setattr('colab_control.workspace.shutil.which',lambda _:None)
    result=open_wsl_command('train','drivemount')
    assert result['opened'] is False
    assert result['command']=='colab drivemount -s train /content/drive'
    assert 'token' not in result['command']
    with pytest.raises(ValueError): open_wsl_command('invalid;rm','drivemount')


@pytest.fixture
def demo_server():
    server=ThreadingHTTPServer(('127.0.0.1',0),build_handler(DemoBackend(),'token',demo=True))
    t=threading.Thread(target=server.serve_forever,daemon=True)
    t.start()
    try:
        root=f'http://127.0.0.1:{server.server_port}'
        pair_server(root,'token')
        yield root
    finally:
        server.shutdown();t.join(timeout=3);server.server_close()


def test_drive_modes_in_http_api(demo_server):
    def get(path):
        request=urllib.request.Request(demo_server+path,headers=auth_headers(demo_server))
        with urllib.request.urlopen(request,timeout=3) as response:
            return json.load(response)
    bootstrap=get('/api/bootstrap')
    assert bootstrap['drive_modes']==['official','custom']
    assert bootstrap['drive_path']==OFFICIAL_ROOT
    for mode,path in (('official',OFFICIAL_ROOT),('custom',CUSTOM_ROOT)):
        result=get('/api/drive?session=training&endpoint=demo-endpoint&drive_mode='+mode)
        assert result['mode']==mode
        assert result['path']==path
    for path in ('/api/drive?session=training&endpoint=demo-endpoint&drive_mode=bad',
                 '/api/drive/watch?drive_mode=official'):
        with pytest.raises(urllib.error.HTTPError) as err:
            get(path)
        assert err.value.code==400


def test_drive_mount_endpoint_routes_to_terminal(monkeypatch):
    import colab_control.server as srv
    monkeypatch.setattr(srv,'open_wsl_drive_mount', lambda n: {'opened':False,'command':f'colab drivemount -s {n} /content/drive','reason':'no wt'})
    server=ThreadingHTTPServer(('127.0.0.1',0),build_handler(DemoBackend(),'token',demo=False))
    t=threading.Thread(target=server.serve_forever,daemon=True);t.start()
    try:
        root=f'http://127.0.0.1:{server.server_port}'
        pair_server(root,'token')
        url=root+'/api/drive/mount'
        req=urllib.request.Request(url,method='POST',data=json.dumps({'session':'training','endpoint':'demo-endpoint','drive_mode':'official'}).encode(),headers=auth_headers(root,{'Content-Type':'application/json'}))
        with urllib.request.urlopen(req,timeout=4) as response: answer=json.load(response)
        assert answer['ok'] and not answer['opened']
        assert answer['command'].endswith('/content/drive')
    finally:
        server.shutdown();t.join(timeout=3);server.server_close()
