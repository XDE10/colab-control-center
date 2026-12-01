import json
import pytest
from auth_helpers import auth_headers, pair_server
from colab_control import preferences


def test_save_preferences_without_credentials(tmp_path, monkeypatch):
    monkeypatch.setenv('XDG_CONFIG_HOME',str(tmp_path))
    assert preferences.load()=={}
    value={'driveMode':'custom','language':'en','theme':'dark','refresh':20,'gpuRefresh':3}
    assert preferences.save(value)==value
    assert preferences.load()==value
    assert (preferences.path().stat().st_mode & 0o777)==0o600
    text=preferences.path().read_text()
    assert 'token' not in text.lower()
    with pytest.raises(ValueError): preferences.save({'refreshToken':'secret'})
    with pytest.raises(ValueError): preferences.save({'driveMode':'../../evil'})
    with pytest.raises(ValueError): preferences.save({'refresh':True})
    assert preferences.load()==value


def test_settings_restored_across_browser_ports(tmp_path, monkeypatch):
    import threading, urllib.request
    from http.server import ThreadingHTTPServer
    from colab_control.backend import DemoBackend
    from colab_control.server import build_handler
    monkeypatch.setenv('XDG_CONFIG_HOME',str(tmp_path))
    preferences.save({'driveMode':'custom','theme':'dark','language':'zh','gpuRefresh':5,'refresh':20})
    for i in range(2):
        srv=ThreadingHTTPServer(('127.0.0.1',0),build_handler(DemoBackend(),'test',demo=True))
        t=threading.Thread(target=srv.serve_forever,daemon=True);t.start()
        try:
            root=f'http://127.0.0.1:{srv.server_port}'
            pair_server(root,'test')
            request=urllib.request.Request(root+'/api/bootstrap',headers=auth_headers(root))
            with urllib.request.urlopen(request,timeout=3) as r:
                result=json.loads(r.read())
            assert result['saved_settings']['driveMode']=='custom'
        finally:
            srv.shutdown();t.join(timeout=2);srv.server_close()
